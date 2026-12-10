from copy import deepcopy
from datetime import date, datetime, timedelta
import os
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from pathodesk.api import app
from pathodesk.patients import PatientSession


class PatientWorkflowTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        authorities = patch.dict(os.environ, {"PATHODESK_ISSUING_AUTHORITIES":
            '[{"system":"urn:synthetic:referrer","name":"Synthetic Referrer"},'
            '{"system":"urn:synthetic:other","name":"Synthetic Other"}]'})
        authorities.start()
        self.addCleanup(authorities.stop)
        self.session = PatientSession()
        patcher = patch("pathodesk.api.session", self.session)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    def registration(self, **updates):
        return {"request_id": str(uuid4()), "first_name": "Élodie-Anne",
                "last_name": "O’Example 山田", "birth_date": "1980-05-12", **updates}

    async def register(self, **updates):
        response = await self.client.post("/api/patients", json=self.registration(**updates))
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def create(self, patient, accession="SYN-A"):
        response = await self.client.post("/api/reports/drafts", json={
            "patient_id": patient["id"], "request_id": str(uuid4()),
            "accession_number": accession, "specimen_identifier": "A",
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    async def test_registration_validation_search_and_optional_fields(self):
        for updates in (
            {"first_name": ""}, {"last_name": "  "}, {"birth_date": None}, {"birth_date": "2023-02-29"},
            {"birth_date": (date.today() + timedelta(days=1)).isoformat()},
            {"external_identifiers": [{"system": "bad namespace", "value": "001"}]},
            {"external_identifiers": [{"system": "https://pathodesk.example/laboratory-patient", "value": "001"}]},
        ):
            with self.subTest(updates=updates):
                response = await self.client.post("/api/patients", json=self.registration(**updates))
                self.assertEqual(response.status_code, 422)
        patient = await self.register()
        self.assertEqual(patient["revision"], 1)

        self.assertEqual(patient["created_at"], patient["modified_at"])
        self.assertIsNotNone(datetime.fromisoformat(patient["created_at"]).tzinfo)
        self.assertIsNone(patient["administrative_gender"])
        self.assertEqual((await self.client.get(f"/api/patients/{patient['id']}/reports")).json(), [])
        full = await self.register(
            middle_names="Marie  Claire", birth_date="1981-05-12", administrative_gender="unknown",
            external_identifiers=[{"system": "urn:synthetic:referrer", "value": "000007"}],
            street_address="Synthetic Street", address_line_2="Unit A", postal_code="00000",
            city="Synthetic City", region="Synthetic Region", country="Synthetic Country",
            telephone="+00 0000", email="test@example.org", comments="Synthetic comment\nSecond line",
        )
        self.assertNotEqual(patient["laboratory_identifier"], full["laboratory_identifier"])
        for query in ("ÉLODIE", "o’example", "marie", "Élodie-Anne O’Example", "1981-05-12", "000007",
                      "urn:synthetic:referrer|000007", full["laboratory_identifier"], "Marie  Claire"):
            found = (await self.client.get("/api/patients", params={"q": query})).json()
            self.assertIn(full["id"], [entry["id"] for entry in found], query)
        self.assertEqual((await self.client.get(f"/api/patients/{full['id']}")).json(), full)
        self.assertEqual(full["external_identifiers"][0]["value"], "000007")

    async def test_issuing_authorities_and_independent_session_numbers(self):
        directory = await self.client.get("/api/issuing-authorities")
        self.assertEqual(directory.json(), [
            {"system": "urn:synthetic:other", "name": "Synthetic Other"},
            {"system": "urn:synthetic:referrer", "name": "Synthetic Referrer"},
        ])
        pair = {"system": "urn:synthetic:referrer", "value": "00042"}
        first = await self.register(external_identifiers=[pair])
        conflict = await self.client.post("/api/patients", json=self.registration(
            first_name="Different", external_identifiers=[pair]))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["detail"]["patient_id"], first["id"])
        second = await self.register(first_name="Different",
                                     external_identifiers=[{**pair, "system": "urn:synthetic:other"}])
        results = await self.client.get("/api/patients", params={"q": "00042"})
        self.assertEqual({row["id"] for row in results.json()}, {first["id"], second["id"]})
        self.assertNotEqual(self.session._number_prefix, PatientSession()._number_prefix)
        self.assertNotEqual(first["laboratory_identifier"], second["laboratory_identifier"])
        with patch.dict(os.environ, {"PATHODESK_ISSUING_AUTHORITIES": "[]"}):
            unknown = await self.client.post("/api/patients", json=self.registration(
                first_name="Unconfigured", external_identifiers=[pair]))
            self.assertEqual(unknown.json()["detail"]["code"], "issuing_authority_not_configured")
            retained = await self.client.get(f"/api/patients/{first['id']}")
            self.assertEqual(retained.json()["external_identifiers"], [pair])
            edited = await self.client.put(f"/api/patients/{first['id']}", json={
                "first_name": first["first_name"], "last_name": first["last_name"],
                "birth_date": first["birth_date"], "revision": 1, "external_identifiers": [],
                "comments": "Synthetic correction",
            })
            self.assertEqual(edited.status_code, 200, edited.text)
            self.assertEqual(edited.json()["external_identifiers"], [pair])
        with patch.dict(os.environ, {"PATHODESK_ISSUING_AUTHORITIES":
                '[{"system":"urn:synthetic:one","name":"Synthetic"},'
                '{"system":"urn:synthetic:two","name":"synthetic"}]'}):
            self.assertEqual((await self.client.get("/api/issuing-authorities")).status_code, 503)
            await self.register(first_name="No external number", birth_date="1984-05-12")

    async def test_one_edit_duplicate_review_requires_all_candidates_to_be_confirmed(self):
        def payload(first, confirmed=()):
            return self.registration(first_name=first, last_name="A", birth_date="2001-01-01",
                                     confirmed_matches=list(confirmed))

        endpoint = "/api/patients"
        original = (await self.client.post(endpoint, json=payload("Ahmed"))).json()
        warning = await self.client.post(endpoint, json=payload("Ahmad"))
        self.assertEqual(warning.status_code, 409)
        candidate, = warning.json()["detail"]["matches"]
        self.assertEqual(candidate["match_reason"], "first_name_one_edit")
        self.assertEqual(candidate["id"], original["id"])
        distinct = await self.client.post(endpoint, json=payload("Ahmad", [original["id"]]))
        self.assertEqual(distinct.status_code, 201)
        refreshed = await self.client.post(endpoint, json=payload("Ahmed", [original["id"]]))
        self.assertEqual(refreshed.status_code, 409)
        self.assertEqual({row["id"]: row["match_reason"] for row in refreshed.json()["detail"]["matches"]}, {
            original["id"]: "exact_names", distinct.json()["id"]: "first_name_one_edit",
        })

    async def test_duplicates_need_explicit_confirmation_and_replays_are_idempotent(self):
        request = self.registration(middle_names="First")
        original = (await self.client.post("/api/patients", json=request)).json()
        replay = await self.client.post("/api/patients", json=request)
        self.assertEqual(replay.json()["id"], original["id"])
        distinct = self.registration(first_name="  E\u0301LODIE-ANNE ", middle_names="Second")
        warning = await self.client.post("/api/patients", json=distinct)
        self.assertEqual(warning.status_code, 409)
        self.assertEqual(warning.json()["detail"]["matches"][0]["id"], original["id"])
        created = await self.client.post("/api/patients", json={**distinct, "confirmed_matches": [original["id"]]})
        self.assertEqual(created.status_code, 201)
        self.assertNotEqual(created.json()["id"], original["id"])
        self.assertEqual(created.json()["first_name"], distinct["first_name"])
        self.assertEqual(len((await self.client.get("/api/patients")).json()), 2)
        other = await self.register(first_name="Synthetic")
        correction = {**{key: distinct[key] for key in ("first_name", "last_name", "birth_date")}, "revision": 1}
        conflict = await self.client.put(f"/api/patients/{other['id']}", json=correction)
        self.assertEqual(len(conflict.json()["detail"]["matches"]), 2)

    async def test_report_lifecycle_preserves_canonical_identity_and_draft_metadata(self):
        patient = await self.register(middle_names="Marie", comments="Private synthetic comment",
                                      street_address="Private synthetic address", telephone="Private synthetic phone",
                                      email="private@example.org",
                                      external_identifiers=[{"system": "urn:synthetic:referrer", "value": "00009"}])
        other = await self.register(first_name="Other")
        invalid = await self.client.post("/api/reports/drafts", json={
            "patient_id": str(uuid4()), "request_id": str(uuid4()),
            "accession_number": "SYN-UNKNOWN", "specimen_identifier": "A",
        })
        self.assertEqual(invalid.status_code, 404)
        first = await self.create(patient)
        second = await self.create(patient, "SYN-B")
        separate = await self.create(other)
        draft = deepcopy(first["draft"])
        self.assertEqual(first["draft"]["patient"], second["draft"]["patient"])
        self.assertNotEqual(draft["case"]["id"], second["draft"]["case"]["id"])
        self.assertNotEqual(draft["case"]["specimens"][0]["id"], second["draft"]["case"]["specimens"][0]["id"])
        self.assertEqual(len((await self.client.get("/api/patients")).json()), 2)
        self.assertEqual(len((await self.client.get(f"/api/patients/{patient['id']}/reports")).json()), 2)
        demographic_edit = await self.client.put(f"/api/patients/{patient['id']}", json={
            "revision": 1, "first_name": patient["first_name"], "middle_names": "Marie Claire",
            "last_name": patient["last_name"], "birth_date": patient["birth_date"],
        })
        updated = demographic_edit.json()
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(updated["laboratory_identifier"], patient["laboratory_identifier"])
        self.assertEqual(updated["external_identifiers"], patient["external_identifiers"])
        path = f"/api/reports/drafts/{draft['id']}"
        draft["case"]["specimens"][0]["sections"]["gross_description"] = "Synthetic change 🧪\n"
        draft["case"]["specimens"][0]["expanded_findings"] = ["immunohistochemistry"]
        draft["case"]["specimens"][0]["findings_review_required"] = True
        draft["patient"]["given_names"] = "Stale synthetic name"
        forged = deepcopy(draft)
        forged["patient"]["id"] = other["id"]
        self.assertEqual((await self.client.put(path, json={"revision": 1, "draft": forged})).status_code, 409)
        saved = await self.client.put(path, json={"revision": 1, "draft": draft})
        self.assertEqual(saved.status_code, 200, saved.text)
        reopened = (await self.client.get(path)).json()
        self.assertEqual(reopened, saved.json())
        self.assertEqual(reopened["draft"]["case"], draft["case"])
        self.assertEqual(reopened["draft"]["patient"]["given_names"], "Élodie-Anne Marie Claire")
        self.assertEqual((await self.client.put(path, json={"revision": 1, "draft": draft})).status_code, 409)
        self.assertEqual((await self.client.get(f"/api/reports/drafts/{separate['draft']['id']}")).json(), separate)

        case = draft["case"]
        specimen = case["specimens"][0]
        clinical = {"id": draft["id"], "case_id": case["id"], "reporting_pathologist": "Dr. Synthetic",
                    "patient": {**draft["patient"], "cases": [{
                        "id": case["id"], "accession_number": case["accession_number"],
                        "specimens": [{"id": specimen["id"], "identifier": "A", "specimen_name": "Synthetic biopsy"}],
                    }]}, "specimen_findings": [{"specimen_id": specimen["id"],
                                                 "gross_description": "Synthetic gross finding"}]}
        text = (await self.client.post("/api/reports/preview", json=clinical)).json()["text"]
        for visible in ("Élodie-Anne Marie Claire", patient["laboratory_identifier"], "00009",
                        "Synthetic gross finding", "Draft (unsigned)"):
            self.assertIn(visible, text)
        for hidden in ("Stale synthetic name", "Private synthetic", "private@example.org"):
            self.assertNotIn(hidden, text)

    async def test_report_creation_replay_and_cross_report_specimen_reuse(self):
        patient = await self.register()
        request = {"patient_id": patient["id"], "request_id": str(uuid4()),
                   "accession_number": "SYN-REPLAY", "specimen_identifier": "A"}
        first = await self.client.post("/api/reports/drafts", json=request)
        replay = await self.client.post("/api/reports/drafts", json=request)
        self.assertEqual(first.json(), replay.json())
        self.assertEqual((await self.client.post("/api/reports/drafts", json={
            **request, "accession_number": "SYN-CHANGED",
        })).status_code, 409)
        second = await self.create(patient, "SYN-OWNERSHIP")
        previous = first.json()["draft"]
        specimen = previous["case"]["specimens"].pop()
        removed = await self.client.put(f"/api/reports/drafts/{previous['id']}", json={
            "draft": previous, "revision": 1,
        })
        self.assertEqual(removed.status_code, 200)
        draft = second["draft"]
        draft["case"]["specimens"].append(specimen)
        rejected = await self.client.put(f"/api/reports/drafts/{draft['id']}", json={
            "draft": draft, "revision": 1,
        })
        self.assertEqual(rejected.status_code, 409)

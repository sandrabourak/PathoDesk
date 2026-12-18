"""Focused machine-authentication and input boundary checks."""

from dataclasses import replace
from time import time
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx2 as httpx
from pydantic import ValidationError

from pathodesk.clinical_repository import ClinicalError
from pathodesk.interoperability.fhir.r4.api import _cursor, _pairs, _token, capability, operation_definition
from pathodesk.interoperability.fhir.r4.identity import bundle_id
from pathodesk.interoperability.fhir.r4.inbound import IdentifierInput, PatientInput, RequestInput
from pathodesk.interoperability.fhir.r4.machine import IntegrationSettings, authenticate_machine


class FhirApiBoundaryTests(TestCase):
    def setUp(self):
        self.settings = IntegrationSettings(
            "http://127.0.0.1:8000/fhir/R4", "http://127.0.0.1:8080/realms/synthetic-fhir",
            "pathodesk-fhir-api", "pathodesk-fhir-api", "fixture", b"fixture-cursor-key".ljust(32, b"-"),
        )
        self.claims = {
            "active": True, "iss": self.settings.issuer, "typ": "Bearer", "aud": ["pathodesk-fhir-api"],
            "client_id": "pathodesk-fhir-sender", "sub": str(uuid4()), "scope": "pathodesk-fhir",
            "exp": int(time()) + 240,
        }

    def test_denies_invalid_token_claims(self):
        for changed in (
            {"active": False}, {"iss": "https://other.invalid"}, {"aud": "pathodesk-web"},
            {"typ": "Refresh"}, {"typ": "ID"}, {"exp": int(time()) - 1}, {"nbf": int(time()) + 50},
            {"scope": "profile"}, {"client_id": "pathodesk-web"}, {"sub": None},
        ):
            with self.subTest(changed=changed), patch(
                "pathodesk.interoperability.fhir.r4.machine._claims", return_value=self.claims | changed
            ), self.assertRaises(ClinicalError) as error:
                authenticate_machine(self.settings, "Bearer fixture")
            self.assertEqual(error.exception.status, 401)

    def test_cursor_bound_to_integration_and_criteria(self):
        with patch("pathodesk.interoperability.fhir.r4.machine._claims", return_value=self.claims):
            principal = authenticate_machine(self.settings, "Bearer fixture")
        position = uuid4()
        token = _cursor(self.settings.cursor_key, principal, "same patient", position=position)
        self.assertEqual(_cursor(self.settings.cursor_key, principal, "same patient", token=token), position)
        for actual_principal, criteria, actual_token in (
            (principal, "different patient", token),
            (replace(principal, subject=str(uuid4())), "same patient", token),
            (principal, "same patient", "A" + token[1:] if token[0] != "A" else "B" + token[1:]),
        ):
            with self.assertRaises(ClinicalError):
                _cursor(self.settings.cursor_key, actual_principal, criteria, token=actual_token)

    def test_introspection_rejects_malformed_oversized_and_unavailable_responses(self):
        client = httpx.Client
        for status, content in ((200, b"{"), (200, b" " * 33000), (503, b"{}"),
                                (200, b'{"active": false, "active": true}')):
            transport = httpx.MockTransport(lambda request: httpx.Response(status, content=content))
            with self.subTest(status=status, length=len(content)), patch(
                "pathodesk.interoperability.fhir.r4.machine.httpx.Client",
                side_effect=lambda **options: client(transport=transport, **options),
            ), self.assertRaises(ClinicalError) as error:
                authenticate_machine(self.settings, "Bearer fixture")
            self.assertEqual(error.exception.status, 503)

    def test_input_scope_rejects_unsupported_fields(self):
        patient = {"resourceType": "Patient", "identifier": [{"system": "urn:fixture", "value": "001"}],
                   "name": [{"given": ["Synthetic"], "family": "Person"}], "birthDate": "2000-01-01"}
        order = {"resourceType": "ServiceRequest", "identifier": [{"system": "urn:fixture", "value": "order"}],
                 "subject": {"reference": "Patient/" + str(uuid4())}, "status": "active", "intent": "order",
                 "code": {"text": "Pathology examination"}}
        self.assertEqual(PatientInput.model_validate(patient).command().external_identifiers[0].value, "001")
        self.assertEqual(RequestInput.model_validate(order).fields()["code"]["text"], "Pathology examination")
        for model, payload in ((PatientInput, patient | {"id": str(uuid4())}),
                               (PatientInput, patient | {"modifierExtension": []}),
                               (RequestInput, order | {"intent": "proposal"}),
                               (RequestInput, order | {"status": "completed"})):
            with self.assertRaises(ValidationError):
                model.model_validate(payload)
        with self.assertRaises(ClinicalError):
            RequestInput.model_validate(order | {"subject": {"reference": "https://external.invalid/Patient/1"}}).patient_id()
        with self.assertRaises(ClinicalError):
            _pairs("identifier=one&identifier=two")
        self.assertEqual(_token("urn:fixture|001"), ("urn:fixture", "001"))

    def test_authored_date_time_preserves_supported_precision(self):
        order = {"resourceType": "ServiceRequest", "identifier": [{"system": "urn:fixture", "value": "001"}],
                 "subject": {"reference": "Patient/" + str(uuid4())}, "status": "active", "intent": "order",
                 "code": {"text": "Pathology examination"}}
        for value in ("2024-02-29", "2024-02-29T10:20:30Z", "2024-02-29T10:20:30.123456789-04:00",
                      "2024-02-29T10:20:30+14:00", "2024-02-29T10:20:30-14:00"):
            with self.subTest(value=value):
                self.assertEqual(RequestInput.model_validate({**order, "authoredOn": value}).fields()["authoredOn"], value)
        for value in ("2023-02-29", "2024-02", "2024-02-29T24:00:00Z", "2024-02-29T10:60:00Z",
                      "2024-02-29T10:20:60Z", "2024-02-29T10:20:30+12:60", "2024-02-29T10:20:30-14:01",
                      "2024-02-29T10:20:30+15:00", "2024-02-29T10:20:30+0200",
                      "2024-02-29T10:20:30", "2024-02-29T10:20Z"):
            with self.subTest(value=value), self.assertRaises((ValueError, ClinicalError)):
                RequestInput.model_validate({**order, "authoredOn": value}).fields()

    def test_identifier_input_and_exact_search_share_the_supported_grammar(self):
        pair = IdentifierInput(system="urn:Fixture", value="00Ab")
        self.assertEqual(_token("urn:Fixture|00Ab"), (pair.system, pair.value))
        for system, value in (("relative/path", "001"), ("urn:fi$xture", "001"), ("urn:fixture", " 001"),
                              ("urn:fixture", "00|1"), ("urn:fixture", "00\x011"), ("urn:fixture", "00\x7f1")):
            with self.subTest(system=system, value=value):
                with self.assertRaises((ValueError, ValidationError)):
                    IdentifierInput(system=system, value=value)
                with self.assertRaises(ClinicalError):
                    _token(f"{system}|{value}")

    def test_operation_discovery_and_representation_version(self):
        resources = capability()["rest"][0]["resource"]
        self.assertEqual([resource["type"] for resource in resources], ["Patient", "ServiceRequest", "DiagnosticReport"])
        self.assertEqual(resources[-1]["operation"][0]["definition"], operation_definition()["url"])
        version = uuid4()
        self.assertNotEqual(bundle_id(version), bundle_id(version, "r4-1"))
        self.assertNotEqual(bundle_id(version, "r4-1"), bundle_id(version, "r4-2"))

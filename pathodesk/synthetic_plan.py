"""Reproducible, database-independent scenario selection."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from random import Random

from .clinical_commands import RegisterPersistentPatient
from .synthetic_scenarios import PATIENT_NAMES, SCENARIOS, Scenario


DOMAINS = dict(zip(SCENARIOS, (100, 38, 25, 25, 25, 13, 12, 12), strict=True))
PATIENT_CASES = (28, 6, *([1] * 50), *([2] * 25), *([4] * 15), *([7] * 8))
SPECIMEN_COUNTS = (27, *([1] * 100), *([2] * 75), *([3] * 50), *([7] * 19), *([8] * 5))
COMPLETENESS = {"new": 25, "early": 50, "partial": 75, "full": 100}
COMPLEXITY = {"simple": 125, "intermediate": 87, "complex": 38}
ANCHOR = date(2025, 10, 1)


@dataclass(frozen=True)
class PlannedCase:
    domain: str
    scenario: Scenario
    received: date
    count: int
    completeness: str
    complexity: str
    prenatal: bool = False


@dataclass(frozen=True)
class PlannedPatient:
    registration: RegisterPersistentPatient
    cases: tuple[PlannedCase, ...]


def build_plan(seed: int, patients: int = 100, cases: int = 250) -> tuple[PlannedPatient, ...]:
    if not 4 <= patients <= 100 or not patients <= cases <= 250:
        raise ValueError("Choose 4–100 patients and between that patient count and 250 cases.")
    random = Random(seed)
    default = (patients, cases) == (100, 250)
    distribution = list(PATIENT_CASES if default else [1] * patients)
    if not default:
        for index in range(cases - patients):
            distribution[index % patients] += 1

    def shuffled(counts, fixed):
        remainder = Counter(counts)
        remainder.subtract(fixed.values())
        values = list(remainder.elements())
        random.shuffle(values)
        return [fixed[i] if i in fixed else values.pop() for i in range(cases)]

    placenta_index = sum(distribution[:2])
    longitudinal = {i: "GI" for i in range(distribution[0])}
    if distribution[1] > 1:
        longitudinal.update({i: "Breast" for i in range(distribution[0], placenta_index)})
    longitudinal[placenta_index] = "Other"
    domains = shuffled(DOMAINS if default else Counter(tuple(SCENARIOS)[i % len(SCENARIOS)] for i in range(cases)) +
                       Counter(longitudinal.values()), longitudinal)
    completeness = shuffled(COMPLETENESS, {0: "full", placenta_index: "full"})
    counts = shuffled(Counter(SPECIMEN_COUNTS), {0: 27, placenta_index: 1})
    complexities = ["simple"] * cases
    ranked = sorted(range(cases), key=lambda i: (counts[i], i), reverse=True)
    for i, index in enumerate(ranked):
        complexities[index] = "complex" if i < min(38, max(1, cases * 38 // 250)) else (
            "intermediate" if i < min(125, max(2, cases // 2)) else "simple")
    result = []
    index = 0
    for patient_index, case_count in enumerate(distribution):
        name_index = patient_index if default or patient_index < patients - 2 else 98 + patient_index - (patients - 2)
        first, last = PATIENT_NAMES[name_index].split("|")
        # Hermione's similar record and its source share this birth date.
        birth = date(1981, 5, 12) if name_index in (10, 99) else date(
            1940 + ((name_index * 17 + seed) % 62), 1 + name_index % 12, 1 + name_index % 27)
        if patient_index == 2:
            birth = ANCHOR
        missing = patient_index == 3
        external = []
        if patient_index % 3 != 2:
            external.append({"system": f"https://example.invalid/pathodesk-fixtures/{'pawnee' if patient_index % 2 else 'gotham'}",
                             "value": f"{seed}-{patient_index // 2:05d}"})
        registration = RegisterPersistentPatient(
            first_name=first, last_name=None if missing else last, birth_date=birth,
            middle_names="Élodie Anne" if patient_index == 0 else "J." if patient_index % 13 == 0 else None,
            administrative_gender=("male", "female", "other", "unknown", None)[patient_index % 5],
            email=f"fictional.{patient_index}@example.invalid" if patient_index % 4 == 0 else None,
            street_address="17 Imaginary Lane" if patient_index % 5 == 0 else None,
            city="Fictional Test Borough" if patient_index % 5 == 0 else None,
            demographic_exceptions={"last_name": "Family name omitted in the fictional referral."} if missing else {},
            external_identifiers=external,
        )
        history = []
        for episode in range(case_count):
            domain = domains[index]
            scenario = random.choice(SCENARIOS[domain])
            if patient_index == 0:
                # The large case is a mapped colonic surveillance set.
                scenario = SCENARIOS["GI"][2] if episode % 3 == 0 else SCENARIOS["GI"][0 if episode % 3 == 1 else 3]
            if patient_index == 1 and case_count > 1:
                scenario = SCENARIOS["Breast"][min(episode, 2)]
            if domain == "Breast" and patient_index != 1 and scenario.key == "breast-excision":
                scenario = SCENARIOS["Breast"][0]
            prenatal = index == placenta_index
            if domain == "Other":
                scenario = SCENARIOS["Other"][0] if prenatal else random.choice(SCENARIOS["Other"][1:])
            if patient_index == 2 and not prenatal:
                domain, scenario = "Other", SCENARIOS["Other"][2]
            received = ANCHOR - timedelta(days=(case_count - episode - 1) * 207 + patient_index)
            if patient_index == 2:
                received = ANCHOR + timedelta(days=episode)
            history.append(PlannedCase(domain, scenario, received, counts[index],
                                       completeness[index], complexities[index], prenatal))
            index += 1
        result.append(PlannedPatient(registration, tuple(history)))
    return tuple(result)

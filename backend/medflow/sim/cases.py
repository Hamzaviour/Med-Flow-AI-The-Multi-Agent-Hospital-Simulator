"""Synthetic patient presentations with scenario ground-truth acuity.

These are fictional teaching cases for an operational simulation. They are not
clinical guidance and the acuity labels are simulation rules, not diagnoses.

Each template fixes the ground-truth acuity. Some templates carry context in
`notes` (history, mechanism of injury) that raises acuity beyond what the vital
signs alone show - this is what separates a keyword/vitals rule from a reasoner.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from medflow.models import PatientCase, Vitals


@dataclass(frozen=True)
class Template:
    complaint: str
    notes: str
    acuity: int
    hr: tuple[int, int]
    sbp: tuple[int, int]
    rr: tuple[int, int]
    spo2: tuple[int, int]
    temp: tuple[float, float]
    pain: tuple[int, int]
    consciousness: str = "alert"
    age: tuple[int, int] = (18, 85)


TEMPLATES: list[Template] = [
    # --- Acuity 1 ---
    Template("Collapsed in waiting room, not breathing normally", "Found by family member.", 1,
             (35, 45), (60, 75), (4, 7), (75, 84), (35.8, 36.6), (0, 0), "unresponsive"),
    Template("Severe difficulty breathing, cannot speak in sentences", "Lips appear blue.", 1,
             (130, 160), (85, 100), (36, 44), (78, 84), (36.5, 37.5), (6, 8), "voice"),
    Template("Major trauma after high-speed road collision", "Ejected from vehicle, drifting in and out of consciousness.", 1,
             (130, 155), (70, 82), (28, 34), (86, 90), (35.5, 36.5), (8, 10), "pain"),
    # --- Acuity 2 ---
    Template("Crushing chest pain radiating to left arm", "Sweating, started 30 minutes ago.", 2,
             (95, 115), (130, 165), (18, 24), (93, 97), (36.5, 37.2), (7, 9)),
    Template("Sudden weakness on one side of the body and slurred speech", "Symptoms began 40 minutes ago.", 2,
             (80, 100), (160, 190), (16, 20), (95, 98), (36.5, 37.2), (0, 2)),
    Template("Mild chest tightness", "Known coronary artery disease, had a stent placed last year; pain started at rest.", 2,
             (78, 92), (125, 145), (16, 20), (96, 98), (36.5, 37.0), (3, 4), "alert", (55, 80)),
    Template("Headache after a fall at home", "Takes blood thinners (anticoagulant); hit head on the floor this morning.", 2,
             (70, 88), (130, 150), (14, 18), (96, 99), (36.4, 37.0), (3, 4), "alert", (65, 90)),
    Template("High fever and confusion", "Recently started chemotherapy.", 2,
             (115, 135), (88, 100), (22, 28), (92, 95), (39.2, 40.2), (4, 6), "voice"),
    Template("Severe allergic reaction after bee sting", "Throat feels tight, hives spreading.", 2,
             (115, 135), (88, 100), (24, 30), (91, 94), (36.6, 37.2), (5, 7)),
    # --- Acuity 3 ---
    Template("Abdominal pain in lower right side", "Pain worsened over 12 hours, mild nausea.", 3,
             (92, 108), (115, 135), (16, 20), (96, 99), (37.8, 38.6), (5, 7)),
    Template("Suspected broken wrist after fall", "Visible deformity, fingers warm and moving.", 3,
             (85, 100), (120, 140), (14, 18), (97, 99), (36.5, 37.0), (6, 7)),
    Template("Persistent vomiting and dizziness", "Unable to keep fluids down for 24 hours.", 3,
             (100, 115), (100, 115), (16, 20), (96, 99), (37.0, 37.8), (3, 5)),
    Template("Asthma flare, using inhaler more often", "Can speak in full sentences.", 3,
             (95, 110), (120, 135), (20, 24), (93, 95), (36.6, 37.2), (2, 4)),
    Template("Fever and productive cough for four days", "", 3,
             (95, 110), (115, 130), (20, 24), (93, 95), (38.3, 39.0), (3, 4)),
    Template("Mild abdominal cramps", "Pregnant, 30 weeks, noticed light bleeding.", 3,
             (80, 95), (110, 125), (14, 18), (97, 99), (36.5, 37.1), (2, 4), "alert", (20, 38)),
    # --- Acuity 4 ---
    Template("Twisted ankle while playing football", "Can bear some weight.", 4,
             (70, 90), (115, 130), (12, 16), (98, 100), (36.4, 37.0), (3, 5)),
    Template("Small cut on hand that needs closing", "Bleeding controlled with pressure.", 4,
             (70, 88), (115, 130), (12, 16), (98, 100), (36.4, 37.0), (2, 4)),
    Template("Ear pain and mild fever", "", 4,
             (80, 95), (110, 125), (14, 18), (98, 100), (37.6, 38.2), (3, 4)),
    Template("Painful urination for two days", "", 4,
             (72, 90), (115, 130), (12, 16), (98, 100), (36.8, 37.6), (2, 4)),
    # --- Acuity 5 ---
    Template("Needs repeat prescription for blood pressure tablets", "Ran out yesterday, feels well.", 5,
             (65, 80), (125, 140), (12, 16), (98, 100), (36.4, 36.9), (0, 0)),
    Template("Mild sore throat for a day", "", 5,
             (68, 82), (110, 125), (12, 16), (98, 100), (36.6, 37.3), (1, 2)),
    Template("Rash on forearm, not itchy", "Present for a week, no other symptoms.", 5,
             (65, 80), (110, 125), (12, 16), (98, 100), (36.4, 36.9), (0, 1)),
    Template("Wants a check-up after a minor cold", "", 5,
             (65, 80), (110, 125), (12, 16), (98, 100), (36.4, 37.0), (0, 1)),
]

FIRST_NAMES = ["Ali", "Fatima", "Yusuf", "Mariam", "Omar", "Aisha", "Bilal", "Zainab", "Hassan", "Noor",
               "Imran", "Hira", "Kamran", "Sana", "Tariq", "Amna", "Faisal", "Rabia", "Usman", "Iqra"]
LAST_NAMES = ["Khan", "Ahmed", "Malik", "Hussain", "Raza", "Qureshi", "Siddiqui", "Sheikh", "Butt", "Chaudhry"]


def make_case(template: Template, rng: random.Random) -> PatientCase:
    return PatientCase(
        complaint=template.complaint,
        age=rng.randint(*template.age),
        vitals=Vitals(
            heart_rate=rng.randint(*template.hr),
            systolic_bp=rng.randint(*template.sbp),
            resp_rate=rng.randint(*template.rr),
            spo2=rng.randint(*template.spo2),
            temperature=round(rng.uniform(*template.temp), 1),
            pain=rng.randint(*template.pain),
            consciousness=template.consciousness,  # type: ignore[arg-type]
        ),
        notes=template.notes,
        true_acuity=template.acuity,
    )


# Arrival mix for a normal day (weights by acuity).
ACUITY_WEIGHTS = {1: 0.04, 2: 0.16, 3: 0.32, 4: 0.28, 5: 0.20}


def random_case(rng: random.Random, acuity: int | None = None) -> PatientCase:
    if acuity is None:
        levels = list(ACUITY_WEIGHTS)
        acuity = rng.choices(levels, weights=[ACUITY_WEIGHTS[a] for a in levels])[0]
    options = [t for t in TEMPLATES if t.acuity == acuity]
    return make_case(rng.choice(options), rng)


def case_by_complaint(fragment: str, rng: random.Random) -> PatientCase:
    for template in TEMPLATES:
        if fragment.lower() in template.complaint.lower():
            return make_case(template, rng)
    raise KeyError(fragment)


# FIRST_NAMES alternates male / female, so the index gives the (synthetic) sex used for the avatar.
SEX_OF = {name: ("M" if i % 2 == 0 else "F") for i, name in enumerate(FIRST_NAMES)}


def random_name(rng: random.Random, case: PatientCase | None = None) -> tuple[str, str]:
    """Return (name, sex). Same RNG draws as before, so seeded runs are unchanged."""
    first, last = rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)
    if case is not None and "pregnan" in f"{case.complaint} {case.notes}".lower() and SEX_OF[first] == "M":
        first = FIRST_NAMES[FIRST_NAMES.index(first) + 1]  # keep the case plausible
    return f"{first} {last}", SEX_OF[first]

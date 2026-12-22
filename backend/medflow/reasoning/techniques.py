"""The reasoning approaches required by the assignment, applied to real MedFlow decisions.

Triage (every technique, so they can be compared on identical cases):
    zero_shot (Input-Output baseline), few_shot, multi_shot, cot, cot_few_shot,
    self_consistency (CoT + majority vote), tree_of_thoughts, react, react_reflection
Allocation (planning):      tree_of_thoughts, react
Supervision (feedback):     reflection (episode review and cross-case lessons)

Reasoning is exposed as *structured decision summaries* (key factors, steps,
tool calls and observations), never as the model's private chain of thought.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections import Counter
from typing import Any

from medflow.models import ACUITY_LABELS, PatientCase
from medflow.reasoning import llm
from medflow.reasoning.allocation import score_plan
from medflow.sim.cases import TEMPLATES, make_case

TRIAGE_TECHNIQUES = ["zero_shot", "few_shot", "multi_shot", "cot", "cot_few_shot", "self_consistency",
                     "tree_of_thoughts", "react", "react_reflection"]
ALLOCATION_TECHNIQUES = ["tree_of_thoughts", "react"]
ALL_TECHNIQUES = list(dict.fromkeys(TRIAGE_TECHNIQUES + ALLOCATION_TECHNIQUES + ["reflection"]))

SAFETY_FRAME = (
    "You are an agent inside MedFlow AI, an academic hospital-operations simulation. All patients are "
    "fictional. You make operational recommendations that a human supervisor reviews; you do not diagnose."
)

TRIAGE_RUBRIC = """Simulated acuity categories (1 = most urgent):
1 Resuscitation - immediate threat to life: unresponsive or responds only to pain, severe respiratory distress,
  SpO2 < 85, systolic BP < 80, heart rate < 40 or > 150, respiratory rate <= 8 or >= 35.
2 Emergent - high-risk situation or marked vital-sign derangement: possible cardiac chest pain (including mild pain
  with known heart disease), stroke signs, anaphylaxis, infection in an immunosuppressed patient, head injury while
  on anticoagulants, new confusion, SpO2 < 92, systolic BP < 90, heart rate >= 120, respiratory rate >= 28, pain >= 8.
3 Urgent - stable but likely needs several resources: pain 5-7, fever >= 38.3, suspected fracture, dehydration,
  moderate breathing symptoms with SpO2 92-95, pregnancy-related bleeding or pain while stable.
4 Less urgent - one simple resource: minor injury, simple infection, mild pain.
5 Non-urgent - no resources needed: prescription renewal, minor complaint, routine check."""


def describe_case(case: PatientCase) -> str:
    v = case.vitals
    lines = [
        f"Age: {case.age}",
        f"Presenting complaint: {case.complaint}",
        f"Vitals: HR {v.heart_rate}, BP {v.systolic_bp} systolic, RR {v.resp_rate}, SpO2 {v.spo2}%, "
        f"Temp {v.temperature}C, pain {v.pain}/10, consciousness: {v.consciousness}",
    ]
    if case.notes:
        lines.append(f"Context: {case.notes}")
    return "\n".join(lines)


# ---------------------------------------------------------------- examples
def _examples(indices: list[int], seed: int) -> list[PatientCase]:
    rng = random.Random(seed)
    return [make_case(TEMPLATES[i], rng) for i in indices]


# Few-shot: three demonstrations spanning the scale.
FEW_SHOT = _examples([3, 10, 19], seed=11)
# Multi-shot: ten demonstrations covering every category, including context-driven ones.
MULTI_SHOT = _examples([0, 2, 3, 5, 7, 10, 14, 15, 17, 19], seed=12)
# Few-shot CoT, self-consistency and the ReAct case library all use the same worked examples
# (eight worked examples covering every category), so the compared techniques see the same knowledge.
COT_EXAMPLES = MULTI_SHOT[:6] + [MULTI_SHOT[7], MULTI_SHOT[9]]  # templates 0,2,3,5,7,10,15,19: every category

EXAMPLE_RATIONALES = {
    0: "unresponsive with failing breathing and circulation",
    1: "cannot speak in sentences, SpO2 below 85",
    2: "major trauma with reduced consciousness and low blood pressure",
    3: "chest pain with features of a cardiac cause",
    5: "chest symptoms at rest in a patient with known coronary disease",
    7: "fever and confusion while immunosuppressed by chemotherapy",
    10: "deformity suggests fracture, pain 6-7, stable vitals",
    14: "pregnancy with bleeding, vitals stable",
    15: "minor injury needing one resource",
    17: "simple infection with mild symptoms",
    19: "prescription renewal, no resources needed",
}


def _format_examples(cases: list[PatientCase], with_rationale: bool) -> str:
    blocks = []
    for i, case in enumerate(cases, 1):
        idx = next(j for j, t in enumerate(TEMPLATES) if t.complaint == case.complaint)
        answer = f"Acuity: {case.true_acuity} ({ACUITY_LABELS[case.true_acuity]})"
        if with_rationale:
            answer += f"\nKey factor: {EXAMPLE_RATIONALES.get(idx, '')}"
        blocks.append(f"Example {i}\n{describe_case(case)}\n{answer}")
    return "\n\n".join(blocks)


# ----------------------------------------------------------------- schemas
TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "acuity": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "key_factors": {"type": "array", "items": {"type": "string"}},
        "escalate_to_human": {"type": "boolean"},
        "summary": {"type": "string"},
    },
    "required": ["acuity", "key_factors", "escalate_to_human", "summary"],
    "additionalProperties": False,
}

COT_SCHEMA = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "description": "Structured decision summary: observations, risk factors, category check.",
            "items": {
                "type": "object",
                "properties": {"step": {"type": "string"}, "finding": {"type": "string"}},
                "required": ["step", "finding"],
                "additionalProperties": False,
            },
        },
        **TRIAGE_SCHEMA["properties"],
    },
    "required": ["steps", *TRIAGE_SCHEMA["required"]],
    "additionalProperties": False,
}

COT_INSTRUCTION = (
    "Work through the decision in explicit steps and report each as a short finding: "
    "(1) vital-sign red flags, (2) high-risk features in complaint and context, "
    "(3) which category's criteria are met first from the top of the scale, (4) final category."
)


def _triage_system(lessons: list[str] | None) -> str:
    system = f"{SAFETY_FRAME}\nYou are the Patient Triage Agent. Assign a simulated acuity category.\n\n{TRIAGE_RUBRIC}"
    if lessons:
        system += "\n\nLessons from previous simulation reviews:\n" + "\n".join(f"- {x}" for x in lessons)
    return system


def _pack(results: list[llm.LLMResult], data: dict[str, Any], steps: int,
          trace: list[Any], **extra: Any) -> dict[str, Any]:
    """Common return shape for every triage technique: answer + measured cost."""
    total = llm.combine(results, data)
    return {
        "acuity": int(data["acuity"]),
        "summary": data.get("summary", ""),
        "key_factors": data.get("key_factors", []),
        "escalate_to_human": bool(data.get("escalate_to_human", False)),
        "latency_ms": total.latency_ms,
        "wall_ms": total.wall_ms,
        "input_tokens": total.input_tokens,
        "output_tokens": total.output_tokens,
        "cost_usd": round(total.cost_usd, 6),
        "calls": total.calls,
        "steps": steps,
        "trace": trace,
        **extra,
    }


async def triage(technique: str, case: PatientCase, lessons: list[str] | None = None,
                 samples: int = 5, prior: dict[str, Any] | None = None) -> dict[str, Any]:
    """Run one triage technique. Returns acuity, structured trace, step count and usage.

    Reasoning steps are counted the same way for every technique: one per recorded unit of
    reasoning (a direct answer, a CoT step, a ToT branch or evaluation, a ReAct cycle, a
    reflection round).
    """
    system = _triage_system(lessons)
    patient = f"Patient to triage:\n{describe_case(case)}"
    if technique == "zero_shot":  # Input-Output baseline: no examples, no explicit reasoning
        r = await llm.structured(system, patient, TRIAGE_SCHEMA)
        return _pack([r], r.data, 1, [])
    if technique == "few_shot":
        r = await llm.structured(system, f"{_format_examples(FEW_SHOT, False)}\n\n{patient}", TRIAGE_SCHEMA)
        return _pack([r], r.data, 1, [])
    if technique == "multi_shot":
        r = await llm.structured(system, f"{_format_examples(MULTI_SHOT, False)}\n\n{patient}", TRIAGE_SCHEMA)
        return _pack([r], r.data, 1, [])
    if technique == "cot":
        r = await llm.structured(system, f"{patient}\n\n{COT_INSTRUCTION}", COT_SCHEMA)
        return _pack([r], r.data, len(r.data.get("steps", [])), r.data.get("steps", []))
    if technique == "cot_few_shot":
        r = await llm.structured(system, _cot_few_shot_prompt(patient), COT_SCHEMA)
        return _pack([r], r.data, len(r.data.get("steps", [])), r.data.get("steps", []))
    if technique == "self_consistency":
        return await _self_consistency(system, patient, samples)
    if technique == "tree_of_thoughts":
        return await _tot_triage(system, patient)
    if technique == "react":
        return await _react_triage(system, case)
    if technique == "react_reflection":
        first = prior or await _react_triage(system, case)
        return await _reflect_triage(system, case, first)
    raise ValueError(f"unknown triage technique {technique}")


def _cot_few_shot_prompt(patient: str) -> str:
    return f"{_format_examples(COT_EXAMPLES, True)}\n\n{patient}\n\n{COT_INSTRUCTION}"


# ------------------------------------------------- CoT + self-consistency
async def _self_consistency(system: str, patient: str, samples: int) -> dict[str, Any]:
    """Sample several independent few-shot CoT answers and take the majority vote."""
    prompt = _cot_few_shot_prompt(patient)
    runs = await asyncio.gather(*[llm.structured(system, prompt, COT_SCHEMA) for _ in range(samples)],
                                return_exceptions=True)
    good = [r for r in runs if isinstance(r, llm.LLMResult)]
    if not good:
        raise llm.LLMUnavailable(f"all {samples} samples failed: {runs[0]}")
    votes = Counter(int(r.data["acuity"]) for r in good)
    top = votes.most_common()
    acuity, count = top[0]
    # Tie-break towards the more urgent category: under-triage is the costlier error.
    tied = [a for a, c in top if c == count]
    acuity = min(tied)
    winner = next(r for r in good if int(r.data["acuity"]) == acuity)
    data = {**winner.data, "acuity": acuity,
            "escalate_to_human": any(r.data["escalate_to_human"] for r in good)}
    # Samples run in parallel, so the wall-clock latency is the slowest sample.
    packed = _pack(good, data, sum(len(r.data.get("steps", [])) for r in good),
                   [{"type": "sample", "acuity": int(r.data["acuity"]), "steps": len(r.data.get("steps", []))}
                    for r in good],
                   agreement=round(count / len(good), 2), votes={str(k): v for k, v in votes.items()},
                   samples=len(good))
    packed["latency_ms"] = max(r.latency_ms for r in good)
    packed["wall_ms"] = max(r.wall_ms for r in good)
    return packed


# ------------------------------------------------------- Tree of Thoughts
TOT_PERSPECTIVES = [
    "vital signs: which category's numeric thresholds are crossed",
    "high-risk features: complaint, history, medications, mechanism of injury",
    "stability and resources: how many resources the patient will need and how quickly they could deteriorate",
]

TOT_GEN_SCHEMA = {
    "type": "object",
    "properties": {
        "branches": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "perspective": {"type": "string"},
                    "acuity": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
                    "argument": {"type": "string"},
                },
                "required": ["perspective", "acuity", "argument"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["branches"],
    "additionalProperties": False,
}

TOT_EVAL_SCHEMA = {
    "type": "object",
    "properties": {
        "evaluations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "branch": {"type": "integer"},
                    "score": {"type": "integer", "minimum": 0, "maximum": 10},
                    "flaw": {"type": "string"},
                },
                "required": ["branch", "score", "flaw"],
                "additionalProperties": False,
            },
        },
        "selected_branch": {"type": "integer"},
        **TRIAGE_SCHEMA["properties"],
    },
    "required": ["evaluations", "selected_branch", *TRIAGE_SCHEMA["required"]],
    "additionalProperties": False,
}


async def _tot_triage(system: str, patient: str) -> dict[str, Any]:
    """Generate one reasoning branch per perspective, evaluate every branch, select one."""
    lines = "\n".join(f"Branch {i + 1}: {p}" for i, p in enumerate(TOT_PERSPECTIVES))
    gen = await llm.structured(
        system,
        f"{patient}\n\nExplore {len(TOT_PERSPECTIVES)} separate lines of reasoning, one per branch, each looking "
        f"only through its own lens:\n{lines}\nFor each branch give the category that lens supports and a short "
        f"argument.",
        TOT_GEN_SCHEMA,
    )
    branches = gen.data["branches"][: len(TOT_PERSPECTIVES)]
    listing = "\n".join(f"Branch {i + 1} ({b['perspective']}): category {b['acuity']} - {b['argument']}"
                        for i, b in enumerate(branches))
    sel = await llm.structured(
        system,
        f"{patient}\n\nCandidate reasoning branches:\n{listing}\n\nEvaluate each branch against the rubric. The "
        f"rubric is applied from the top: the most urgent category whose criteria are met wins, so a branch that "
        f"ignores a criterion another branch found is flawed. Score each branch 0-10, name its main flaw (or "
        f"'none'), select the best branch and give the final category.",
        TOT_EVAL_SCHEMA,
    )
    trace: list[dict[str, Any]] = [{"type": "branch", "branch": i + 1, "perspective": b["perspective"],
                                    "acuity": b["acuity"], "argument": b["argument"]} for i, b in enumerate(branches)]
    trace += [{"type": "evaluation", **e} for e in sel.data["evaluations"]]
    trace.append({"type": "selection", "branch": sel.data["selected_branch"], "acuity": sel.data["acuity"]})
    steps = len(branches) + len(sel.data["evaluations"]) + 1
    return _pack([gen, sel], sel.data, steps, trace, branches=[b["acuity"] for b in branches])


# ------------------------------------------------------------------ ReAct
# Examples the ReAct agent can retrieve: the same cases the few-shot CoT prompt shows, so both
# techniques have access to identical knowledge.
def vital_red_flags(case: PatientCase) -> list[dict[str, Any]]:
    """Deterministic check of the rubric's numeric thresholds (vital signs only, no context)."""
    v = case.vitals
    checks = [
        (1, v.consciousness in ("pain", "unresponsive"), f"consciousness '{v.consciousness}'"),
        (1, v.spo2 < 85, f"SpO2 {v.spo2} < 85"),
        (1, v.systolic_bp < 80, f"systolic BP {v.systolic_bp} < 80"),
        (1, v.heart_rate < 40 or v.heart_rate > 150, f"heart rate {v.heart_rate} outside 40-150"),
        (1, v.resp_rate <= 8 or v.resp_rate >= 35, f"respiratory rate {v.resp_rate} outside 9-34"),
        (2, v.consciousness == "voice", "responds only to voice (new confusion)"),
        (2, 85 <= v.spo2 < 92, f"SpO2 {v.spo2} < 92"),
        (2, 80 <= v.systolic_bp < 90, f"systolic BP {v.systolic_bp} < 90"),
        (2, 120 <= v.heart_rate <= 150, f"heart rate {v.heart_rate} >= 120"),
        (2, 28 <= v.resp_rate < 35, f"respiratory rate {v.resp_rate} >= 28"),
        (2, v.pain >= 8, f"pain {v.pain}/10 >= 8"),
        (3, 5 <= v.pain <= 7, f"pain {v.pain}/10 in 5-7"),
        (3, v.temperature >= 38.3, f"temperature {v.temperature} >= 38.3"),
        (3, 92 <= v.spo2 <= 95, f"SpO2 {v.spo2} in 92-95"),
    ]
    return [{"category": cat, "criterion": text} for cat, hit, text in checks if hit]


def _tokens(text: str) -> set[str]:
    return {w.strip(".,;:()'\"").lower() for w in text.split() if len(w) > 3}


def search_case_library(query: str, k: int = 2) -> list[dict[str, Any]]:
    q = _tokens(query)
    scored = []
    for case in COT_EXAMPLES:
        idx = next(j for j, t in enumerate(TEMPLATES) if t.complaint == case.complaint)
        overlap = len(q & _tokens(f"{case.complaint} {case.notes}"))
        if overlap:
            scored.append((overlap, {"complaint": case.complaint, "context": case.notes,
                                     "acuity": case.true_acuity, "key_factor": EXAMPLE_RATIONALES.get(idx, "")}))
    scored.sort(key=lambda x: -x[0])
    return [s for _, s in scored[:k]]


def _rubric_by_category() -> dict[int, str]:
    """Split the rubric into one full entry per category (entries wrap over several lines)."""
    out: dict[int, str] = {}
    current = 0
    for line in TRIAGE_RUBRIC.split("\n")[1:]:
        if line[:1].isdigit():
            current = int(line[0])
            out[current] = line.strip()
        elif current:
            out[current] += " " + line.strip()
    return out


RUBRIC_LINES = _rubric_by_category()

TRIAGE_TOOLS = [
    {"name": "get_vital_signs", "description": "Read the patient's measured vital signs.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "get_history", "description": "Read the patient's age and recorded context (history, medication, "
                                           "mechanism of injury).",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "check_red_flags", "description": "Check the vital signs against the rubric's numeric thresholds. "
                                               "Does not consider history or complaint.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "search_case_library", "description": "Find similar past cases with their confirmed category.",
     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"],
                      "additionalProperties": False}},
    {"name": "lookup_rubric", "description": "Read the full criteria for one category.",
     "input_schema": {"type": "object", "properties": {"category": {"type": "integer", "enum": [1, 2, 3, 4, 5]}},
                      "required": ["category"], "additionalProperties": False}},
    {"name": "submit_triage", "description": "Submit the final category. Ends the loop.",
     "input_schema": TRIAGE_SCHEMA},
]

REACT_MAX_TURNS = 6


async def _react_triage(system: str, case: PatientCase) -> dict[str, Any]:
    """Reason -> Act (tool) -> Observe until `submit_triage` or the turn limit.

    The agent starts with only the age and complaint; vitals, history and similar cases must be
    fetched with actions, so every observation is something it chose to look at.
    """

    def execute(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "get_vital_signs":
            return case.vitals.model_dump()
        if name == "get_history":
            return {"age": case.age, "context": case.notes or "nothing recorded"}
        if name == "check_red_flags":
            flags = vital_red_flags(case)
            return {"flags": flags or "no vital-sign thresholds crossed"}
        if name == "search_case_library":
            return {"similar_cases": search_case_library(args.get("query", case.complaint)) or "no similar cases"}
        if name == "lookup_rubric":
            return {"criteria": RUBRIC_LINES.get(int(args.get("category", 0)), "unknown category")}
        raise ValueError(f"unknown tool {name}")

    react_system = system.split("\n\n")[0] + ("\nYou triage by gathering evidence with tools before deciding. "
                                              "Categories: 1 Resuscitation, 2 Emergent, 3 Urgent, 4 Less urgent, "
                                              "5 Non-urgent. Use lookup_rubric for the exact criteria.")
    if "Lessons from previous" in system:
        react_system += "\n\n" + system[system.index("Lessons from previous"):]
    user = f"New patient: age {case.age}, presenting complaint: {case.complaint}. Decide the category."
    result = await llm.tool_loop(react_system, user, TRIAGE_TOOLS, execute, final_tool="submit_triage",
                                 max_turns=REACT_MAX_TURNS)
    data = result.data
    if "acuity" not in data:
        raise llm.LLMUnavailable("submit_triage called without a category")
    cycles = sum(1 for t in result.trace if t["type"] == "action")
    return _pack([result], {**data, "acuity": int(data["acuity"])}, cycles, result.trace,
                 tools_used=[t["tool"] for t in result.trace if t["type"] == "action"])


# ------------------------------------------------------------- Reflection
REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "weaknesses": {"type": "array", "items": {"type": "string"},
                       "description": "Concrete problems in the answer; empty if none."},
        "verdict": {"type": "string", "enum": ["keep", "revise"]},
        **TRIAGE_SCHEMA["properties"],
    },
    "required": ["weaknesses", "verdict", *TRIAGE_SCHEMA["required"]],
    "additionalProperties": False,
}

REFLECT_MAX_ROUNDS = 2


async def _reflect_triage(system: str, case: PatientCase, first: dict[str, Any]) -> dict[str, Any]:
    """Self-reflection: critique the ReAct answer against the rubric and revise it if needed.

    Stops when the critic keeps the answer or after REFLECT_MAX_ROUNDS rounds.
    """
    current = {k: first[k] for k in ("acuity", "summary", "key_factors", "escalate_to_human")}
    evidence = [t for t in first.get("trace", []) if t.get("type") == "observation"]
    rounds: list[dict[str, Any]] = []
    results: list[llm.LLMResult] = []
    for n in range(1, REFLECT_MAX_ROUNDS + 1):
        r = await llm.structured(
            system,
            f"{_reflect_prompt(case, evidence, current)}\n\nThis is review round {n} of {REFLECT_MAX_ROUNDS}.",
            REFLECT_SCHEMA,
        )
        results.append(r)
        d = r.data
        rounds.append({"type": "reflection", "round": n, "verdict": d["verdict"], "weaknesses": d["weaknesses"],
                       "acuity_before": current["acuity"], "acuity_after": int(d["acuity"])})
        if d["verdict"] == "keep" or int(d["acuity"]) == current["acuity"]:
            break
        current = {"acuity": int(d["acuity"]), "summary": d["summary"], "key_factors": d["key_factors"],
                   "escalate_to_human": d["escalate_to_human"]}
    # Cost = the ReAct run it reflected on + the reflection rounds.
    packed = _pack(results, current, len(rounds), first.get("trace", []) + rounds,
                   react_acuity=first["acuity"], revised=current["acuity"] != first["acuity"],
                   reflection_rounds=len(rounds))
    for key in ("latency_ms", "wall_ms", "input_tokens", "output_tokens", "calls", "steps"):
        packed[key] += first.get(key, 0)
    packed["cost_usd"] = round(packed["cost_usd"] + first.get("cost_usd", 0.0), 6)
    return packed


def _reflect_prompt(case: PatientCase, evidence: list[dict[str, Any]], answer: dict[str, Any]) -> str:
    return (f"You are reviewing another agent's triage decision.\n\nPatient record:\n{describe_case(case)}\n\n"
            f"Evidence the agent gathered:\n{json.dumps(evidence, default=str)}\n\n"
            f"Agent's answer:\n{json.dumps(answer)}\n\n"
            "Check the answer against the rubric from category 1 downwards. Look for: high-risk history or "
            "context that was ignored, vital signs misread, over-triage of a stable patient. List concrete "
            "weaknesses. If the category is right, return verdict 'keep' with the same category. Otherwise return "
            "'revise' with the corrected category, factors and summary.")


# -------------------------------------------------------------- allocation
PLAN_ITEM = {
    "type": "object",
    "properties": {
        "patient_id": {"type": "string"},
        "doctor_id": {"type": "string"},
        "bed_id": {"type": ["string", "null"]},
    },
    "required": ["patient_id", "doctor_id", "bed_id"],
    "additionalProperties": False,
}

ALLOCATION_RULES = """Allocation rules:
- Each doctor and each bed can take at most one patient now; patients left out keep waiting.
- Acuity 1-3 patients need a bed; acuity 1-2 need an emergency (E*) bed. Acuity 4-5 are seen without a bed (bed_id null).
- Acuity 1-2 should be seen by an emergency doctor; acuity 3-5 by a general doctor. Crossing departments is allowed
  but less suitable.
- Prefer doctors with lower current workload. Never leave a more urgent patient waiting to treat a less urgent one
  when the same resources could serve the urgent patient."""


def _situation_text(situation: dict[str, Any]) -> str:
    return json.dumps({k: situation[k] for k in ("patients", "doctors", "beds")}, indent=1)


async def tree_of_thoughts(situation: dict[str, Any], branches: int = 3) -> dict[str, Any]:
    """Generate several allocation plans, evaluate each with the simulator, then select."""
    system = f"{SAFETY_FRAME}\nYou are the Emergency Coordination Agent planning resource allocation.\n\n{ALLOCATION_RULES}"
    gen_schema = {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "strategy": {"type": "string"},
                        "plan": {"type": "array", "items": PLAN_ITEM},
                    },
                    "required": ["strategy", "plan"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["candidates"],
        "additionalProperties": False,
    }
    gen = await llm.structured(
        system,
        f"Current situation:\n{_situation_text(situation)}\n\nPropose {branches} genuinely different allocation "
        f"strategies (for example: most-urgent-first, maximise patients seen, protect emergency capacity). "
        f"Give each a short strategy name and a complete plan.",
        gen_schema,
    )
    trace: list[dict[str, Any]] = []
    evaluated = []
    for i, candidate in enumerate(gen.data["candidates"][:branches]):
        score = score_plan(situation, candidate["plan"])
        evaluated.append({"branch": i + 1, "strategy": candidate["strategy"], "plan": candidate["plan"], **score})
        trace.append({"type": "branch", "branch": i + 1, "strategy": candidate["strategy"],
                      "cost": score["cost"], "violations": score["violations"]})
    select_schema = {
        "type": "object",
        "properties": {
            "selected_branch": {"type": "integer"},
            "final_plan": {"type": "array", "items": PLAN_ITEM},
            "justification": {"type": "string"},
        },
        "required": ["selected_branch", "final_plan", "justification"],
        "additionalProperties": False,
    }
    sel = await llm.structured(
        system,
        f"Situation:\n{_situation_text(situation)}\n\nCandidate plans with simulator evaluation (lower cost is better; "
        f"violations make a plan infeasible):\n{json.dumps(evaluated, indent=1)}\n\n"
        f"Select the best branch. You may refine it to fix violations or improve cost. Return the final plan.",
        select_schema,
    )
    final = sel.data["final_plan"]
    final_score = score_plan(situation, final)
    trace.append({"type": "selection", "branch": sel.data["selected_branch"], "justification": sel.data["justification"],
                  "cost": final_score["cost"]})
    return {
        "plan": final,
        "score": final_score,
        "summary": sel.data["justification"],
        "latency_ms": gen.latency_ms + sel.latency_ms,
        "input_tokens": gen.input_tokens + sel.input_tokens,
        "output_tokens": gen.output_tokens + sel.output_tokens,
        "trace": trace,
    }


REACT_TOOLS = [
    {
        "name": "get_waiting_patients",
        "description": "List patients waiting for care with their simulated acuity and minutes waited.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_available_doctors",
        "description": "List doctors free right now, with department and current workload. Optionally filter by department.",
        "input_schema": {
            "type": "object",
            "properties": {"department": {"type": "string", "enum": ["emergency", "general"]}},
            "additionalProperties": False,
        },
    },
    {
        "name": "check_bed_availability",
        "description": "List free beds. Optionally filter by zone (emergency or ward).",
        "input_schema": {
            "type": "object",
            "properties": {"zone": {"type": "string", "enum": ["emergency", "ward"]}},
            "additionalProperties": False,
        },
    },
    {
        "name": "validate_plan",
        "description": "Ask the simulation engine to check a draft plan. Returns cost, violations and feasibility.",
        "input_schema": {
            "type": "object",
            "properties": {"plan": {"type": "array", "items": PLAN_ITEM}},
            "required": ["plan"],
            "additionalProperties": False,
        },
    },
    {
        "name": "recommend_allocation",
        "description": "Submit the final allocation recommendation for human-supervised execution.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"plan": {"type": "array", "items": PLAN_ITEM}, "summary": {"type": "string"}},
            "required": ["plan", "summary"],
            "additionalProperties": False,
        },
    },
]


async def react(situation: dict[str, Any]) -> dict[str, Any]:
    """Reason -> act (tool call) -> observe, until a recommendation is submitted."""

    def execute(name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "get_waiting_patients":
            return {"patients": situation["patients"]}
        if name == "get_available_doctors":
            dept = args.get("department")
            return {"doctors": [d for d in situation["doctors"] if dept is None or d["department"] == dept]}
        if name == "check_bed_availability":
            zone = args.get("zone")
            return {"beds": [b for b in situation["beds"] if zone is None or b["zone"] == zone]}
        if name == "validate_plan":
            return score_plan(situation, args.get("plan", []))
        raise ValueError(f"unknown tool {name}")

    system = (f"{SAFETY_FRAME}\nYou are the Doctor Allocation Agent. Use the tools to inspect the hospital, "
              f"validate a draft, then call recommend_allocation.\n\n{ALLOCATION_RULES}")
    result = await llm.tool_loop(system, "New allocation cycle. Patients are waiting; decide who is seen now.",
                                 REACT_TOOLS, execute, final_tool="recommend_allocation")
    plan = result.data.get("plan", [])
    return {
        "plan": plan,
        "score": score_plan(situation, plan),
        "summary": result.data.get("summary", ""),
        "latency_ms": result.latency_ms,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "trace": result.trace,
    }


# -------------------------------------------------------------- reflection
POLICY_BOUNDS = {
    "cross_department_wait": (0.0, 30.0),
    "overcrowding_queue": (4.0, 20.0),
    "ed_capacity_warning": (0.5, 1.0),
    "ed_bed_overflow_limit": (0.0, 1.0),
}

REFLECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "assessment": {"type": "string"},
        "lessons": {"type": "array", "items": {"type": "string"}},
        "adjustments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "parameter": {"type": "string", "enum": list(POLICY_BOUNDS)},
                    "new_value": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["parameter", "new_value", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["assessment", "lessons", "adjustments"],
    "additionalProperties": False,
}


async def reflect_on_episode(metrics: dict[str, Any], policy: dict[str, float],
                             decisions: list[dict[str, Any]]) -> dict[str, Any]:
    system = (f"{SAFETY_FRAME}\nYou are the Hospital Supervisor Agent reviewing a finished simulation episode. "
              "Identify what went well and what caused delays, write short reusable lessons for the other agents, "
              "and propose at most two bounded policy adjustments (or none if performance was good).\n"
              f"Policy parameters and allowed ranges: {json.dumps(POLICY_BOUNDS)}\n"
              "cross_department_wait: minutes an acuity 1-2 patient waits for an emergency doctor before any doctor "
              "may take them. ed_bed_overflow_limit: ED occupancy below which acuity-3 patients may use ED beds.")
    user = (f"Episode metrics:\n{json.dumps(metrics, indent=1)}\n\nCurrent policy:\n{json.dumps(policy)}\n\n"
            f"Recent agent decisions:\n{json.dumps(decisions[-25:], indent=1, default=str)}")
    result = await llm.structured(system, user, REFLECTION_SCHEMA, effort="medium")
    adjustments = []
    for adj in result.data["adjustments"][:2]:
        lo, hi = POLICY_BOUNDS[adj["parameter"]]
        adjustments.append({**adj, "new_value": max(lo, min(hi, float(adj["new_value"])))})
    return {**result.data, "adjustments": adjustments, "latency_ms": result.latency_ms}


async def reflect_on_triage_errors(errors: list[dict[str, Any]]) -> list[str]:
    """Turn misclassified training cases into lessons used by later triage calls."""
    schema = {
        "type": "object",
        "properties": {"lessons": {"type": "array", "items": {"type": "string"}}},
        "required": ["lessons"],
        "additionalProperties": False,
    }
    system = (f"{SAFETY_FRAME}\nYou are the Hospital Supervisor Agent. Review triage mistakes from a training batch "
              f"and write at most five short, general lessons that would prevent similar mistakes. Do not mention "
              f"specific patient IDs.\n\n{TRIAGE_RUBRIC}")
    result = await llm.structured(system, json.dumps(errors, indent=1), schema, effort="medium")
    return result.data["lessons"][:5]

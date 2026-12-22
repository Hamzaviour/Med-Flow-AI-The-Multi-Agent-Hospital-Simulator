"""Comparative evaluation of the reasoning techniques on identical, fixed inputs.

Every number reported here is measured from real runs; nothing is precomputed.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from medflow.agents.triage import rules_triage
from medflow.memory.store import MemoryStore
from medflow.models import PatientCase
from medflow.reasoning import llm, techniques
from medflow.reasoning.allocation import ALLOCATION_SITUATIONS, greedy_plan, optimal_plan, score_plan
from medflow.sim.cases import TEMPLATES, make_case


def triage_eval_cases(seed: int = 2024) -> list[PatientCase]:
    """One case per template, vitals drawn with a fixed seed (different from the example seeds)."""
    rng = random.Random(seed)
    return [make_case(t, rng) for t in TEMPLATES]


JOBS: dict[str, dict[str, Any]] = {}


def new_job(kind: str) -> dict[str, Any]:
    job = {"id": uuid.uuid4().hex[:10], "kind": kind, "status": "running", "progress": 0, "total": 0,
           "results": [], "error": None, "started": time.time()}
    JOBS[job["id"]] = job
    return job


def _summarise_triage(technique: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if r.get("predicted") is not None]
    metrics: dict[str, Any] = {
        "cases": len(rows),
        "errors": len(rows) - len(ok),
        "accuracy": round(sum(r["predicted"] == r["truth"] for r in ok) / len(ok), 3) if ok else None,
        "within_one": round(sum(abs(r["predicted"] - r["truth"]) <= 1 for r in ok) / len(ok), 3) if ok else None,
        "undertriage_rate": round(sum(r["predicted"] > r["truth"] for r in ok) / len(ok), 3) if ok else None,
        "critical_recall": None,
        "avg_latency_ms": round(mean(r["latency_ms"] for r in ok)) if ok else None,
        "avg_tokens": round(mean(r["tokens"] for r in ok)) if ok else None,
    }
    critical = [r for r in ok if r["truth"] <= 2]
    if critical:
        metrics["critical_recall"] = round(sum(r["predicted"] <= 2 for r in critical) / len(critical), 3)
    repeats = [r for r in ok if r.get("repeat_predictions")]
    if repeats:
        metrics["consistency"] = round(mean(
            Counter(r["repeat_predictions"]).most_common(1)[0][1] / len(r["repeat_predictions"]) for r in repeats), 3)
    agreements = [r["agreement"] for r in ok if "agreement" in r]
    if agreements:
        metrics["avg_self_agreement"] = round(mean(agreements), 3)
    return metrics


async def run_triage_eval(job: dict[str, Any], memory: MemoryStore, technique_list: list[str],
                          limit: int | None = None, repeats: int = 1) -> None:
    cases = triage_eval_cases()[:limit] if limit else triage_eval_cases()
    job["total"] = len(technique_list) * len(cases)
    sem = asyncio.Semaphore(4)
    for technique in technique_list:
        rows: list[dict[str, Any]] = []

        async def one(case: PatientCase) -> dict[str, Any]:
            if technique == "rules":
                started = time.perf_counter()
                acuity, _ = rules_triage(case)
                return {"complaint": case.complaint, "truth": case.true_acuity, "predicted": acuity,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 3), "tokens": 0}
            async with sem:
                preds = []
                first: dict[str, Any] | None = None
                try:
                    for _ in range(max(1, repeats)):
                        out = await techniques.triage(technique, case)
                        preds.append(out["acuity"])
                        first = first or out
                except Exception as exc:  # noqa: BLE001 - recorded as an error row
                    return {"complaint": case.complaint, "truth": case.true_acuity, "predicted": None,
                            "error": str(exc)[:200], "latency_ms": 0, "tokens": 0}
                assert first is not None
                row = {"complaint": case.complaint, "truth": case.true_acuity, "predicted": first["acuity"],
                       "latency_ms": first["latency_ms"],
                       "tokens": first["input_tokens"] + first["output_tokens"], "summary": first["summary"],
                       "trace": first.get("trace")}
                if repeats > 1:
                    row["repeat_predictions"] = preds
                if "agreement" in first:
                    row["agreement"] = first["agreement"]
                return row

        for coro in asyncio.as_completed([one(c) for c in cases]):
            rows.append(await coro)
            job["progress"] += 1
        metrics = _summarise_triage(technique, rows)
        model = "rules" if technique == "rules" else llm.model_name()
        memory.record_eval("triage", technique, model, metrics, rows)
        job["results"].append({"technique": technique, "metrics": metrics})


async def run_allocation_eval(job: dict[str, Any], memory: MemoryStore, technique_list: list[str]) -> None:
    job["total"] = len(technique_list) * len(ALLOCATION_SITUATIONS)
    optimal = [optimal_plan(s) for s in ALLOCATION_SITUATIONS]
    for technique in technique_list:
        rows = []
        for situation, best in zip(ALLOCATION_SITUATIONS, optimal):
            started = time.perf_counter()
            try:
                if technique == "rules":
                    plan = greedy_plan(situation)
                    out = {"plan": plan, "score": score_plan(situation, plan), "latency_ms": 0,
                           "input_tokens": 0, "output_tokens": 0, "trace": [], "summary": "greedy rule policy"}
                    out["latency_ms"] = round((time.perf_counter() - started) * 1000, 3)
                elif technique == "tree_of_thoughts":
                    out = await techniques.tree_of_thoughts(situation)
                elif technique == "react":
                    out = await techniques.react(situation)
                else:
                    raise ValueError(technique)
                score = out["score"]
                rows.append({
                    "situation": situation["name"], "cost": score["cost"], "optimal_cost": best["cost"],
                    "feasible": score["feasible"], "violations": score["violations"],
                    "optimal": score["cost"] <= best["cost"] + 1e-6,
                    "patients_seen": len(score["assigned"]), "latency_ms": out["latency_ms"],
                    "tokens": out["input_tokens"] + out["output_tokens"], "plan": out["plan"],
                    "summary": out["summary"], "trace": out["trace"],
                })
            except Exception as exc:  # noqa: BLE001
                rows.append({"situation": situation["name"], "error": str(exc)[:200]})
            job["progress"] += 1
        ok = [r for r in rows if "error" not in r]
        metrics = {
            "situations": len(rows),
            "errors": len(rows) - len(ok),
            "optimal_rate": round(sum(r["optimal"] for r in ok) / len(ok), 3) if ok else None,
            "feasible_rate": round(sum(r["feasible"] for r in ok) / len(ok), 3) if ok else None,
            "avg_cost_gap": round(mean(r["cost"] - r["optimal_cost"] for r in ok), 2) if ok else None,
            "avg_latency_ms": round(mean(r["latency_ms"] for r in ok)) if ok else None,
            "avg_tokens": round(mean(r["tokens"] for r in ok)) if ok else None,
        }
        memory.record_eval("allocation", technique, "rules" if technique == "rules" else llm.model_name(),
                           metrics, rows)
        job["results"].append({"technique": technique, "metrics": metrics})


async def run_reflection_triage_eval(job: dict[str, Any], memory: MemoryStore, base: str = "few_shot") -> None:
    """Reflection: score a test split, learn lessons from training-split errors, re-score the test split."""
    cases = triage_eval_cases()
    rng = random.Random(7)
    order = list(range(len(cases)))
    rng.shuffle(order)
    train = [cases[i] for i in order[: len(cases) // 2]]
    test = [cases[i] for i in order[len(cases) // 2:]]
    job["total"] = len(train) + 2 * len(test) + 1

    async def score(batch: list[PatientCase], lessons: list[str] | None) -> list[dict[str, Any]]:
        out = []
        for case in batch:
            try:
                r = await techniques.triage(base, case, lessons=lessons)
                out.append({"complaint": case.complaint, "notes": case.notes, "truth": case.true_acuity,
                            "predicted": r["acuity"], "latency_ms": r["latency_ms"],
                            "tokens": r["input_tokens"] + r["output_tokens"]})
            except Exception as exc:  # noqa: BLE001
                out.append({"complaint": case.complaint, "truth": case.true_acuity, "predicted": None,
                            "error": str(exc)[:200], "latency_ms": 0, "tokens": 0})
            job["progress"] += 1
        return out

    before = await score(test, None)
    train_rows = await score(train, None)
    errors = [{"complaint": r["complaint"], "context": r.get("notes", ""), "predicted": r["predicted"],
               "correct": r["truth"]} for r in train_rows if r["predicted"] not in (None, r["truth"])]
    lessons = await techniques.reflect_on_triage_errors(errors) if errors else []
    job["progress"] += 1
    after = await score(test, lessons)
    m_before = _summarise_triage(base, before)
    m_after = _summarise_triage(base, after)
    metrics = {
        "base_technique": base,
        "train_errors": len(errors),
        "lessons": lessons,
        "accuracy_before": m_before["accuracy"],
        "accuracy_after": m_after["accuracy"],
        "undertriage_before": m_before["undertriage_rate"],
        "undertriage_after": m_after["undertriage_rate"],
        "reflection_improvement": round((m_after["accuracy"] or 0) - (m_before["accuracy"] or 0), 3),
        "avg_latency_ms": m_after["avg_latency_ms"],
        "avg_tokens": m_after["avg_tokens"],
    }
    memory.record_eval("reflection", "reflection", llm.model_name(), metrics, {"before": before, "after": after})  # type: ignore[arg-type]
    job["results"].append({"technique": "reflection", "metrics": metrics})


def run_reflection_sim(scenario: str, seeds: list[int]) -> dict[str, Any]:
    """Offline feedback-loop experiment: run, reflect, re-run the same seeds with the updated policy."""
    from medflow.sim.engine import HospitalEngine

    scratch = MemoryStore("sqlite://")  # isolated memory so experiments never touch the live policy

    def run(seed: int) -> dict[str, Any]:
        engine = HospitalEngine(scratch, seed=seed, record=False)
        engine.reset(seed=seed, scenario=scenario)
        engine.agents.supervisor.use_llm_reflection = False
        engine.auto_reflect = False  # reflection happens once, between the two rounds
        engine.auto_approve = True  # stands in for an administrator approving agent requests
        for _ in range(engine.scenario.duration):
            engine.tick()
        return engine.episode_metrics()

    keys = ["avg_wait", "avg_wait_critical", "avg_care_wait_critical", "critical_within_10", "peak_queue", "seen"]
    before = [run(s) for s in seeds]
    policy_before = scratch.policy()
    # Reflection over the first-round episodes (rule-based supervisor lessons).
    engine = HospitalEngine(scratch, seed=seeds[0], record=False)
    engine.reset(seed=seeds[0], scenario=scenario)
    combined = {k: round(mean(m[k] for m in before), 2) for k in keys}
    combined.update(arrivals=sum(m["arrivals"] for m in before), scenario=scenario,
                    avg_wait_by_acuity={"3": round(mean(m["avg_wait_by_acuity"].get("3", 0) for m in before), 1)},
                    undertriaged=0)
    engine.agents.supervisor.use_llm_reflection = False
    reflection = engine.agents.supervisor.reflect(combined)
    policy_after = scratch.policy()
    after = [run(s) for s in seeds]
    return {
        "scenario": scenario,
        "seeds": seeds,
        "policy_before": policy_before,
        "policy_after": policy_after,
        "lessons": reflection["lessons"],
        "before": {k: round(mean(m[k] for m in before), 2) for k in keys},
        "after": {k: round(mean(m[k] for m in after), 2) for k in keys},
    }


# =====================================================================================
# Main comparison (assignment section 5): every reasoning technique on the same cases
# =====================================================================================
# Held-out test set: twelve presentations covering every category, none of which appears in
# the worked examples used by the few-shot, CoT, self-consistency or ReAct prompts. Five of them
# carry context (history, medication, pregnancy) that raises acuity beyond the vital signs.
COMPARISON_TEMPLATES = [1, 4, 6, 8, 9, 11, 13, 14, 16, 17, 20, 22]
COMPARISON_TECHNIQUES = ["rules", "zero_shot", "few_shot", "cot", "cot_few_shot", "self_consistency",
                         "tree_of_thoughts", "react", "react_reflection"]
TECHNIQUE_LABELS = {
    "rules": "Rule-based baseline (no LLM)",
    "zero_shot": "Input-Output (zero-shot)",
    "few_shot": "Few-Shot (Input-Output)",
    "multi_shot": "Multi-Shot (Input-Output)",
    "cot": "CoT (zero-shot)",
    "cot_few_shot": "Few-Shot CoT",
    "self_consistency": "CoT + Self-Consistency (5 samples)",
    "tree_of_thoughts": "Tree of Thought",
    "react": "ReAct",
    "react_reflection": "ReAct + Reflection",
}
CACHE_DIR = Path(__file__).resolve().parents[2] / "eval_cache"


def comparison_cases() -> list[tuple[int, PatientCase]]:
    """(template index, case) pairs. Vitals come from the same fixed seed as the triage eval."""
    cases = triage_eval_cases()
    return [(i, cases[i]) for i in COMPARISON_TEMPLATES]


def _cache_path(technique: str, template: int, rep: int) -> Path:
    model = llm.model_name().replace("/", "_")
    return CACHE_DIR / "comparison" / model / technique / f"t{template:02d}_r{rep}.json"


def _load(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _save(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row, indent=1, default=str), encoding="utf-8")


async def _comparison_row(technique: str, template: int, case: PatientCase, rep: int) -> dict[str, Any]:
    path = _cache_path(technique, template, rep)
    cached = _load(path)
    if cached is not None:
        return cached
    base = {"technique": technique, "template": template, "repeat": rep, "complaint": case.complaint,
            "context": case.notes, "truth": case.true_acuity}
    if technique == "rules":
        started = time.perf_counter()
        acuity, factors = rules_triage(case)
        row = {**base, "predicted": acuity, "latency_ms": round((time.perf_counter() - started) * 1000, 3),
               "wall_ms": 0, "steps": len(factors) or 1, "calls": 0, "tokens": 0, "cost_usd": 0.0,
               "summary": "; ".join(factors)}
        _save(path, row)
        return row
    prior = None
    if technique == "react_reflection":
        # Reflect on the very same ReAct answer that the ReAct row reports, so the difference
        # between the two rows is caused by reflection alone.
        react_row = await _comparison_row("react", template, case, rep)
        prior = react_row.get("raw")
        if prior is None:
            raise llm.LLMUnavailable("ReAct run failed; nothing to reflect on")
    out = await techniques.triage(technique, case, prior=prior)
    row = {**base, "predicted": out["acuity"], "latency_ms": out["latency_ms"], "wall_ms": out["wall_ms"],
           "steps": out["steps"], "calls": out["calls"], "tokens": out["input_tokens"] + out["output_tokens"],
           "cost_usd": out["cost_usd"], "summary": out["summary"], "key_factors": out["key_factors"],
           "trace": out.get("trace", [])}
    for key in ("agreement", "votes", "branches", "react_acuity", "revised", "reflection_rounds", "tools_used"):
        if key in out:
            row[key] = out[key]
    if technique == "react":
        row["raw"] = out
    _save(path, row)
    return row


def summarise_comparison(technique: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if r.get("predicted") is not None]
    if not ok:
        return {"label": TECHNIQUE_LABELS.get(technique, technique), "runs": len(rows), "errors": len(rows)}
    by_case: dict[int, list[int]] = {}
    for r in ok:
        by_case.setdefault(r["template"], []).append(r["predicted"])
    multi = [v for v in by_case.values() if len(v) > 1]
    critical = [r for r in ok if r["truth"] <= 2]
    context = [r for r in ok if r.get("context")]
    m: dict[str, Any] = {
        "label": TECHNIQUE_LABELS.get(technique, technique),
        "cases": len(by_case),
        "runs": len(rows),
        "errors": len(rows) - len(ok),
        "accuracy": round(sum(r["predicted"] == r["truth"] for r in ok) / len(ok), 3),
        "within_one": round(sum(abs(r["predicted"] - r["truth"]) <= 1 for r in ok) / len(ok), 3),
        "undertriage_rate": round(sum(r["predicted"] > r["truth"] for r in ok) / len(ok), 3),
        "overtriage_rate": round(sum(r["predicted"] < r["truth"] for r in ok) / len(ok), 3),
        "critical_recall": round(sum(r["predicted"] <= 2 for r in critical) / len(critical), 3) if critical else None,
        "context_accuracy": round(sum(r["predicted"] == r["truth"] for r in context) / len(context), 3)
        if context else None,
        # Consistency: share of repeats that agree with the most common answer for the case.
        "consistency": round(mean(Counter(v).most_common(1)[0][1] / len(v) for v in multi), 3) if multi else None,
        "fully_consistent_cases": sum(len(set(v)) == 1 for v in multi) if multi else None,
        "avg_latency_ms": round(mean(r["latency_ms"] for r in ok)),
        "avg_wall_ms": round(mean(r.get("wall_ms", 0) for r in ok)),
        "avg_steps": round(mean(r["steps"] for r in ok), 2),
        "avg_calls": round(mean(r["calls"] for r in ok), 2),
        "avg_tokens": round(mean(r["tokens"] for r in ok)),
        "total_tokens": sum(r["tokens"] for r in ok),
        "avg_cost_usd_equiv": round(mean(r.get("cost_usd", 0.0) for r in ok), 5),
    }
    if technique == "self_consistency":
        m["avg_sample_agreement"] = round(mean(r["agreement"] for r in ok if "agreement" in r), 3)
    if technique == "react_reflection":
        revised = [r for r in ok if r.get("revised")]
        m["revisions"] = len(revised)
        m["revisions_fixed"] = sum(r["react_acuity"] != r["truth"] and r["predicted"] == r["truth"] for r in revised)
        m["revisions_broke"] = sum(r["react_acuity"] == r["truth"] and r["predicted"] != r["truth"] for r in revised)
        m["avg_reflection_rounds"] = round(mean(r.get("reflection_rounds", 0) for r in ok), 2)
    if technique == "react":
        m["avg_tool_calls"] = round(mean(len(r.get("tools_used", [])) for r in ok), 2)
    return m


async def run_comparison(job: dict[str, Any], memory: MemoryStore | None,
                         technique_list: list[str] | None = None, repeats: int = 3,
                         progress: Any = None) -> dict[str, Any]:
    """Run every technique on every comparison case `repeats` times (cached, resumable)."""
    selected = technique_list or COMPARISON_TECHNIQUES
    if "react_reflection" in selected and "react" not in selected:
        selected = ["react", *selected]
    cases = comparison_cases()
    job["total"] = len(selected) * len(cases) * repeats
    rows: dict[str, list[dict[str, Any]]] = {t: [] for t in selected}
    stopped: str | None = None
    for technique in selected:
        async def one(template: int, case: PatientCase, rep: int) -> dict[str, Any]:
            try:
                return await _comparison_row(technique, template, case, rep)
            except llm.UsageLimitReached:
                raise
            except Exception as exc:  # noqa: BLE001 - recorded as an error row, retried on the next run
                return {"technique": technique, "template": template, "repeat": rep, "truth": case.true_acuity,
                        "predicted": None, "error": str(exc)[:300]}

        coros = [one(t, c, rep) for rep in range(repeats) for t, c in cases]
        try:
            for coro in asyncio.as_completed(coros):
                row = await coro
                rows[technique].append(row)
                job["progress"] += 1
                if progress:
                    progress(technique, row)
        except llm.UsageLimitReached as exc:
            stopped = str(exc)
            break
    results = {}
    for technique, trows in rows.items():
        if not trows:
            continue
        metrics = summarise_comparison(technique, trows)
        results[technique] = {"metrics": metrics, "rows": trows}
        job["results"].append({"technique": technique, "metrics": metrics})
        if memory is not None and not stopped:
            light = [{k: v for k, v in r.items() if k not in ("raw", "trace")} for r in trows]
            memory.record_eval("comparison", technique, "rules" if technique == "rules" else llm.model_name(),
                               metrics, light)
    if stopped:
        job["error"] = f"stopped early: {stopped}. Re-run to resume from the cache."
    return {"model": llm.model_name(), "provider": llm.provider(), "repeats": repeats,
            "cases": [{"template": t, "complaint": c.complaint, "context": c.notes, "truth": c.true_acuity,
                       "vitals": c.vitals.model_dump(), "age": c.age} for t, c in cases],
            "results": results, "stopped": stopped}


async def run_reflection_transfer(base: str = "few_shot", repeats: int = 3,
                                  progress: Any = None) -> dict[str, Any]:
    """Cross-case reflection without leakage.

    1. Run `base` on the cases that are NOT in the comparison set (training cases), `repeats` times.
    2. The Supervisor reflects on the mistakes and writes general lessons.
    3. Re-run `base` on the 12 comparison cases with the lessons in the prompt and compare with the
       cached comparison rows for the same technique, cases and repeats (no lessons).
    """
    all_cases = triage_eval_cases()
    train = [(i, c) for i, c in enumerate(all_cases) if i not in COMPARISON_TEMPLATES]
    train_rows = []
    for rep in range(repeats):
        outs = await asyncio.gather(*[techniques.triage(base, c) for _, c in train], return_exceptions=True)
        for (i, c), out in zip(train, outs):
            if isinstance(out, BaseException):
                continue
            train_rows.append({"template": i, "repeat": rep, "complaint": c.complaint, "context": c.notes,
                               "truth": c.true_acuity, "predicted": out["acuity"]})
    errors = [{"complaint": r["complaint"], "context": r["context"], "predicted": r["predicted"],
               "correct": r["truth"]} for r in train_rows if r["predicted"] != r["truth"]]
    unique_errors = [dict(t) for t in {tuple(sorted(e.items())) for e in errors}]
    lessons = await techniques.reflect_on_triage_errors(unique_errors) if unique_errors else []

    before = [await _comparison_row(base, t, c, rep) for rep in range(repeats) for t, c in comparison_cases()]

    async def after_one(t: int, c: PatientCase, rep: int) -> dict[str, Any]:
        out = await techniques.triage(base, c, lessons=lessons)
        row = {"template": t, "repeat": rep, "truth": c.true_acuity, "predicted": out["acuity"],
               "latency_ms": out["latency_ms"], "tokens": out["input_tokens"] + out["output_tokens"],
               "steps": out["steps"], "calls": out["calls"], "complaint": c.complaint, "context": c.notes}
        if progress:
            progress(f"{base}+lessons", row)
        return row

    after = await asyncio.gather(*[after_one(t, c, rep) for rep in range(repeats) for t, c in comparison_cases()])
    m_before = summarise_comparison(base, before)
    m_after = summarise_comparison(base, list(after))
    return {
        "base_technique": base, "repeats": repeats,
        "train_cases": [i for i, _ in train], "train_runs": len(train_rows),
        "train_accuracy": round(sum(r["predicted"] == r["truth"] for r in train_rows) / max(1, len(train_rows)), 3),
        "train_errors": errors, "lessons": lessons,
        "before": m_before, "after": m_after,
        "rows_after": list(after),
    }

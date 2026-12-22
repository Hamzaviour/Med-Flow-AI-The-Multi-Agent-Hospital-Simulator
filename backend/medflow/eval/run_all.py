"""Run every experiment from the command line and write the results to docs/results/.

    cd backend
    uv run python -m medflow.eval.run_all                 # everything, 3 repeats
    uv run python -m medflow.eval.run_all --suites comparison --repeats 3

With no API key this uses the Claude Code CLI and your Claude subscription (see llm.py).
Comparison results are cached per (technique, case, repeat) in backend/eval_cache/, so a run
that stops at a subscription usage limit continues where it left off when started again.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

from medflow.eval import runner
from medflow.memory.store import MemoryStore
from medflow.reasoning import llm

DOCS = Path(__file__).resolve().parents[3] / "docs" / "results"


def _write(name: str, data: Any) -> Path:
    DOCS.mkdir(parents=True, exist_ok=True)
    path = DOCS / name
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    return path


def _progress(technique: str, row: dict[str, Any]) -> None:
    mark = "ERR" if row.get("predicted") is None else ("ok " if row["predicted"] == row["truth"] else "x  ")
    print(f"  {technique:18s} t{row['template']:02d} r{row['repeat']} {mark} "
          f"truth {row['truth']} pred {row.get('predicted')} {row.get('error', '')[:80]}", flush=True)


async def comparison(memory: MemoryStore, repeats: int, techniques: list[str] | None) -> None:
    job = runner.new_job("comparison")
    started = time.time()
    out = await runner.run_comparison(job, memory, techniques, repeats=repeats, progress=_progress)
    out["elapsed_s"] = round(time.time() - started)
    for res in out["results"].values():  # keep the JSON readable: drop the full nested ReAct output
        for row in res["rows"]:
            row.pop("raw", None)
    print("comparison ->", _write("comparison.json", out))
    if out["stopped"]:
        print("STOPPED:", out["stopped"])


async def allocation(memory: MemoryStore) -> None:
    job = runner.new_job("allocation")
    await runner.run_allocation_eval(job, memory, ["rules", "tree_of_thoughts", "react"])
    print("allocation ->", _write("allocation.json", job["results"]))


async def reflection(memory: MemoryStore) -> None:
    job = runner.new_job("reflection")
    await runner.run_reflection_triage_eval(job, memory)
    print("reflection ->", _write("reflection_lessons.json", job["results"]))


async def reflection_transfer(memory: MemoryStore, repeats: int) -> None:
    out = await runner.run_reflection_transfer(repeats=repeats, progress=_progress)
    memory.record_eval("reflection", "reflection (lessons, held-out)", llm.model_name(),
                       {"base_technique": out["base_technique"], "train_errors": len(out["train_errors"]),
                        "lessons": out["lessons"], "accuracy_before": out["before"]["accuracy"],
                        "accuracy_after": out["after"]["accuracy"],
                        "reflection_improvement": round(out["after"]["accuracy"] - out["before"]["accuracy"], 3),
                        "consistency_before": out["before"]["consistency"],
                        "consistency_after": out["after"]["consistency"]}, [out])
    print("reflection-transfer ->", _write("reflection_transfer.json", out), flush=True)


def reflection_sim(memory: MemoryStore) -> None:
    result = runner.run_reflection_sim("overcrowding", [1, 2, 3, 4, 5])
    memory.record_eval("reflection-sim", "reflection (rules)", "rules",
                       {"before": result["before"], "after": result["after"], "lessons": result["lessons"]}, [result])
    print("reflection-sim ->", _write("reflection_sim.json", result))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suites", default="comparison,allocation,reflection,reflection-transfer,reflection-sim")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--techniques", default="", help="comma list; default: all comparison techniques")
    args = ap.parse_args()
    print("LLM:", llm.describe())
    memory = MemoryStore()
    suites = args.suites.split(",")
    if "comparison" in suites:
        asyncio.run(comparison(memory, args.repeats, [t for t in args.techniques.split(",") if t] or None))
    if "allocation" in suites:
        asyncio.run(allocation(memory))
    if "reflection" in suites:
        asyncio.run(reflection(memory))
    if "reflection-transfer" in suites:
        asyncio.run(reflection_transfer(memory, args.repeats))
    if "reflection-sim" in suites:
        reflection_sim(memory)


if __name__ == "__main__":
    main()

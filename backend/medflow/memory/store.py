"""Persistent memory: decisions, episode outcomes, lessons and policy parameters.

Three memory levels from the design:
- short-term: the live `HospitalState` (in the simulation engine, not here)
- long-term: episodes + lessons (operational patterns across simulation runs)
- agent-specific: decisions per agent and their recorded outcomes
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Float, Integer, String, Text, create_engine, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from medflow import config


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DecisionRow(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    tick: Mapped[int] = mapped_column(Integer)
    agent: Mapped[str] = mapped_column(String(40), index=True)
    trigger: Mapped[str] = mapped_column(String(80))
    strategy: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    outcome: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EpisodeRow(Base):
    __tablename__ = "episodes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), index=True)
    scenario: Mapped[str] = mapped_column(String(60))
    ticks: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class LessonRow(Base):
    __tablename__ = "lessons"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(40))  # "rules" or "llm-reflection"
    lesson: Mapped[str] = mapped_column(Text)
    adjustment: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PolicyRow(Base):
    __tablename__ = "policy"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[float] = mapped_column(Float)


class EvalRow(Base):
    __tablename__ = "evaluations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    suite: Mapped[str] = mapped_column(String(40))
    technique: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(60))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    details: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# Default operating policy. Reflection adjusts these values between episodes.
DEFAULT_POLICY: dict[str, float] = {
    # Minutes an acuity-1/2 patient may wait for an emergency doctor before any doctor is used.
    "cross_department_wait": 10.0,
    # Waiting-queue length that triggers an overcrowding alert.
    "overcrowding_queue": 8.0,
    # Fraction of emergency beds occupied that triggers a capacity warning.
    "ed_capacity_warning": 0.75,
    # Acuity-3 patients may use an emergency bed when ward beds are full and ED occupancy is below this.
    "ed_bed_overflow_limit": 0.5,
}


class MemoryStore:
    def __init__(self, url: str | None = None) -> None:
        url = url or config.DATABASE_URL
        kwargs: dict[str, Any] = {}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if url in ("sqlite://", "sqlite:///:memory:"):
                kwargs["poolclass"] = StaticPool  # one shared in-memory DB (headless experiments)
        self.engine = create_engine(url, **kwargs)
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._session()

    # --- agent-specific memory -------------------------------------------------
    def record_decision(self, run_id: str, decision: dict[str, Any]) -> None:
        with self.session() as s:
            s.add(DecisionRow(
                run_id=run_id,
                tick=decision["tick"],
                agent=decision["agent"],
                trigger=decision["trigger"],
                strategy=decision["strategy"],
                summary=decision.get("summary", ""),
                data={k: decision.get(k) for k in ("tool_calls", "recommendation", "validated")},
                outcome=decision.get("outcome"),
            ))
            s.commit()

    def agent_stats(self) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.execute(select(DecisionRow.agent, DecisionRow.strategy, DecisionRow.outcome)).all()
        stats: dict[str, dict[str, Any]] = {}
        for agent, strategy, outcome in rows:
            entry = stats.setdefault(agent, {"agent": agent, "decisions": 0, "strategies": {}, "failed": 0})
            entry["decisions"] += 1
            entry["strategies"][strategy] = entry["strategies"].get(strategy, 0) + 1
            if outcome and outcome.startswith("rejected"):
                entry["failed"] += 1
        return list(stats.values())

    # --- long-term memory --------------------------------------------------------
    def record_episode(self, run_id: str, scenario: str, ticks: int, metrics: dict[str, Any], policy: dict[str, float]) -> None:
        with self.session() as s:
            s.add(EpisodeRow(run_id=run_id, scenario=scenario, ticks=ticks, metrics=metrics, policy=policy))
            s.commit()

    def episodes(self, limit: int = 50) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(select(EpisodeRow).order_by(EpisodeRow.id.desc()).limit(limit)).all()
        return [
            {"id": r.id, "run_id": r.run_id, "scenario": r.scenario, "ticks": r.ticks,
             "metrics": r.metrics, "policy": r.policy, "created_at": r.created_at.isoformat()}
            for r in rows
        ]

    def add_lesson(self, run_id: str, source: str, lesson: str, adjustment: dict[str, Any]) -> None:
        with self.session() as s:
            s.add(LessonRow(run_id=run_id, source=source, lesson=lesson, adjustment=adjustment))
            s.commit()

    def lessons(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(select(LessonRow).order_by(LessonRow.id.desc()).limit(limit)).all()
        return [
            {"id": r.id, "run_id": r.run_id, "source": r.source, "lesson": r.lesson,
             "adjustment": r.adjustment, "created_at": r.created_at.isoformat()}
            for r in rows
        ]

    def policy(self) -> dict[str, float]:
        values = dict(DEFAULT_POLICY)
        with self.session() as s:
            for row in s.scalars(select(PolicyRow)).all():
                values[row.key] = row.value
        return values

    def set_policy(self, key: str, value: float) -> None:
        with self.session() as s:
            row = s.get(PolicyRow, key)
            if row is None:
                s.add(PolicyRow(key=key, value=value))
            else:
                row.value = value
            s.commit()

    def reset_policy(self) -> None:
        with self.session() as s:
            for row in s.scalars(select(PolicyRow)).all():
                s.delete(row)
            s.commit()

    # --- evaluation ------------------------------------------------------------
    def record_eval(self, suite: str, technique: str, model: str, metrics: dict[str, Any], details: list[Any]) -> None:
        with self.session() as s:
            s.add(EvalRow(suite=suite, technique=technique, model=model, metrics=metrics,
                          details=json.loads(json.dumps(details, default=str))))
            s.commit()

    def evaluations(self, limit: int = 200) -> list[dict[str, Any]]:
        with self.session() as s:
            rows = s.scalars(select(EvalRow).order_by(EvalRow.id.desc()).limit(limit)).all()
        return [
            {"id": r.id, "suite": r.suite, "technique": r.technique, "model": r.model,
             "metrics": r.metrics, "details": r.details, "created_at": r.created_at.isoformat()}
            for r in rows
        ]

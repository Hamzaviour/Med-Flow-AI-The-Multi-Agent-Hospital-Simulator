"""Runtime configuration, read from environment variables (and an optional .env file)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# Database: SQLite by default so the project runs with zero setup.
# Point at PostgreSQL with e.g. postgresql+psycopg://medflow:medflow@localhost:5432/medflow
DATABASE_URL = os.getenv(
    "MEDFLOW_DATABASE_URL",
    f"sqlite:///{Path(__file__).resolve().parent.parent / 'medflow.db'}",
)

# LLM settings. The simulation never depends on the LLM being reachable:
# every agent has a deterministic rule-based policy used as the fallback.
#
# Provider:
#   auto       - Anthropic API if ANTHROPIC_API_KEY is set, otherwise the Claude Code CLI if installed
#   api        - Anthropic API (pay-as-you-go key)
#   claude_cli - the local `claude` command in headless mode, which uses the Claude Pro/Max
#                subscription you are logged in with (`claude login`); no API key needed
LLM_PROVIDER = os.getenv("MEDFLOW_LLM_PROVIDER", "auto").strip().lower()
LLM_MODEL = os.getenv("MEDFLOW_LLM_MODEL", "")  # empty: claude-opus-5-5 on the API, "haiku" on the CLI
LLM_EFFORT = os.getenv("MEDFLOW_LLM_EFFORT", "low")
LLM_ENABLED = _bool("MEDFLOW_LLM_ENABLED", True)
# Claude Code CLI settings.
CLAUDE_BIN = os.getenv("MEDFLOW_CLAUDE_BIN", "")  # empty: found on PATH
CLI_CONCURRENCY = int(os.getenv("MEDFLOW_CLI_CONCURRENCY", "4"))
CLI_TIMEOUT_S = float(os.getenv("MEDFLOW_CLI_TIMEOUT_S", "240"))

# Simulation pacing: one tick = one simulated minute.
TICK_SECONDS = float(os.getenv("MEDFLOW_TICK_SECONDS", "1.0"))

# Zaheen / MCP access. Commands that change state require this key.
API_KEY = os.getenv("MEDFLOW_API_KEY", "dev-medflow-key")
# When false, Zaheen only ever receives patient IDs and acuity, never names or symptoms.
ZAHEEN_SHARE_PATIENT_DETAILS = _bool("MEDFLOW_ZAHEEN_SHARE_PATIENT_DETAILS", False)

BACKEND_URL = os.getenv("MEDFLOW_BACKEND_URL", "http://127.0.0.1:8100")
CORS_ORIGINS = os.getenv("MEDFLOW_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")

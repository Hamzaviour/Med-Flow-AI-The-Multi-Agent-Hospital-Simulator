<div align="center">

# 🏥 Med Flow AI: The Multi-Agent Hospital Simulator

**Five AI agents run patient flow in a simulated 3D hospital. They triage, allocate doctors and beds, handle emergencies, learn from feedback, and reflect after every shift.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![Three.js](https://img.shields.io/badge/React_Three_Fiber-3D-000000?logo=threedotjs&logoColor=white)
![Claude](https://img.shields.io/badge/LLM-Claude-D97757?logo=anthropic&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-Zaheen_server-6E56CF)

*Agent Based Modeling, Assignment 3 (CLO 2): University of Central Punjab*

![3D hospital, emergency scenario, overhead view](docs/screenshots/live/01b_3d_overhead_emergency.png)

</div>

> [!IMPORTANT]
> All patients are synthetic, and every acuity label is a simulation rule. This is a teaching model of hospital operations. It does not diagnose anyone and is not medical advice.

---

## 📑 Contents

- [What it does](#-what-it-does)
- [Screenshots](#-screenshots)
- [Architecture](#-architecture)
- [The five agents](#-the-five-agents)
- [Reasoning techniques](#-reasoning-techniques)
- [Memory, feedback and reflection](#-memory-feedback-and-reflection)
- [Results](#-results)
- [Tech stack](#-tech-stack)
- [Project structure](#-project-structure)
- [Getting started](#-getting-started)
- [Configuration](#%EF%B8%8F-configuration)
- [Using the app](#-using-the-app)
- [API reference](#-api-reference)
- [Zaheen (WhatsApp) through MCP](#-zaheen-whatsapp-through-mcp)
- [Reproducing the experiments](#-reproducing-the-experiments)
- [Honest notes and limitations](#-honest-notes-and-limitations)
- [Third-party assets](#-third-party-assets)
- [Team](#-team)

---

## 💡 What it does

Emergency departments lose time at hand-offs. A patient is registered, triaged, queued, matched to a doctor and a bed, and escalated if something is missing. Each step belongs to a different person, and an early mistake (for example, under-triaging a stable-looking patient with heart disease) delays everything after it.

Med Flow AI models this as a **multi-agent system**:

- 🧠 **Five agents** with separate roles observe the hospital, message each other, reason and propose actions.
- 🏗️ **A simulation engine** checks every proposed action before running it (is the doctor free? is the bed free? is the action allowed?).
- 🤖 **Nine reasoning techniques**, from simple rules to Tree of Thought and ReAct with Reflection, can be compared on the same cases.
- 📝 **Short-term and episodic memory** let agents fix their own mistakes after doctor feedback.
- 🔁 **Supervisor reflection** at the end of each shift turns mistakes into permanent rules and policy changes.
- 🙋 **Human in the loop:** high-impact actions (on-call doctor, ED overflow, second triage station) wait for an administrator, either in the 3D HUD or over WhatsApp through the **Zaheen** MCP server.
- 🌐 **A 3D hospital** (React Three Fiber) where you can walk around, watch patients and staff, and inspect anyone.

---

## 📸 Screenshots

All screenshots below were taken from the running app (`docs/screenshots/live/`).

### 3D hospital

| Third-person view, live HUD and agent decision feed | Emergency scenario, overhead view, human approval request |
|---|---|
| ![3D hospital](docs/screenshots/live/01_3d_hospital.png) | ![Emergency overhead](docs/screenshots/live/01b_3d_overhead_emergency.png) |

### Operations and agents dashboard

Live patient flow, department occupancy, all five agents with their latest decisions, the decision log with engine validation, and inter-agent messages.

![Dashboard](docs/screenshots/live/02_dashboard.png)

<details>
<summary>Full dashboard page</summary>

![Dashboard full page](docs/screenshots/live/02b_dashboard_fullpage.png)

</details>

### Evaluation: comparison of reasoning techniques

![Evaluation](docs/screenshots/live/03_evaluation_fullpage.png)

### Practical demo: how the agents learn from a mistake

| 3D story: patient A arrives | 3D story: end-of-shift reflection |
|---|---|
| ![Demo 3D mistake](docs/screenshots/live/05b_demo_3d_mistake.png) | ![Demo 3D reflection](docs/screenshots/live/05c_demo_3d_reflection.png) |

| Step-by-step story | Shift 2: long-term memory still has the rule |
|---|---|
| ![Demo story](docs/screenshots/live/04_demo_story.png) | ![Demo long-term memory](docs/screenshots/live/04b_demo_long_term_memory.png) |

<details>
<summary>More: interactive API docs and the annotated report screenshots</summary>

![API docs](docs/screenshots/live/06_api_docs.png)

The report's annotated screenshots (feedback, memory write and recall, reflection, Zaheen approval) are in [`docs/screenshots/`](docs/screenshots/README.md).

</details>

---

## 🏛 Architecture

![Med Flow AI architecture](docs/architecture.png)

```mermaid
flowchart LR
    subgraph ENV["🏥 Environment (sim/engine.py)"]
        E[Discrete-time hospital<br/>1 tick = 1 sim minute<br/>patients, doctors, nurses, beds]
    end

    subgraph ORCH["📨 Orchestrator + message bus"]
        O[Routes messages each tick<br/>triage → emergency → allocation → resource → supervisor]
    end

    subgraph AGENTS["🤖 Agents"]
        T[1 · Triage]
        EM[2 · Emergency]
        A[3 · Doctor Allocation]
        R[4 · Bed & Resource]
        S[5 · Supervisor]
    end

    subgraph REASON["🧠 Reasoning layer"]
        RL[Rules · IO · Few-shot · CoT<br/>Self-Consistency · ToT<br/>ReAct · ReAct + Reflection]
        LLM[LLM provider<br/>Claude CLI or API<br/>→ rule fallback]
    end

    subgraph MEM["💾 Memory (SQLite / PostgreSQL)"]
        STM[Short-term<br/>this shift]
        EPI[Episodic<br/>rules and lessons]
        POL[Policy + decision log]
    end

    H[🙋 Administrator<br/>HUD · Dashboard · Zaheen MCP]

    E -- observe state / events --> O
    O --> T & EM & A & R & S
    T & EM & A & R & S -- proposed actions --> E
    T & S <--> RL
    RL --> LLM
    T -- doctor feedback --> STM
    S -- reflection --> EPI
    S -- policy update --> POL
    EPI -. recall .-> T
    POL -. read each tick .-> AGENTS
    S -- approval request --> H
    H -- approve / reject --> E
```

**Loop.** Each tick the engine advances the hospital (arrivals, vitals, treatment progress, scenario events). The orchestrator delivers events to the agents in a fixed order. Agents observe, reason, and propose actions. The engine validates and runs them. Results and feedback flow into memory. At the end of the shift the Supervisor reflects and updates policy, and the next shift starts with what was learned.

**Communication mechanisms:** direct messages over the bus, shared state through the engine, and request–response for human approvals.

---

## 🤖 The five agents

| Agent | Responsibility | Decisions | Code |
|---|---|---|---|
| **1. Patient Triage** | Assesses every registered patient, assigns acuity 1–5 | Category, escalation; when memory overrides the rules | `agents/triage.py` |
| **2. Emergency Coordination** | Owns every acuity 1–2 patient until care starts | Doctor and bed for the patient; ReAct trace; escalates after 5 min | `agents/emergency.py` |
| **3. Doctor Allocation** | Matches waiting patients to free doctors | Which doctor sees whom, by department and workload (greedy, ToT or ReAct planner) | `agents/allocation.py` |
| **4. Bed & Resource** | Tracks ED and ward beds | Bed choice, ED overflow for acuity 3, capacity warnings | `agents/resource.py` |
| **5. Hospital Supervisor** | Monitors the whole hospital, reflects after each shift | Overcrowding response, approval requests, lessons, policy changes | `agents/supervisor.py` |

Agents **never change the hospital directly**. They propose, the engine validates, and high-impact actions wait for a human.

---

## 🧠 Reasoning techniques

| Technique | How it works here | Where |
|---|---|---|
| Rule-based baseline | Vital-sign thresholds and red-flag rules, no LLM | `agents/triage.py` |
| Input–Output (zero-shot) | One prompt, structured JSON answer | `reasoning/techniques.py` → `triage()` |
| Few-shot / multi-shot | Worked examples from a case library | `triage()` |
| Chain of Thought | Step-by-step reasoning before the category | `triage()` |
| Few-shot CoT | Examples plus step-by-step reasoning | `triage()` |
| CoT + Self-Consistency | 5 independent samples, majority vote (ties go to the more urgent category) | `_self_consistency()` |
| Tree of Thought | 3 perspective branches, then evaluate, score and select. Allocation: 3 plans scored by the simulator's cost model | `_tot_triage()`, `tree_of_thoughts()` |
| ReAct | Thought → tool → observation loop (vitals, history, red flags, case library, rubric), up to 6 turns | `_react_triage()`, `reasoning/llm.py` → `tool_loop()` |
| ReAct + Reflection | Critiques the ReAct answer against the rubric, then keeps or revises it (up to 2 rounds) | `_reflect_triage()` |

Every LLM call uses a JSON schema for the output. **Any failure (timeout, bad JSON, no provider) falls back to the rule-based agent**, so the simulation never stops.

---

## 🔁 Memory, feedback and reflection

```mermaid
sequenceDiagram
    autonumber
    participant P as Patient A / B / C
    participant T as Triage Agent
    participant D as Doctor
    participant STM as Short-term memory
    participant S as Supervisor
    participant EPI as Episodic memory

    Note over P,EPI: Shift 1
    P->>T: Patient A: mild chest tightness, history of heart disease
    T->>D: Level 4 (less urgent): rules only see normal vitals ❌
    D-->>T: Feedback: "This is level 2"
    T->>STM: Save correction
    P->>T: Patient B: similar case
    STM-->>T: Recall similar case
    T->>D: Level 2 ✅
    Note over S,EPI: End of shift
    S->>EPI: Reflect: "chest tightness + heart disease ⇒ at least level 2"
    Note over P,EPI: Shift 2 (short-term memory wiped)
    P->>T: Patient C: similar case
    EPI-->>T: Recall rule
    T->>D: Level 2 ✅
```

| Memory | Lifetime | Written by | Used for |
|---|---|---|---|
| **Short-term** | One shift | Triage, after doctor feedback | Fixing similar cases later in the same shift |
| **Episodic (long-term)** | Permanent (database) | Supervisor reflection | Fixing similar cases in every later shift |
| **Policy + decision log** | Permanent | Supervisor | Bounded policy parameters (cross-department wait, overflow limits); audit trail of every decision |

This exact story is the practical demo at `/demo/3d` (3D) and `/demo` (step by step). Every step comes from real engine events, not scripted text.

---

## 📊 Results

Main comparison: **9 techniques × 12 held-out triage cases × 3 repeats = 324 decisions**, Claude Haiku through the Claude Code CLI, **zero failed calls**.

| Technique | Correctness | Critical recall | Under-triage | Consistency | Time / decision | LLM calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rule-based baseline (no LLM) | 83% | 75% | 17% | 100% | 0.0 s | 0 | 0 |
| **Input–Output (zero-shot)** | **97%** | 100% | 0% | 97% | 4.4 s | 1 | 2,572 |
| Few-shot (Input–Output) | 92% | 100% | 0% | 100% | 4.1 s | 1 | 2,994 |
| CoT (zero-shot) | 83% | 100% | 0% | 94% | 7.7 s | 1 | 3,547 |
| Few-shot CoT | 89% | 100% | 0% | 97% | 7.4 s | 1 | 4,687 |
| CoT + Self-Consistency (5) | 89% | 100% | 0% | 97% | 8.6 s | 5 | 23,647 |
| Tree of Thought | 92% | 100% | 0% | 94% | 17.7 s | 2 | 8,172 |
| ReAct | 83% | 100% | 0% | 100% | 20.4 s | 5.4 | 16,238 |
| ReAct + Reflection | 92% | 100% | 0% | 94% | 29.9 s | 6.6 | 21,420 |

**Key findings**

- Every LLM technique reached **100% critical recall and 0% under-triage**. The rules missed 1 in 4 critical patients.
- On this small, well-specified task, the cheapest technique (**zero-shot IO**) scored highest. More reasoning added time and tokens but did not add accuracy.
- **Resource allocation:** Tree of Thought and ReAct planners found the optimal plan in 100% of contention situations, against 80% for the greedy rules.
- **Reflection on triage lessons:** accuracy went from 0.917 to 1.0 on the held-out set after the Supervisor's lessons.
- **Reflection in simulation:** changes policy, but the waiting-time metrics barely move (see honest notes).

The full analysis is in [`docs/REPORT.md`](docs/REPORT.md) and the PDF report [`docs/MedFlow_AI_Report.pdf`](docs/MedFlow_AI_Report.pdf). Raw results are in [`docs/results/`](docs/results/) and execution logs in [`docs/logs/`](docs/logs/).

---

## 🧰 Tech stack

| Layer | Technology |
|---|---|
| Simulation and agents | Python 3.12, custom orchestrator, in-process event bus |
| API | FastAPI, WebSocket live updates, Pydantic |
| Storage | SQLAlchemy: SQLite by default, PostgreSQL supported |
| LLM | Claude through the Claude Code CLI (subscription) or the Anthropic API, JSON-schema outputs |
| Human-in-the-loop channel | MCP server for Zaheen (WhatsApp assistant) |
| Frontend | Next.js 16, React 19, TypeScript, Zustand |
| 3D | React Three Fiber, drei, postprocessing, Three.js |
| Charts | Recharts |
| Package managers | `uv` (Python), `npm` (Node) |

---

## 🗂 Project structure

```text
Med-Flow-AI/
├── backend/
│   ├── pyproject.toml / uv.lock
│   ├── eval_cache/                # cached LLM answers, so experiments re-run for free
│   └── medflow/
│       ├── api/main.py            # FastAPI app: REST, WebSocket, Zaheen endpoints
│       ├── agents/                # triage, emergency, allocation, resource, supervisor, orchestrator
│       ├── sim/                   # engine (environment), scenarios, synthetic cases
│       ├── reasoning/             # llm.py (providers, tool loop), techniques.py, allocation.py
│       ├── memory/store.py        # short-term, episodic, policy, decision log
│       ├── eval/                  # runner, run_all, export_logs
│       ├── demo.py                # practical demo story (/api/demo/story)
│       ├── mcp_server.py          # Zaheen MCP server (12 tools)
│       ├── models.py / config.py
├── frontend/
│   ├── public/models/             # Rocketbox avatars, Poly Haven props and textures
│   └── src/
│       ├── app/                   # / (3D hospital), /dashboard, /evaluation, /demo, /demo/3d
│       ├── components/            # world/ (3D scene), hud/, demo/, Nav.tsx
│       └── lib/                   # api, store, types, layout, avatars
├── docs/
│   ├── architecture.svg / .png
│   ├── REPORT.md, MedFlow_AI_Report.pdf
│   ├── results/                   # JSON results of every experiment
│   ├── logs/                      # demo execution log, simulation trace
│   └── screenshots/               # report screenshots + live/ (this README)
└── tools/                         # scripts to download and convert 3D assets
```

---

## 🚀 Getting started

### Prerequisites

- **Python 3.12** and [**uv**](https://docs.astral.sh/uv/)
- **Node.js 20+** and npm
- *Optional, for the LLM techniques:* [Claude Code](https://docs.claude.com/en/docs/claude-code) logged in (`claude login`), **or** an `ANTHROPIC_API_KEY`. Without either, every agent uses its rule-based fallback and the app still works.

### 1. Clone

```bash
git clone https://github.com/Hamzaviour/Med-Flow-AI-The-Multi-Agent-Hospital-Simulator.git
cd Med-Flow-AI-The-Multi-Agent-Hospital-Simulator
```

### 2. Backend

```bash
cd backend
uv sync
uv run uvicorn medflow.api.main:app --port 8100
```

The API is at http://localhost:8100, with interactive docs at http://localhost:8100/docs.

### 3. Frontend

```bash
cd frontend
npm install
npm run dev          # http://localhost:3000
# or, for better 3D performance:
npm run build && npm run start
```

Open **http://localhost:3000**.

| Page | URL |
|---|---|
| 3D hospital | http://localhost:3000/ |
| Practical demo (3D) | http://localhost:3000/demo/3d |
| Practical demo (step by step) | http://localhost:3000/demo |
| Operations & agents dashboard | http://localhost:3000/dashboard |
| Evaluation | http://localhost:3000/evaluation |

---

## ⚙️ Configuration

**Backend** (environment variables or a `.env` file in `backend/`):

| Variable | Default | Purpose |
|---|---|---|
| `MEDFLOW_LLM_PROVIDER` | `auto` | `api` (needs `ANTHROPIC_API_KEY`), `claude_cli` (Claude Code CLI on your subscription, no key), or `auto` (API if a key is set, otherwise the CLI). With neither available, agents use rules. |
| `ANTHROPIC_API_KEY` | (unset) | Enables the `api` provider. |
| `MEDFLOW_LLM_MODEL` | `haiku` (CLI) / `claude-opus-5-5` (API) | Model for the LLM techniques. |
| `MEDFLOW_CLI_CONCURRENCY` | `4` | Maximum parallel `claude -p` processes. |
| `MEDFLOW_API_KEY` | `dev-medflow-key` | Shared secret for write endpoints and Zaheen (`X-MedFlow-Key` header). **Change it outside local development.** |
| `MEDFLOW_DATABASE_URL` | `sqlite:///backend/medflow.db` | Any SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host/db`. |
| `MEDFLOW_ZAHEEN_SHARE_PATIENT_DETAILS` | `false` | When false, Zaheen only receives redacted patient summaries. |

**Frontend:** `NEXT_PUBLIC_MEDFLOW_API_URL` (default `http://127.0.0.1:8100`) and `NEXT_PUBLIC_MEDFLOW_API_KEY`.

> [!TIP]
> **Using a Claude subscription instead of an API key.** Log in to Claude Code once. The backend then calls `claude -p` in headless mode for each LLM step, with no tools, hooks, MCP servers or CLAUDE.md, and with a system prompt and JSON schema supplied by Med Flow AI (`backend/medflow/reasoning/llm.py`). Calls count against your plan's usage limits. If a limit is reached, the evaluation stops cleanly and resumes from its cache next time.

---

## 🎮 Using the app

### 3D hospital controls

| Control | Action |
|---|---|
| **WASD** / arrow keys | Move (hold **Shift** to run) |
| Drag, or **Q** / **R** | Rotate the third-person camera |
| **V**, or the button at the bottom | Toggle third-person / overhead view (overhead: drag to pan, scroll to zoom, right-drag to rotate) |
| **E**, or click a person | Inspect a patient or staff member |
| Graphics: High / Low | High adds ambient occlusion, anti-aliasing and sharper shadows. Use Low on integrated GPUs, or add `?lite` to the URL. |

Walls close to the camera drop to half height so you can see into rooms. Floor rings show acuity, bed monitors show bed status, and patients with acuity 1–2 walk with an injured gait.

### Scenarios

| Scenario | What happens |
|---|---|
| Normal day | Baseline arrivals with a typical acuity mix |
| Emergency patient arrival | Three high-acuity patients arrive within three minutes, including crushing chest pain |
| Hospital overcrowding | Arrivals quadruple for 30 minutes; the Supervisor must detect congestion and redistribute |
| Doctor unavailability | An emergency doctor is called away mid-shift; the Allocation Agent must re-plan |
| Bed shortage | Several beds go out of service while urgent arrivals continue |
| Remote hospital supervision | A normal shift with an emergency mid-way; Zaheen pushes alerts and asks for approvals |

You can also add patients (**+ Patient**, **+ Chest pain**), pause, change speed, and switch the **triage reasoning** technique live from the HUD.

---

## 🔌 API reference

Full interactive docs: **http://localhost:8100/docs**. Write endpoints need the `X-MedFlow-Key` header.

<details>
<summary><b>Simulation and state</b></summary>

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/state` | Full hospital state |
| GET | `/api/metrics` | Live metrics |
| GET | `/api/agents` | Agents and their last decisions |
| GET | `/api/decisions` | Decision log |
| GET | `/api/messages` | Inter-agent messages |
| GET | `/api/alerts` | Alerts |
| GET | `/api/report` | Daily report |
| GET | `/api/scenarios` | Available scenarios |
| POST | `/api/scenarios/{key}/run` | Start a scenario |
| POST | `/api/sim/pause` · `/resume` · `/reset` · `/speed` | Simulation control |
| POST | `/api/patients` | Add a patient |
| POST | `/api/triage/strategy` | Switch the triage technique |
| POST | `/api/doctors/{doctor_id}/availability` | Mark a doctor on or off duty |
| WS | `/ws` | Live state stream |

</details>

<details>
<summary><b>Approvals, memory and demo</b></summary>

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/approvals` | Pending approvals |
| POST | `/api/approvals/{approval_id}` | Approve or reject |
| GET | `/api/memory/lessons` · `/episodes` · `/policy` · `/agents` | Memory contents |
| POST | `/api/memory/policy/reset` | Reset learned policy |
| GET | `/api/demo/story` | Seeded practical-demo story |

</details>

<details>
<summary><b>Evaluation</b></summary>

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/techniques` | Available reasoning techniques |
| GET | `/api/evaluations` | Stored evaluation results |
| POST | `/api/evaluate/comparison` | Main comparison (all techniques × 12 cases × 3) |
| POST | `/api/evaluate/triage` | Triage evaluation (23 cases) |
| POST | `/api/evaluate/allocation` | Allocation vs exhaustive optimum |
| POST | `/api/evaluate/reflection` | Triage lessons before / after |
| POST | `/api/evaluate/reflection-sim` | Simulation feedback loop over 5 seeds |
| GET | `/api/evaluate/jobs/{job_id}` | Background job status |

</details>

<details>
<summary><b>Zaheen</b></summary>

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/zaheen/status` | Hospital status summary |
| GET | `/api/zaheen/emergency-patients` | Emergency patients (redacted by default) |
| GET | `/api/zaheen/doctors` | Doctor availability |
| GET | `/api/zaheen/beds` | Bed availability |
| GET | `/api/zaheen/notifications` | New alerts |
| POST | `/api/zaheen/request-action` | Create a pending approval |

</details>

---

## 💬 Zaheen (WhatsApp) through MCP

```bash
cd backend
MEDFLOW_BACKEND_URL=http://127.0.0.1:8100 MEDFLOW_API_KEY=... uv run python -m medflow.mcp_server
```

Register that command as a stdio MCP server in Zaheen. It exposes **12 tools**:

`hospital_status` · `emergency_patients` · `available_doctors` · `bed_availability` · `doctor_workload` · `daily_report` · `recent_agent_decisions` · `new_alerts` · `list_scenarios` · `request_action` · `pending_approvals` · `confirm_action`

Tools that change anything work in **two steps**: `request_action` creates a pending approval, and `confirm_action` runs it only after the admin explicitly says yes. The simulation runs whether or not Zaheen is connected.

---

## 🔬 Reproducing the experiments

```bash
cd backend
uv run python -m medflow.eval.run_all       # comparison (12 cases × 3), allocation, reflection
uv run python -m medflow.eval.export_logs   # execution logs → docs/logs/
```

Results go to `docs/results/`, the database, and the Evaluation page. LLM answers are cached in `backend/eval_cache/`, so re-running reuses them instead of calling the model again.

---

## 📝 Honest notes and limitations

- **LLM results use Claude Haiku through the Claude Code CLI** (subscription), not the API. "Execution time" is the model's API time per decision. Wall-clock time also includes CLI start-up and queueing, so it is recorded but not compared.
- **Reflection results are modest.** In the overcrowding scenario, reflection changes policy but the metrics barely move. In the doctor-unavailability and bed-shortage scenarios, it produces no lessons. The app reports these as measured.
- **The evaluation set is small** (12 held-out cases for the main table), so differences of one case are within noise.
- **Different stack from the proposal.** The proposal named LangGraph and Redis. This project uses a small custom orchestrator and an in-process event bus. SQLite is the default; PostgreSQL is supported.
- **3D performance.** On an Intel HD 630 at 1600×900, a production build runs at about 9 fps on High and 15 fps on Low. A discrete GPU is much faster.

---

## 🎨 Third-party assets

| Asset | Source | Licence |
|---|---|---|
| People (19 avatars) and motion clips | [Microsoft Rocketbox](https://github.com/microsoft/Microsoft-Rocketbox) | MIT, see `frontend/public/models/people/LICENSE-Rocketbox.md` |
| Props, floor paving, plaster texture, `hospital_room` HDRI | [Poly Haven](https://polyhaven.com) | CC0 |
| Hospital vinyl floor texture | Generated procedurally (`tools/`) | — |
| Beds, curtains, seating, counters, crash cart, ambulance, signage | Built procedurally in `frontend/src/components/world/Furniture.tsx` | — |

<details>
<summary>Rebuilding the 3D assets</summary>

Run these from `tools/`. Raw downloads go to `assets-src/` (about 1.3 GB, not committed).

1. `npm install`
2. `./fetch_avatar.sh <Category> <Name>` for each avatar
3. `uv run --with pillow python -I shrink_textures.py <dir>`
4. `node build_people.mjs`
5. `node fetch_polyhaven.mjs`

</details>

---

## 👥 Team

**University of Central Punjab**, Faculty of IT & CS, Department of Applied Computing & Technologies: *Agent Based Modeling, Assignment 3 (CLO 2)*

| Member | Registration no. |
|---|---|
| Ch Hamza Younas | L1F23BSAI0089 |
| Rida | L1F23BSAI0091 |
| Muhammad Abdullah | L1F23BSAI0063 |

<div align="center">

Built with ❤️ for safer, faster patient flow (in simulation).

</div>

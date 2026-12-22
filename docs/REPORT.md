# MedFlow AI: a multi-agent system for hospital patient flow

**Agent Based Modeling, Assignment 3 (CLO 2)**

University of Central Punjab, Faculty of IT & CS, Department of Applied Computing & Technologies

| Group member | Registration no. |
|---|---|
| Ch Hamza Younas | L1F23BSAI0089 |
| Rida | L1F23BSAI0091 |
| Muhammad Abdullah | L1F23BSAI0063 |

All patients in this project are synthetic and every acuity label is a simulation rule. The system is a teaching model of hospital operations. It does not diagnose and is not medical advice.

---

## 1. Problem and use case

Emergency departments lose time at hand-offs: a patient is registered, triaged, queued, matched to a doctor and a bed, and escalated if something is missing. Each step is owned by a different person, and a mistake early on (for example, under-triaging a stable-looking patient with heart disease) delays everything after it.

MedFlow AI models this flow as a multi-agent system. Five agents, each with its own role, coordinate patients through a simulated hospital. They observe the hospital, exchange messages, reason (with rules or with an LLM), act through a validating engine, remember corrections, and reflect after each shift to change their own policy. A human administrator approves high-impact actions.

## 2. Architecture

![MedFlow AI architecture](architecture.svg)

*Figure 1. Agents, communication channels, reasoning layer, memory and feedback loops (`docs/architecture.svg`).*

| Agent | Role and responsibilities | Decisions it makes |
|---|---|---|
| **1. Patient Triage Agent** (`agents/triage.py`) | Assesses every registered patient and assigns acuity 1–5 | Category, escalation flag; when to trust memory over its rules |
| **2. Emergency Coordination Agent** (`agents/emergency.py`) | Owns every acuity 1–2 patient until care starts | Doctor and bed for the patient; when to escalate to a human |
| **3. Doctor Allocation Agent** (`agents/allocation.py`) | Matches waiting patients to free doctors | Which doctor sees which patient, considering department and workload |
| **4. Bed & Resource Agent** (`agents/resource.py`) | Tracks beds and ED capacity | Bed choice; ED-overflow for acuity 3; capacity warnings |
| **5. Hospital Supervisor Agent** (`agents/supervisor.py`) | Monitors the whole hospital and reflects after each shift | Overcrowding response, approval requests, lessons and policy changes |

The **environment** is a discrete-time simulation (`sim/engine.py`): one tick is one simulated minute, with Poisson arrivals, synthetic vital signs and history, doctors, nurses, ED and ward beds, and scripted scenario events (overcrowding, a doctor going off duty, beds out of service). Agents never change the hospital directly. They propose actions, and the engine checks each one (is the doctor free, is the bed free, is the action allowed) before it runs.

**Technology.** Python 3.12, FastAPI, Pydantic, SQLAlchemy (SQLite by default, PostgreSQL supported). The frontend is Next.js with React Three Fiber, for a 3D hospital, dashboards and an evaluation page. The LLM is Claude. For this assignment it runs through the Claude Code CLI in headless mode on the group's Claude Pro subscription (`reasoning/llm.py`), with the Anthropic API as a drop-in alternative.

## 3. Communication, observation and adaptation

### 3.1 Communication (three mechanisms)

| Mechanism | How it works | Example |
|---|---|---|
| **Direct messaging** | `engine.send(sender, recipient, event, payload)`. The orchestrator routes each message to the recipient's `handle()` every tick. | `triage_agent → emergency_agent: high_priority_patient {patient_id, priority}` |
| **Request–response** | An agent creates an approval request; the administrator (HUD or WhatsApp through the Zaheen MCP server) answers it; the engine executes only on "yes". | `emergency_agent → human: call_in_doctor D5` → approved → doctor on duty |
| **Shared state** | All agents read the same engine state (queues, beds, doctors) and the shared policy table in memory. | The Resource Agent's ED-overflow decision reads the policy value the Supervisor changed |

In one 90-minute overcrowding episode (`docs/logs/simulation_trace.md`) the agents exchanged **229 messages** across 15 event types, logged **70 decisions** and raised **2 approval requests**.

### 3.2 Observation

Each tick, every agent reads the part of the environment it is responsible for and updates its internal state:
- Triage reads complaint, vitals and history.
- Emergency keeps a watch-list of critical patients and re-checks it every 2 ticks.
- Allocation reads doctor availability and workload.
- Resource reads bed occupancy.
- Supervisor reads hospital-wide metrics every 5 ticks.

Environment events arrive as messages too: `doctor_unavailable`, `beds_out_of_service`, `doctor_released`.

### 3.3 Adaptation

Agents change what they do when observations, conditions or feedback change:
- **Feedback:** a doctor's assessment that differs from triage is sent back as `triage_feedback`. The Triage Agent stores it, and later similar patients get the corrected level (Section 7).
- **Changing conditions:** when an ED doctor goes off duty, the Allocation Agent lets a general doctor take a critical patient after `cross_department_wait` minutes. When ED occupancy is low, the Resource Agent lets acuity-3 patients use ED beds.
- **Reflection:** after each shift, the Supervisor changes bounded policy parameters, and every agent reads the new values from then on (Section 8).

## 4. Reasoning loops and stopping conditions

| Loop | Purpose | Workflow | Stopping condition |
|---|---|---|---|
| Simulation loop (`engine.tick`) | Advance the hospital one minute | events → arrivals → staff → patients → agents → metrics | Episode closes when `scenario.duration` ticks have elapsed; the hospital keeps running but reflection is triggered once |
| Agent step loop (`orchestrator.step`) | Let each agent act once per tick | triage → route messages → emergency → allocation → resource → supervisor | One pass per tick |
| Emergency re-check | Keep critical patients moving | find doctor → check bed → assign or queue → escalate | Patient leaves `WAITING_CARE`; escalation after 5 min without resources |
| Triage LLM wait | Avoid blocking on the model | async request; poll each tick | Answer received, or after 6 simulated minutes fall back to rules |
| ReAct loop (`llm.tool_loop`) | Gather evidence before deciding | Thought → Action (tool) → Observation, repeated | `submit_triage` / `recommend_allocation` called, or **6 turns** (triage) / 8 turns (allocation); the last turn forces a final answer |
| Reflection loop (`_reflect_triage`) | Check and fix an answer | critique → keep or revise | Critic returns "keep", the category stops changing, or **2 rounds** |
| Self-consistency sampling | Reduce variance | 5 independent CoT samples → vote | Fixed sample count (5) |
| CLI retry loop (`llm._cli_structured`) | Survive transient failures | call → retry with back-off | Success, 3 attempts, or a usage-limit error (no retry) |

## 5. Reasoning techniques

All techniques are in `reasoning/techniques.py`. They solve the same task, triage of a synthetic patient against a written five-level rubric, so they can be compared directly (Section 9). Every call returns JSON that must match a schema, so outputs are machine-checkable. The trace stores short decision summaries, not hidden model reasoning.

| Technique | Implementation | Reasoning steps counted as |
|---|---|---|
| **Input–Output (zero-shot)** | Rubric + patient → category. No examples, no reasoning instruction. | 1 |
| **Few-shot** | Same, plus 3 solved examples (categories 2, 3, 5) | 1 |
| **Chain of Thought** | Asks for four explicit steps: vital red flags → high-risk context → first category whose criteria are met → final category | number of recorded steps |
| **Few-shot CoT** | CoT with 8 worked examples that include the key factor (every category) | number of recorded steps |
| **CoT + Self-Consistency** | 5 independent few-shot CoT samples; majority vote; ties go to the more urgent category, because under-triage is the costlier error | sum of steps across samples |
| **Tree of Thought** | Call 1 generates three branches, each reasoning through a single lens: vital signs, high-risk context, stability and resources. Call 2 evaluates each branch against the rubric (score 0–10 and its main flaw), then selects and finalises. | branches + evaluations + selection |
| **ReAct** | The agent starts with only age and complaint. Tools: `get_vital_signs`, `get_history`, `check_red_flags` (deterministic thresholds), `search_case_library` (the same 8 worked examples), `lookup_rubric`, `submit_triage`. | Thought–Action–Observation cycles |
| **ReAct + Reflection** | A critic reviews the *same* ReAct answer with the evidence it gathered, lists weaknesses, and keeps or revises the category | ReAct cycles + reflection rounds |

The same Tree of Thought and ReAct patterns also run on a second task, **doctor and bed allocation**. There, each candidate plan is scored by the simulator's own cost model, and ReAct can call `validate_plan` against the engine (Section 9.4).

## 6. Memory

| Memory | Contents | Written when | Read when | Lifetime |
|---|---|---|---|---|
| **Short-term (working)** | Triage corrections in this shift: complaint terms, risk features, assigned vs. assessed level | A doctor's assessment differs from triage (`triage_feedback` message) | Before every triage decision (`recall`) | Cleared at the start of each shift |
| **Episodic / long-term** | Triage rules consolidated from earlier shifts, episode metrics, lessons | Supervisor reflection at the end of a shift | Loaded at the start of each shift; checked when short-term memory has no match | Persistent (database) |
| **Policy** | Bounded operating parameters | Supervisor reflection | Every tick, by every agent | Persistent |
| **Decision log** | Every decision with trigger, strategy, tool calls, validation and outcome | Every decision | Supervisor reflection, dashboard, Zaheen | Persistent |

## 7. Practical demonstration: an early mistake fixed by feedback and memory

The Demo page (`/demo` and `/demo/3d`) replays a fresh, seeded run of the real engine (`demo.py`). Its execution log is `docs/logs/demo_execution_log.md`, and screenshots are in `docs/screenshots/`.

| Step | What happens | Requirement shown |
|---|---|---|
| Patient A (shift 1) | Mild chest tightness with known heart disease; vitals normal. Triage rules give **level 4**. Short-term memory and episodic memory are both empty. | Observation, reasoning, **initial incorrect decision** |
| | Triage → Allocation: `patient_queued`. The doctor assesses **level 2** and sends `triage_feedback`. | Communication, feedback |
| | Triage writes the correction to short-term memory. | Memory update |
| Patient B (shift 1) | Same presentation. Rules say level 3, **short-term memory** finds Patient A's correction and raises it to **level 2** (correct). Triage → Emergency: `high_priority_patient`. | **Short-term memory changes a later decision** |
| End of shift | The Supervisor reflects on the shift, finds the under-triage pattern, and saves the rule "chest tightness + heart disease ⇒ at least level 2" to episodic memory. | Reflection, adaptation |
| Patient C (shift 2) | Short-term memory has been wiped. Rules say level 4; **episodic memory** matches the rule and raises it to **level 2** (correct). | **Episodic memory changes a later decision** |

Result: Patient A was wrong (4 instead of 2). Patients B and C were right, one through each type of memory. Every step is generated from engine events, not scripted text.

## 8. Reflection, feedback and improvement

Reflection runs at three levels:

1. **Within a decision (ReAct + Reflection).** A critic checks the ReAct answer against the rubric and revises it. Measured effect: Sections 9.2 and 9.3.
2. **Across cases (lesson learning).** The Supervisor reviews triage errors on training cases, writes general lessons, and the same technique is re-scored on held-out cases with those lessons in its prompt (`run_reflection_transfer`). Measured effect: Section 9.4.
3. **Across episodes (policy reflection).** After each shift, the Supervisor turns metrics into lessons and bounded policy changes, either with rules or with the LLM, which now runs live on the subscription (see `docs/screenshots/10_dashboard_agents_messages.png`). The run is then repeated on the same seeds with the new policy (`run_reflection_sim`). Measured effect: Section 9.6.

## 9. Experimental comparison

### 9.1 Setup

- **Task:** triage of synthetic patients into acuity 1–5, against fixed ground truth.
- **Test set:** 12 held-out presentations covering every category. None of them appears in any prompt's examples or in the ReAct case library. Five carry context that changes the category: heart disease, anticoagulants, pregnancy, an allergic airway reaction, and duration of symptoms.
- **Conditions:** same model (Claude Haiku 5.5 through the Claude Code CLI), same rubric and system prompt, same vitals (fixed seed). Each technique ran **3 times on every case (36 decisions per technique, 324 in total)**, because sampling is stochastic. Zero errors, zero failed calls.
- **Criteria:**
    - *Correctness*: exact category match.
    - *Critical recall*: category 1–2 patients recognised as 1–2.
    - *Under-triage*: predicted less urgent than the truth.
    - *Consistency*: the share of a case's 3 repeats that agree with that case's most common answer.
    - *Execution time*: model API time per decision. Self-consistency samples run in parallel, so the slowest sample counts.
    - *Reasoning steps*: as defined in Section 5.
    - *Resource usage*: LLM calls and tokens per decision.
- **Reproduce:** `uv run python -m medflow.eval.run_all`. Raw rows with traces are in `docs/results/comparison.json`, and the cache is in `backend/eval_cache/`.

### 9.2 Results

| Reasoning technique | Correctness | Consistency | Execution time | Reasoning steps | LLM calls | Tokens / decision | Under-triage |
|---|---|---|---|---|---|---|---|
| Rule-based baseline (no LLM) | 83.3% | 100% | < 1 ms | 1 | 0 | 0 | 16.7% |
| **Input–Output (zero-shot)** | **97.2%** | 97.2% | 4.4 s | 1 | 1 | 2,572 | 0% |
| Few-Shot (Input–Output) | 91.7% | 100% | 4.1 s | 1 | 1 | 2,994 | 0% |
| CoT | 83.3% | 94.4% | 7.7 s | 4 | 1 | 3,547 | 0% |
| Few-Shot CoT | 88.9% | 97.2% | 7.4 s | 4 | 1 | 4,687 | 0% |
| CoT + Self-Consistency (5) | 88.9% | 97.2% | 8.6 s (parallel) | 20 | 5 | 23,647 | 0% |
| Tree of Thought | 91.7% | 94.4% | 17.7 s | 7 | 2 | 8,172 | 0% |
| ReAct | 83.3% | 100% | 20.4 s | 5.4 | 5.4 | 16,238 | 0% |
| **ReAct + Reflection** | **91.7%** | 94.4% | 29.9 s | 6.6 | 6.6 | 21,420 | 0% |

All LLM techniques reached **100% critical recall** and **100% within-one-category** accuracy. The rule baseline missed 1 of 4 critical cases: head injury on anticoagulants, which the rules saw as level 4.

**Where the errors are.** Almost every LLM error falls on two cases:
- **"Mild sore throat for a day"** (truth 5): often answered 4. The rubric's "simple infection, mild pain" (category 4) and "minor complaint" (category 5) overlap, and the models read a sore throat as a possible infection.
- **"Mild abdominal cramps, pregnant 30 weeks, light bleeding, stable"** (truth 3): often answered 2. The rubric explicitly lists "pregnancy-related bleeding or pain while stable" under 3, but the models treat any pregnancy bleeding as high-risk.

Both are **over-triage**, the safe direction. No LLM technique ever under-triaged.

### 9.3 Interpretation

- **More reasoning did not mean more correct answers on this task.** The rubric is in the prompt and most cases map onto one rubric line, so the direct Input–Output answer was already 97% correct. CoT (83%) and Few-Shot CoT (89%) were *less* accurate. Making the model list "high-risk features" pushed it towards caution on the two ambiguous cases. Extra reasoning helps when the model would otherwise miss something; here it mostly added doubt.
- **Few-shot vs zero-shot.** The three examples made answers perfectly consistent (100%) but slightly less accurate (92% vs 97%). The model copied the examples' calibration: no example showed a mild infection as category 5, so the sore throat was always answered 4. Examples steer, for better or worse.
- **Self-consistency** (5 samples) did not beat a single few-shot CoT answer (both 89%). Samples agreed 94% of the time, and the six split votes were exactly the two ambiguous cases, where the majority was sometimes wrong (for example 3 votes for 2 against 2 votes for 3). Voting removes random noise, but it cannot fix a *systematic* bias that most samples share. It cost 5× the tokens.
- **Tree of Thought** (92%) gained over plain CoT (83%). In 23 of 36 decisions the three branches disagreed, so the evaluation step had something to choose between. In 8 decisions the final category differed from the majority branch, meaning the evaluator overruled weaker branches. This cost 2 calls and about 2.3× the tokens of CoT.
- **ReAct** (83%) was the slowest single-agent method (5.4 tool cycles, 20 s) but perfectly consistent. It always fetched vitals, history and red flags. It looked up the rubric 46 times in 36 decisions, but used the case library only 9 times. Its errors were the same two ambiguous cases, every repeat.
- **ReAct + Reflection** (92%) shows the clearest feedback effect. Reflecting on the *same* ReAct answers, the critic revised **3 of 36 decisions, and all 3 revisions fixed a wrong answer (0 broke a correct one)**. For example, it pointed out that the rubric lists "pregnancy-related bleeding or pain while stable" under category 3 and that the agent's own evidence showed the patient was stable. The cost was +1.1 calls and +5,200 tokens per decision.
- **Cost.** Moving down the table, tokens per decision rise from about 2.6k to about 24k and time from about 4 s to about 30 s. Only reflection bought a measurable correctness gain over its own base technique for the extra cost: +8.3 points within a decision (ReAct + Reflection) and +8.3 points across cases (§9.4). With 12 cases × 3 repeats, differences of one or two errors (3–6 points) are within noise; the error analysis above is more informative than the ranking.

### 9.4 Reflection across cases: lessons learned on training cases, tested on held-out cases

To show reflection changing *later* decisions without leaking the answers, lessons are learned only from the 11 cases **outside** the comparison set and tested on the 12 comparison cases (`run_reflection_transfer`, `docs/results/reflection_transfer.json`).

1. Few-shot triage ran 3 times on the 11 training cases: 30 of 33 correct. All 3 mistakes were the same: *"Rash on forearm, not itchy, present for a week"* was given 4 instead of 5.
2. The Supervisor reflected on those mistakes and wrote 5 general lessons. The first was: *"Count only resources the patient will actually need … a stable complaint with no treatment or testing need belongs in category 5, not 4."* The lessons never name the test cases.
3. Few-shot triage was re-run on the 12 held-out cases × 3 repeats with the lessons added to its system prompt.

| Few-shot triage on the 12 held-out cases (× 3) | Correctness | Consistency | Over-triage | Under-triage | Time | Tokens |
|---|---|---|---|---|---|---|
| Before reflection (no lessons) | 91.7% | 100% | 8.3% | 0% | 4.1 s | 2,994 |
| After reflection (5 lessons) | **100%** | 100% | **0%** | 0% | 7.2 s | 3,749 |

The lesson learned from a *rash* fixed a *different* case, "mild sore throat for a day", which few-shot had answered 4 in all 3 repeats before and 5 in all 3 after. It did not break the cases where a higher category is correct: every category 1–3 case stayed right. The cost was about 750 extra prompt tokens per decision.

A first version of this experiment split all 23 cases at random. Accuracy was already 100% on that test split before reflection, so it could show no effect (`docs/results/reflection_lessons.json`). This is why the held-out design above is used.

### 9.5 Allocation planning (Tree of Thought and ReAct on a second task)

Five resource-contention situations (for example "three critical arrivals, one ED doctor, one ED bed"). Every plan is scored by the simulator's cost model and compared with the exhaustive-search optimum.

| Technique | Optimal plans | Feasible plans | Avg. cost gap | Time / situation | Tokens |
|---|---|---|---|---|---|
| Greedy rules | 80% | 100% | 0.7 | < 1 ms | 0 |
| Tree of Thought (3 plans → simulator scores → select) | **100%** | 100% | 0.0 | 26.5 s | 12,722 |
| ReAct (inspect → draft → `validate_plan` → submit) | **100%** | 100% | 0.0 | 22.8 s | 18,994 |

Here, unlike triage, structured search clearly helps. Both methods use the simulator as an external evaluator: ToT scores its branches with it, and ReAct calls `validate_plan`. Both found the optimum in the one situation where the greedy rule did not.

### 9.6 Reflection across episodes: policy adaptation in the simulation

The Supervisor ran the overcrowding scenario on 5 seeds, reflected once over the results, and changed policy. The same 5 seeds were then re-run with the new policy (`docs/results/reflection_sim.json`).

- **Lessons:** "Urgent (acuity 3) patients waited 33.7 min; allow ED-bed overflow earlier" and "Queue peaked at 16.8; detect overcrowding earlier".
- **Policy change:** `ed_bed_overflow_limit` 0.50 → 0.75 and `overcrowding_queue` 8 → 6.

| Overcrowding, mean of 5 seeds | Avg wait | Critical: wait | Critical: wait for doctor after triage | Critical seen ≤ 10 min | Peak queue | Patients seen |
|---|---|---|---|---|---|---|
| Before reflection | 34.3 min | 11.6 min | 2.4 min | 79% | 16.8 | 23.0 |
| After reflection | 34.3 min | 11.7 min | 4.1 min | 73% | 16.4 | 22.2 |

**Honest result:** the adaptation worked mechanically (lessons → policy → changed agent behaviour), but it did **not** improve outcomes. Letting acuity-3 patients use ED beds earlier left fewer ED beds free for critical arrivals, so critical patients waited longer for care. This is the expected failure of a single-objective heuristic. A better reflection would need to check the critical-care metric before accepting a policy change. The Supervisor's own lesson, "triage capacity, not doctors, was the bottleneck", points the same way. We report the result as measured.

## 10. Self-consistency, reflection and adaptation: what the results show

| | Self-consistency | Reflection | Adaptation |
|---|---|---|---|
| **What changes** | Nothing is learned. Several independent answers to the *same* question are aggregated. | The answer to the *same* question is critiqued and revised. | The agent's *future* behaviour (memory, policy) changes. |
| **Signal used** | Agreement between samples | A critic's check against the rubric and evidence | Feedback from the environment (doctor assessments, episode metrics) |
| **Observed result** | 94% sample agreement; disagreements only on the two ambiguous cases; no accuracy gain over a single few-shot CoT answer (89% vs 89%) at 5× tokens | Within a decision: 3 of 36 ReAct answers revised, 3 fixed, 0 broken (83% → 92%). Across cases: lessons from a training mistake raised few-shot from 92% to 100% on held-out cases | Demo: Patient A wrong → B and C right through short-term then episodic memory. Policy reflection changed behaviour but not outcomes (§9.6) |
| **Persists?** | No | No (per decision) | Yes (memory and policy) |

## 11. Limitations

- Small test set (12 cases × 3 repeats). The rubric is given to the model, which makes this triage task easy for a modern LLM; harder or noisier cases would separate the techniques more.
- Execution time is measured through the Claude Code CLI. Wall-clock time includes about 4 s of process start-up and queueing behind parallel calls, so the comparison uses the model's reported API time instead.
- The live simulation uses rule-based agents by default so it runs at real-time speed. LLM triage can be switched on from the HUD, and the Supervisor's end-of-shift reflection uses the LLM when one is available.
- All patients are synthetic. Acuity labels are simulation rules, not clinical judgement.

## 12. Requirement checklist

| # | Requirement | Where |
|---|---|---|
| 1 | Communication (≥ 2 mechanisms) | §3.1; `sim/engine.py` `send`, `request_approval`; `docs/logs/simulation_trace.md` |
| 2 | Observation | §3.2; each agent's `step()` |
| 3 | Adaptation | §3.3, §7, §9.4, §9.6 |
| 4 | Reasoning loops + stopping conditions | §4 |
| 5 | Input–Output baseline | `zero_shot`; §9.2 |
| 6 | Chain of Thought | `cot`, `cot_few_shot`; steps recorded in traces |
| 7 | Few-shot vs zero-shot | `few_shot` vs `zero_shot`; §9.3 |
| 8 | CoT + Self-Consistency | `_self_consistency()`; §9.3 |
| 9 | Tree of Thought | `_tot_triage()`, `tree_of_thoughts()`; §9.3, §9.5 |
| 10 | ReAct | `_react_triage()`, `react()`, `llm.tool_loop()`; §9.3 |
| 11 | Short-term + episodic memory | §6, §7; `agents/triage.py`, `memory/store.py` |
| 12 | Reflection | §8, §9.3, §9.4, §9.6; `_reflect_triage()`, `reflect_on_triage_errors()`, `supervisor.reflect()` |
| 13 | Comparative evaluation | §9; `eval/runner.py`, `eval/run_all.py`; Evaluation page |
| Demo | End-to-end run, incorrect → improved, both memories | §7; `/demo`, `/demo/3d`; `docs/logs/demo_execution_log.md`; `docs/screenshots/` |

## 13. How to run

```bash
# backend (Python 3.12, uv). Needs either Claude Code logged in (`claude login`) or ANTHROPIC_API_KEY
cd backend && uv sync && uv run uvicorn medflow.api.main:app --port 8100
# frontend (Node 20+)
cd frontend && npm install && npm run dev        # http://localhost:3000
# experiments and logs
cd backend && uv run python -m medflow.eval.run_all && uv run python -m medflow.eval.export_logs
```

Pages: `/` 3D hospital · `/demo` and `/demo/3d` practical demonstration · `/dashboard` agents, messages and decisions · `/evaluation` comparison tables.

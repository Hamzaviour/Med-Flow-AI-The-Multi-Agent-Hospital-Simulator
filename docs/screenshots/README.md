# Screenshots: what each one shows

| File | Shows | Requirement |
|---|---|---|
| `01_3d_hospital_environment.png` | The simulated hospital (environment), live metrics, scenario controls and the agent decision feed | Environment, observation, agent decisions |
| `02_3d_demo_story.png` | Practical demonstration played in the 3D hospital | End-to-end demo |
| `02b_demo_step_by_step_overview.png` | The four chapters of the demo: mistake → short-term memory → reflection → episodic memory | End-to-end demo |
| `03_feedback_initial_mistake.png` | Doctor sends feedback: Patient A should be level 2, not level 4 (the initial wrong decision) | Feedback, incorrect decision |
| `04_short_term_memory_write.png` | Triage writes the correction to short-term memory | Memory update |
| `05_short_term_memory_recall.png` | Patient B: short-term memory recall raises the level to 2 | Short-term memory changes a later decision |
| `06_reflection_supervisor.png` | End of shift: the Supervisor reviews the shift's mistakes | Reflection |
| `07_episodic_memory_rule.png` | The Supervisor saves a permanent rule to long-term memory | Reflection → episodic memory |
| `08_episodic_memory_used_next_shift.png` | Shift 2, Patient C: short-term memory is empty, the episodic rule gives the right level; results A ✗, B ✓, C ✓ | Episodic memory changes a later decision; improvement after feedback |
| `09_demo_results_fullpage.png` | Full demo page | Demo |
| `10_dashboard_agents_messages.png` | Operations dashboard: patient flow, five agents and their last decisions, the Supervisor's LLM reflection (run live through the Claude subscription) | Communication, observation, reflection |
| `11_dashboard_fullpage.png` | Full dashboard including messages and decisions | Communication |
| `12_evaluation_comparison_table.png` | The assignment's comparison table (9 techniques × 12 cases × 3 repeats) | Comparative evaluation |
| `13_evaluation_fullpage.png` | All experiments: comparison, triage, allocation, reflection | Comparative evaluation, reflection |

Text logs of the same runs: `docs/logs/demo_execution_log.md` and `docs/logs/simulation_trace.md`.

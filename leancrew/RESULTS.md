# Lean Crew results

Meko: local · LLM: deterministic agents; prompts counted exactly for claude-sonnet-5-5 (dry run) · 4 agents (researcher, analyst, writer, reviewer) · same 12 tasks in both modes

| | Baseline (no Meko) | With Meko | Change |
|---|---:|---:|---:|
| Runs | 12 | 12 | |
| Total tokens | 194,368 | 39,558 | -80% |
| Prompt / output tokens | 185,546 / 8,822 | 32,876 / 6,682 | |
| Tokens per task | 16,197 | 3,296 | -80% |
| Latency per task (s) | 12.7 | 7.81 | -39% |
| Cost, all runs | $0.6890 | $0.1989 | -71% |
| Quality (gold facts present) | 100% | 100% | |
| Tasks answered from shared findings | 0 | 3 | |

## Reduction at different scales

| agents | tasks | baseline tokens | Meko tokens | reduction |
|---:|---:|---:|---:|---:|
| 3 | 6 | 72,054 | 19,403 | 73% |
| 3 | 12 | 142,187 | 31,599 | 78% |
| 4 | 6 | 98,702 | 23,611 | 76% |
| 4 | 12 | 194,368 | 39,558 | 80% |
| 5 | 6 | 127,086 | 27,392 | 78% |
| 5 | 12 | 249,755 | 46,720 | 81% |

The reduction grows with more agents (each extra baseline agent re-reads the whole history) and with more tasks (later tasks reuse findings).

## Methodology

- **Task.** 12 research questions over a 40-document synthetic incident corpus (30 incident reports, 10 runbooks). Each question has 3–9 gold facts (incident ids, root causes, durations, owners, follow-ups).
- **Baseline.** Context passed the usual way: the researcher opens every document that mentions the service, and each agent receives the full conversation history (documents + every earlier agent's output).
- **Meko.** The corpus is indexed once (knowledge base). The researcher retrieves chunks, keeps only those about the task's scope, and runs targeted follow-up retrievals for incidents with missing facts; findings go to shared memory (`memory_add`). Downstream agents read findings, not history. A later task on the same scope reuses findings instead of re-reading.
- **Tokens.** Every prompt is built in full exactly as it would be sent. Counting method: dry run: every prompt counted exactly with Anthropic's messages.count_tokens (no generation); output tokens estimated. Retrieval calls to Meko are not LLM tokens and are not counted as such; they show up in latency.
- **Latency.** Measured wall-clock time (including Meko network calls) plus, without an LLM key, modeled generation time at 5000 prompt and 80 output tokens per second.
- **Cost.** $3.0/M prompt tokens and $15.0/M output tokens (Sonnet-class list price assumption).
- **Quality.** Share of each task's gold facts present in the final brief (exact string match), averaged over tasks. Both modes use the same deterministic agents, so a quality gap can only come from missing context.
- **Per-turn tokens in Meko.** Each Meko run records its per-turn token counts with `track_token_usage` on the task's trace.
- **Limits.** With deterministic agents, outputs are short and similar in both modes; with a real LLM the absolute numbers change, and quality should be re-scored (an LLM grader is the natural next step). Run `python -m leancrew.results` with `ANTHROPIC_API_KEY` set to regenerate this file with provider-reported usage.

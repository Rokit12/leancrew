# Lean Crew: do more with fewer tokens

**Theme 8 · Token efficiency.** A four-agent incident-research crew (researcher → analyst → writer → reviewer) answers 12 questions over a 40-document corpus, twice on the same inputs: passing context the usual way, and with Meko.

**Key tools:** **Anthropic `count_tokens`** (exact token counts, free, without generating).

## Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Retrieval quality and Meko self-learning](#retrieval-quality-and-meko-self-learning)
4. [Live with Claude on hosted Meko](#live-with-claude-on-hosted-meko)
5. [Demo video](#demo-video)
6. [Run](#run)
7. [Setup](#setup)
8. [Exact token counts without generating](#exact-token-counts-without-generating)
9. [How it's built](#how-its-built)
10. [Models](#models)
11. [What running on hosted Meko taught us](#what-running-on-hosted-meko-taught-us)
12. [Meko plan limits](#meko-plan-limits)
13. [Notes](#notes)

## Overview

![Lean Crew](docs/screenshots/leancrew.png)

**Results, scaling sweep and methodology: [RESULTS.md](RESULTS.md)** (`python -m leancrew.results` regenerates it).

| | Baseline | With Meko |
|---|---:|---:|
| Tokens per task | 11,901 | **2,332** (−80%) |
| Cost, 12 runs | $0.53 | $0.16 (−69%) |
| Latency per task | 11.4 s | 7.3 s (−36%) |
| Quality (gold facts present) | 100% | **100%** |

**Live on hosted Meko, current version** (Standard tier, Nov 28, 2026, [log](docs/live/leancrew-live-2026-11-28.log)): 142,816 → 37,013 tokens (−74%), quality 100% vs 100%, cost −60%. Latency per task is 13.1 s with Meko against 11.4 s for the baseline, down from 22.5 s before findings were written in the background. Each Meko call is still a network round trip.

That run's first attempt scored 92% quality and caught a real bug, now fixed. Task T07 ("what follow-ups were agreed?") reused shared findings that an earlier task had saved for the same incidents, but those findings only held durations. A task now reuses findings only if they cover every field its question asks for, for every incident; otherwise it retrieves. Live, no task met that bar (hosted search returns fewer chunks, so saved findings were less complete), so reuse was 0 against 3 offline, and quality stayed at 100%.

Where the savings come from: the baseline researcher reads every document about the service and each agent receives the whole history; with Meko the corpus is indexed once, the researcher sends only relevant chunks (with targeted gap-filling retrievals so nothing is missed), findings go to shared memory, downstream agents read findings, and three later tasks are answered from findings earlier tasks saved. Per-turn token counts are recorded on each Meko trace with `track_token_usage`.

Tokens are counted from the exact prompts with a documented estimator when no Anthropic key is set, and from Claude's reported usage when one is.

## Architecture

```mermaid
flowchart LR
  C[40 incident reports] -->|index once| KB[(leancrew-corpus KB)]
  T[Task] --> A1[Agent 1] & A2[Agent 2] & A3[Agent N]
  A1 & A2 & A3 -->|check shared findings first| F[(Meko memories<br/>FINDING per field)]
  A1 & A2 & A3 -->|only missing fields| KB
  A1 & A2 & A3 -->|write findings| F
  A1 & A2 & A3 --> CT[Anthropic count_tokens<br/>exact token counts]
  B[Baseline crew] -->|full history + all docs| CT
  SL[Meko self-learning] -.->|weak searches → context notes| KB
```

Solid arrows are what agents read and write in Meko; dotted ones are traces and the self-learning loop.

## Retrieval quality and Meko self-learning

Every repo ships `mekokit/learning.py`, which uses Meko's self-learning tools on the hosted service. It runs in five steps:

1. `selflearning_query_log` lists the agents' searches that Meko rated low or mid.
2. For each one, Claude checks whether any stored memory or knowledge document answers it.
3. If one does, the loop adds a `CONTEXT NOTE` memory that pairs the question with that answer word for word.
4. `selflearning_verify` asks Meko to replay the original search and say whether its score went up.
5. Eight held-out probes (`leancrew/probes.py`) score retrieval before and after, with hit@1, hit@3 and MRR. If those probes get worse, the loop deletes its own notes.

Run on hosted Meko, 2026-12-04 ([json](docs/live/selflearning-cloud-2026-12-04.json)):

| Probes (held out) | hit@1 | hit@3 | MRR |
|---|---:|---:|---:|
| Before · as agents ask today | 38% | 62% | 0.57 |
| Before · as a plain question | 12% | 38% | 0.33 |
| After loop · as agents ask today | 38% | 62% | 0.57 |
| After loop · as a plain question | 12% | 38% | 0.33 |

| Datapack (Meko's replay of real agent searches) | Weak searches | Note added | Score up | Mean score gain | Band up | Reached high |
|---|---:|---:|---:|---:|---:|---:|
| leancrew-corpus | 8 | 2 | 0 | – | 0 | 0 |

The loop added 2 notes, and neither changed Meko's replay score. The incident probes are the weakest of the 8 apps (MRR 0.57, and 0.33 for plain questions), so the next step is more corpus content, not more notes.

Run it yourself: `MEKO_MODE=cloud python -m mekokit.learning leancrew`. Use `--seed` for the local stand-in.

## Live with Claude on hosted Meko

Nov 29, 2026: hosted Meko (Standard tier) plus `claude-sonnet-5-5`, every model call real (0 fallbacks), [log](docs/live/leancrew-live-claude-2026-11-29.log).

| | Baseline | With Meko |
|---|---:|---:|
| Tokens (12 tasks, real usage) | 182,287 | **40,858** (−78%) |
| Cost | $0.66 | **$0.20** (−69%) |
| Quality | 100% | 97.2% |
| Latency / task | 7.1 s | 10.6 s |

Every agent is the model. The one quality miss is T09 ("who owns search?"): the model answered with the team and left out the engineering lead, whom the scorer expects; the baseline, reading the whole runbook, mentioned both. Latency is higher with Meko on hosted Meko (network round trips; with the local stand-in Meko is faster, 5.4 s vs 7.2 s). Shared findings were again not reused live: each task's findings didn't cover every field the next task needed, so it retrieved instead and kept quality.

## Demo video
[docs/demo/leancrew.mp4](docs/demo/leancrew.mp4): narrated, captioned walk-through of every step (captions also in [leancrew.srt](docs/demo/leancrew.srt)). It is recorded from the dashboard on the local Meko stand-in, so anyone can regenerate it, and ends on the numbers from the live run on hosted Meko with Claude.
```bash
python scripts/demo_video.py          # add --live to record against hosted Meko and the model
```
Narration is in `docs/demo/narration.json`. The voice is Piper (`pip install piper-tts`, set `PIPER_VOICE` to an .onnx voice), or espeak-ng if Piper is not installed. Needs ffmpeg and playwright's Chromium.

Shot list for a longer hand-recorded version:
Index → baseline (open T01: 11k-token prompts) → Meko (open T01: chunk retrieval, gap fill, 2k tokens) → open T11: REUSE, no documents re-read → scoreboard and RESULTS.md table + sweep.

## Run
```bash
uvicorn leancrew.server:app --port 8008     # or: python -m leancrew.headless --sweep
```

## Setup

```bash
pip install -r requirements.txt
python -m pytest -q                              # no keys needed
uvicorn leancrew.server:app --port 8008         # dashboard at http://localhost:8008
python -m leancrew.headless                        # or headless, printing the metrics
```

Open the dashboard, press the numbered steps left to right, then click any item. The timeline shows every agent step (retrievals, memory writes, access denials, tool calls) with timing and tokens. **Replay from Meko trace** re-runs the decision from the trace stored in Meko, and **Raw Meko trace** shows `conversation_get`.

**Connect real Meko.** `cp .env.example .env` and set `MEKO_API_KEY` (from your Meko account → API keys). The app then uses hosted Meko and creates its datapacks on first use. `ANTHROPIC_API_KEY` is optional: with it, agents that write text use Claude and real token usage is recorded. `DATABASE_URL` (YugabyteDB/Postgres, see `docker-compose.yml`) is optional for the app's own tables; SQLite otherwise. On a Free-tier account that can't create more datapacks, map them onto an existing one: `MEKO_DATAPACK_MAP="*=meko_default_datapack"`.

## Exact token counts without generating

Lean Crew's claim is a token comparison, so the counts should be exact even when nothing is generated. With `LLM_DRY_RUN=1` and an Anthropic key, agents keep their deterministic text, but every prompt is counted by Anthropic's tokenizer with `messages.count_tokens`, which is exact, free and generates nothing. The scaling sweep in [RESULTS.md](leancrew/RESULTS.md) now uses these exact counts: **−80% at 4 agents × 12 tasks, from 73% (3 × 6) up to 81% (5 × 12)**, at 100% quality.

The rough estimator used before undercounted by about a quarter on both sides (142k against 194k baseline tokens), so the reduction it reported was right, but the absolute numbers weren't. Live runs with generation use the usage the API reports. The dry-run mode is in the shared model wrapper, so any of the eight apps can measure its prompts the same way.

## How it's built

```
leancrew/        the agents, data, app, dashboard server, headless runner, tests
mekokit/       the Meko layer: MCP client, typed Meko client, local stand-in with Meko's tool surface (tests and keyless
               runs), per-agent datapack scopes and roles, decision traces (one Meko conversation per decision),
               knowledge seeding, plain-English explanations, Postgres in the datapack (AMP), token accounting, dashboard
tests/         tests for mekokit
scripts/       screenshots.py: runs the dashboard and captures docs/screenshots/leancrew.png
```

Offline runs use `mekokit`'s local stand-in, which implements Meko's tool names and the response shapes verified on hosted Meko. Live runs use the same code against `https://mcp.mekodata.ai/mcp` (logs in [docs/live](docs/live)).

## Models

With `ANTHROPIC_API_KEY` set, agents call Claude (`claude-sonnet-5-5` by default; set `LLM_MODEL` to change it). Here the model is every agent: researcher, analyst, writer, reviewer and editor. What stays deterministic, so results are auditable and replayable: retrieval, gap filling, which findings may be reused, and the quality score (gold facts present in the brief).

Without a key, each model call is replaced by deterministic text built from the same retrieved context, and tokens are estimated from the exact prompt. Every run with a key ends with a line like `llm: claude-sonnet-5-5 · 96 model calls · 0 fallbacks`. Any call that failed is counted as a fallback and its error is shown, never hidden. Extended thinking is off for these short, structured turns (`LLM_THINKING=1` turns it on).

## What running on hosted Meko taught us

All of these are handled in `mekokit` and pinned by tests against the local stand-in:

1. **Stored turns become memories.** Meko auto-extracts memories from conversation turns, and memory search spans every agent in a datapack. Traces therefore live in a separate `leancrew-traces` datapack, and evidence only counts if it carries our metadata `kind`, or comes from one of our agents and *starts with* our header (extracted text can quote headers).
2. **`context_search`'s knowledge bucket came back empty for promoted knowledge**, while `knowledgebase_search` found it; the client falls back automatically and labels it. Hosted KB search also trims results relative to the best match, so agents query per concern.
3. **Document upload never indexed** (S3 upload accepted, document stayed `awaiting_upload`), while `memory_promote` makes content searchable immediately, so knowledge is seeded via promote.
4. **Response shapes differ by tool**: `memory_add` takes metadata as a JSON string; `memory_get_all` returns `memories` / `promoted_memories` with `data` and no metadata; tool results can be JSON text inside `structuredContent`; `conversation_get` returns JSON already parsed.
5. **Eventual consistency**: new conversations can 404 for seconds; new memories take seconds to become searchable. Writes retry with backoff; agents keep a write-through view of their own recent writes.
6. **`memory_delete_all` removes ~1 row per call**, so reset deletes by id in parallel.
7. **`conversation_add_message` is accepted asynchronously**: a trace read right after writing can miss the last messages (an audit read 7 s after billing found 0 of 5 denials; re-read later, 5 of 5). `from_meko` now waits until Meko holds every step that was written.
8. **Each API key is rate-limited.** Eight apps running at once got `PAT_RATE_LIMITED` ("retry after 60s"). The client now waits the time Meko asks for and retries.
9. **`context_search` only searches the current conversation.** Its conversation bucket came back empty for earlier sessions that were stored in the same datapack. Recalling past conversations now lists the datapack's conversations and reads them (`recall_conversations`). Meko does extract memories from those turns automatically, and memory search finds them.
10. **Long write runs meet gateway errors.** Writing about 3,600 customer-memory updates hit a `502 Bad Gateway` once and a dropped connection once. The client now retries those for calls that are safe to repeat (searches, reads, updates), but not for adds, where a retry could create a duplicate.

## Meko plan limits

The live runs of Nov 28, 2026 used the **Standard** tier (50 datapacks, 10,000 conversations, 30,000 memory adds; mekodata.ai/pricing). The notes below are from the Free tier, where development started.


Free accounts can create 10 datapacks **over the account's lifetime** (deleting datapacks does not free slots: measured) and get 1,000 lifetime calls each for `conversation_add_message`, `context_search`, `memory_search` and `knowledgebase_search` (Meko docs). Traces are therefore written as **one Meko message per decision** containing every step (set `MEKO_TRACE_MODE=step` for one message per step). One full live pass of all eight apps needs about 18 datapacks and ~460 trace messages, ~345 `context_search`, ~250 `memory_search` calls. Before recording all eight live, upgrade to Standard or ask Yugabyte (Discord) for hackathon credits; or use `MEKO_DATAPACK_MAP="*=<existing datapack>"` to run apps inside one existing datapack (at the cost of server-side separation and some retrieval quality).

## Notes

- All data is synthetic. Any ground-truth labels are used only for scoring; agents never see them.
- Without an LLM key, agents are deterministic: they build the real prompts, retrieve from Meko and follow its context, but generation is rule- or template-based, and tokens are estimated from the exact prompts. The effect of shared context is measured the same way with or without a model.

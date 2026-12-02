# Lean Crew · ContextCon submission

**Theme:** Theme 8 · Token efficiency
**One line:** Share memory, send less: measured token savings at equal quality.
**Repository:** https://github.com/<your-account>/leancrew
**Demo video:** [docs/demo/leancrew.mp4](docs/demo/leancrew.mp4)

## Problem
Multi-agent crews resend full histories and re-read the same documents on every task.

## Solution
The corpus is indexed once into Meko. Agents retrieve only the passages they need and reuse findings other agents saved, filling only missing fields. Token counts are exact (Anthropic `count_tokens`), and quality is scored on every answer.

## How it uses Meko
knowledge base, shared findings memories, `context_search`, token tracking.

## Third-party tools
Anthropic `messages.count_tokens` for exact counts, Claude for every agent; Anthropic Claude (`claude-sonnet-5-5`), FastAPI dashboard, Playwright, Piper TTS + ffmpeg (demo video).

## Results
- Live with Claude: tokens 182,287 → 40,858 (−78%); cost −69%; quality 97.2% vs 100%
- Exact-count sweep (3–5 agents, 6–12 tasks): −73% to −81%

Logs for every live run are in `docs/live/`. The dashboard and tests also run fully offline on a local Meko stand-in.

## Run it
```bash
pip install -r requirements.txt && cp .env.example .env   # add MEKO_API_KEY, ANTHROPIC_API_KEY
uvicorn leancrew.server:app --port 8000                      # or: python -m leancrew.headless
```

## Known limits
One quality miss live (T09, reported); latency is higher on hosted Meko due to network round trips.

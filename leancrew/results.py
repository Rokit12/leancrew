"""Write leancrew/RESULTS.md: results table, scaling sweep and methodology.

  python -m leancrew.results
"""
from pathlib import Path

from mekokit import tokens

from .app import LLM_IN_TPS, LLM_OUT_TPS, PRICE_IN, PRICE_OUT, build

if __name__ == "__main__":
    app = build()
    app.reset(); app.tracer.reset()
    for s in ("index", "baseline", "meko"):
        app.run(s)
    s = app.summary()
    sweep = app.run("scale")
    b, m = s["baseline"], s["meko"]
    import os
    method = ("Claude usage reported by the API" if app.llm.enabled else
              "dry run: every prompt counted exactly with Anthropic's messages.count_tokens (no generation); output "
              "tokens estimated" if os.getenv("LLM_DRY_RUN") == "1" and app.llm.exact_counts else tokens.METHOD)
    out = [
        "# Lean Crew results", "",
        f"Meko: {app.meko.mode} · LLM: {app.llm.label} · 4 agents (researcher, analyst, writer, reviewer) · same 12 tasks in both modes", "",
        "| | Baseline (no Meko) | With Meko | Change |", "|---|---:|---:|---:|",
        f"| Runs | {b['runs']} | {m['runs']} | |",
        f"| Total tokens | {b['tokens']:,} | {m['tokens']:,} | {m['tokens'] / b['tokens'] - 1:+.0%} |",
        f"| Prompt / output tokens | {b['tokens_in']:,} / {b['tokens_out']:,} | {m['tokens_in']:,} / {m['tokens_out']:,} | |",
        f"| Tokens per task | {b['per_task']:,} | {m['per_task']:,} | {m['per_task'] / b['per_task'] - 1:+.0%} |",
        f"| Latency per task (s) | {b['latency_s']} | {m['latency_s']} | {m['latency_s'] / b['latency_s'] - 1:+.0%} |",
        f"| Cost, all runs | ${b['cost']:.4f} | ${m['cost']:.4f} | {m['cost'] / b['cost'] - 1:+.0%} |",
        f"| Quality (gold facts present) | {b['quality']:.0%} | {m['quality']:.0%} | |",
        f"| Tasks answered from shared findings | 0 | {m['reused']} | |", "",
        "## Reduction at different scales", "", "| agents | tasks | baseline tokens | Meko tokens | reduction |", "|---:|---:|---:|---:|---:|",
    ] + [f"| {r['agents']} | {r['tasks']} | {r['baseline']:,} | {r['meko']:,} | {r['reduction']:.0%} |" for r in sweep] + [
        "", "The reduction grows with more agents (each extra baseline agent re-reads the whole history) and with more tasks (later tasks reuse findings).", "",
        "## Methodology", "",
        "- **Task.** 12 research questions over a 40-document synthetic incident corpus (30 incident reports, 10 runbooks). "
        "Each question has 3–9 gold facts (incident ids, root causes, durations, owners, follow-ups).",
        "- **Baseline.** Context passed the usual way: the researcher opens every document that mentions the service, and each agent "
        "receives the full conversation history (documents + every earlier agent's output).",
        "- **Meko.** The corpus is indexed once (knowledge base). The researcher retrieves chunks, keeps only those about the task's scope, "
        "and runs targeted follow-up retrievals for incidents with missing facts; findings go to shared memory (`memory_add`). "
        "Downstream agents read findings, not history. A later task on the same scope reuses findings instead of re-reading.",
        f"- **Tokens.** Every prompt is built in full exactly as it would be sent. Counting method: {method}. "
        "Retrieval calls to Meko are not LLM tokens and are not counted as such; they show up in latency.",
        f"- **Latency.** Measured wall-clock time (including Meko network calls) plus, without an LLM key, modeled generation time at "
        f"{LLM_IN_TPS:.0f} prompt and {LLM_OUT_TPS:.0f} output tokens per second.",
        f"- **Cost.** ${PRICE_IN}/M prompt tokens and ${PRICE_OUT}/M output tokens (Sonnet-class list price assumption).",
        "- **Quality.** Share of each task's gold facts present in the final brief (exact string match), averaged over tasks. "
        "Both modes use the same deterministic agents, so a quality gap can only come from missing context.",
        "- **Per-turn tokens in Meko.** Each Meko run records its per-turn token counts with `track_token_usage` on the task's trace.",
        "- **Limits.** With deterministic agents, outputs are short and similar in both modes; with a real LLM the absolute numbers change, "
        "and quality should be re-scored (an LLM grader is the natural next step). Run `python -m leancrew.results` with "
        "`ANTHROPIC_API_KEY` set to regenerate this file with provider-reported usage.",
    ]
    p = Path(__file__).parent / "RESULTS.md"
    p.write_text("\n".join(out) + "\n")
    print("wrote", p)

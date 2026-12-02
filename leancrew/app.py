"""Lean Crew — Theme 8, "Do More With Fewer Tokens".

A 4-agent incident-research crew (researcher → analyst → writer → reviewer)
answers 12 questions over a 40-document corpus, twice on the same inputs:

  baseline  context passed the usual way: the researcher opens every document
            about the service, and each agent hands its full history to the next.
  meko      the corpus is indexed once in a Meko knowledge base; the researcher
            retrieves only relevant chunks and saves FINDINGs to shared memory;
            downstream agents read findings, not history; later tasks reuse
            findings other runs already produced.

Every prompt is built in full and counted (provider usage with an Anthropic
key; otherwise the mekokit.tokens estimator). Quality = share of each task's
gold facts present in the final brief.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path

from mekokit import App, Ctx, Scope, kb, tokens, trusted

from .corpus import build as build_corpus

DP = "leancrew-corpus"
PRICE_IN, PRICE_OUT = 3.0, 15.0           # $ per million tokens (Sonnet-class list price assumption)
LLM_IN_TPS, LLM_OUT_TPS = 5000.0, 80.0    # modeled generation speed when no LLM key (tokens/second)
FIND_AUTHORS = {"leancrew:researcher"}
FACT_FORM = ("one fact per line, in the form '<source>: <field>: <value>', where <source> is the incident id (INC-1234) "
             "or 'runbook <service>' for service facts. Include every field the task asks about, for example Root cause, "
             "Duration, Follow-up action, Owning team, On-call rotation, Engineering lead or Availability SLO, and copy "
             "values verbatim")
SYSTEM = {"researcher": f"You are a research agent. From the context, extract the facts the task needs: {FACT_FORM}. No other text.",
          "analyst": f"You are an analyst. Clean the research into the facts the task needs: {FACT_FORM}. Drop duplicates and "
                     "facts the task doesn't ask about. No other text.",
          "writer": "You are a writer. Write a short brief that answers the task from the facts. Mention every incident id and "
                    "copy figures, causes and actions exactly as given.",
          "reviewer": "You are a reviewer. Check the brief answers every part of the task from the facts. Reply 'OK' or list "
                      "what is missing.",
          "editor": "You are an editor. Tighten the brief without changing or dropping any incident id, figure, cause or action."}
TITLE_RE = re.compile(r"(Incident report (INC-\d+): ([\w-]+) degradation \((\w+) 2026, (Q\d)\)|Runbook: ([\w-]+) ([\w-]+))")


def scope_of(task: dict) -> tuple[str, str]:
    svc = task["terms"][0]
    q = task["terms"][1] if len(task["terms"]) > 1 and task["terms"][1].startswith("Q") else ""
    return svc, q


def needed_fields(task_text: str) -> set[str]:
    """Which incident fields a question asks for, read from its wording (not from any answer key)."""
    t = task_text.lower()
    need = set()
    if "follow-up" in t or "follow up" in t:
        need.add("Follow-up action")
    if "cause" in t:
        need.add("Root cause")
    if "how long" in t or "duration" in t or "last" in t:
        need.add("Duration")
    return need or {"Root cause", "Duration"}


def covers(lines: list[str], need: set[str]) -> bool:
    """True if every incident in the findings has every field the task needs."""
    have: dict[str, set] = {}
    for l in lines:
        m = re.match(r"(INC-\d+): ([A-Za-z -]+):", l)
        if m:
            have.setdefault(m.group(1), set()).add(m.group(2))
    return bool(have) and all(need <= f for f in have.values())


def evidence(text: str, svc: str, q: str) -> list[str]:
    """Researcher's reading: keep only lines that answer questions about this scope."""
    out, title = [], ""
    for line in text.splitlines():
        m = TITLE_RE.search(line)
        if m:
            title = m.group(0)
        is_inc = title.startswith("Incident") and f": {svc} degradation" in title and (not q or f", {q})" in title)
        is_rb = title.startswith("Runbook") and f"Runbook: {svc} " in title and not q
        if not (is_inc or is_rb):
            continue
        l = line.strip().lstrip("[").rstrip("]")
        if l.startswith(("Root cause:", "Duration:", "Follow-up action:", "Owning team:", "On-call rotation:")):
            inc = re.search(r"INC-\d+", title)
            out.append(f"{inc.group(0) if inc else 'runbook ' + svc}: {l}")
    return list(dict.fromkeys(out))


class LeanCrew(App):
    slug = "leancrew"
    name = "Lean Crew"
    theme = "Theme 8 · Token efficiency"
    tagline = "share memory, send less; measured, at equal quality"
    feed_title = "Task runs"
    steps = [
        {"id": "index", "label": "Index the corpus once", "sub": "40 docs → knowledge base"},
        {"id": "baseline", "label": "Run 12 tasks · baseline", "sub": "full history, re-read docs"},
        {"id": "meko", "label": "Run 12 tasks · Meko", "sub": "retrieve + shared findings"},
        {"id": "scale", "label": "Scaling sweep", "sub": "3/4/5 agents · 6/12 tasks", "primary": False},
    ]
    metric_columns = ["Baseline", "Meko"]

    def __init__(self, ctx: Ctx, n_agents: int = 4):
        super().__init__(ctx)
        self.docs, self.tasks = build_corpus()
        self.n_agents = n_agents
        self.scopes = {a: Scope(self.meko, f"leancrew:{a}", read={DP}, write={DP} if a == "researcher" else set()) for a in SYSTEM}
        self.db = sqlite3.connect(str(Path(ctx.s.data_dir) / "leancrew.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS runs(mode TEXT, task TEXT, agents INTEGER, tokens_in INTEGER, tokens_out INTEGER,
                           llm_s REAL, wall_s REAL, quality REAL, data TEXT, case_id TEXT, PRIMARY KEY(mode, task, agents))""")
        self.db.execute("CREATE TABLE IF NOT EXISTS sweep(data TEXT)")

    def meta(self) -> dict:
        return {**super().meta(), "feed_title": self.feed_title}

    def reset(self) -> None:
        self.db.execute("DELETE FROM runs")
        self.db.execute("DELETE FROM sweep")
        self.db.commit()
        self.meko.delete_memories(DP, FIND_AUTHORS)

    def do_index(self, _: dict) -> dict:
        self.progress("indexing 40 documents")
        return kb.seed(self.meko, DP, self.docs, "leancrew:librarian")

    def do_baseline(self, _: dict) -> None:
        for i, t in enumerate(self.tasks):
            self.progress(f"baseline {t['id']}", i, len(self.tasks))
            self.run_task(t, "baseline")

    def do_meko(self, _: dict) -> None:
        for i, t in enumerate(self.tasks):
            self.progress(f"meko {t['id']}", i, len(self.tasks))
            self.run_task(t, "meko")

    # -- one task ----------------------------------------------------------------------------
    def _call(self, agent: str, prompt: str, out: str, acc: dict, case=None, label: str = "") -> str:
        c = self.llm.complete(SYSTEM[agent], prompt, lambda: out)
        acc["in"] += c.tokens_in
        acc["out"] += c.tokens_out
        acc["llm_s"] += c.tokens_in / LLM_IN_TPS + c.tokens_out / LLM_OUT_TPS if c.estimated else 0.0
        acc["calls"].append({"agent": agent, "in": c.tokens_in, "out": c.tokens_out})
        if case:
            case.step(agent, label or "turn", {"prompt_tokens": c.tokens_in, "prompt_preview": prompt[:400]}, {"output": c.text[:600]},
                      f"{agent}: {c.tokens_in} prompt + {c.tokens_out} output tokens", tokens_in=c.tokens_in, tokens_out=c.tokens_out, model=c.model)
        return c.text

    def run_task(self, t: dict, mode: str, n_agents: int | None = None) -> dict:
        n_agents = n_agents or self.n_agents
        svc, q = scope_of(t)
        acc = {"in": 0, "out": 0, "llm_s": 0.0, "calls": []}
        t0 = time.perf_counter()
        case = self.tracer.case(f"{mode}:{t['id']}:{n_agents}", f"{t['id']} · {mode} · {n_agents} agents") if mode == "meko" else None
        reused = False
        if mode == "baseline":
            # the usual way: open every document that mentions the service, pass full history along
            ctx_docs = [txt for name, txt in self.docs.items() if f": {svc} " in txt.split("\n", 1)[0] or f"Runbook: {svc} " in txt]
            history = f"TASK: {t['text']}\n\n" + "\n\n".join(ctx_docs)
            notes = "\n".join(evidence("\n\n".join(ctx_docs), svc, q))
            r_out = self._call("researcher", history, notes, acc)
            history += f"\n\nRESEARCHER NOTES:\n{r_out}"
            facts = notes
            a_out = self._call("analyst", history, facts, acc)
            history += f"\n\nANALYST FACTS:\n{a_out}"
        else:
            sc = self.scopes["researcher"]
            prior = [m for m in sc.memory_search(f"FINDING [{svc} {q}]".strip(), DP, case, limit=12)
                     if trusted(m, {"finding"}, FIND_AUTHORS, {"finding": "FINDING ["}) and m["memory"].startswith(f"FINDING [{svc} {q}]".replace("  ", " "))]
            lines = [m["memory"].split("] ", 1)[1] for m in prior]
            need = needed_fields(t["text"])
            if q and lines and not covers(lines, need):
                case.step("researcher", "shared findings incomplete", {"query": f"FINDING [{svc} {q}]", "needs": sorted(need)},
                          {"findings": len(lines)}, f"{len(lines)} finding(s) for {svc} {q} in shared memory, but they don't cover "
                          f"{', '.join(sorted(need))} for every incident: retrieving instead", kind="retrieval")
            if lines and (not q or covers(lines, need)):
                reused = True
                case.step("researcher", "reuse findings", {"query": f"FINDING [{svc} {q}]"}, {"findings": lines},
                          f"{len(lines)} finding(s) for {svc} {q} already in shared memory (from earlier tasks); no documents re-read", kind="retrieval")
                notes = "\n".join(lines)
            else:
                res = sc.context_search(f"{t['text']} {svc} {q} root cause duration follow-up owning team on-call", DP, case, limit=20,
                                        force_source="knowledge_base")
                chunks = [kb.strip_marker(k.get("chunk_text", "")) for k in res["knowledge"]]
                # gap filling: enumerate incidents in scope, then fetch any incident whose facts are incomplete
                if q:
                    titles = sc.knowledge_search(f"Incident report {svc} degradation 2026 {q}", DP, case, limit=20)
                    chunks += [kb.strip_marker(k.get("chunk_text", "")) for k in titles]
                    seen = {}
                    for c in chunks:
                        for l in evidence(c, svc, q):
                            inc, field = l.split(": ", 1)
                            seen.setdefault(inc, set()).add(field.split(":")[0])
                    ids = set(seen) | {m.group(2) for c in chunks for m in TITLE_RE.finditer(c)
                                       if m.group(2) and m.group(3) == svc and m.group(5) == q}
                    full = {"Root cause", "Duration", "Follow-up action"}
                    gaps = [(i, f) for i in sorted(ids) for f in sorted(full - seen.get(i, set()))]
                    # one targeted search per missing field (hosted search trims broad queries, so ask narrowly)
                    ask = lambda g: [kb.strip_marker(k.get("chunk_text", "")) for k in  # noqa: E731
                                     sc.knowledge_search(f"{g[0]} {g[1].lower()}", DP, case, limit=4) if g[0] in k.get("chunk_text", "")]
                    if self.meko.mode == "cloud" and len(gaps) > 1:
                        with ThreadPoolExecutor(6) as ex:
                            for got in ex.map(ask, gaps):
                                chunks += got
                    else:
                        for g in gaps:
                            chunks += ask(g)
                    if gaps:
                        case.step("researcher", "fill gaps", {"incomplete": [f"{i} {f}" for i, f in gaps]}, {"extra_searches": len(gaps)},
                                  f"{len({i for i, _ in gaps})} incident(s) had {len(gaps)} missing field(s); one targeted retrieval each",
                                  kind="retrieval")
                chunks = list(dict.fromkeys(chunks))
                relevant = [c for c in chunks if evidence(c if c.startswith("[") or c.startswith("#") else c, svc, q)]
                case.step("researcher", "retrieve relevant chunks", {"query": t["text"], "datapack": DP},
                          {"chunks_returned": len(chunks), "chunks_relevant": len(relevant), "token_savings": res["token_savings"]},
                          f"{len(relevant)} of {len(chunks)} retrieved chunks are about {svc} {q}; only those go into the prompt", kind="retrieval")
                notes = "\n".join(dict.fromkeys(l for c in relevant for l in evidence(c, svc, q)))
                r_prompt = f"TASK: {t['text']}\n\n" + "\n\n".join(relevant)
                notes = self._call("researcher", r_prompt, notes, acc, case, "extract findings")
                # findings are only needed by later tasks: write them in the background so the
                # current task doesn't wait on Meko's write latency (measured live: ~2x slower otherwise)
                for line in notes.splitlines():
                    if line.strip():
                        text = f"FINDING [{svc} {q}] {line}".replace("  ", " ")
                        self.meko.submit(lambda text=text, c=case: sc.remember(text, DP, c, {"kind": "finding", "service": svc, "quarter": q}),
                                         "finding")
            facts = notes
            a_out = self._call("analyst", f"TASK: {t['text']}\n\nFINDINGS:\n{notes}", facts, acc, case, "organise facts")
            history = f"TASK: {t['text']}\n\nFACTS:\n{a_out}"
        brief = self.write_brief(t, a_out)
        w_out = self._call("writer", history, brief, acc, case, "write brief")
        if mode == "baseline":
            history += f"\n\nDRAFT:\n{w_out}"
        if n_agents >= 4:
            verdict = "Covers every part of the task." if self.quality(t, w_out) == 1.0 else "Missing facts."
            r_prompt = history if mode == "baseline" else f"TASK: {t['text']}\n\nFACTS:\n{a_out}\n\nDRAFT:\n{w_out}"
            self._call("reviewer", r_prompt, verdict, acc, case, "review")
            if mode == "baseline":
                history += f"\n\nREVIEW:\n{verdict}"
        if n_agents >= 5:
            e_prompt = history if mode == "baseline" else f"TASK: {t['text']}\n\nDRAFT:\n{w_out}"
            w_out = self._call("editor", e_prompt, w_out, acc, case, "edit")
        quality = self.quality(t, w_out)
        wall = time.perf_counter() - t0
        rec = {"brief": w_out, "calls": acc["calls"], "reused_findings": reused, "gold": t["gold"]}
        if case:
            case.step("orchestrator", "task done", {"task": t["id"]}, {"tokens_in": acc["in"], "tokens_out": acc["out"], "quality": quality},
                      f"{acc['in'] + acc['out']} tokens, quality {quality:.0%}" + (" (reused shared findings)" if reused else ""))
        self.db.execute("INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (mode, t["id"], n_agents, acc["in"], acc["out"], acc["llm_s"], wall, quality, json.dumps(rec), case.id if case else None))
        self.db.commit()
        return rec

    @staticmethod
    def write_brief(t: dict, facts: str) -> str:
        lines = [l for l in facts.splitlines() if l.strip()]
        return f"Brief: {t['text']}\n" + "\n".join(f"- {l}" for l in lines)

    @staticmethod
    def quality(t: dict, brief: str) -> float:
        b = brief.lower()
        return round(sum(1 for g in t["gold"] if g.lower() in b) / len(t["gold"]), 3) if t["gold"] else 1.0

    # -- scaling sweep -----------------------------------------------------------------------
    def do_scale(self, _: dict) -> list:
        rows = []
        for n_agents in (3, 4, 5):
            for n_tasks in (6, 12):
                tot = {}
                for mode in ("baseline", "meko"):
                    if mode == "meko":
                        self.meko.delete_memories(DP, FIND_AUTHORS)
                    s = 0
                    for t in self.tasks[:n_tasks]:
                        self.progress(f"sweep {n_agents} agents · {n_tasks} tasks · {mode}")
                        self.run_task(t, mode, n_agents)
                        r = self.db.execute("SELECT tokens_in + tokens_out AS n FROM runs WHERE mode=? AND task=? AND agents=?", (mode, t["id"], n_agents)).fetchone()
                        s += r["n"]
                    tot[mode] = s
                rows.append({"agents": n_agents, "tasks": n_tasks, "baseline": tot["baseline"], "meko": tot["meko"],
                             "reduction": round(1 - tot["meko"] / tot["baseline"], 3)})
        self.db.execute("DELETE FROM sweep")
        self.db.execute("INSERT INTO sweep VALUES(?)", (json.dumps(rows),))
        self.db.commit()
        return rows

    # -- results -------------------------------------------------------------------------------
    def summary(self, n_agents: int | None = None) -> dict:
        n_agents = n_agents or self.n_agents
        out = {}
        for mode in ("baseline", "meko"):
            rs = self.db.execute("SELECT * FROM runs WHERE mode=? AND agents=?", (mode, n_agents)).fetchall()
            if not rs:
                continue
            ti, to = sum(r["tokens_in"] for r in rs), sum(r["tokens_out"] for r in rs)
            out[mode] = {"runs": len(rs), "tokens": ti + to, "tokens_in": ti, "tokens_out": to, "per_task": round((ti + to) / len(rs)),
                         "latency_s": round(sum(r["llm_s"] + r["wall_s"] for r in rs) / len(rs), 2),
                         "cost": round(ti / 1e6 * PRICE_IN + to / 1e6 * PRICE_OUT, 4),
                         "quality": round(sum(r["quality"] for r in rs) / len(rs), 3),
                         "reused": sum(1 for r in rs if json.loads(r["data"])["reused_findings"])}
        return out

    def metrics(self) -> list[dict]:
        s = self.summary()
        col = {"baseline": "Baseline", "meko": "Meko"}
        row = lambda l, k, b=None, u=None: {"label": l, "values": {col[m]: v[k] for m, v in s.items()}, **({"better": b} if b else {}), **({"unit": u} if u else {})}  # noqa: E731
        red = (f"Token reduction: {1 - s['meko']['tokens'] / s['baseline']['tokens']:.0%} at quality {s['meko']['quality']:.0%} vs "
               f"{s['baseline']['quality']:.0%}. ") if len(s) == 2 else ""
        return [row("Runs", "runs"), row("Total tokens", "tokens", "lower"), row("Tokens / task", "per_task", "lower"),
                row("Latency / task (s)", "latency_s", "lower"), row("Cost (all runs)", "cost", "lower", "$"), row("Quality", "quality", "higher", "%"),
                {"note": red + ("Tokens = Claude usage. " if self.llm.enabled else f"Tokens = {tokens.METHOD} on the exact prompts. ")
                 + f"Latency = measured wall time + modeled LLM time ({LLM_IN_TPS:.0f} in / {LLM_OUT_TPS:.0f} out tok/s) when no key. "
                 f"Cost at ${PRICE_IN}/M in, ${PRICE_OUT}/M out. Quality = share of gold facts in the final brief."}]

    def items(self) -> list[dict]:
        out = []
        for r in self.db.execute("SELECT * FROM runs WHERE agents=? ORDER BY task, mode", (self.n_agents,)):
            d = json.loads(r["data"])
            out.append({"id": f"{r['mode']}|{r['task']}", "title": f"{r['task']} · {r['mode']}", "subtitle": f"{r['tokens_in'] + r['tokens_out']:,} tokens",
                        "group": r["task"], "badge": f"q {r['quality']:.0%}", "tone": "good" if r["mode"] == "meko" else "neutral",
                        "tag": "REUSE" if d["reused_findings"] else ""})
        if self.db.execute("SELECT 1 FROM sweep").fetchone():
            out.insert(0, {"id": "sweep", "title": "Scaling sweep", "badge": "table", "tone": "info"})
        return out

    def item(self, item_id: str) -> dict:
        if item_id == "sweep":
            rows = json.loads(self.db.execute("SELECT data FROM sweep").fetchone()["data"])
            return {"title": "Reduction factor at different scales", "sections": [{"title": "Tokens, baseline vs Meko", "kind": "table", "data": {
                "columns": ["agents", "tasks", "baseline tokens", "Meko tokens", "reduction"],
                "rows": [[r["agents"], r["tasks"], f"{r['baseline']:,}", f"{r['meko']:,}", f"{r['reduction']:.0%}"] for r in rows]}}]}
        mode, task = item_id.split("|")
        r = self.db.execute("SELECT * FROM runs WHERE mode=? AND task=? AND agents=?", (mode, task, self.n_agents)).fetchone()
        if not r:
            return {}
        d = json.loads(r["data"])
        t = next(x for x in self.tasks if x["id"] == task)
        return {"title": f"{task} · {mode}", "subtitle": t["text"], "badge": f"quality {r['quality']:.0%}", "tone": "good",
                "summary": f"{r['tokens_in']:,} prompt + {r['tokens_out']:,} output tokens" + (" · reused shared findings" if d["reused_findings"] else ""),
                "case_id": r["case_id"],
                "sections": [{"title": "Tokens per agent turn", "kind": "table", "data": {"columns": ["agent", "prompt", "output"],
                                                                                          "rows": [[c["agent"], c["in"], c["out"]] for c in d["calls"]]}},
                             {"title": "Final brief", "kind": "code", "data": d["brief"]},
                             {"title": "Gold facts", "kind": "list", "data": d["gold"]}]}

    def replay(self, item_id: str) -> dict:
        if "|" not in item_id or not item_id.startswith("meko"):
            return {"error": "replay is for Meko runs"}
        mode, task = item_id.split("|")
        r = self.db.execute("SELECT * FROM runs WHERE mode=? AND task=? AND agents=?", (mode, task, self.n_agents)).fetchone()
        steps = self.tracer.from_meko(r["case_id"])
        traced = sum(int(s.get("tokens_in") or 0) + int(s.get("tokens_out") or 0) for s in steps)
        return {"source": "meko", "original": f"{r['tokens_in'] + r['tokens_out']} tokens", "replayed": f"{traced} tokens in trace",
                "reproduced": traced == r["tokens_in"] + r["tokens_out"], "note": "per-turn token counts recorded in the Meko trace (track_token_usage) add up to the reported total"}

    def memory_panels(self) -> list[dict]:
        f = [m for m in self.meko.memory_get_all(DP) if trusted(m, {"finding"}, FIND_AUTHORS, {"finding": "FINDING ["})]
        return [{"title": f"Shared findings ({len(f)})", "datapack": DP, "cards": [{"kind": "finding", "text": m["memory"], "tone": "good"} for m in f[:20]],
                 "empty": "Run the Meko tasks."}]


def build(settings=None, n_agents: int = 4) -> LeanCrew:
    return LeanCrew(Ctx.build("leancrew", settings), n_agents)

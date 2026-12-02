"""Synthetic incident corpus for 'Northwind Cloud' + 12 research tasks with gold facts.

40 documents: 30 incident reports and 10 service runbooks (~300-450 words each,
with realistic filler). Each task's gold facts are short strings that a correct
brief must contain; quality = share of gold facts present in the final brief.
"""
from __future__ import annotations

import random

SERVICES = {
    "payments": ("payments-core", "Rita Alvarez", "99.95%"), "auth": ("identity-platform", "Ken Mori", "99.99%"),
    "search": ("discovery", "Ada Okoye", "99.9%"), "notifications": ("messaging", "Liam Park", "99.9%"),
    "billing-export": ("finance-eng", "Zoe Brandt", "99.5%"),
}
CAUSES = [
    ("expired TLS certificate", "automate certificate renewal with 30-day alerts"),
    ("database connection pool exhaustion", "raise pool limits and add saturation alerts"),
    ("bad config push", "add staged rollout for config changes"),
    ("upstream DNS outage", "add a secondary DNS resolver"),
    ("memory leak in a new release", "add canary analysis on memory growth"),
    ("cache stampede after a deploy", "add request coalescing and jittered TTLs"),
]
FILLER = [
    "The on-call engineer acknowledged the page within five minutes and opened an incident channel.",
    "Status page updates were posted every thirty minutes until resolution.",
    "Dashboards showed elevated error rates in two regions before the alert fired.",
    "A customer-facing banner was considered but not used because impact was limited.",
    "The team reviewed recent deploys, feature flags and dependency health in parallel.",
    "Support received a moderate increase in tickets during the window.",
    "Logs were sampled at one percent, which slowed initial diagnosis.",
    "No data loss occurred and no customer data was exposed.",
    "The incident commander handed over once during the response.",
    "A follow-up review was scheduled with the owning team and SRE.",
]


def build(seed: int = 8) -> tuple[dict[str, str], list[dict]]:
    r = random.Random(seed)
    docs: dict[str, str] = {}
    incidents = []
    n = 3100
    for svc in SERVICES:
        for q in ("Q2", "Q3"):
            for _ in range(3):
                n += 1
                cause, fix = r.choice(CAUSES)
                mins = r.randint(12, 180)
                month = {"Q2": r.choice(["April", "May", "June"]), "Q3": r.choice(["July", "August", "September"])}[q]
                inc = dict(id=f"INC-{n}", service=svc, quarter=q, month=month, cause=cause, fix=fix, minutes=mins,
                           owner=SERVICES[svc][0])
                incidents.append(inc)
                body = [f"# Incident report {inc['id']}: {svc} degradation ({month} 2026, {q})", "",
                        f"Service: {svc}. Owning team: {inc['owner']}. Severity: SEV-{r.choice([1, 2, 2, 3])}.",
                        f"Duration: {mins} minutes of customer impact.", ""]
                body += r.sample(FILLER, 4)
                body += ["", f"Root cause: {cause}.", "", "Timeline:"]
                body += [f"- T+{k * r.randint(3, 9)}m: {r.choice(FILLER)}" for k in range(1, 6)]
                body += ["", f"Follow-up action: {fix} (owner: {inc['owner']})."]
                body += r.sample(FILLER, 3)
                docs[f"{inc['id']}.md"] = "\n".join(body)
    for svc, (team, lead, slo) in SERVICES.items():
        for part in ("on-call", "architecture"):
            body = [f"# Runbook: {svc} {part}", "", f"Owning team: {team}. Engineering lead: {lead}. Availability SLO: {slo} monthly.", ""]
            if part == "on-call":
                body += [f"On-call rotation: weekly, handoff Mondays 10:00 UTC. Escalation path: primary on-call, then secondary, then {lead}.",
                         "Pages route through the incident tool; acknowledge within 5 minutes."]
            else:
                body += [f"The {svc} service runs in three regions behind a global load balancer.",
                         f"Dependencies include the shared Postgres cluster and the internal DNS resolvers."]
            body += r.sample(FILLER, 6) + ["", "Review this runbook every quarter."] + r.sample(FILLER, 4)
            docs[f"runbook-{svc}-{part}.md"] = "\n".join(body)

    def inc_facts(f):
        return [i for i in incidents if f(i)]
    tasks = []

    def task(tid, text, rows, extra=None, terms=None):
        gold = []
        for i in rows:
            gold += [i["id"], i["cause"], f"{i['minutes']} minutes"]
        gold += extra or []
        tasks.append({"id": tid, "text": text, "gold": sorted(set(gold)), "terms": terms or []})
    task("T01", "What caused the payments incidents in Q3 2026 and how long did each last?",
         inc_facts(lambda i: i["service"] == "payments" and i["quarter"] == "Q3"), terms=["payments", "Q3"])
    task("T02", "Summarize the auth incidents in Q3 2026: causes and durations.",
         inc_facts(lambda i: i["service"] == "auth" and i["quarter"] == "Q3"), terms=["auth", "Q3"])
    task("T03", "Which team owns payments, who is the engineering lead, and what is the availability SLO?", [],
         ["payments-core", "Rita Alvarez", "99.95%"], terms=["payments", "runbook"])
    task("T04", "What were the search incidents in Q2 2026, their root causes and durations?",
         inc_facts(lambda i: i["service"] == "search" and i["quarter"] == "Q2"), terms=["search", "Q2"])
    task("T05", "What is the on-call rotation and escalation path for notifications?", [],
         ["weekly", "Liam Park"], terms=["notifications", "on-call"])
    task("T06", "List the billing-export incidents in Q3 2026 with root causes and durations.",
         inc_facts(lambda i: i["service"] == "billing-export" and i["quarter"] == "Q3"), terms=["billing-export", "Q3"])
    task("T07", "For the payments Q3 2026 incidents, what follow-up actions were agreed?",
         [], [i["fix"] for i in inc_facts(lambda i: i["service"] == "payments" and i["quarter"] == "Q3")], terms=["payments", "Q3"])
    task("T08", "What caused the notifications incidents in Q2 2026 and how long were they?",
         inc_facts(lambda i: i["service"] == "notifications" and i["quarter"] == "Q2"), terms=["notifications", "Q2"])
    task("T09", "Who owns search and what is its availability SLO?", [], ["discovery", "Ada Okoye", "99.9%"], terms=["search", "runbook"])
    task("T10", "Summarize the auth incidents in Q2 2026: causes and durations.",
         inc_facts(lambda i: i["service"] == "auth" and i["quarter"] == "Q2"), terms=["auth", "Q2"])
    task("T11", "Recap the auth Q3 2026 incidents again for the quarterly review, with durations.",
         inc_facts(lambda i: i["service"] == "auth" and i["quarter"] == "Q3"), terms=["auth", "Q3"])
    task("T12", "What follow-up actions came out of the billing-export Q3 2026 incidents?",
         [], [i["fix"] for i in inc_facts(lambda i: i["service"] == "billing-export" and i["quarter"] == "Q3")], terms=["billing-export", "Q3"])
    return docs, tasks

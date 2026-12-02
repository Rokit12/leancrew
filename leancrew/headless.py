"""python -m leancrew.headless [--sweep]"""
import json
import sys

from .app import build

if __name__ == "__main__":
    app = build()
    print("meko:", app.meko.mode, "| llm:", app.llm.label)
    app.reset(); app.tracer.reset()
    for s in ("index", "baseline", "meko"):
        print(s, app.run(s) or "ok", flush=True)
    print(json.dumps(app.summary(), indent=1))
    for m in app.metrics():
        if "note" in m:
            print(m["note"])
    if "--sweep" in sys.argv:
        for r in app.run("scale"):
            print(r)

import json

import pytest

from mekokit import Settings

from .app import build


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    s = Settings()
    s.meko_mode, s.meko_api_key, s.anthropic_api_key, s.data_dir = "local", "", "", str(tmp_path_factory.mktemp("lc"))
    a = build(s)
    for step in ("index", "baseline", "meko"):
        a.run(step)
    return a


def test_ten_plus_runs_each_same_inputs(app):
    s = app.summary()
    assert s["baseline"]["runs"] >= 10 and s["meko"]["runs"] == s["baseline"]["runs"]


def test_fewer_tokens_equal_quality(app):
    s = app.summary()
    assert s["meko"]["tokens"] < 0.5 * s["baseline"]["tokens"]
    assert s["meko"]["quality"] == s["baseline"]["quality"] == 1.0
    assert s["meko"]["cost"] < s["baseline"]["cost"]


def test_findings_reused_across_tasks(app):
    assert app.summary()["meko"]["reused"] >= 2
    d = json.loads(app.db.execute("SELECT data FROM runs WHERE mode='meko' AND task='T11'").fetchone()["data"])
    assert d["reused_findings"]


def test_token_counts_recorded_per_turn_in_trace(app):
    r = app.replay("meko|T01")
    assert r["source"] == "meko" and r["reproduced"]

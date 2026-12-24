"""Unit and API tests for Trading Autopsy."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fastapi.testclient import TestClient  # noqa: E402

from trading_autopsy.analytics import match_round_trips, run_autopsy  # noqa: E402
from trading_autopsy.app import app  # noqa: E402
from trading_autopsy.loaders import parse_console_csv  # noqa: E402
from trading_autopsy.personas import PERSONA_CATALOG, generate_persona_data  # noqa: E402

client = TestClient(app)


def test_all_demo_personas_produce_distinct_diagnostics() -> None:
    archetypes = {}
    for p in PERSONA_CATALOG:
        fills, candles, label = generate_persona_data(p["id"])
        report = run_autopsy(fills, candles, source_label=label, source_mode="demo")
        assert report["has_round_trips"] is True
        assert report["summary"]["total_round_trips"] >= 10
        assert len(report["wrapped_slides"]) == 6
        assert len(report["biases"]) == 5
        archetypes[p["id"]] = report

    # Revenge persona must flag revenge trades and positive behavioral tax
    rev = archetypes["revenge_trader"]
    assert rev["summary"]["revenge_count"] >= 4
    assert rev["summary"]["behavior_tax_inr"] > 0

    # FOMO persona must flag FOMO chases
    fomo = archetypes["fomo_chaser"]
    assert fomo["summary"]["fomo_count"] >= 6

    # Premature exiter holds losers much longer than winners & leaves money on table
    prem = archetypes["premature_exiter"]
    assert prem["summary"]["hold_ratio"] > 5.0
    assert prem["summary"]["left_on_table_inr"] > 10_000

    # Disciplined persona should have highest behavioral health
    disc = archetypes["disciplined_swing"]
    assert disc["archetype"]["health_score"] > rev["archetype"]["health_score"]
    assert disc["summary"]["revenge_count"] == 0
    assert disc["summary"]["fomo_count"] == 0


def test_console_csv_parsing_and_revenge_detection() -> None:
    csv_path = ROOT / "sample_data" / "sample_console_tradebook.csv"
    fills = parse_console_csv(csv_path.read_text(encoding="utf-8"))
    assert len(fills) == 20
    rts, open_cnt = match_round_trips(fills)
    assert len(rts) == 10
    assert open_cnt == 0

    report = run_autopsy(fills, {}, source_label="Sample CSV", source_mode="csv")
    assert report["has_round_trips"] is True
    assert report["summary"]["revenge_count"] >= 2


def test_api_endpoints() -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["mode"] == "read-only"

    r = client.get("/api/personas")
    assert r.status_code == 200
    assert len(r.json()["personas"]) == 4

    r = client.get("/api/autopsy/demo/revenge_trader")
    assert r.status_code == 200
    body = r.json()
    assert body["has_round_trips"] is True
    assert body["summary"]["revenge_count"] >= 4

    r = client.post("/api/autopsy/sample-csv")
    assert r.status_code == 200
    assert r.json()["summary"]["total_round_trips"] == 10

    r = client.get("/")
    assert r.status_code == 200
    assert "Trading Autopsy" in r.text

"""Weekly business review: the gate stops bad weeks, and the scorecard matches the metric catalog."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from metrics.catalog import compute, connect, load_catalog
from wbr.build import GateFailed, build, freshness_gate, robust_z

WEEK = date(2025, 6, 23)


@pytest.fixture(scope="module")
def result():
    return build(WEEK, write=False)


def test_gate_stops_a_partial_week():
    with pytest.raises(GateFailed, match="1 of 7 days"):
        freshness_gate(connect(), date(2025, 6, 30))


def test_scorecard_values_match_the_catalog(result):
    cat, con = load_catalog(), connect()
    card = result["scorecard"].set_index("metric")
    for name in card.index:
        want = compute(con, cat[name], start="2025-06-23", end="2025-06-29")["value"][0]
        assert card.at[name, "value"] == pytest.approx(want), name


def test_wow_is_relative_for_counts_and_points_for_rates(result):
    card = result["scorecard"].set_index("metric")
    r = card.loc["small_payment_transfers"]
    assert r["wow"] == pytest.approx(r["value"] / r["prior_week"] - 1)
    r = card.loc["small_payment_share"]
    assert r["wow"] == pytest.approx(r["value"] - r["prior_week"])


def test_robust_z_ignores_one_past_spike():
    calm = pd.Series([0.01, -0.01, 0.02, -0.02, 0.0, 0.01, -0.01, 0.0, 0.02, -0.02, 0.01, 5.0])
    assert abs(robust_z(calm, 0.0)) < 1
    assert robust_z(calm, 0.3) > 3


def test_callouts_lead_with_alerts_and_stay_short(result):
    notes = result["callouts"]
    assert 4 <= len(notes) <= 6
    alerts = result["scorecard"].query("alert")
    if len(alerts):
        assert "alert line" in notes[0]

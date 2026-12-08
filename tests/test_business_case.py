"""Payout business case: the cost arithmetic and the break-even logic agree with each other."""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from analysis.q5_payout_business_case import ROOT, corridor_table, cost_usd, load_rpw, period_key


def test_cost_interpolates_between_survey_amounts():
    assert cost_usd(5.0, 3.0, 200) == pytest.approx(10.0)
    assert cost_usd(5.0, 3.0, 500) == pytest.approx(15.0)
    assert cost_usd(5.0, 3.0, 350) == pytest.approx(12.5)


def test_period_key_orders_quarters():
    assert sorted(["2025_1Q", "2024_4Q", "2024_3Q"], key=period_key) == ["2024_3Q", "2024_4Q", "2025_1Q"]


@pytest.mark.parametrize("off_ramp", [0.5, 1.0, 2.0, 3.0])
def test_breakeven_matches_saving_sign(off_ramp):
    profile = yaml.safe_load((ROOT / "config" / "company_profile.yml").read_text())
    profile["stablecoin"]["off_ramp_pct"] = off_ramp
    d = load_rpw()
    latest = d[d.pk.isin(sorted(d.pk.unique())[-4:])]
    t = corridor_table(latest, network_usd=0.40, profile=profile)
    wins = t.annual_saving_vs_low_cost > 0
    pd.testing.assert_series_equal(wins, t.breakeven_off_ramp_vs_low_cost > off_ramp, check_names=False)


def test_corridor_shares_sum_to_one():
    profile = yaml.safe_load((ROOT / "config" / "company_profile.yml").read_text())
    assert sum(profile["corridors"].values()) == pytest.approx(1.0)

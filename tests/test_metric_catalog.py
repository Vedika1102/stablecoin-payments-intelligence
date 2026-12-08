"""The metric catalog is code: every definition is validated, runs, and passes its own quality tests."""

from __future__ import annotations

import pytest

from metrics.catalog import CatalogError, compute, connect, load_catalog, metric_sql, run_tests, validate

CATALOG = load_catalog()


@pytest.fixture(scope="module")
def con():
    return connect()


def test_catalog_loads_and_names_are_unique():
    assert len(CATALOG) >= 8
    assert len({m.display_name for m in CATALOG.values()}) == len(CATALOG)


def test_validator_catches_bad_specs():
    bad = {"name": "x", "display_name": "X", "summary": "s", "business_definition": "b", "type": "ratio",
           "unit": "percent", "direction": "up", "owner": "o", "source": "raw.table", "time_column": "d",
           "grain": "day", "dimensions": ["a"], "does_not_answer": "n", "tests": [{"type": "sum_of_parts"}],
           "not_allowed": [{"dimension": "a", "reason": "r"}]}
    errs = "\n".join(validate(bad))
    for expected in ["direction", "numerator", "marts", "both allowed", "additive"]:
        assert expected in errs


def test_disallowed_breakdown_is_refused_with_the_reason():
    with pytest.raises(CatalogError, match="ratio would be 0 or 1"):
        metric_sql(CATALOG["small_payment_share"], by=["flow_category"])


@pytest.mark.parametrize("name", sorted(CATALOG))
def test_metric_quality_tests_pass(con, name):
    failing = [r for r in run_tests(con, CATALOG[name]) if not r["passed"]]
    assert not failing, failing


def test_ratio_equals_numerator_over_denominator(con):
    """Reconciliation: the catalog ratio matches a hand-written query on the same mart."""
    got = compute(con, CATALOG["small_payment_share"], start="2024-03-01", end="2024-03-31")["value"][0]
    want = con.sql("""select sum(transfers) filter (where flow_category = 'p2p_small_ticket')
                           / sum(transfers) filter (where flow_category <> 'dust_spam')
                      from marts.mart_payment_mix_daily
                      where activity_date between '2024-03-01' and '2024-03-31'""").fetchall()[0][0]
    assert got == pytest.approx(want, rel=1e-12)


def test_weekly_counts_add_up_to_the_window_total(con):
    m = CATALOG["small_payment_transfers"]
    weekly = compute(con, m, start="2024-01-01", end="2024-12-29", period="week")["value"].sum()
    total = compute(con, m, start="2024-01-01", end="2024-12-29")["value"][0]
    assert weekly == pytest.approx(total)

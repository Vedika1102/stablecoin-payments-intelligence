"""Load, validate and compute metrics from the YAML catalog.

A metric is defined once in metrics/catalog/<name>.yml. Every consumer (the weekly business review,
the Tableau extracts, ad hoc questions) asks this module for the number instead of writing its own SQL,
so two reports cannot compute the same metric two ways.

The SQL targets the `marts` schema. Locally the marts are DuckDB views over the CSV extracts in
tableau/extracts (same columns as the Redshift marts); in production the same SELECT runs on Redshift.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOG_DIR = ROOT / "metrics" / "catalog"
EXTRACTS = ROOT / "tableau" / "extracts"

MARTS = {
    "mart_payment_mix_daily": "payment_mix_daily.csv",
    "mart_fee_hourly_panel": "fee_hourly_panel.csv",
    "mart_wallet_activation_funnel": "activation_funnel.csv",
    "mart_wallet_cohort_retention": "cohort_retention.csv",
    "mart_segment_mix_monthly": "segment_mix_monthly.csv",
    "mart_dq_summary": "dq_summary.csv",
}

REQUIRED = ["name", "display_name", "summary", "business_definition", "type", "unit", "direction",
            "owner", "source", "time_column", "grain", "dimensions", "does_not_answer", "tests"]
TYPES = {"count", "ratio", "aggregate"}
UNITS = {"transfers", "wallets", "percent", "usd"}
DIRECTIONS = {"higher_is_better", "lower_is_better", "neutral"}
GRAINS = {"hour", "day", "week", "month"}
TEST_TYPES = {"not_null", "range", "sum_of_parts", "sql"}
PERIODS = {"day": "day", "week": "week", "month": "month"}


@dataclass
class Metric:
    name: str
    display_name: str
    summary: str
    business_definition: str
    type: str
    unit: str
    direction: str
    owner: str
    source: str
    time_column: str
    grain: str
    dimensions: list[str]
    does_not_answer: str
    tests: list[dict]
    expression: str | None = None
    numerator: str | None = None
    denominator: str | None = None
    filters: list[str] = field(default_factory=list)
    not_allowed: list[dict] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    example_questions: list[str] = field(default_factory=list)
    wbr: dict | None = None

    @property
    def is_additive(self) -> bool:
        return self.type == "count"

    def value_sql(self) -> str:
        if self.type == "ratio":
            return f"({self.numerator}) / nullif(({self.denominator}), 0)"
        return self.expression


class CatalogError(ValueError):
    pass


def validate(spec: dict, path: Path | None = None) -> list[str]:
    """Return a list of problems with one metric spec (empty list = valid)."""
    where = path.name if path else spec.get("name", "?")
    errs = [f"{where}: missing '{k}'" for k in REQUIRED if k not in spec]
    if errs:
        return errs
    if path and spec["name"] != path.stem:
        errs.append(f"{where}: name '{spec['name']}' must match the file name")
    for key, allowed in [("type", TYPES), ("unit", UNITS), ("direction", DIRECTIONS), ("grain", GRAINS)]:
        if spec[key] not in allowed:
            errs.append(f"{where}: {key} '{spec[key]}' not in {sorted(allowed)}")
    if spec["type"] == "ratio" and not (spec.get("numerator") and spec.get("denominator")):
        errs.append(f"{where}: a ratio needs numerator and denominator")
    if spec["type"] != "ratio" and not spec.get("expression"):
        errs.append(f"{where}: a {spec['type']} needs an expression")
    if not spec["source"].startswith("marts."):
        errs.append(f"{where}: source must be a reviewed mart (marts.*)")
    banned = {d["dimension"] for d in spec.get("not_allowed", [])}
    if banned & set(spec["dimensions"]):
        errs.append(f"{where}: {sorted(banned & set(spec['dimensions']))} is both allowed and not allowed")
    for t in spec["tests"]:
        if t.get("type") not in TEST_TYPES:
            errs.append(f"{where}: unknown test type {t.get('type')}")
        if t.get("type") == "sum_of_parts" and spec["type"] != "count":
            errs.append(f"{where}: sum_of_parts only applies to additive (count) metrics")
        if t.get("type") == "sum_of_parts" and t.get("dimension") not in spec["dimensions"]:
            errs.append(f"{where}: sum_of_parts dimension {t.get('dimension')} is not an allowed dimension")
    if "wbr" in spec and spec["wbr"] and spec["grain"] == "month":
        errs.append(f"{where}: monthly metrics cannot go on the weekly scorecard")
    return errs


def load_catalog(directory: Path = CATALOG_DIR) -> dict[str, Metric]:
    metrics, errs = {}, []
    for path in sorted(directory.glob("*.yml")):
        spec = yaml.safe_load(path.read_text())
        problems = validate(spec, path)
        if problems:
            errs += problems
            continue
        metrics[spec["name"]] = Metric(**spec)
    if errs:
        raise CatalogError("\n".join(errs))
    return metrics


def connect(extracts: Path = EXTRACTS, warehouse: Path | None = None) -> duckdb.DuckDBPyConnection:
    """DuckDB connection exposing the marts. Uses the dbt warehouse if it exists, else the CSV extracts."""
    warehouse = warehouse or ROOT / "warehouse" / "analytics.duckdb"
    con = duckdb.connect()
    if warehouse.exists():
        con.execute(f"attach '{warehouse}' as wh (read_only)")
        con.execute("create schema if not exists marts")
        for mart in MARTS:
            con.execute(f"create view marts.{mart} as select * from wh.marts.{mart}")
        return con
    con.execute("create schema if not exists marts")
    for mart, csv in MARTS.items():
        con.execute(f"create view marts.{mart} as select * from read_csv_auto('{extracts / csv}', header=true)")
    return con


def metric_sql(m: Metric, start: str | None = None, end: str | None = None, period: str | None = None,
               by: list[str] | None = None) -> str:
    """SQL for a metric over [start, end], optionally bucketed by period and broken down by dimensions."""
    by = by or []
    for d in by:
        if d not in m.dimensions:
            reason = next((x["reason"] for x in m.not_allowed if x["dimension"] == d), "not in the catalog entry")
            raise CatalogError(f"{m.name} cannot be broken down by {d}: {reason}")
    if period and period not in PERIODS:
        raise CatalogError(f"unknown period {period}")
    where = list(m.filters)
    if start:
        where.append(f"cast({m.time_column} as date) >= date '{start}'")
    if end:
        where.append(f"cast({m.time_column} as date) <= date '{end}'")
    keys = ([f"cast(date_trunc('{period}', cast({m.time_column} as date)) as date) as period_start"]
            if period else []) + by
    select = keys + [f"{m.value_sql()} as value"]
    sql = f"select {', '.join(select)} from {m.source}"
    if where:
        sql += " where " + " and ".join(f"({w})" for w in where)
    if keys:
        n = len(keys)
        sql += " group by " + ", ".join(str(i + 1) for i in range(n)) + " order by " + ", ".join(
            str(i + 1) for i in range(n))
    return sql


def compute(con, m: Metric, **kwargs):
    return con.sql(metric_sql(m, **kwargs)).df()


def run_tests(con, m: Metric) -> list[dict]:
    """Run a metric's quality tests at its natural daily or monthly grain. Returns one result per test."""
    period = "month" if m.grain == "month" else "day"
    results = []
    daily = compute(con, m, period=period)
    for t in m.tests:
        name = t.get("name", t["type"] + (f"_{t['dimension']}" if "dimension" in t else ""))
        if t["type"] == "not_null":
            bad = int(daily["value"].isna().sum())
        elif t["type"] == "range":
            bad = int(((daily["value"] < t["min"]) | (daily["value"] > t["max"])).sum())
        elif t["type"] == "sum_of_parts":
            parts = compute(con, m, period=period, by=[t["dimension"]]).groupby("period_start")["value"].sum()
            merged = daily.set_index("period_start")["value"].to_frame("total").join(parts.rename("parts"))
            bad = int(((merged["total"] - merged["parts"]).abs() > 1e-6 * merged["total"].abs()).sum())
        else:
            bad = len(con.sql(t["sql"]).df())
        results.append({"metric": m.name, "test": name, "failing_rows": bad, "passed": bad == 0})
    return results

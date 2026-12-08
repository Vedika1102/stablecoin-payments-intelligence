"""Build the weekly business review (WBR) for stablecoin payouts.

    python -m wbr.build                 # latest complete week in the data
    python -m wbr.build --week 2024-03-11

Steps, in the order an on-call analyst would do them by hand:
1. Freshness gate. Stop (exit code 2) if the week is not fully loaded or any error-level data quality
   check failed for it. A late, correct WBR beats an on-time wrong one.
2. Scorecard. Every metric comes from the metric catalog, so it matches the dashboards exactly.
   Each gets the week's value, week over week (WoW), versus the trailing 4-week average (T4W) and
   year over year (YoY).
3. Anomaly flags. A WoW move is flagged when it is unusual for that metric: robust z-score of the
   log change against the previous 12 weeks (median and MAD, so one past spike does not hide the next).
4. Callouts. 4 to 6 plain-English sentences, biggest unusual moves first, each with the token that
   drove it, so leaders read what changed and why before the table.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

import numpy as np
import pandas as pd

from metrics.catalog import ROOT, compute, connect, load_catalog

OUT = ROOT / "reports" / "wbr"
EXTRACT = ROOT / "tableau" / "extracts" / "wbr_weekly.csv"
HISTORY_WEEKS = 12
Z_FLAG = 3.0


class GateFailed(RuntimeError):
    pass


# ---------------------------------------------------------------------------- freshness gate
def freshness_gate(con, week_start: date) -> list[str]:
    """Return the checks run; raise GateFailed with the reasons if any fail."""
    week_end = week_start + timedelta(days=6)
    problems, checks = [], []
    days = con.sql(f"""select count(distinct activity_date) from marts.mart_payment_mix_daily
                       where activity_date between '{week_start}' and '{week_end}'""").fetchall()[0][0]
    checks.append(f"payment mix has {days} of 7 days")
    if days < 7:
        problems.append(f"payment mix has only {days} of 7 days for the week")
    hours = con.sql(f"""select count(*) from marts.mart_fee_hourly_panel
                        where activity_date between '{week_start}' and '{week_end}'""").fetchall()[0][0]
    checks.append(f"fee panel has {hours} of 168 hours")
    if hours < 168:
        problems.append(f"fee panel has only {hours} of 168 hours for the week")
    months = sorted({week_start.strftime("%Y-%m"), week_end.strftime("%Y-%m")})
    labels = ", ".join(f"'{m}'" for m in months)
    failed = con.sql(f"""select dataset || '.' || check_name from marts.mart_dq_summary
                         where severity = 'error' and not passed and partition_label in ({labels})""").fetchall()
    checks.append(f"0 failed error-level DQ checks for {', '.join(months)}" if not failed
                  else f"{len(failed)} failed DQ checks")
    if failed:
        problems.append("failed DQ checks: " + ", ".join(r[0] for r in failed))
    if problems:
        raise GateFailed("; ".join(problems))
    return checks


def latest_complete_week(con) -> date:
    last = con.sql("select max(cast(activity_date as date)) from marts.mart_payment_mix_daily").fetchall()[0][0]
    # weeks run Monday to Sunday; step back to the last Sunday on or before the last loaded day
    last_sunday = last - timedelta(days=(last.weekday() + 1) % 7)
    return last_sunday - timedelta(days=6)


# ---------------------------------------------------------------------------- scorecard
def weekly_series(con, metrics, first_week: date, last_week: date) -> pd.DataFrame:
    end = last_week + timedelta(days=6)
    frames = []
    for m in metrics:
        df = compute(con, m, start=str(first_week), end=str(end), period="week")
        df["metric"] = m.name
        frames.append(df)
    out = pd.concat(frames)
    out["period_start"] = pd.to_datetime(out["period_start"]).dt.date
    return out.pivot(index="period_start", columns="metric", values="value").sort_index()


def robust_z(history: pd.Series, value: float) -> float:
    h = history.dropna()
    if len(h) < 6:
        return float("nan")
    med = h.median()
    mad = (h - med).abs().median() * 1.4826
    return float((value - med) / mad) if mad > 0 else float("nan")


def scorecard(series: pd.DataFrame, metrics: dict, week: date) -> pd.DataFrame:
    rows = []
    idx = list(series.index)
    i = idx.index(week)
    for name in series.columns:
        m = metrics[name]
        s = series[name]
        cur, prev = s.iloc[i], s.iloc[i - 1]
        t4w = s.iloc[i - 4:i].mean()
        yoy_week = week - timedelta(weeks=52)
        yoy = s.get(yoy_week, np.nan)
        log_chg = np.log(s / s.shift(1))
        z = robust_z(log_chg.iloc[i - HISTORY_WEEKS:i], log_chg.iloc[i])
        delta = (lambda a, b: a - b) if m.unit == "percent" else (lambda a, b: a / b - 1)
        rows.append({
            "metric": name, "display_name": m.display_name, "unit": m.unit, "direction": m.direction,
            "order": m.wbr["order"], "week_start": week, "value": cur, "prior_week": prev,
            "wow": delta(cur, prev), "vs_t4w": delta(cur, t4w),
            "yoy": delta(cur, yoy) if pd.notna(yoy) else np.nan, "z": z,
            "flag": bool(abs(z) >= Z_FLAG) if pd.notna(z) else False,
            "alert": bool(m.wbr.get("alert_above") is not None and cur > m.wbr["alert_above"]),
        })
    return pd.DataFrame(rows).sort_values("order").reset_index(drop=True)


# ---------------------------------------------------------------------------- callouts
def token_driver(con, m, week: date) -> str | None:
    """For an additive metric, name the token that contributed most of the WoW change."""
    if not m.is_additive or "token_symbol" not in m.dimensions:
        return None
    prev = week - timedelta(days=7)
    df = compute(con, m, start=str(prev), end=str(week + timedelta(days=6)), period="week", by=["token_symbol"])
    df["period_start"] = pd.to_datetime(df["period_start"]).dt.date
    p = df.pivot(index="token_symbol", columns="period_start", values="value").fillna(0)
    chg = p[week] - p[prev]
    total = chg.sum()
    if total == 0:
        return None
    top = chg.abs().idxmax()
    return f"{top} accounts for {chg[top] / total:.0%} of the change ({chg[top]:+,.0f})"


def fmt_value(unit: str, v: float) -> str:
    if pd.isna(v):
        return "n/a"
    if unit == "percent":
        return f"{v:.1%}"
    if unit == "usd":
        return f"${v:,.2f}"
    return f"{v:,.0f}"


def fmt_delta(unit: str, v: float) -> str:
    if pd.isna(v):
        return "n/a"
    return f"{v * 100:+.1f} pp" if unit == "percent" else f"{v:+.1%}"


def fmt_size(unit: str, v: float) -> str:
    """Unsigned size of a change, for sentences that already say rose or fell."""
    return f"{abs(v) * 100:.1f} pp" if unit == "percent" else f"{abs(v):.1%}"


def callouts(con, card: pd.DataFrame, metrics: dict, week: date) -> list[str]:
    out = []
    for r in card.itertuples():
        if r.alert:
            out.append(f"**{r.display_name} is {fmt_value(r.unit, r.value)}, above the "
                       f"{metrics[r.metric].wbr['alert_above']:.0%} alert line.** Payment counts may be inflated; "
                       f"check the spam filter before reading the rest.")
    ranked = card.assign(abs_z=card["z"].abs()).sort_values("abs_z", ascending=False)
    for r in ranked.itertuples():
        if len(out) >= 6:
            break
        if not r.flag and len(out) >= 4:
            break
        word = "rose" if r.wow > 0 else "fell"
        good = {"higher_is_better": r.wow > 0, "lower_is_better": r.wow < 0}.get(r.direction)
        tone = "" if good is None else (" (good)" if good else " (watch)")
        unusual = f", an unusual move (z = {r.z:+.1f})" if r.flag else ""
        text = (f"**{r.display_name} {word} {fmt_size(r.unit, r.wow)} "
                f"WoW to {fmt_value(r.unit, r.value)}{tone}{unusual}.** "
                f"Against the trailing 4-week average it is {fmt_delta(r.unit, r.vs_t4w)}")
        text += f", and {fmt_delta(r.unit, r.yoy)} YoY." if pd.notna(r.yoy) else "."
        driver = token_driver(con, metrics[r.metric], week)
        if driver:
            text += f" {driver}."
        out.append(text)
    return out


# ---------------------------------------------------------------------------- outputs
def render_markdown(week: date, checks: list[str], card: pd.DataFrame, notes: list[str]) -> str:
    end = week + timedelta(days=6)
    lines = [f"# Stablecoin payouts WBR, week of {week:%b %d, %Y}", "",
             f"Week {week:%Y-%m-%d} to {end:%Y-%m-%d} (Monday to Sunday, UTC). "
             "All metrics from the metric catalog (`docs/metric_catalog.md`).", "",
             "## Callouts", ""]
    lines += [f"{i}. {c}" for i, c in enumerate(notes, 1)]
    lines += ["", "## Scorecard", "",
              "| Metric | This week | Prior week | WoW | vs T4W | YoY | Flag |", "|---|---|---|---|---|---|---|"]
    for r in card.itertuples():
        flag = "unusual" if r.flag else ("alert" if r.alert else "")
        lines.append(f"| {r.display_name} | {fmt_value(r.unit, r.value)} | {fmt_value(r.unit, r.prior_week)} | "
                     f"{fmt_delta(r.unit, r.wow)} | {fmt_delta(r.unit, r.vs_t4w)} | {fmt_delta(r.unit, r.yoy)} | {flag} |")
    lines += ["", "Rates show changes in percentage points (pp); counts and dollars show percent change. "
              f"Flag = robust z-score of the week-over-week change of at least {Z_FLAG:.0f} against the previous "
              f"{HISTORY_WEEKS} weeks.", "", "![trend](wbr_trend.png)", "",
              "## Freshness gate", ""]
    lines += [f"* passed: {c}" for c in checks]
    return "\n".join(lines) + "\n"


def trend_chart(series: pd.DataFrame, metrics: dict, card: pd.DataFrame, path) -> None:
    from analysis.common import INK_2, SERIES, plt
    names = list(card["metric"])
    fig, axes = plt.subplots(2, 4, figsize=(13, 5.2))
    tail = series.tail(13)
    for ax, name in zip(axes.flat, names):
        m = metrics[name]
        y = tail[name] * {"percent": 100, "usd": 1}.get(m.unit, 1e-6)
        ax.plot(range(len(y)), y.values, color=SERIES[0])
        ax.plot(len(y) - 1, y.values[-1], "o", color=SERIES[1] if card.set_index("metric").at[name, "flag"]
                else SERIES[0])
        ax.set_title(m.display_name, fontsize=9)
        ax.set_xticks([0, len(y) - 1], [f"{tail.index[0]:%b %d}", f"{tail.index[-1]:%b %d}"], fontsize=8)
        ax.tick_params(axis="y", labelsize=8)
        ax.set_ylabel({"percent": "%", "usd": "$"}.get(m.unit, "millions"), fontsize=8, color=INK_2)
    for ax in list(axes.flat)[len(names):]:
        ax.axis("off")
    fig.suptitle("Last 13 weeks (orange dot = unusual move this week)", x=0.01, ha="left", fontsize=10)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def build(week: date | None = None, write: bool = True) -> dict:
    metrics = load_catalog()
    wbr_metrics = {k: m for k, m in metrics.items() if m.wbr}
    con = connect()
    week = week or latest_complete_week(con)
    if week.weekday() != 0:
        raise ValueError(f"{week} is not a Monday")
    checks = freshness_gate(con, week)
    first = con.sql("select min(cast(activity_date as date)) from marts.mart_payment_mix_daily").fetchall()[0][0]
    first_monday = first + timedelta(days=(7 - first.weekday()) % 7)
    series = weekly_series(con, wbr_metrics.values(), first_monday, latest_complete_week(con))
    if week not in series.index or list(series.index).index(week) < HISTORY_WEEKS + 1:
        raise ValueError(f"need {HISTORY_WEEKS + 1} weeks of history before {week}")
    card = scorecard(series, wbr_metrics, week)
    notes = callouts(con, card, wbr_metrics, week)
    result = {"week": week, "checks": checks, "scorecard": card, "callouts": notes, "series": series}
    if write:
        OUT.mkdir(parents=True, exist_ok=True)
        md = render_markdown(week, checks, card, notes)
        trend_chart(series.loc[:week], wbr_metrics, card, OUT / "wbr_trend.png")
        (OUT / f"wbr_{week}.md").write_text(md)
        (OUT / "latest.md").write_text(md)
        export_history(series, wbr_metrics)
        print(f"wrote reports/wbr/wbr_{week}.md")
    return result


def export_history(series: pd.DataFrame, metrics: dict) -> None:
    """Every week's scorecard for the Tableau WBR dashboard."""
    frames = []
    idx = list(series.index)
    for week in idx[HISTORY_WEEKS + 1:]:
        frames.append(scorecard(series, metrics, week))
    out = pd.concat(frames)
    # display columns so the Tableau scorecard shows the same formatting as the markdown WBR
    out["metric_label"] = out["order"].astype(str) + " " + out["display_name"]
    out["this_week"] = [fmt_value(u, v) for u, v in zip(out.unit, out.value)]
    for col in ["wow", "vs_t4w", "yoy"]:
        out[f"{col}_fmt"] = [fmt_delta(u, v) for u, v in zip(out.unit, out[col])]
    out["flag_label"] = np.where(out.alert, "alert", np.where(out.flag, "unusual", ""))
    out.drop(columns=["order"]).to_csv(EXTRACT, index=False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--week", type=date.fromisoformat, help="Monday of the week to report")
    args = ap.parse_args(argv)
    try:
        r = build(args.week)
    except GateFailed as e:
        print(f"FRESHNESS GATE FAILED, WBR not built: {e}", file=sys.stderr)
        return 2
    for c in r["callouts"]:
        print("-", c)
    return 0


if __name__ == "__main__":
    sys.exit(main())

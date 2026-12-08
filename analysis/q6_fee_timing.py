"""
Q6. Can the client cut network fees by choosing *when* to send each day's small payouts?

Setup. Payouts approved by 00:00 UTC must land the same UTC day (24-hour SLA), so the client can send
the day's batch in any one of 24 hours. Policies compared, day by day, on 2 years of real hourly fees:

  * fixed run      send at 15:00 UTC, the client's current wire run time
  * as approved    send through the day, weighted like real small-payment traffic by hour
  * timed          send in the hour with the lowest *forecast* fee, using only data known at 00:00 UTC
  * oracle         send in the actual cheapest hour (unreachable upper bound)

Forecast (deliberately simple, so ops can explain it): tomorrow's log fee at hour h = yesterday's mean
log fee + the median hour-of-day shape over the last 28 days. Compared with a naive same-hour-yesterday
forecast. Walk-forward: every forecast uses only past data, so there is no look-ahead.

Statistics. Paired t-test and Wilcoxon signed-rank on daily cost per payout (timed minus fixed), with a
bootstrap CI, overall and by protocol era. Dollars use config/client_profile.yml (planning assumptions).

Run: python -m analysis.q6_fee_timing
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import yaml
from scipy import stats

from analysis import stats_utils as su
from analysis.common import FIGURES, INK_2, SERIES, df_to_md, plt, write_report
from metrics.catalog import ROOT, connect

LOOKBACK = 28


def load_hourly(con) -> pd.DataFrame:
    h = con.sql("""select cast(activity_date as date) as day, hour_of_day as hour, protocol_era as era,
                          est_transfer_fee_usd as fee, p2p_small_transfers as small
                   from marts.mart_fee_hourly_panel order by 1, 2""").df()
    return h


def forecast_and_backtest(h: pd.DataFrame, run_hour: int) -> tuple[pd.DataFrame, dict]:
    fee = h.pivot(index="day", columns="hour", values="fee").sort_index()
    small = h.pivot(index="day", columns="hour", values="small").reindex(fee.index)
    era = h.drop_duplicates("day").set_index("day")["era"].reindex(fee.index)
    complete = fee.notna().all(axis=1)
    logf = np.log(fee)
    day_mean = logf.mean(axis=1)
    shape = logf.sub(day_mean, axis=0)
    rows, err_model, err_naive = [], [], []
    days = list(fee.index)
    for i in range(LOOKBACK + 1, len(days)):
        d = days[i]
        hist = days[i - LOOKBACK:i]
        if not (complete[d] and complete[hist].all()):
            continue
        prof = shape.loc[hist].median()
        f_hat = day_mean.loc[days[i - 1]] + prof          # log-scale forecast for each hour of day d
        naive = logf.loc[days[i - 1]]
        actual = logf.loc[d]
        err_model.append(np.abs(np.exp(f_hat) / np.exp(actual) - 1).mean())
        err_naive.append(np.abs(np.exp(naive) / np.exp(actual) - 1).mean())
        h_star = int(f_hat.idxmin())
        w = small.loc[d] / small.loc[d].sum()
        rows.append({"day": d, "era": era[d], "fixed": fee.at[d, run_hour], "as_approved": float((fee.loc[d] * w).sum()),
                     "timed": fee.at[d, h_star], "oracle": fee.loc[d].min(), "timed_hour": h_star,
                     "cheapest_hour": int(fee.loc[d].idxmin())})
    bt = pd.DataFrame(rows)
    acc = {"mape_model": float(np.mean(err_model)), "mape_naive": float(np.mean(err_naive)), "days": len(bt)}
    return bt, acc


def summarize(bt: pd.DataFrame) -> pd.DataFrame:
    out = []
    for label, g in [("All days", bt)] + [(e, g) for e, g in bt.groupby("era", sort=False)]:
        diff = g.timed - g.fixed
        t = stats.ttest_rel(g.timed, g.fixed)
        wil = stats.wilcoxon(diff)
        boot = su.bootstrap_diff_ci(g.fixed.values, g.timed.values)
        captured = (g.fixed - g.timed).sum() / (g.fixed - g.oracle).sum()
        out.append({"period": label, "days": len(g), "fixed_run": g.fixed.mean(), "as_approved": g.as_approved.mean(),
                    "timed": g.timed.mean(), "oracle": g.oracle.mean(), "saving_per_payout": -diff.mean(),
                    "saving_pct": -diff.mean() / g.fixed.mean(), "median_day_saving": -diff.median(), "ci_low": -boot["ci_high"], "ci_high": -boot["ci_low"],
                    "paired_t": t.statistic, "p_t": t.pvalue, "p_wilcoxon": wil.pvalue, "share_of_oracle": captured,
                    "days_timed_cheaper": (diff < 0).mean()})
    return pd.DataFrame(out)


def chart(bt: pd.DataFrame, h: pd.DataFrame, path) -> None:
    recent = h[h.day >= bt.day.max() - pd.Timedelta(days=180)]
    prof = recent.groupby("hour").fee.agg(["median", lambda s: s.quantile(0.25), lambda s: s.quantile(0.75)])
    prof.columns = ["median", "q25", "q75"]
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    ax = axes[0]
    ax.fill_between(prof.index, prof.q25, prof.q75, color=SERIES[0], alpha=0.18, linewidth=0)
    ax.plot(prof.index, prof["median"], color=SERIES[0])
    ax.axvline(15, color=SERIES[1], linestyle="--", linewidth=1.5)
    ax.text(15.3, prof.q75.max(), "current run\n15:00 UTC", color=SERIES[1], fontsize=8, va="top")
    ax.set_title("Fee per transfer by hour, last 180 days")
    ax.set_xlabel("hour of day (UTC)")
    ax.set_ylabel("USD (median, IQR band)")
    ax = axes[1]
    cum = (bt.set_index("day")[["fixed", "timed", "oracle"]].pipe(lambda d: d.rsub(d.fixed, axis=0)).cumsum())
    ax.plot(cum.index, cum.timed, color=SERIES[0], label="timed (forecast)")
    ax.plot(cum.index, cum.oracle, color=INK_2, linestyle=":", label="oracle (perfect hindsight)")
    ax.set_title("Cumulative saving per payout vs the 15:00 run")
    ax.set_ylabel("USD saved per daily payout, cumulative")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> dict:
    profile = yaml.safe_load((ROOT / "config" / "client_profile.yml").read_text())
    con = connect()
    h = load_hourly(con)
    h["day"] = pd.to_datetime(h["day"])
    bt, acc = forecast_and_backtest(h, profile["current_payout_run_hour_utc"])
    summ = summarize(bt)
    chart(bt, h, FIGURES / "q6_fee_timing.png")
    small_per_year = profile["monthly_payouts"] * profile["small_payout_share"] * 12
    last180 = bt[bt.day >= bt.day.max() - pd.Timedelta(days=180)]
    s180 = summarize(last180).iloc[0]
    all_ = summ.iloc[0]
    hour_mode = bt.timed_hour.value_counts(normalize=True).head(3)
    by_era = summ.set_index("period").saving_per_payout.to_dict()
    dollars_all = all_.saving_per_payout * small_per_year
    dollars_recent = s180.saving_per_payout * small_per_year
    show = summ[["period", "days", "fixed_run", "as_approved", "timed", "oracle", "saving_per_payout", "saving_pct",
                 "median_day_saving", "ci_low", "ci_high", "p_t", "share_of_oracle", "days_timed_cheaper"]]
    text = f"""# Q6. When to send payouts: fee timing backtest

Walk-forward backtest over {acc['days']:,} days (Aug 2023 to Jun 2025) of real hourly Ethereum fees. Each day the
client sends its small payouts in one hour. Policies are compared on the fee per payout.

![timing](figures/q6_fee_timing.png)

## Result
{df_to_md(show)}

Fee columns are average USD per payout. `saving_per_payout` is fixed run minus timed, with a bootstrap 95% CI
(`ci_low`, `ci_high`); `p_t` is a paired t-test on the daily costs. `share_of_oracle` is how much of the
perfect-hindsight saving the forecast captured.

* **Timing alone cuts the fee per payout by {all_.saving_pct:.0%}** across the two years
  (${all_.saving_per_payout:.2f} per payout, 95% CI ${all_.ci_low:.2f} to ${all_.ci_high:.2f}, paired t-test
  p {su.fmt_p(all_.p_t)}, Wilcoxon p {su.fmt_p(all_.p_wilcoxon)}). The forecast captures {all_.share_of_oracle:.0%} of what perfect
  hindsight would save, and is cheaper than the 15:00 run on {all_.days_timed_cheaper:.0%} of days.
* **The dollars shrank as fees fell, the percentage did not.** The saving per payout went from
  ${by_era.get('pre_dencun', np.nan):.2f} before Dencun to ${by_era.get('post_pectra', np.nan):.2f} after Pectra, while the relative saving held
  at {summ.iloc[1:].saving_pct.min():.0%} or more in every era.
* **The cheap hours are predictable.** The forecast picks {', '.join(f'{int(k):02d}:00 UTC ({v:.0%} of days)' for k, v in hour_mode.items())}.
  Fees track US and European working hours, so the 15:00 UTC run lands near the daily peak.
* **Forecast accuracy:** mean absolute percentage error {acc['mape_model']:.0%} for the model against
  {acc['mape_naive']:.0%} for "same hour yesterday". It only needs to rank hours, not predict the level.

## What it is worth to the client
With the planning assumption of {profile['monthly_payouts']:,} payouts a month, {profile['small_payout_share']:.0%} of them
under $1K ({small_per_year:,.0f} a year), timing saves about **${dollars_all / 1000:,.0f}K a year at the two-year average fee
level** and **${dollars_recent / 1000:,.0f}K a year at the last 180 days' level** (${s180.saving_per_payout:.2f} per payout,
{s180.saving_pct:.0%}). The mean includes fee-spike days; on a typical (median) day the saving was
${s180.median_day_saving:.2f} per payout, so most of the money comes from dodging spikes. Plan on the recent
figure, since fees move with the market. These are network fees only.
The bigger lever is the rail itself (Q5): timing is a free rule that sits on top of that decision.

## Recommendation
Move the daily stablecoin payout run out of the 15:00 UTC peak, using the forecast hour, and keep a fixed
fallback of 08:00 UTC if the forecast job fails. Track "fee per payout vs the day's cheapest hour" on the
WBR so drift shows up within a week.

## Caveats
Fee = base fee x 65k gas x ETH/USD, no priority tip. Sending a whole batch in one hour can itself raise the
fee slightly; at {profile['monthly_payouts'] * profile['small_payout_share'] / 30:,.0f} payouts a day against about
{h.small.mean():,.0f} small transfers per hour network-wide, that effect is negligible. Results assume a same-day SLA.
"""
    write_report("q6_fee_timing.md", text)
    bt.to_csv(ROOT / "tableau" / "extracts" / "fee_timing_backtest.csv", index=False)
    return {"accuracy": acc, "summary": summ.to_dict("records"), "last_180_days": s180.to_dict(),
            "annual_saving_usd_two_year_avg": dollars_all, "annual_saving_usd_last_180d": dollars_recent}


if __name__ == "__main__":
    main()

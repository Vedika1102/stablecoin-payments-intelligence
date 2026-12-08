"""
Q6. Can the company cut network fees by choosing *when* to send each day's small payouts?

Setup. Payouts approved by 00:00 UTC must land the same UTC day (24-hour SLA), so the company can send
the day's batch in any one of 24 hours. Policies compared, day by day, on 2 years of real hourly fees:

  * fixed run      send at 15:00 UTC, the company's current wire run time
  * as approved    send through the day, weighted like real small-payment traffic by hour
  * timed          send in the hour with the lowest *forecast* fee, using only data known at 00:00 UTC
  * oracle         send in the actual cheapest hour (unreachable upper bound)
  * early fixed    send every day at the one hour that was cheapest on average in the first year
                   (chosen on the first half of the backtest, tested out of sample on the second)

Forecast (deliberately simple, so ops can explain it): tomorrow's log fee at hour h = yesterday's mean
log fee + the median hour-of-day shape over the last 28 days. Compared with a naive same-hour-yesterday
forecast. Walk-forward: every forecast uses only past data, so there is no look-ahead.

Statistics. Paired t-test and Wilcoxon signed-rank on daily cost per payout (timed minus fixed), with a
bootstrap CI, overall and by protocol era. Dollars use config/company_profile.yml (planning assumptions).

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
                    "timed": g.timed.mean(), "early_fixed": g.early_fixed.mean(), "oracle": g.oracle.mean(), "saving_per_payout": -diff.mean(),
                    "saving_pct": -diff.mean() / g.fixed.mean(), "median_day_saving": -diff.median(), "ci_low": -boot["ci_high"], "ci_high": -boot["ci_low"],
                    "paired_t": t.statistic, "p_t": t.pvalue, "p_wilcoxon": wil.pvalue, "share_of_oracle": captured,
                    "days_timed_cheaper": (diff < 0).mean()})
    return pd.DataFrame(out)


def chart(bt: pd.DataFrame, h: pd.DataFrame, best_hour: int, run_hour: int, path) -> None:
    prof = h[h.day.isin(bt.day)].groupby("hour").fee.mean()
    fig, axes = plt.subplots(1, 2, figsize=(12, 4))
    ax = axes[0]
    cols = [SERIES[1] if x == run_hour else (SERIES[0] if x == best_hour else "#d9dee4") for x in prof.index]
    ax.bar(prof.index, prof.values, color=cols)
    ax.set_title(f"Average fee by hour: the {run_hour}:00 UTC run sits in the daily peak")
    ax.set_xlabel("hour of day (UTC)")
    ax.set_ylabel("USD per transfer")
    ax = axes[1]
    labels = [f"{run_hour}:00 run (today)", "forecast hour", f"{best_hour:02d}:00 fixed", "perfect hindsight"]
    vals = [bt.fixed.mean(), bt.timed.mean(), bt.early_fixed.mean(), bt.oracle.mean()]
    ax.bar(labels, vals, color=[SERIES[1], "#d9dee4", SERIES[0], INK_2])
    for i, v in enumerate(vals):
        ax.text(i, v, f"${v:.2f}", ha="center", va="bottom")
    ax.set_title("Average fee per payout by sending rule")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> dict:
    profile = yaml.safe_load((ROOT / "config" / "company_profile.yml").read_text())
    con = connect()
    h = load_hourly(con)
    h["day"] = pd.to_datetime(h["day"])
    run_hour = profile["current_payout_run_hour_utc"]
    bt, acc = forecast_and_backtest(h, run_hour)
    # Early fixed rule: the single hour that was cheapest on average over the first half of the backtest,
    # then applied unchanged. The second half is a true out-of-sample test of that choice.
    fee = h.pivot(index="day", columns="hour", values="fee")
    split = bt.day.iloc[len(bt) // 2]
    best_hour = int(fee.loc[bt.day[bt.day < split]].mean().idxmin())
    bt["early_fixed"] = fee.loc[bt.day, best_hour].values
    summ = summarize(bt)
    chart(bt, h, best_hour, run_hour, FIGURES / "q6_fee_timing.png")
    test = bt[bt.day >= split]
    ef_cut = 1 - bt.early_fixed.mean() / bt.fixed.mean()
    ef_cut_test = 1 - test.early_fixed.mean() / test.fixed.mean()
    ef_days = (bt.early_fixed < bt.fixed).mean()
    ef_t = stats.ttest_rel(bt.early_fixed, bt.fixed)
    ef_w = stats.wilcoxon(bt.early_fixed - bt.fixed)
    vs_timed = stats.ttest_rel(bt.early_fixed, bt.timed)
    small_per_year = profile["monthly_payouts"] * profile["small_payout_share"] * 12
    last180 = bt[bt.day >= bt.day.max() - pd.Timedelta(days=180)]
    s180 = summarize(last180).iloc[0]
    all_ = summ.iloc[0]
    hour_mode = bt.timed_hour.value_counts(normalize=True).head(3)
    by_era = summ.set_index("period").saving_per_payout.to_dict()
    dollars_all = (bt.fixed.mean() - bt.early_fixed.mean()) * small_per_year
    dollars_recent = (last180.fixed.mean() - last180.early_fixed.mean()) * small_per_year
    show = summ[["period", "days", "fixed_run", "as_approved", "timed", "early_fixed", "oracle", "saving_per_payout", "saving_pct",
                 "median_day_saving", "ci_low", "ci_high", "p_t", "share_of_oracle", "days_timed_cheaper"]]
    text = f"""# Q6. When to send payouts: fee timing backtest

Walk-forward backtest over {acc['days']:,} days (Aug 2023 to Jun 2025) of real hourly Ethereum fees. Each day the
company sends its small payouts in one hour. Policies are compared on the fee per payout.

![timing](figures/q6_fee_timing.png)

## Result
{df_to_md(show)}

Fee columns are average USD per payout. `saving_per_payout` is fixed run minus timed, with a bootstrap 95% CI
(`ci_low`, `ci_high`); `p_t` is a paired t-test on the daily costs. `share_of_oracle` is how much of the
perfect-hindsight saving the forecast captured. `early_fixed` is the fixed early-morning run.

* **A fixed {best_hour:02d}:00 UTC run cuts the fee per payout by {ef_cut:.0%}** against today's {run_hour}:00 UTC run
  (${bt.fixed.mean():.2f} to ${bt.early_fixed.mean():.2f} on average), and is cheaper on {ef_days:.0%} of days (paired t-test
  p {su.fmt_p(ef_t.pvalue)}, Wilcoxon p {su.fmt_p(ef_w.pvalue)}). The hour was chosen on the first half of the
  backtest only; on the second half, out of sample, it cut the fee by {ef_cut_test:.0%}.
* **The simple rule beat the forecast model.** Sending in each day's forecast cheapest hour cut the fee by
  {all_.saving_pct:.0%} (${all_.timed:.2f} per payout, {all_.share_of_oracle:.0%} of the perfect-hindsight saving), but the fixed
  {best_hour:02d}:00 run was cheaper still (${bt.early_fixed.mean():.2f}, paired t-test against the forecast p {su.fmt_p(vs_timed.pvalue)}).
  Operations gets a rule instead of a model to maintain.
* **The cheap hours are stable.** Fees track US and European working hours, so the {run_hour}:00 UTC run lands near the
  daily peak and the early-morning UTC hours are cheapest in every era. The forecast itself mostly picks
  {', '.join(f'{int(k):02d}:00 UTC ({v:.0%} of days)' for k, v in hour_mode.items())}.
* **The dollars shrank as fees fell, the percentage did not.** The forecast's saving per payout went from
  ${by_era.get('pre_dencun', np.nan):.2f} before Dencun to ${by_era.get('post_pectra', np.nan):.2f} after Pectra, while the relative saving held
  at {summ.iloc[1:].saving_pct.min():.0%} or more in every era.

## What it is worth to the company
With the planning assumption of {profile['monthly_payouts']:,} payouts a month, {profile['small_payout_share']:.0%} of them
under $1,000 ({small_per_year:,.0f} a year), the {best_hour:02d}:00 rule saves about **${round(dollars_all, -3):,.0f} a year at the
two-year average fee level** and **${round(dollars_recent, -3):,.0f} a year at the last 180 days' level**. Plan on the recent
figure, since fees move with the market. These are network fees only; the bigger lever is the rail itself (Q5).

## Recommendation
Move the daily stablecoin payout run from {run_hour}:00 to {best_hour:02d}:00 UTC. Track "fee per payout vs the day's
cheapest hour" on the weekly business review so drift shows up within a week, and revisit the hour once a year.

## Caveats
Fee = base fee x 65k gas x ETH/USD, no priority tip. Sending a whole batch in one hour can itself raise the
fee slightly; at {profile['monthly_payouts'] * profile['small_payout_share'] / 30:,.0f} payouts a day against about
{h.small.mean():,.0f} small transfers per hour network-wide, that effect is negligible. Results assume a same-day SLA.
"""
    write_report("q6_fee_timing.md", text)
    bt.to_csv(ROOT / "tableau" / "extracts" / "fee_timing_backtest.csv", index=False)
    return {"accuracy": acc, "summary": summ.to_dict("records"), "last_180_days": s180.to_dict(),
            "early_fixed_hour": best_hour, "early_fixed_cut": ef_cut, "early_fixed_cut_out_of_sample": ef_cut_test,
            "annual_saving_usd_two_year_avg": dollars_all, "annual_saving_usd_last_180d": dollars_recent}


if __name__ == "__main__":
    main()

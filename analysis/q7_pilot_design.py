"""
Q7. Pilot design: how big and how long must a stablecoin payout pilot be to give a clear answer?

The decision. Leadership will not switch rails on a backtest alone. The plan is a randomized pilot in the
pilot corridors: eligible sellers are split 50/50, treatment is offered stablecoin payouts, control keeps
wires. This script sizes it from real baselines instead of guesses:

  * primary metric, payee month-3 retention. Baseline from the metric catalog (new payee wallets whose first
    receipt was $100 to $1K, the company's ticket range). Two-proportion z-test / chi-squared.
  * cost metric, fee per payout under the timed send rule. Day-level variance from the Q6 backtest.
    Paired t-test.
  * every sample size is checked by simulation, and the plan fixes SRM checks, guardrails and a
    decision rule before launch, so nobody can move the goalposts after seeing results.

Run: python -m analysis.q7_pilot_design   (after q6)
"""

from __future__ import annotations

import math

import pandas as pd
import yaml

from analysis import stats_utils as su
from analysis.common import df_to_md, write_report
from metrics.catalog import ROOT, compute, connect, load_catalog


def main() -> dict:
    profile = yaml.safe_load((ROOT / "config" / "company_profile.yml").read_text())
    pilot = profile["pilot"]
    con, cat = connect(), load_catalog()
    ret = compute(con, cat["month3_payee_retention"], by=["first_receive_band"]).set_index("first_receive_band")
    p0 = float(ret.at["$100-1K", "value"])
    n_cohort = int(compute(con, cat["new_payee_wallets"], by=["first_receive_band"])
                   .set_index("first_receive_band").at["$100-1K", "value"])

    eligible_per_week = profile["monthly_payouts"] * pilot["eligible_share"] * 12 / 52
    rows = []
    for mde in [0.005, 0.01, 0.02, 0.03]:
        n = su.sample_size_two_proportions(p0, mde, pilot["alpha"], pilot["power"])
        weeks = 2 * n / eligible_per_week
        sim = su.simulated_power_two_proportions(p0, mde, n, pilot["alpha"])
        rows.append({"lift_to_detect": f"+{mde * 100:.1f} pp ({mde / p0:+.0%} relative)", "per_arm": n,
                     "total": 2 * n, "enrolment_weeks": math.ceil(weeks), "simulated_power": sim})
    retention = pd.DataFrame(rows)

    bt = pd.read_csv(ROOT / "tableau" / "extracts" / "fee_timing_backtest.csv", parse_dates=["day"])
    recent = bt[bt.day >= bt.day.max() - pd.Timedelta(days=180)]
    d = recent.fixed - recent.timed
    cost_rows = []
    for rel in [0.10, 0.20, 0.30]:
        mde = rel * recent.fixed.mean()
        n_days = su.sample_size_paired_means(d.std(ddof=1), mde, pilot["alpha"], pilot["power"])
        cost_rows.append({"cost_cut_to_detect": f"{rel:.0%} (${mde:.3f} per payout)", "payout_days_needed": n_days})
    cost = pd.DataFrame(cost_rows)

    srm_ok = su.srm_check(5012, 4988)
    srm_bad = su.srm_check(5300, 4700)
    chosen = retention.iloc[1]
    text = f"""# Q7. Pilot design: stablecoin payouts vs wires

## Decision this pilot informs
Whether to roll stablecoin payouts out to all corridors. The pilot answers one question: **do sellers paid in
stablecoins stay at least as active, at a lower cost per payout, without more failed payouts?**

## Design
* **Unit and randomization:** seller, 50/50, stratified by corridor and by payout size band, assigned when the
  seller's next payout is approved. Randomizing sellers (not payouts) keeps one seller from seeing both rails.
* **Eligible sellers:** {pilot['eligible_share']:.0%} of the company's sellers in the pilot corridors, about
  {eligible_per_week:,.0f} a week under the planning assumptions in `config/company_profile.yml`.
* **Primary metric:** month-3 payee retention, as defined in the metric catalog (`month3_payee_retention`).
* **Cost metric:** all-in cost per payout (network fee under the Q6 timed rule plus on and off ramp) against the corridor wire cost (Q5).
* **Guardrails** (stop the pilot if breached): failed or returned payouts above 0.5%, payout support tickets per
  1,000 payouts up more than 20%, median time to funds above 24 hours.

## Baseline from real data
New payee wallets whose first receipt was $100 to $1K ({n_cohort / 1e6:.1f}M wallets, Jan 2024 to Jun 2025
cohorts; the rate uses the cohorts whose third month is fully observed) have month-3 retention of **{p0:.1%}**. That is the control-group rate the pilot plans against. It is on-chain
behaviour, so the plan re-estimates it from the first 4 weeks of control data (see decision rule).

## Sample size for the primary metric (alpha {pilot['alpha']}, power {pilot['power']:.0%}, two-sided)
{df_to_md(retention, floatfmt="{:.3f}")}

`simulated_power` re-runs 4,000 simulated pilots at that size; it lands near 80%, which confirms the formula.
**Recommendation: size for +1 pp ({chosen.per_arm:,} sellers per arm, about {chosen.enrolment_weeks} weeks of
enrolment) plus 3 months of follow-up.** A +0.5 pp lift is too small to matter commercially and would take
{retention.iloc[0].enrolment_weeks} weeks to enrol.

## Should the pilot also test the fee timing rule? No.
A live test of the timing rule would alternate send rules by day (a switchback test). Using the day-level
variance of the last 180 days of the Q6 backtest (paired t-test, fixed run vs timed):
{df_to_md(cost)}

Fees swing so much from day to day that a live test would need months to years. The 702-day backtest in Q6
is far stronger evidence, so the timing rule is decided there and the pilot only monitors it. The wire
side of the cost comparison is a published fee schedule (Q5), so it needs no sample size either.

## Checks fixed before launch
* **Sample ratio mismatch (SRM):** chi-squared goodness of fit on arm sizes every day. Example: 5,012 vs 4,988
  gives p = {srm_ok['p_value']:.2f} (fine); 5,300 vs 4,700 gives p {su.fmt_p(srm_bad['p_value'])} (stop and fix assignment).
* **One primary metric.** Secondary metrics (activation, payout size, token mix) use Holm correction.
* **No peeking.** Results are read once, at the planned sample size. A mid-point look is for guardrails only.
* **Analysis:** two-proportion z-test (equivalently chi-squared on the 2x2 table) with a 95% CI on the
  difference, and Welch t-test on cost per payout. Effect sizes (Cohen's h, dollars per payout) lead the readout.

## Decision rule
| Outcome | Action |
|---|---|
| Retention not worse (CI lower bound above -1 pp), cost lower, guardrails held | Roll out corridor by corridor |
| Retention not worse, cost not lower | Keep as an opt-in rail only |
| Retention worse or any guardrail breached | Stop, investigate, no rollout |
| Control retention after 4 weeks differs from {p0:.1%} by more than 2 pp | Re-size the pilot before continuing |
"""
    write_report("q7_pilot_design.md", text)
    return {"baseline_retention": p0, "retention_sizes": rows, "cost_sizes": cost_rows}


if __name__ == "__main__":
    main()

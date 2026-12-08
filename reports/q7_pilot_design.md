# Q7. Pilot design: stablecoin payouts vs wires

## Decision this pilot informs
Whether to roll stablecoin payouts out to all corridors. The pilot answers one question: **do sellers paid in
stablecoins stay at least as active, at a lower cost per payout, without more failed payouts?**

## Design
* **Unit and randomization:** seller, 50/50, stratified by corridor and by payout size band, assigned when the
  seller's next payout is approved. Randomizing sellers (not payouts) keeps one seller from seeing both rails.
* **Eligible sellers:** 40% of the company's sellers in the pilot corridors, about
  2,308 a week under the planning assumptions in `config/company_profile.yml`.
* **Primary metric:** month-3 payee retention, as defined in the metric catalog (`month3_payee_retention`).
* **Cost metric:** all-in cost per payout (network fee under the Q6 timed rule plus on and off ramp) against the corridor wire cost (Q5).
* **Guardrails** (stop the pilot if breached): failed or returned payouts above 0.5%, payout support tickets per
  1,000 payouts up more than 20%, median time to funds above 24 hours.

## Baseline from real data
New payee wallets whose first receipt was $100 to $1K (5.9M wallets, Jan 2024 to Jun 2025
cohorts; the rate uses the cohorts whose third month is fully observed) have month-3 retention of **8.1%**. That is the control-group rate the pilot plans against. It is on-chain
behaviour, so the plan re-estimates it from the first 4 weeks of control data (see decision rule).

## Sample size for the primary metric (alpha 0.05, power 80%, two-sided)
| lift_to_detect | per_arm | total | enrolment_weeks | simulated_power |
|---|---|---|---|---|
| +0.5 pp (+6% relative) | 48,003 | 96,006 | 42 | 0.803 |
| +1.0 pp (+12% relative) | 12,326 | 24,652 | 11 | 0.800 |
| +2.0 pp (+25% relative) | 3,243 | 6,486 | 3 | 0.803 |
| +3.0 pp (+37% relative) | 1,512 | 3,024 | 2 | 0.808 |

`simulated_power` re-runs 4,000 simulated pilots at that size; it lands near 80%, which confirms the formula.
**Recommendation: size for +1 pp (12,326 sellers per arm, about 11 weeks of
enrolment) plus 3 months of follow-up.** A +0.5 pp lift is too small to matter commercially and would take
42 weeks to enrol.

## Should the pilot also test the fee timing rule? No.
A live test of the timing rule would alternate send rules by day (a switchback test). Using the day-level
variance of the last 180 days of the Q6 backtest (paired t-test, fixed run vs timed):
| cost_cut_to_detect | payout_days_needed |
|---|---|
| 10% ($0.109 per payout) | 1,959 |
| 20% ($0.218 per payout) | 491 |
| 30% ($0.326 per payout) | 219 |

Fees swing so much from day to day that a live test would need months to years. The 702-day backtest in Q6
is far stronger evidence, so the timing rule is decided there and the pilot only monitors it. The wire
side of the cost comparison is a published fee schedule (Q5), so it needs no sample size either.

## Checks fixed before launch
* **Sample ratio mismatch (SRM):** chi-squared goodness of fit on arm sizes every day. Example: 5,012 vs 4,988
  gives p = 0.81 (fine); 5,300 vs 4,700 gives p < 0.001 (stop and fix assignment).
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
| Control retention after 4 weeks differs from 8.1% by more than 2 pp | Re-size the pilot before continuing |

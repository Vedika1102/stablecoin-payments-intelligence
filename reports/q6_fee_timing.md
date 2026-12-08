# Q6. When to send payouts: fee timing backtest

Walk-forward backtest over 702 days (Aug 2023 to Jun 2025) of real hourly Ethereum fees. Each day the
company sends its small payouts in one hour. Policies are compared on the fee per payout.

![timing](figures/q6_fee_timing.png)

## Result
| period | days | fixed_run | as_approved | timed | early_fixed | oracle | saving_per_payout | saving_pct | median_day_saving | ci_low | ci_high | p_t | share_of_oracle | days_timed_cheaper |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| All days | 702 | 3.7363 | 2.5847 | 1.8610 | 1.7913 | 1.5191 | 1.8752 | 0.5019 | 1.2496 | 1.5407 | 2.2240 | 0.0000 | 0.8458 | 0.9672 |
| pre_dencun | 227 | 5.7906 | 4.2602 | 3.2152 | 3.1457 | 2.7506 | 2.5754 | 0.4448 | 1.9716 | 1.8376 | 3.3520 | 0.0000 | 0.8472 | 0.9648 |
| post_dencun | 420 | 3.0159 | 1.9665 | 1.3540 | 1.2746 | 1.0395 | 1.6619 | 0.5511 | 1.0818 | 1.3370 | 2.0008 | 0.0000 | 0.8409 | 0.9643 |
| post_pectra | 55 | 0.7584 | 0.3900 | 0.1440 | 0.1470 | 0.0990 | 0.6144 | 0.8102 | 0.4494 | 0.4689 | 0.7700 | 0.0000 | 0.9318 | 1.0000 |

Fee columns are average USD per payout. `saving_per_payout` is fixed run minus timed, with a bootstrap 95% CI
(`ci_low`, `ci_high`); `p_t` is a paired t-test on the daily costs. `share_of_oracle` is how much of the
perfect-hindsight saving the forecast captured. `early_fixed` is the fixed early-morning run.

* **A fixed 05:00 UTC run cuts the fee per payout by 52%** against today's 15:00 UTC run
  ($3.74 to $1.79 on average), and is cheaper on 98% of days (paired t-test
  p < 0.001, Wilcoxon p < 0.001). The hour was chosen on the first half of the
  backtest only; on the second half, out of sample, it cut the fee by 62%.
* **The simple rule beat the forecast model.** Sending in each day's forecast cheapest hour cut the fee by
  50% ($1.86 per payout, 85% of the perfect-hindsight saving), but the fixed
  05:00 run was cheaper still ($1.79, paired t-test against the forecast p < 0.001).
  Operations gets a rule instead of a model to maintain.
* **The cheap hours are stable.** Fees track US and European working hours, so the 15:00 UTC run lands near the
  daily peak and the early-morning UTC hours are cheapest in every era. The forecast itself mostly picks
  05:00 UTC (43% of days), 04:00 UTC (29% of days), 06:00 UTC (13% of days).
* **The dollars shrank as fees fell, the percentage did not.** The forecast's saving per payout went from
  $2.58 before Dencun to $0.61 after Pectra, while the relative saving held
  at 44% or more in every era.

## What it is worth to the company
With the planning assumption of 25,000 payouts a month, 80% of them
under $1,000 (240,000 a year), the 05:00 rule saves about **$467,000 a year at the
two-year average fee level** and **$166,000 a year at the last 180 days' level**. Plan on the recent
figure, since fees move with the market. These are network fees only; the bigger lever is the rail itself (Q5).

## Recommendation
Move the daily stablecoin payout run from 15:00 to 05:00 UTC. Track "fee per payout vs the day's
cheapest hour" on the weekly business review so drift shows up within a week, and revisit the hour once a year.

## Caveats
Fee = base fee x 65k gas x ETH/USD, no priority tip. Sending a whole batch in one hour can itself raise the
fee slightly; at 667 payouts a day against about
3,398 small transfers per hour network-wide, that effect is negligible. Results assume a same-day SLA.

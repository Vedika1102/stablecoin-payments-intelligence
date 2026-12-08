# Q6. When to send payouts: fee timing backtest

Walk-forward backtest over 702 days (Aug 2023 to Jun 2025) of real hourly Ethereum fees. Each day the
client sends its small payouts in one hour. Policies are compared on the fee per payout.

![timing](figures/q6_fee_timing.png)

## Result
| period | days | fixed_run | as_approved | timed | oracle | saving_per_payout | saving_pct | median_day_saving | ci_low | ci_high | p_t | share_of_oracle | days_timed_cheaper |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| All days | 702 | 3.7363 | 2.5847 | 1.8610 | 1.5191 | 1.8752 | 0.5019 | 1.2496 | 1.5407 | 2.2240 | 0.0000 | 0.8458 | 0.9672 |
| pre_dencun | 227 | 5.7906 | 4.2602 | 3.2152 | 2.7506 | 2.5754 | 0.4448 | 1.9716 | 1.8376 | 3.3520 | 0.0000 | 0.8472 | 0.9648 |
| post_dencun | 420 | 3.0159 | 1.9665 | 1.3540 | 1.0395 | 1.6619 | 0.5511 | 1.0818 | 1.3370 | 2.0008 | 0.0000 | 0.8409 | 0.9643 |
| post_pectra | 55 | 0.7584 | 0.3900 | 0.1440 | 0.0990 | 0.6144 | 0.8102 | 0.4494 | 0.4689 | 0.7700 | 0.0000 | 0.9318 | 1.0000 |

Fee columns are average USD per payout. `saving_per_payout` is fixed run minus timed, with a bootstrap 95% CI
(`ci_low`, `ci_high`); `p_t` is a paired t-test on the daily costs. `share_of_oracle` is how much of the
perfect-hindsight saving the forecast captured.

* **Timing alone cuts the fee per payout by 50%** across the two years
  ($1.88 per payout, 95% CI $1.54 to $2.22, paired t-test
  p < 0.001, Wilcoxon p < 0.001). The forecast captures 85% of what perfect
  hindsight would save, and is cheaper than the 15:00 run on 97% of days.
* **The dollars shrank as fees fell, the percentage did not.** The saving per payout went from
  $2.58 before Dencun to $0.61 after Pectra, while the relative saving held
  at 44% or more in every era.
* **The cheap hours are predictable.** The forecast picks 05:00 UTC (43% of days), 04:00 UTC (29% of days), 06:00 UTC (13% of days).
  Fees track US and European working hours, so the 15:00 UTC run lands near the daily peak.
* **Forecast accuracy:** mean absolute percentage error 37% for the model against
  51% for "same hour yesterday". It only needs to rank hours, not predict the level.

## What it is worth to the client
With the planning assumption of 25,000 payouts a month, 80% of them
under $1K (240,000 a year), timing saves about **$450K a year at the two-year average fee
level** and **$164K a year at the last 180 days' level** ($0.68 per payout,
63%). The mean includes fee-spike days; on a typical (median) day the saving was
$0.24 per payout, so most of the money comes from dodging spikes. Plan on the recent
figure, since fees move with the market. These are network fees only.
The bigger lever is the rail itself (Q5): timing is a free rule that sits on top of that decision.

## Recommendation
Move the daily stablecoin payout run out of the 15:00 UTC peak, using the forecast hour, and keep a fixed
fallback of 08:00 UTC if the forecast job fails. Track "fee per payout vs the day's cheapest hour" on the
WBR so drift shows up within a week.

## Caveats
Fee = base fee x 65k gas x ETH/USD, no priority tip. Sending a whole batch in one hour can itself raise the
fee slightly; at 667 payouts a day against about
3,398 small transfers per hour network-wide, that effect is negligible. Results assume a same-day SLA.

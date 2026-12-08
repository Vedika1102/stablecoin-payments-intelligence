# Q5. Payout business case: stablecoins vs wires, by corridor

**Benchmark:** World Bank Remittance Prices Worldwide, US-outbound quotes paid into a bank account,
2024_3Q, 2024_4Q, 2025_1Q, 2025_3Q (1,057 quotes). **Stablecoin cost:** network fee from the Q6 timed rule
(last 180 days of real fees, $0.40 per payout) plus a 1.0% off-ramp and
0.0% on-ramp. **Company volumes:** planning assumptions in `config/company_profile.yml`
(25,000 payouts a month, $250 median).

![corridors](figures/q5_corridor_costs.png)

## Bottom line
* **Against bank wires the case is clear.** In the 4 corridors with enough bank quotes
  (India, Philippines, Mexico, Colombia, 55% of payouts), a $250 payout costs $8.10
  by bank against $2.90 by stablecoin: about **$857,000 a year** on
  those corridors alone, and it stays positive up to a 3% off-ramp.
* **Against a low-cost digital provider it is corridor by corridor.** That benchmark costs $5.88 per payout
  (MTO median $7.98). At a 1.0% off-ramp stablecoins win in 9 of 10
  corridors (Bangladesh, Vietnam, Mexico, Colombia, Brazil, Kenya, Philippines, Pakistan, India) and lose in Nigeria. Launching
  only the winning corridors saves about **$938,000 a year**
  ($893,000 if all ten switched).
* **So the number to negotiate is the off-ramp.** Each corridor's `breakeven_off_ramp_vs_low_cost` below is the
  most a local payout partner can charge before stablecoins stop paying off.
* **Speed is the second benefit.** 95% of surveyed bank services take 2 days or more; a stablecoin
  payout settles in minutes, which matters to sellers who live on payout cash flow.
* **Transfer prices are not falling.** In the company's corridors, holding the corridor fixed, the cost to send $200
  moved +0.10 pp a year since 2016 (95% CI -0.02 to +0.22; banks +0.81, MTOs
  -0.01). The median quote is 4.0% today. Waiting for prices to fall is not a plan.

## By corridor
| corridor | payout_share | quotes | bank_quotes | bank_pct_200 | mto_pct_200 | low_cost_pct_200 | bank_usd | mto_usd | low_cost_usd | stablecoin_usd | breakeven_off_ramp_vs_bank | breakeven_off_ramp_vs_low_cost | annual_saving_vs_bank | annual_saving_vs_low_cost |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| India | 0.20 | 95 | 14 | 2.24 | 2.79 | 1.60 | 4.84 | 6.28 | 3.65 | 2.90 | 1.77 | 1.30 | 115,982.97 | 44,482.97 |
| Philippines | 0.15 | 61 | 16 | 4.62 | 3.00 | 2.53 | 9.93 | 6.64 | 5.61 | 2.90 | 3.81 | 2.08 | 316,299.72 | 121,674.72 |
| Mexico | 0.12 | 54 | 16 | 4.88 | 4.04 | 3.41 | 10.89 | 9.02 | 7.40 | 2.90 | 4.19 | 2.80 | 287,539.78 | 161,839.78 |
| Nigeria | 0.10 | 46 | 0 | n/a | 1.79 | 0.78 | n/a | 3.72 | 1.38 | 2.90 | n/a | 0.39 | n/a | -45,883.52 |
| Pakistan | 0.08 | 29 | 0 | n/a | 2.51 | 1.90 | n/a | 5.77 | 4.36 | 2.90 | n/a | 1.58 | n/a | 34,893.19 |
| Colombia | 0.08 | 35 | 12 | 4.02 | 4.24 | 3.41 | 8.61 | 10.28 | 7.32 | 2.90 | 3.28 | 2.76 | 136,893.19 | 105,893.19 |
| Kenya | 0.07 | 19 | 0 | n/a | 3.52 | 2.58 | n/a | 7.91 | 5.96 | 2.90 | n/a | 2.22 | n/a | 64,219.04 |
| Vietnam | 0.07 | 44 | 4 | n/a | 5.29 | 4.30 | n/a | 11.48 | 9.01 | 2.90 | n/a | 3.44 | n/a | 128,225.29 |
| Brazil | 0.07 | 57 | 2 | n/a | 4.19 | 3.06 | n/a | 9.43 | 6.92 | 2.90 | n/a | 2.61 | n/a | 84,431.54 |
| Bangladesh | 0.06 | 29 | 0 | n/a | 6.82 | 5.72 | n/a | 16.19 | 13.62 | 2.90 | n/a | 5.28 | n/a | 192,819.89 |

Percent columns are total cost (fee plus FX margin) as % of a $200 transfer. Bank and MTO are median quotes;
low-cost is the 25th percentile of all quotes. Dollar columns are for one $250 payout,
interpolated between the $200 and $500 quotes. `breakeven_off_ramp_*` is the highest off-ramp % at which
stablecoins still cost less. Bank columns are n/a where the survey has fewer than 5 bank quotes.

## Sensitivity to the off-ramp cost (per year; the bank column covers corridors with bank quotes only)
| off_ramp_pct | stablecoin_usd_per_payout | saving_vs_bank_usd_per_year | saving_vs_mto_usd_per_year | saving_vs_low_cost_usd_per_year | corridors_beating_low_cost |
|---|---|---|---|---|---|
| 0.50 | 1.65 | 1,062,965.65 | 1,897,264.83 | 1,267,596.08 | 9 |
| 1.00 | 2.90 | 856,715.65 | 1,522,264.83 | 892,596.08 | 9 |
| 2.00 | 5.40 | 444,215.65 | 772,264.83 | 142,596.08 | 7 |
| 3.00 | 7.90 | 31,715.65 | 22,264.83 | -607,403.92 | 2 |

## Are banks really pricier than MTOs, or do they just serve pricier corridors?
* Raw gap, Welch t-test: banks charge +8.66 pp more than MTOs for $200 (95% CI +7.37 to
  +9.96, p < 0.001, Cohen's d 2.07).
* Within the same corridor (corridor fixed effects, errors clustered by corridor, 1,057 quotes in
  34 corridors): +6.91 pp (95% CI +3.42 to +10.40,
  p < 0.001). The gap is about the provider, not the route, so the rail choice is a real lever.

## Recommendation
1. Move bank-wire payouts to stablecoins first; that saving holds under every off-ramp assumption tested.
2. Where the company already uses a low-cost provider, switch only in corridors where a payout partner contracts an
   off-ramp below the corridor's break-even, starting with Bangladesh, Vietnam, Mexico.
3. Keep the existing provider as the fallback rail, and confirm with a randomized pilot before full rollout (Q7).

## Caveats
* RPW surveys consumer remittance prices. Business payout contracts are often cheaper, so replace the benchmarks
  with the company's contracted rates before a budget decision.
* The off-ramp is an assumption. Compliance, wallet support and FX hedging costs are outside this model.
* Quotes with promotional exchange rates can show negative cost; they are kept as reported, and medians and
  percentiles limit their influence.

Source: World Bank, Remittance Prices Worldwide (CC BY 4.0), extracted by `scripts/extract_rpw.py`.

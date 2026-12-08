# Metric catalog

Generated from `metrics/catalog/*.yml` by `python -m metrics.render_docs`. Do not edit by hand.
Each KPI has one reviewed definition. The weekly business review, the Tableau extracts and ad hoc
questions all compute it through `metrics.catalog.compute`, so two reports cannot disagree.

**10 metrics, 25 of 25 quality tests passing.**

| Metric | What it tells you | Type | Better when | Owner | Grain |
|---|---|---|---|---|---|
| [Average small payment](#avg_small_payment_ticket_usd) | Average dollar size of a small payment. | ratio (usd) | context | Payments analytics | day |
| [Median transfer fee](#median_transfer_fee_usd) | What it typically costs to send one stablecoin transfer on mainnet. | aggregate (usd) | lower | Payments analytics | hour |
| [Month-3 payee retention](#month3_payee_retention) | Share of new payee wallets still active in their third month. | ratio (percent) | higher | Growth analytics | month |
| [New payee wallets](#new_payee_wallets) | Wallets whose first ever stablecoin activity was receiving funds, by month of first receipt. | count (wallets) | higher | Growth analytics | month |
| [Expensive-hour fee (p90)](#p90_transfer_fee_usd) | The fee in the most expensive 10% of hours. Tells finance how bad a spike gets. | aggregate (usd) | lower | Payments analytics | hour |
| [Small payment share](#small_payment_share) | Share of real stablecoin transfers that look like small payments. | ratio (percent) | higher | Payments analytics | day |
| [Small payments](#small_payment_transfers) | Wallet-to-wallet transfers under $1,000, the payment-like flow a payouts product competes for. | count (transfers) | higher | Payments analytics | day |
| [Spam share](#spam_share) | Share of raw transfers that are address-poisoning spam. A data quality guardrail. | ratio (percent) | lower | Data engineering | day |
| [Stablecoin transfers](#stablecoin_transfers) | How many real stablecoin transfers happened, with address-poisoning spam removed. | count (transfers) | context | Payments analytics | day |
| [USDT share of small payments](#usdt_share_of_small_payments) | How much of the payment-like flow runs on USDT rather than USDC, DAI or PYUSD. | ratio (percent) | context | Payments analytics | day |

## avg_small_payment_ticket_usd

**Average small payment.** Small payment dollar volume divided by the number of small payments.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `token_symbol`, `protocol_era`
* **Does not answer:** The typical payment. The mean is pulled up by transfers near $1,000; use ticket buckets for shape.
* **Caveat:** All four tokens are valued at $1.00.
* **Example question:** Are small payments getting bigger or smaller?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, (sum(case when flow_category = 'p2p_small_ticket' then volume_usd else 0 end)) / nullif((sum(case when flow_category = 'p2p_small_ticket' then transfers else 0 end)), 0) as value from marts.mart_payment_mix_daily group by 1 order by 1
```

## median_transfer_fee_usd

**Median transfer fee.** Median across hours of the estimated network fee for one stablecoin transfer, priced as base fee times 65,000 gas times the on-chain ETH/USD price. The cost a payouts product pays per payout.

* **Source:** `marts.mart_fee_hourly_panel`, time column `activity_date`
* **Allowed breakdowns:** `protocol_era`, `hour_of_day`, `day_of_week`
* **Does not answer:** The fee a given user paid. Priority tips are excluded, so this is a lower bound.
* **Caveat:** Median of hourly averages, not of individual transfers.
* **Example question:** What did a payout cost to send last week?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, median(est_transfer_fee_usd) as value from marts.mart_fee_hourly_panel group by 1 order by 1
```

## month3_payee_retention

**Month-3 payee retention.** New payee wallets active in calendar month 3 after first receipt, divided by new payee wallets. Only cohorts whose month 3 is fully observed are counted, so recent cohorts do not drag the rate down.

* **Source:** `marts.mart_wallet_activation_funnel`, time column `cohort_month`
* **Allowed breakdowns:** `primary_token`, `first_receive_band`
* **Does not answer:** Whether the same person came back with a new address.
* **Caveat:** Pooled with pass-through wallets, which retain at 5%. See docs/findings_memo.md.
* **Example question:** Do payees who receive $100 or more stick around longer?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(cohort_month as date)) as date) as period_start, (sum(active_month_3)) / nullif((sum(new_wallets)), 0) as value from marts.mart_wallet_activation_funnel where (month_3_observed) group by 1 order by 1
```

## new_payee_wallets

**New payee wallets.** Wallets with no stablecoin activity since July 2023 whose first activity on or after January 2024 was a receipt. The closest public proxy for a newly onboarded payout recipient.

* **Source:** `marts.mart_wallet_activation_funnel`, time column `cohort_month`
* **Allowed breakdowns:** `primary_token`, `first_receive_band`
* **Does not answer:** New people. Exchanges create millions of deposit addresses.
* **Caveat:** Monthly grain only, so it is not on the weekly scorecard.
* **Example question:** How many new recipient wallets appeared in May 2025?
* **Quality tests:** 3 of 3 passing (not_null, sum_of_parts_primary_token, sum_of_parts_first_receive_band)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(cohort_month as date)) as date) as period_start, sum(new_wallets) as value from marts.mart_wallet_activation_funnel group by 1 order by 1
```

## p90_transfer_fee_usd

**Expensive-hour fee (p90).** 90th percentile across hours of the estimated fee for one stablecoin transfer.

* **Source:** `marts.mart_fee_hourly_panel`, time column `activity_date`
* **Allowed breakdowns:** `protocol_era`, `day_of_week`
* **Does not answer:** The single worst hour. Use max for that.
* **Example question:** How much should we budget for fee spikes?
* **Quality tests:** 3 of 3 passing (not_null, range, p90_at_least_median)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, quantile_cont(est_transfer_fee_usd, 0.9) as value from marts.mart_fee_hourly_panel group by 1 order by 1
```

## small_payment_share

**Small payment share.** Small payments divided by all stablecoin transfers excluding spam. Tells the business whether payment-like use is growing faster or slower than trading and treasury flows.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `token_symbol`, `protocol_era`
* **Not allowed:** `flow_category`. The numerator is one flow category, so the ratio would be 0 or 1.
* **Does not answer:** Share of value. Small payments are about 28% of transfers but under 0.1% of dollars moved.
* **Caveat:** Ratios do not add up across tokens. Read each token's share against its own total.
* **Example question:** Is the payment-like share of USDT growing?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, (sum(case when flow_category = 'p2p_small_ticket' then transfers else 0 end)) / nullif((sum(case when flow_category <> 'dust_spam' then transfers else 0 end)), 0) as value from marts.mart_payment_mix_daily group by 1 order by 1
```

## small_payment_transfers

**Small payments.** Count of transfers where both sender and receiver are ordinary wallets (not contracts) and the amount is at least $0.01 and under $1,000.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `token_symbol`, `protocol_era`
* **Not allowed:** `flow_category`. The metric is itself one flow category, so splitting by it is meaningless.
* **Does not answer:** Whether a transfer was a purchase, a payout or a person moving funds between their own wallets.
* **Caveat:** Wallet means an externally owned address, not a person.
* **Example question:** Which token carried most of the small payments last month?
* **Quality tests:** 3 of 3 passing (not_null, range, sum_of_parts_token_symbol)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, sum(transfers) as value from marts.mart_payment_mix_daily where (flow_category = 'p2p_small_ticket') group by 1 order by 1
```

## spam_share

**Spam share.** Transfers under $0.01 divided by all transfers including spam. Attackers send fake zero-value transfers from look-alike addresses. Left in, they inflate small payment counts and new wallet counts.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `token_symbol`, `protocol_era`
* **Does not answer:** How much money was lost to address poisoning.
* **Caveat:** Alert threshold is 10% of raw transfers in a week.
* **Example question:** Is spam rising enough to distort payment metrics?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, (sum(case when flow_category = 'dust_spam' then transfers else 0 end)) / nullif((sum(transfers)), 0) as value from marts.mart_payment_mix_daily group by 1 order by 1
```

## stablecoin_transfers

**Stablecoin transfers.** Count of USDC, USDT, DAI and PYUSD transfer events on Ethereum mainnet, excluding sub-cent spam transfers. The basic volume number every other rate is read against.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `token_symbol`, `flow_category`, `protocol_era`
* **Does not answer:** How many people or businesses transacted. One transaction can hold several transfers and one person can control many addresses.
* **Caveat:** Mainnet only. Activity on layer 2 rollups is not in the source.
* **Example question:** How many stablecoin transfers happened last week, and how does that compare with the week before?
* **Quality tests:** 4 of 4 passing (not_null, range, sum_of_parts_token_symbol, sum_of_parts_flow_category)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, sum(transfers) as value from marts.mart_payment_mix_daily where (flow_category <> 'dust_spam') group by 1 order by 1
```

## usdt_share_of_small_payments

**USDT share of small payments.** USDT small payments divided by all small payments.

* **Source:** `marts.mart_payment_mix_daily`, time column `activity_date`
* **Allowed breakdowns:** `protocol_era`
* **Not allowed:** `token_symbol`. The numerator is one token, so splitting by token gives 0 or 1.
* **Does not answer:** Which token payees prefer. It reflects where payers send, which is shaped by exchanges.
* **Example question:** Should payouts default to USDT or USDC?
* **Quality tests:** 2 of 2 passing (not_null, range)

Reference SQL (weekly):

```sql
select cast(date_trunc('week', cast(activity_date as date)) as date) as period_start, (sum(case when token_symbol = 'USDT' then transfers else 0 end)) / nullif((sum(transfers)), 0) as value from marts.mart_payment_mix_daily where (flow_category = 'p2p_small_ticket') group by 1 order by 1
```

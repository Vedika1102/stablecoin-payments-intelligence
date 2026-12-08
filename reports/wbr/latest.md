# Stablecoin payouts WBR, week of Jun 23, 2025

Week 2025-06-23 to 2025-06-29 (Monday to Sunday, UTC). All metrics from the metric catalog (`docs/metric_catalog.md`).

## Callouts

1. **Spam share is 16.1%, above the 10% alert line.** Payment counts may be inflated; check the spam filter before reading the rest.
2. **Stablecoin transfers fell 15.6% WoW to 3,047,008, an unusual move (z = -3.4).** Against the trailing 4-week average it is -10.7%, and +79.4% YoY. USDT accounts for 51% of the change (-287,145).
3. **Small payments fell 11.5% WoW to 996,939 (watch).** Against the trailing 4-week average it is -5.7%, and +88.0% YoY. USDT accounts for 66% of the change (-85,484).
4. **Average small payment rose 11.6% WoW to $203.75.** Against the trailing 4-week average it is +4.1%, and -18.0% YoY.

## Scorecard

| Metric | This week | Prior week | WoW | vs T4W | YoY | Flag |
|---|---|---|---|---|---|---|
| Stablecoin transfers | 3,047,008 | 3,609,555 | -15.6% | -10.7% | +79.4% | unusual |
| Small payments | 996,939 | 1,126,565 | -11.5% | -5.7% | +88.0% |  |
| Small payment share | 32.7% | 31.2% | +1.5 pp | +1.8 pp | +1.5 pp |  |
| Average small payment | $203.75 | $182.53 | +11.6% | +4.1% | -18.0% |  |
| USDT share of small payments | 64.0% | 64.2% | -0.2 pp | +1.2 pp | -10.0 pp |  |
| Median transfer fee | $0.17 | $0.13 | +32.8% | -25.4% | -78.9% |  |
| Expensive-hour fee (p90) | $0.87 | $0.46 | +89.0% | +7.1% | -54.3% |  |
| Spam share | 16.1% | 10.0% | +6.1 pp | +4.9 pp | +15.1 pp | alert |

Rates show changes in percentage points (pp); counts and dollars show percent change. Flag = robust z-score of the week-over-week change of at least 3 against the previous 12 weeks.

![trend](wbr_trend.png)

## Freshness gate

* passed: payment mix has 7 of 7 days
* passed: fee panel has 168 of 168 hours
* passed: 0 failed error-level DQ checks for 2025-06

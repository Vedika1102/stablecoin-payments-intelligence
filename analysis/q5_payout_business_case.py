"""
Q5. Payout business case: what would stablecoin payouts cost against wires, corridor by corridor?

Benchmark. World Bank Remittance Prices Worldwide (RPW), the public, quarterly mystery-shopping survey of
what banks and money transfer operators (MTOs) charge to send $200 and $500, fees plus exchange rate margin.
Kept: US-outbound quotes paid into a bank account (how sellers get paid), last 4 survey quarters.

Stablecoin cost per payout = on-ramp % + network fee (Q6 timed rule, last 180 days, real data) + off-ramp %.
The off-ramp (stablecoin to local currency in the seller's country) is not in any public dataset, so it is a
parameter with a sensitivity table, and the headline is the *break-even off-ramp*: the highest local
conversion cost at which stablecoins still beat each corridor's wire.

Statistics. Welch t-test and a corridor fixed-effects regression for bank vs MTO pricing; a quarterly trend
with a 95% CI to check whether wire prices are falling fast enough to close the gap on their own.

Run: python -m analysis.q5_payout_business_case   (after q6, which writes the fee backtest)
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
import yaml

from analysis import stats_utils as su
from analysis.common import FIGURES, INK_2, SERIES, df_to_md, plt, write_report
from metrics.catalog import ROOT

RPW = ROOT / "reference" / "rpw_usa_outbound.csv.gz"
BANK_ACCOUNT = {"Bank account", "Own/partner bank account", "Own/partner Bank account", "Bank account (same/partner bank)"}


def period_key(p: str) -> int:
    year, q = p.split("_")
    return int(year) * 10 + int(q[0])


def load_rpw() -> pd.DataFrame:
    d = pd.read_csv(RPW)
    d = d[d.pickup_method.isin(BANK_ACCOUNT)].copy()
    d["firm"] = np.where(d.firm_type.eq("Bank"), "Bank",
                         np.where(d.firm_type.str.contains("Money Transfer"), "MTO", "Other"))
    d["pk"] = d.period.map(period_key)
    d["year_frac"] = d.pk // 10 + (d.pk % 10 - 1) / 4
    d["slow"] = d.speed_actual.isin(["2 days", "3-5 days", "6 days or more"])
    return d


def cost_usd(pct200: float, pct500: float, amount: float) -> float:
    """Dollar cost of sending `amount`, interpolated between the survey's $200 and $500 quotes."""
    c200, c500 = pct200 / 100 * 200, pct500 / 100 * 500
    return c200 + (c500 - c200) * (amount - 200) / 300


def corridor_table(latest: pd.DataFrame, network_usd: float, profile: dict) -> pd.DataFrame:
    """Three benchmarks per corridor: bank wire (median bank quote), MTO (median MTO quote), and a low-cost
    provider (25th percentile of all quotes, a stand-in for a well-negotiated digital provider; the raw
    minimum is avoided because promotional exchange rates can make it negative)."""
    sc = profile["stablecoin"]
    ticket = profile["median_payout_usd"]
    yearly = profile["monthly_payouts"] * 12
    stable_usd = network_usd + (sc["on_ramp_pct"] + sc["off_ramp_pct"]) / 100 * ticket
    rows = []
    for code, share in profile["corridors"].items():
        g = latest[latest.destination_code == code]
        bank, mto = g[g.firm == "Bank"], g[g.firm == "MTO"]
        no_bank = len(bank) < 5          # too few bank quotes to benchmark wires in this corridor
        bank_pct = bank[["cc1_total_cost_pct", "cc2_total_cost_pct"]].median() * (np.nan if no_bank else 1)
        mto_pct = mto[["cc1_total_cost_pct", "cc2_total_cost_pct"]].median()
        low_pct = g[["cc1_total_cost_pct", "cc2_total_cost_pct"]].quantile(0.25)
        usd = {k: cost_usd(v.cc1_total_cost_pct, v.cc2_total_cost_pct, ticket)
               for k, v in {"bank": bank_pct, "mto": mto_pct, "low": low_pct}.items()}
        payouts = yearly * share
        rows.append({
            "corridor": g.destination_name.iloc[0], "code": code, "quotes": len(g),
            "payout_share": share, "bank_pct_200": bank_pct.cc1_total_cost_pct, "mto_pct_200": mto_pct.cc1_total_cost_pct,
            "low_cost_pct_200": low_pct.cc1_total_cost_pct, "bank_quotes": len(bank),
            "bank_usd": usd["bank"], "mto_usd": usd["mto"], "low_cost_usd": usd["low"], "stablecoin_usd": stable_usd,
            "breakeven_off_ramp_vs_bank": (usd["bank"] - network_usd) / ticket * 100 - sc["on_ramp_pct"],
            "breakeven_off_ramp_vs_low_cost": (usd["low"] - network_usd) / ticket * 100 - sc["on_ramp_pct"],
            "annual_saving_vs_bank": (usd["bank"] - stable_usd) * payouts,
            "annual_saving_vs_mto": (usd["mto"] - stable_usd) * payouts,
            "annual_saving_vs_low_cost": (usd["low"] - stable_usd) * payouts,
        })
    return pd.DataFrame(rows)


def sensitivity(latest, network_usd, profile) -> pd.DataFrame:
    rows = []
    for off in profile["stablecoin"]["off_ramp_sensitivity"]:
        p = {**profile, "stablecoin": {**profile["stablecoin"], "off_ramp_pct": off}}
        t = corridor_table(latest, network_usd, p)
        rows.append({"off_ramp_pct": off, "stablecoin_usd_per_payout": t.stablecoin_usd.iloc[0],
                     "saving_vs_bank_usd_per_year": t.annual_saving_vs_bank.sum(),
                     "saving_vs_mto_usd_per_year": t.annual_saving_vs_mto.sum(),
                     "saving_vs_low_cost_usd_per_year": t.annual_saving_vs_low_cost.sum(),
                     "corridors_beating_low_cost": int((t.annual_saving_vs_low_cost > 0).sum())})
    return pd.DataFrame(rows)


def pricing_tests(latest: pd.DataFrame) -> dict:
    g = latest[latest.firm.isin(["Bank", "MTO"])].dropna(subset=["cc1_total_cost_pct"])
    welch = su.welch_t_test(g[g.firm == "MTO"].cc1_total_cost_pct, g[g.firm == "Bank"].cc1_total_cost_pct)
    fe = smf.ols("cc1_total_cost_pct ~ C(firm, Treatment('MTO')) + C(destination_code)", data=g).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(g.destination_code)[0]})
    term = "C(firm, Treatment('MTO'))[T.Bank]"
    return {"welch": welch, "fe_coef": fe.params[term], "fe_ci": tuple(fe.conf_int().loc[term]), "fe_p": fe.pvalues[term],
            "n": len(g), "corridors": g.destination_code.nunique()}


def trend(d: pd.DataFrame, corridors: list[str]) -> tuple[pd.DataFrame, dict]:
    """Price trend in the company's corridors. Which corridors the survey covers changes over time, so the
    slope comes from a quote-level regression with corridor fixed effects, not from a line of medians."""
    d = d[d.destination_code.isin(corridors) & d.firm.isin(["Bank", "MTO"])].dropna(subset=["cc1_total_cost_pct"])
    q = d.groupby(["pk", "year_frac"]).cc1_total_cost_pct.median().rename("all").to_frame()
    q["MTO"] = d[d.firm == "MTO"].groupby(["pk", "year_frac"]).cc1_total_cost_pct.median()
    q = q.reset_index()
    out = {}
    for firm, g in [("all", d), ("Bank", d[d.firm == "Bank"]), ("MTO", d[d.firm == "MTO"])]:
        m = smf.ols("cc1_total_cost_pct ~ year_frac + C(destination_code)", data=g).fit(
            cov_type="cluster", cov_kwds={"groups": pd.factorize(g.destination_code)[0]})
        out[firm] = {"slope": m.params["year_frac"], "ci": tuple(m.conf_int().loc["year_frac"]),
                     "latest": g[g.pk >= sorted(g.pk.unique())[-4]].cc1_total_cost_pct.median(), "n": len(g)}
    return q, out


def chart(q: pd.DataFrame, table: pd.DataFrame, sc: dict, path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6), gridspec_kw={"width_ratios": [1, 1.25]})
    ax = axes[0]
    ax.plot(q.year_frac, q["all"], color=SERIES[0], label="all providers (median)")
    ax.plot(q.year_frac, q["MTO"], color=SERIES[1], label="money transfer operators (median)")
    ax.axhline(3, color=INK_2, linestyle=":", linewidth=1)
    ax.text(2016.3, 3.2, "UN SDG target 3%", color=INK_2, fontsize=8)
    ax.set_title("Cost to send $200 to a bank account, company corridors")
    ax.set_ylabel("total cost, % of amount (median quote)")
    ax.legend()
    ax = axes[1]
    t = table.sort_values("bank_usd")
    y = np.arange(len(t))
    ax.barh(y + 0.27, t.bank_usd, height=0.27, color=SERIES[1], label="bank wire (median)")
    ax.barh(y, t.low_cost_usd, height=0.27, color=SERIES[3], label="low-cost provider (25th pct)")
    ax.barh(y - 0.27, t.stablecoin_usd, height=0.27, color=SERIES[0],
            label=f"stablecoin ({sc['off_ramp_pct']:.1f}% off-ramp)")
    ax.set_yticks(y, t.corridor)
    ax.set_title("Cost of one $250 payout, by corridor")
    ax.set_xlabel("USD per payout")
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> dict:
    profile = yaml.safe_load((ROOT / "config" / "company_profile.yml").read_text())
    sc = profile["stablecoin"]
    d = load_rpw()
    periods = sorted(d.pk.unique())[-4:]
    latest = d[d.pk.isin(periods)]
    period_labels = sorted(latest.period.unique(), key=period_key)
    bt = pd.read_csv(ROOT / "tableau" / "extracts" / "fee_timing_backtest.csv", parse_dates=["day"])
    recent = bt[bt.day >= bt.day.max() - pd.Timedelta(days=180)]
    network_usd = recent.timed.mean()
    table = corridor_table(latest, network_usd, profile)
    sens = sensitivity(latest, network_usd, profile)
    tests = pricing_tests(latest)
    q, tr = trend(d, list(profile["corridors"]))
    chart(q, table, sc, FIGURES / "q5_corridor_costs.png")
    table.to_csv(ROOT / "tableau" / "extracts" / "corridor_costs.csv", index=False)

    wsum = table.payout_share.sum()
    hb = table.dropna(subset=["bank_usd"])
    w = (hb.payout_share * hb.bank_usd).sum() / hb.payout_share.sum()
    wm = (table.payout_share * table.mto_usd).sum() / wsum
    wl = (table.payout_share * table.low_cost_usd).sum() / wsum
    s_usd = table.stablecoin_usd.iloc[0]
    off = sc["off_ramp_pct"]
    wins = table[table.breakeven_off_ramp_vs_low_cost > off].sort_values("breakeven_off_ramp_vs_low_cost", ascending=False)
    loses = table[table.breakeven_off_ramp_vs_low_cost <= off]
    base = sens.set_index("off_ramp_pct").loc[off]
    slow = latest[latest.firm == "Bank"].slow.mean()
    bt_, bci = tr["all"]["slope"], tr["all"]["ci"]
    if bci[1] < 0:
        trend_word = f"are falling, but slowly: {abs(bt_):.2f} pp a year"
    else:
        trend_word = "are not falling"
    show = table[["corridor", "payout_share", "quotes", "bank_quotes", "bank_pct_200", "mto_pct_200", "low_cost_pct_200", "bank_usd",
                  "mto_usd", "low_cost_usd", "stablecoin_usd", "breakeven_off_ramp_vs_bank",
                  "breakeven_off_ramp_vs_low_cost", "annual_saving_vs_bank", "annual_saving_vs_low_cost"]]
    wt = tests["welch"]
    text = f"""# Q5. Payout business case: stablecoins vs wires, by corridor

**Benchmark:** World Bank Remittance Prices Worldwide, US-outbound quotes paid into a bank account,
{', '.join(period_labels)} ({len(latest):,} quotes). **Stablecoin cost:** network fee from the Q6 timed rule
(last 180 days of real fees, ${network_usd:.2f} per payout) plus a {off:.1f}% off-ramp and
{sc['on_ramp_pct']:.1f}% on-ramp. **Company volumes:** planning assumptions in `config/company_profile.yml`
({profile['monthly_payouts']:,} payouts a month, ${profile['median_payout_usd']} median).

![corridors](figures/q5_corridor_costs.png)

## Bottom line
* **Against bank wires the case is clear.** In the {len(hb)} corridors with enough bank quotes
  ({', '.join(hb.corridor)}, {hb.payout_share.sum():.0%} of payouts), a ${profile['median_payout_usd']} payout costs ${w:.2f}
  by bank against ${s_usd:.2f} by stablecoin: about **${round(base.saving_vs_bank_usd_per_year, -3):,.0f} a year** on
  those corridors alone, and it stays positive up to a {sens.off_ramp_pct.max():.0f}% off-ramp.
* **Against a low-cost digital provider it is corridor by corridor.** That benchmark costs ${wl:.2f} per payout
  (MTO median ${wm:.2f}). At a {off:.1f}% off-ramp stablecoins win in {len(wins)} of {len(table)}
  corridors ({', '.join(c for c in wins.corridor)}) and lose in {', '.join(c for c in loses.corridor) or 'none'}. Launching
  only the winning corridors saves about **${round(wins.annual_saving_vs_low_cost.sum(), -3):,.0f} a year**
  (${round(base.saving_vs_low_cost_usd_per_year, -3):,.0f} if all ten switched).
* **So the number to negotiate is the off-ramp.** Each corridor's `breakeven_off_ramp_vs_low_cost` below is the
  most a local payout partner can charge before stablecoins stop paying off.
* **Speed is the second benefit.** {slow:.0%} of surveyed bank services take 2 days or more; a stablecoin
  payout settles in minutes, which matters to sellers who live on payout cash flow.
* **Transfer prices {trend_word}.** In the company's corridors, holding the corridor fixed, the cost to send $200
  moved {bt_:+.2f} pp a year since 2016 (95% CI {bci[0]:+.2f} to {bci[1]:+.2f}; banks {tr['Bank']['slope']:+.2f}, MTOs
  {tr['MTO']['slope']:+.2f}). The median quote is {tr['all']['latest']:.1f}% today. Waiting for prices to fall is not a plan.

## By corridor
{df_to_md(show, floatfmt="{:,.2f}")}

Percent columns are total cost (fee plus FX margin) as % of a $200 transfer. Bank and MTO are median quotes;
low-cost is the 25th percentile of all quotes. Dollar columns are for one ${profile['median_payout_usd']} payout,
interpolated between the $200 and $500 quotes. `breakeven_off_ramp_*` is the highest off-ramp % at which
stablecoins still cost less. Bank columns are n/a where the survey has fewer than 5 bank quotes.

## Sensitivity to the off-ramp cost (per year; the bank column covers corridors with bank quotes only)
{df_to_md(sens, floatfmt="{:,.2f}")}

## Are banks really pricier than MTOs, or do they just serve pricier corridors?
* Raw gap, Welch t-test: banks charge {wt['diff']:+.2f} pp more than MTOs for $200 (95% CI {wt['ci_low']:+.2f} to
  {wt['ci_high']:+.2f}, p {su.fmt_p(wt['p_value'])}, Cohen's d {wt['cohens_d']:.2f}).
* Within the same corridor (corridor fixed effects, errors clustered by corridor, {tests['n']:,} quotes in
  {tests['corridors']} corridors): {tests['fe_coef']:+.2f} pp (95% CI {tests['fe_ci'][0]:+.2f} to {tests['fe_ci'][1]:+.2f},
  p {su.fmt_p(tests['fe_p'])}). The gap is about the provider, not the route, so the rail choice is a real lever.

## Recommendation
1. Move bank-wire payouts to stablecoins first; that saving holds under every off-ramp assumption tested.
2. Where the company already uses a low-cost provider, switch only in corridors where a payout partner contracts an
   off-ramp below the corridor's break-even, starting with {', '.join(c for c in wins.corridor[:3])}.
3. Keep the existing provider as the fallback rail, and confirm with a randomized pilot before full rollout (Q7).

## Caveats
* RPW surveys consumer remittance prices. Business payout contracts are often cheaper, so replace the benchmarks
  with the company's contracted rates before a budget decision.
* The off-ramp is an assumption. Compliance, wallet support and FX hedging costs are outside this model.
* Quotes with promotional exchange rates can show negative cost; they are kept as reported, and medians and
  percentiles limit their influence.

Source: World Bank, Remittance Prices Worldwide (CC BY 4.0), extracted by `scripts/extract_rpw.py`.
"""
    write_report("q5_payout_business_case.md", text.replace("| nan ", "| n/a "))
    return {"network_usd": network_usd, "bank_usd_weighted": w, "mto_usd_weighted": wm, "low_cost_usd_weighted": wl,
            "stablecoin_usd": s_usd, "corridors_beating_low_cost": list(wins.code), "sensitivity": sens.to_dict("records"), "trend": tr,
            "bank_vs_mto": {k: v for k, v in tests.items() if k != "welch"} | {"welch": wt}}


if __name__ == "__main__":
    main()

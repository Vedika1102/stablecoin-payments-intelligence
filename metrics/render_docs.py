"""Render the YAML catalog as docs/metric_catalog.md so business readers never have to open YAML."""

from __future__ import annotations

from metrics.catalog import ROOT, connect, load_catalog, metric_sql, run_tests

OUT = ROOT / "docs" / "metric_catalog.md"


def main() -> None:
    cat = load_catalog()
    con = connect()
    lines = [
        "# Metric catalog",
        "",
        "Generated from `metrics/catalog/*.yml` by `python -m metrics.render_docs`. Do not edit by hand.",
        "Each KPI has one reviewed definition. The weekly business review, the Tableau extracts and ad hoc",
        "questions all compute it through `metrics.catalog.compute`, so two reports cannot disagree.",
        "",
        "| Metric | What it tells you | Type | Better when | Owner | Grain |",
        "|---|---|---|---|---|---|",
    ]
    for m in cat.values():
        better = {"higher_is_better": "higher", "lower_is_better": "lower", "neutral": "context"}[m.direction]
        lines.append(f"| [{m.display_name}](#{m.name}) | {m.summary} | {m.type} ({m.unit}) | {better} | "
                     f"{m.owner} | {m.grain} |")
    results = []
    for m in cat.values():
        res = run_tests(con, m)
        results += res
        lines += ["", f"## {m.name}", "", f"**{m.display_name}.** {m.business_definition.strip()}", ""]
        lines.append(f"* **Source:** `{m.source}`, time column `{m.time_column}`")
        lines.append(f"* **Allowed breakdowns:** {', '.join(f'`{d}`' for d in m.dimensions) or 'none'}")
        for na in m.not_allowed:
            lines.append(f"* **Not allowed:** `{na['dimension']}`. {na['reason']}")
        lines.append(f"* **Does not answer:** {m.does_not_answer.strip()}")
        for c in m.caveats:
            lines.append(f"* **Caveat:** {c}")
        for q in m.example_questions:
            lines.append(f"* **Example question:** {q}")
        passed = sum(r["passed"] for r in res)
        lines.append(f"* **Quality tests:** {passed} of {len(res)} passing "
                     f"({', '.join(r['test'] for r in res)})")
        lines += ["", "Reference SQL (weekly):", "", "```sql", metric_sql(m, period="week"), "```"]
    total = sum(r["passed"] for r in results)
    lines.insert(6, f"**{len(cat)} metrics, {total} of {len(results)} quality tests passing.**\n")
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(cat)} metrics, {total}/{len(results)} tests passing")
    if total != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

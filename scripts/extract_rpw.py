"""Extract US-outbound corridors from the World Bank Remittance Prices Worldwide (RPW) workbook.

Source: World Bank, Remittance Prices Worldwide, complete dataset 2011 to Q3 2025
(https://datacatalog.worldbank.org/search/dataset/0037898/remittance-prices-worldwide), licensed CC BY 4.0.
The workbook is ~50 MB, so only the columns and rows the business case needs are kept in the repo.

    python scripts/extract_rpw.py path/to/rpw_dataset_2011_2025_q3.xlsx
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "reference" / "rpw_usa_outbound.csv.gz"
COLS = ["id", "period", "source_code", "destination_code", "destination_name", "destination_region", "firm_type",
        "payment instrument", "access point", "pickup method", "speed actual", "cc1 denomination amount",
        "cc1 lcu fee", "cc1 fx margin", "cc1 total cost %", "cc2 denomination amount", "cc2 lcu fee", "cc2 fx margin",
        "cc2 total cost %", "transparent", "corridor"]


def main(path: str) -> None:
    df = pd.read_excel(path, sheet_name="Dataset (from Q2 2016)", usecols=COLS)
    df = df[df.source_code == "USA"]
    df.columns = [c.replace(" ", "_").replace("%", "pct") for c in df.columns]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False, compression="gzip")
    print(f"wrote {OUT.name}: {len(df):,} US-outbound service quotes, {df.period.min()} to {df.period.max()}")


if __name__ == "__main__":
    main(sys.argv[1])

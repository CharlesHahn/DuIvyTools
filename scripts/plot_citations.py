"""Render the citation chart used by the Chinese and English documentation.

The data is the Google Scholar citation alert export kept next to the chart.
``年份`` is the publication year. Eight records left it empty; they are counted
under the year of their alert email, which is what both documents state.

Usage: python scripts/plot_citations.py
"""

import collections
import csv
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parents[1]
CSV = ROOT / "docs" / "static" / "citations" / "duivytools_citation_alert_articles.csv"
OUT = ROOT / "docs" / "static" / "dit_citations_by_year.png"


def year_counts(path):
    counts = collections.Counter()
    inferred = 0
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            year = row["年份"].strip()
            if not year:
                year = row["提醒邮件时间（北京时间）"][:4]
                inferred += 1
            counts[int(year)] += 1
    return counts, inferred


def main():
    counts, inferred = year_counts(CSV)
    years = sorted(counts)
    values = [counts[year] for year in years]
    total = sum(values)

    figure, axes = plt.subplots(figsize=(6.4, 3.6), dpi=200)
    bars = axes.bar([str(year) for year in years], values, color="#4C72B0", width=0.6)
    axes.bar_label(bars, padding=2, fontsize=10)
    axes.set_xlabel("Publication year")
    axes.set_ylabel("Citing articles")
    axes.set_title(f"DuIvyTools citations by publication year (n={total})")
    axes.set_ylim(0, max(values) * 1.12)
    axes.spines[["top", "right"]].set_visible(False)
    axes.tick_params(axis="both", labelsize=9)
    figure.tight_layout()
    figure.savefig(OUT)
    print(f"wrote {OUT} ({total} records, {inferred} year(s) inferred from the alert date)")


if __name__ == "__main__":
    main()

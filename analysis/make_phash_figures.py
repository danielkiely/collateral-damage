"""
Figures 6-9 and Table 3: pHash CDFs and AUC differences.

Rows for --country countries are replaced by their no-VPN runs (starred in the paper).

    python -m analysis.make_phash_figures --out out/phash
"""
import argparse
import os

import pandas as pd

from analysis import plots


def country_slug(country: str) -> str:
    return country.lower().replace(" ", "_")


def merged_phash_df(results_csv: str, novpn_map: dict[str, str]) -> pd.DataFrame:
    """Swap each country in novpn_map out of the main CSV for its no-VPN CSV."""
    main = pd.read_csv(results_csv)
    frames = [main[~main["Country"].isin(novpn_map.keys())]]
    for country, novpn_csv in novpn_map.items():
        novpn = pd.read_csv(novpn_csv)
        if list(main.columns) != list(novpn.columns):
            raise SystemExit(
                f"Column mismatch ({novpn_csv}):\n  main:  {list(main.columns)}\n"
                f"  novpn: {list(novpn.columns)}"
            )
        novpn_countries = set(novpn["Country"].unique())
        if novpn_countries != {country}:
            raise SystemExit(
                f"{novpn_csv} should contain only '{country}' rows, "
                f"found: {sorted(novpn_countries)}"
            )
        frames.append(novpn)
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--country", nargs="+", default=["Russia", "Saudi Arabia"],
                   help="One or more countries whose VPN rows to swap for their "
                        "no-VPN control (default: Russia, Saudi Arabia). Each is starred in the CDF titles.")
    p.add_argument("--results", default="results/Screenshots/phash_results.csv")
    p.add_argument("--novpn-dir", default="results/Screenshots",
                   help="Dir holding phash_<slug>_novpn.csv (default: results/Screenshots).")
    p.add_argument("--fotn", default="results/Screenshots/fotn_scores.csv")
    p.add_argument("--out", default="results/Screenshots")
    args = p.parse_args()

    countries = args.country
    slugs = [country_slug(c) for c in countries]

    novpn_map = {c: os.path.join(args.novpn_dir, f"phash_{s}_novpn.csv")
                 for c, s in zip(countries, slugs)}

    missing = [f"{c} -> {path}" for c, path in novpn_map.items() if not os.path.isfile(path)]
    if missing:
        raise SystemExit("Missing no-VPN CSV(s) — run analysis/phash.py first:\n  "
                         + "\n  ".join(missing))

    joined = "_".join(slugs)
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)

    merged = merged_phash_df(args.results, novpn_map)
    print(f"  {', '.join(countries)}: using the no-VPN crawl")

    merged_path = os.path.join(out_dir, f"phash_results_{joined}_novpn.csv")
    merged.to_csv(merged_path, index=False)

    # Full AUC table
    auc = plots.compute_auc_table(merged_path)
    auc_path = os.path.join(out_dir, "difference_areas_under_curve.csv")
    auc.to_csv(auc_path, index=False)

    # Table 3
    table3_path = os.path.join(out_dir, "table_3.csv")
    plots.save_paper_table(auc, args.fotn, table3_path)

    # Figures 6 and 7
    plots.save_freedom_trendlines(auc, args.fotn, out_dir)

    # Figures 8 and 9
    graphs_dir = os.path.join(out_dir, "phash_graphs")
    plots.save_phash_cdfs(merged_path, graphs_dir,
                          star_countries=set(countries))
    print(f"  wrote figures and tables -> {out_dir}/")


if __name__ == "__main__":
    main()

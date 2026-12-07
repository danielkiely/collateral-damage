import os
from typing import Optional

import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd

VANTAGE_COUNTRIES = {"Hong Kong", "Taiwan"}

EXCLUDED_COUNTRIES = {"Ethiopia"}

HIDDEN_COUNTRIES = VANTAGE_COUNTRIES | EXCLUDED_COUNTRIES

CDN_MAP = {
    "cloudflare": "Cloudflare",
    "cloudfront": "Amazon Cloudfront",
    "fastly": "Fastly",
}

CLOUD_MAP = {
    "gcp": "Google Cloud",
    "ec2": "Amazon EC2",
    "azure": "Azure",
}

CDN_COLORS = {
    "Cloudflare":        "#ff7f0e",  # orange
    "Fastly":            "#1f77b4",  # blue
    "Amazon Cloudfront": "#2ca02c",  # green
}

CLOUD_COLORS = {
    "Google Cloud": "#9467bd",  # purple
    "Amazon EC2":   "#8c564b",  # brown
    "Azure":        "#17becf",  # teal
}

CDN_MARKERS = {
    "Cloudflare":        "o",
    "Amazon Cloudfront": "^",
    "Fastly":            "s",
}

CLOUD_MARKERS = {
    "Google Cloud": "o",
    "Amazon EC2":   "s",
    "Azure":        "^",
}


def set_plot_options() -> None:
    """Global matplotlib styling used by every figure in the paper."""
    options = {
        "font.size": 12,
        "figure.figsize": (4, 4),
        "figure.dpi": 100.0,
        "figure.subplot.left": 0.20,
        "figure.subplot.right": 0.97,
        "figure.subplot.bottom": 0.20,
        "figure.subplot.top": 0.90,
        "grid.color": "0.1",
        "grid.linestyle": ":",
        "axes.grid": True,
        "axes.titlesize": "medium",
        "axes.labelsize": "medium",
        "axes.formatter.limits": (-4, 4),
        "xtick.labelsize": 12,
        "ytick.labelsize": 12,
        "lines.linewidth": 2.0,
        "lines.markeredgewidth": 0.5,
        "lines.markersize": 10,
        "legend.fontsize": 11,
        "legend.fancybox": False,
        "legend.shadow": False,
        "legend.borderaxespad": 0.5,
        "legend.numpoints": 1,
        "legend.handletextpad": 0.5,
        "legend.handlelength": 2.0,
        "legend.labelspacing": 0.75,
        "legend.markerscale": 1.0,
        "ps.useafm": True,
        "pdf.use14corefonts": True,
        "text.usetex": True,
    }
    for k, v in options.items():
        plt.rcParams[k] = v

    if "figure.max_num_figures" in plt.rcParams:
        plt.rcParams["figure.max_num_figures"] = 50
    if "figure.max_open_warning" in plt.rcParams:
        plt.rcParams["figure.max_open_warning"] = 50
    if "legend.ncol" in plt.rcParams:
        plt.rcParams["legend.ncol"] = 50


def _color_map_for(label_values) -> dict:
    if set(label_values) <= set(CDN_COLORS.keys()):
        return CDN_COLORS
    return CLOUD_COLORS


# ===== Web-objects bar charts (figures 2/3/4/5) =====================================

def _grouped_bar_percentage(df: pd.DataFrame, y_label: str, labelmap: dict, totals) -> plt.Figure:
    counts = df.groupby(["country", "service"]).size().unstack(fill_value=0)
    percentages = counts.div(totals, axis=0) * 100
    percentages = percentages.reindex(labelmap.keys(), axis=1).rename(columns=labelmap)
    percentages.index = percentages.index.str.replace("United Arab Emirates", "UAE")

    color_map = _color_map_for(percentages.columns)

    ax = percentages.plot(
        kind="bar",
        figsize=(12, 6),
        rot=45,
        ylabel=y_label,
        xlabel="",
        legend=False,
        color=[color_map[c] for c in percentages.columns],
    )
    for lab in ax.get_xticklabels():
        lab.set_rotation_mode("anchor")
        lab.set_ha("right")
        lab.set_va("top")
    ax.yaxis.set_major_formatter(mticker.PercentFormatter(decimals=1))
    plt.tight_layout()
    return ax.figure


def figure_webobjs_per_provider(df: pd.DataFrame, mode: str) -> Optional[plt.Figure]:
    """% of web objects per country hosted by each provider (CDN or Cloud)."""
    set_plot_options()
    totals = df.groupby("country").size()
    labelmap = CDN_MAP if mode == "cdn" else CLOUD_MAP if mode == "cloud" else None
    if labelmap is None:
        return None
    return _grouped_bar_percentage(df, r"Percentage of Web Objects (\%)", labelmap, totals)


def figure_domains_per_provider(df: pd.DataFrame, mode: str) -> Optional[plt.Figure]:
    """% of unique domains per country with at least one object on each provider."""
    set_plot_options()
    totals = df.groupby("country")["domain"].nunique()
    df_unique = df.drop_duplicates(subset=["country", "domain", "service"])
    labelmap = CDN_MAP if mode == "cdn" else CLOUD_MAP if mode == "cloud" else None
    if labelmap is None:
        return None
    return _grouped_bar_percentage(df_unique, r"Percentage of Domains (\%)", labelmap, totals)


def save_legend(mode: str) -> Optional[plt.Figure]:
    """Standalone horizontal legend for the bar charts."""
    set_plot_options()
    if mode == "cdn":
        labelmap, colors = CDN_MAP, CDN_COLORS
    elif mode == "cloud":
        labelmap, colors = CLOUD_MAP, CLOUD_COLORS
    else:
        return None

    labels = list(labelmap.values())
    fig, ax = plt.subplots(figsize=(6, 1.5))
    ax.axis("off")
    for lbl in labels:
        ax.plot([], [], color=colors[lbl], linewidth=2, label=lbl)
    ax.legend(loc="center", ncol=len(labels), frameon=False, handlelength=2, columnspacing=1)
    fig.tight_layout()
    return fig


# ===== pHash CDFs (figures 8/9) =====================================================

def cdf_area_normalized(data1, data2) -> float:
    a = np.asarray(data1, dtype=float)
    b = np.asarray(data2, dtype=float)
    a = a[np.isfinite(a)]
    b = b[np.isfinite(b)]
    n1, n2 = len(a), len(b)
    if n1 == 0 or n2 == 0:
        return float("nan")
    a.sort()
    b.sort()
    x = np.unique(np.concatenate([a, b]))
    if x.size < 2:
        return 0.0
    F1 = np.searchsorted(a, x[:-1], side="right") / n1
    F2 = np.searchsorted(b, x[:-1], side="right") / n2
    widths = np.diff(x)
    area = np.sum(np.abs(F1 - F2) * widths)
    data_range = x[-1] - x[0]
    return area / data_range if data_range > 0 else 0.0


def plot_cdf(ax, data_array, label, color=None) -> None:
    sorted_scores = np.sort(data_array)
    cdf = np.arange(1, len(sorted_scores) + 1) / len(sorted_scores)
    ax.plot(sorted_scores, cdf, label=label, color=color, alpha=0.7)


def _provider_columns(df: pd.DataFrame) -> list[str]:
    """Provider columns in the phash CSV — anything that isn't an identifier."""
    skip = {"Country", "Screenshot", "pHashDifference_baseline"}
    return [c for c in df.columns if c not in skip]


def save_phash_cdfs(input_csv: str, output_folder: str,
                    star_countries: set[str] | None = None,
                    only_countries: set[str] | None = None) -> None:
    star_countries = star_countries or set()
    df = pd.read_csv(input_csv)
    df = df[~df["Country"].isin(HIDDEN_COUNTRIES)]
    os.makedirs(output_folder, exist_ok=True)
    countries = df["Country"].unique()
    if only_countries is not None:
        countries = [c for c in countries if c in only_countries]
    available = set(_provider_columns(df))

    for country in countries:
        country_df = df[df["Country"] == country]
        for mode, labelmap, colors in (
            ("CDN", CDN_MAP, CDN_COLORS),
            ("Cloud", CLOUD_MAP, CLOUD_COLORS),
        ):
            providers_present = [p for p in labelmap if p in available]
            if not providers_present:
                continue  # nothing to compare against baseline yet for this group
            set_plot_options()
            fig, ax = plt.subplots()
            plot_cdf(ax, country_df["pHashDifference_baseline"].astype(int).values,
                     label="Baseline", color="grey")
            for provider in providers_present:
                label = labelmap[provider]
                plot_cdf(ax, country_df[provider].astype(int).values,
                         label=label, color=colors[label])
            ax.axvline(x=64, linestyle="dotted", color="red", linewidth=2, alpha=0.7)
            ax.set_title(f"{country}*" if country in star_countries else str(country))
            ax.set_xlabel("pHash Difference")
            ax.set_ylabel("Empirical CDF")
            ax.legend(loc="lower right", fontsize=11)
            ax.set_xlim(0, 70)
            ax.set_ylim(0, 1)
            fig.savefig(os.path.join(output_folder, f"{country}_{mode}.pdf"),
                        format="pdf", bbox_inches="tight")
            plt.close(fig)


def compute_auc_table(phash_csv: str) -> pd.DataFrame:
    """Per-country AUC between provider CDF and baseline CDF, one column per provider."""
    df = pd.read_csv(phash_csv)
    df = df[~df["Country"].isin(HIDDEN_COUNTRIES)]
    providers = _provider_columns(df)
    rows = []
    for country in df["Country"].unique():
        sub = df[df["Country"] == country]
        baseline = sub["pHashDifference_baseline"].to_numpy()
        row = {"Country": country}
        for prov in providers:
            row[prov] = cdf_area_normalized(baseline, sub[prov].to_numpy())
        rows.append(row)
    return pd.DataFrame(rows, columns=["Country"] + providers)


# ===== Freedom on the Net trendlines ================================================

def _plot_freedom_trend(auc_df: pd.DataFrame, fotn_df: pd.DataFrame, mode: str) -> plt.Figure:
    """Scatter (FOTN score, AUC) + linear trendline per provider, for CDN or Cloud."""
    set_plot_options()
    if mode == "cdn":
        labelmap, colors, markers = CDN_MAP, CDN_COLORS, CDN_MARKERS
        ylabel = r"$\Delta$ AUC when blocking CDN vs Baseline"
    elif mode == "cloud":
        labelmap, colors, markers = CLOUD_MAP, CLOUD_COLORS, CLOUD_MARKERS
        ylabel = r"$\Delta$ AUC when blocking Cloud vs Baseline"
    else:
        raise ValueError(f"unknown mode: {mode}")

    merged = auc_df.merge(fotn_df, on="Country", how="inner")
    fig, ax = plt.subplots(figsize=(8, 6))
    for provider, label in labelmap.items():
        if provider not in merged.columns:
            continue
        x = merged["freedom_on_the_net_score"]
        y = merged[provider]
        ax.scatter(x, y, s=50, alpha=0.7, label=label,
                   color=colors[label], marker=markers[label])
    ax.set_xlabel("Freedom on the Net Score")
    ax.set_ylabel(ylabel)
    ax.legend(title="Provider")
    return fig


def save_freedom_trendlines(auc_df: pd.DataFrame, fotn_csv: str, output_dir: str) -> None:
    fotn_df = pd.read_csv(fotn_csv)
    os.makedirs(output_dir, exist_ok=True)
    for mode, labelmap, fname in (
        ("cdn", CDN_MAP, "cdn_freedom_trend.pdf"),
        ("cloud", CLOUD_MAP, "cloud_freedom_trend.pdf"),
    ):
        if not any(p in auc_df.columns for p in labelmap):
            continue  # no providers from this group in the results yet
        fig = _plot_freedom_trend(auc_df, fotn_df, mode)
        fig.savefig(os.path.join(output_dir, fname), format="pdf", bbox_inches="tight")
        plt.close(fig)


# Table 3: country, freedom_on_the_net_score, then one column per provider AUC.
# "United Arab Emirates" is shortened to "UAE" to match the paper's rendering.
PAPER_COUNTRY_RENAME = {"United Arab Emirates": "UAE"}


def save_paper_table(auc_df: pd.DataFrame, fotn_csv: str, output_path: str) -> None:
    fotn_df = pd.read_csv(fotn_csv)
    merged = auc_df.merge(fotn_df, on="Country", how="inner")
    providers = [c for c in auc_df.columns if c != "Country"]
    merged = merged[["Country", "freedom_on_the_net_score"] + providers]
    merged["Country"] = merged["Country"].replace(PAPER_COUNTRY_RENAME)
    merged.to_csv(output_path, index=False)

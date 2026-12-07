import argparse
import csv
import ipaddress
import os

import pandas as pd

from analysis import plots

PROVIDER_TO_SERVICE = {
    "cloudflare": "cloudflare",
    "fastly": "fastly",
    "googlecloud": "gcp",
    "azure": "azure",
}

IP_CSV_DIR = "external-data/ip_lists/csv-files"


def _load_networks(*csv_paths):
    v4, v6 = [], []
    for path in csv_paths:
        if not os.path.exists(path):
            continue
        with open(path) as f:
            reader = csv.reader(f)
            next(reader, None)  # header
            for row in reader:
                if not row:
                    continue
                net = ipaddress.ip_network(row[0])
                (v4 if net.version == 4 else v6).append(net)
    return v4, v6


def _in_any(ip_str: str, v4_nets, v6_nets) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    nets = v4_nets if ip.version == 4 else v6_nets
    return any(ip in n for n in nets)


def add_service_column(df: pd.DataFrame) -> pd.DataFrame:
    ec2_v4, ec2_v6 = _load_networks(
        os.path.join(IP_CSV_DIR, "ec2_ip_v4.csv"),
        os.path.join(IP_CSV_DIR, "ec2_ip_v6.csv"),
    )
    cf_v4, cf_v6 = _load_networks(
        os.path.join(IP_CSV_DIR, "cloudfront_ip_v4.csv"),
        os.path.join(IP_CSV_DIR, "cloudfront_ip_v6.csv"),
    )

    def classify(row):
        prov = row["provider"]
        if prov in PROVIDER_TO_SERVICE:
            return PROVIDER_TO_SERVICE[prov]
        if prov == "aws":
            ip = row["ip"]
            if _in_any(ip, cf_v4, cf_v6):
                return "cloudfront"
            if _in_any(ip, ec2_v4, ec2_v6):
                return "ec2"
            return ""
        return ""

    df = df.copy()
    df["service"] = df.apply(classify, axis=1)
    return df


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", default="scratch/main/web_objects.csv")
    p.add_argument("--out", default="results/WebObjects/")
    args = p.parse_args()

    os.makedirs(args.out, exist_ok=True)
    df = pd.read_csv(args.input)
    # Hong Kong and Taiwan are only vantages for China; Ethiopia is not in the paper.
    df = df[~df["country"].isin(plots.HIDDEN_COUNTRIES)]
    df = add_service_column(df)

    savefig_kw = dict(bbox_inches="tight", pad_inches=0)
    plots.figure_webobjs_per_provider(df, "cdn").savefig(
        os.path.join(args.out, "webobjs_cdn.pdf"), **savefig_kw)
    plots.figure_webobjs_per_provider(df, "cloud").savefig(
        os.path.join(args.out, "webobjs_cloud.pdf"), **savefig_kw)
    plots.figure_domains_per_provider(df, "cdn").savefig(
        os.path.join(args.out, "domains_cdn.pdf"), **savefig_kw)
    plots.figure_domains_per_provider(df, "cloud").savefig(
        os.path.join(args.out, "domains_cloud.pdf"), **savefig_kw)
    plots.save_legend("cdn").savefig(
        os.path.join(args.out, "legend_cdn.pdf"), **savefig_kw)
    plots.save_legend("cloud").savefig(
        os.path.join(args.out, "legend_cloud.pdf"), **savefig_kw)

    print(f"  wrote figures -> {args.out}/")


if __name__ == "__main__":
    main()

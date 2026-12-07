"""
Randomly sample N domains per country row from domains.csv.
"""

import csv
import random
import argparse


def sample_domains(input_file: str, output_file: str, n: int, seed: int = None) -> None:
    if seed is not None:
        random.seed(seed)

    with open(input_file, newline='') as f:
        rows = [(r[0], r[1:]) for r in csv.reader(f) if r]

    seen: dict[frozenset, list] = {}
    sampled_rows = []
    dropped = []
    for label, domains in rows:
        key = frozenset(domains)
        if key in seen:
            dropped.append(label)
            continue
        seen[key] = random.sample(domains, min(n, len(domains)))
        sampled_rows.append((label, seen[key]))

    with open(output_file, 'w', newline='') as f:
        writer = csv.writer(f)
        for label, domains in sampled_rows:
            writer.writerow([label] + domains)

    # Report
    total_in = sum(len(d) for _, d in rows)
    total_out = sum(len(d) for _, d in sampled_rows)
    for label, samp in sampled_rows:
        print(f"  {label}: {len(samp)}")
    for label in dropped:
        print(f"  {label}: dropped (duplicate domain list)")
    print(f"\n{len(rows)} rows in, {len(sampled_rows)} rows out, {total_in} -> {total_out} domains written to {output_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sample N domains per row from domains.csv")
    parser.add_argument("-i", "--input", required=True, metavar="FILE")
    parser.add_argument("-o", "--output", required=True, metavar="FILE")
    parser.add_argument("-n", "--count", type=int, default=100, metavar="N",
                        help="Domains to sample per country (default: 100)")
    parser.add_argument("--seed", type=int, default=None, metavar="INT",
                        help="Random seed for reproducibility")
    args = parser.parse_args()
    sample_domains(args.input, args.output, args.count, args.seed)

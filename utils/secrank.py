import csv
from typing import Optional

import pandas as pd
import socket
from tqdm import tqdm
import argparse

SECRANK_COUNTRIES = ('China', 'Taiwan', 'Hong Kong')

def process_secrank(infile, outfile):
    df = pd.read_csv(infile, sep='\t', header=None, names=['domain', 'count', 'rank'])
    domains = []
    unreachable_count = 0
    pbar = tqdm(total=1000, desc='Valid domains', leave=True)

    with open('unreachable_domains.txt', 'w') as logf:
        for domain in df['domain'].tolist():
            if len(domains) == 1000:
                break
            scheme = detect_scheme(domain) or detect_scheme(f'www.{domain}')
            if scheme:
                domains.append(f'{scheme}://{domain}')
                pbar.update(1)
            else:
                logf.write(f'{domain}\n')
                unreachable_count += 1

    with open(outfile, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        for country in SECRANK_COUNTRIES:
            writer.writerow([f'{country} secrank', *domains])
    print(f'wrote {len(domains)} domains across {len(SECRANK_COUNTRIES)} rows; '
          f'{unreachable_count} domains were unreachable')

def detect_scheme(domain: str, timeout: float = 1.5) -> Optional[str]:
    try:
        socket.setdefaulttimeout(timeout)
        socket.create_connection((domain, 443)).close()
        return 'https'
    except Exception:
        pass
    try:
        socket.create_connection((domain, 80)).close()
        return 'http'
    except Exception:
        return None


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('-i', '--infile', required=True,
                        help='Raw SecRank TSV (domain\\tcount\\trank)')
    parser.add_argument('-o', '--outfile', required=True,
                        help='Output CSV (one row per country in SECRANK_COUNTRIES)')

    args = parser.parse_args()
    process_secrank(args.infile, args.outfile)
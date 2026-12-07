import argparse
import csv
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent

COUNTRIES = {
    'ae': 'United Arab Emirates', 'az': 'Azerbaijan', 'bh': 'Bahrain', 'by': 'Belarus',
    'cn': 'China', 'eg': 'Egypt', 'et': 'Ethiopia', 'hk': 'Hong Kong', 'kz': 'Kazakhstan',
    'pk': 'Pakistan', 'ru': 'Russia', 'rw': 'Rwanda', 'sa': 'Saudi Arabia', 'th': 'Thailand',
    'tr': 'Turkey', 'tw': 'Taiwan', 'uz': 'Uzbekistan', 've': 'Venezuela', 'vn': 'Vietnam'
}

def combine(date, outfile):
    with open(outfile, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        for code, country_name in COUNTRIES.items():
            df = pd.read_csv(ROOT / 'external-data' / 'CrUX' / f'{date}_{code}.csv')
            domains = df[df['rank'] == 1000]['origin'].tolist()
            domains.insert(0, country_name)
            writer.writerow(domains)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('-d', '--date', required=True, help='CrUX data date, e.g. 202603')
    parser.add_argument('-o', '--output', required=True, help='Output domains CSV file')
    args = parser.parse_args()

    combine(args.date, args.output)

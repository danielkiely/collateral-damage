"""
Rerun of the May DNS/ASN validation with residential RIPE Atlas probes.

For each country:
- Connect the VPN and check that traffic leaves from the exit, not the host.
- For each of the country's domains from the May run, start an sslcert measurement on the
  country's residential probes (external-data/validation/residential_probes.json).
- Resolve the same domain through the VPN, back to back with the measurement.

  python core/validate_dns.py kickoff [-c Turkey ...]   # needs RIPE_API_KEY; connects VPNs itself
  python core/validate_dns.py collect
"""

import argparse
import csv
import json
import logging
import os
import time
from collections import defaultdict
from typing import Dict, List

import atlas
import vpn
from validation_common import REPO, RIPE_RESULTS, hostname, resolve

PROBES = os.path.join(REPO, 'external-data', 'validation', 'residential_probes.json')
OUT_DIR = os.path.join(REPO, 'scratch', 'validation', 'dns')
FIELDS = ['country', 'domain', 'hostname', 'measurement_id', 'vpn_ip', 'exit_ip', 'created']


def _now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def may_domains() -> Dict[str, List[str]]:
    """Every domain each country had in the May run, in file order."""
    out: Dict[str, List[str]] = defaultdict(list)
    with open(RIPE_RESULTS, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            out[row['country']].append(row['domain'])
    return out


def kickoff(countries: List[str], out_dir: str, api_key: str, limit: int = 0) -> None:
    probes = {c: [p['id'] for p in v['probes']] for c, v in json.load(open(PROBES)).items()}
    domains = may_domains()
    path, done_path = os.path.join(out_dir, 'measurements.csv'), os.path.join(out_dir, 'measurements.csv.done')
    if not os.path.exists(path):
        with open(path, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(FIELDS)
    done = set(open(done_path).read().split('\n')) if os.path.exists(done_path) else set()
    with open(path, newline='', encoding='utf-8') as f:
        started = {(r['country'], r['domain']) for r in csv.DictReader(f) if r['measurement_id']}

    host_ip = vpn.get_ip()
    if not host_ip:
        raise SystemExit('validate_dns: cannot determine the host IP before connecting')
    for country in countries:
        if country in done:
            logging.info(f'validate_dns: {country} already done, skipping')
            continue
        try:
            ok, _ = vpn.connect(country)
            exit_ip = vpn.get_ip() if ok else None
            if not exit_ip or exit_ip == host_ip:
                logging.error(f'[COUNTRY ABORT] {country}: exit IP {exit_ip} (host {host_ip})')
                continue
            todo = [d for d in domains[country][:limit or None] if (country, d) not in started]
            failed = 0
            for domain in todo:
                host = hostname(domain)
                mid = atlas.create_sslcert(host, probes[country], api_key, None,
                                           f'VPN validation DNS rerun {country} {host}')
                failed += mid is None
                # Written per row so a crash never loses a paid-for measurement.
                with open(path, 'a', newline='', encoding='utf-8') as f:
                    csv.writer(f).writerow([country, domain, host, mid, resolve(host), exit_ip, _now()])
            end_ip = vpn.get_ip()
            if end_ip != exit_ip:
                logging.error(f'[COUNTRY ABORT] {country}: exit IP changed from {exit_ip} to {end_ip}; '
                              f'not marked done, check its rows before using them')
                continue
            with open(done_path, 'a', encoding='utf-8') as f:
                f.write(country + '\n')
            logging.info(f'validate_dns: {country} via {exit_ip}: {len(todo)} domains, {failed} failed to start')
        except Exception as e:  # pylint: disable=broad-exception-caught
            logging.exception(f'[COUNTRY ABORT] {country}: {e}')
        finally:
            vpn.disconnect(country)


def collect(out_dir: str) -> None:
    with open(os.path.join(out_dir, 'measurements.csv'), newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['measurement_id']]
    with open(os.path.join(out_dir, 'results.jsonl'), 'w', encoding='utf-8') as out:
        for r in rows:
            for res in atlas.get_results(int(r['measurement_id'])):
                out.write(json.dumps({'measurement_id': r['measurement_id'], 'result': res}) + '\n')
    logging.info(f'validate_dns.collect(): {len(rows)} measurements')


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('step', choices=['kickoff', 'collect'])
    p.add_argument('-c', '--countries', nargs='+', help='default: every country in residential_probes.json')
    p.add_argument('-o', '--out-dir', default=OUT_DIR)
    p.add_argument('-l', '--log', default=None)
    p.add_argument('--limit', type=int, default=0, help='first N domains per country (smoke test)')
    args = p.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s',
                        filename=args.log or os.path.join(args.out_dir, 'validate_dns.log'))
    if args.step == 'kickoff':
        kickoff(args.countries or sorted(json.load(open(PROBES))), args.out_dir, os.environ['RIPE_API_KEY'], args.limit)
    else:
        collect(args.out_dir)


if __name__ == '__main__':
    main()

"""
TLS certificate comparison between a VPN exit and in-country RIPE Atlas probes.

For each country, compares the leaf certificate fetched through the VPN with those fetched
by the country's probes. Countries with fewer than 30 comparable domains are topped up with
the next domains in ranked_domains.csv.
"""

import argparse
import csv
import hashlib
import json
import logging
import os
import random
import time
from collections import defaultdict
from typing import Dict, List, Optional

import atlas
import certs
import vpn
from validation_common import (COUNTRIES, DOMAINS_CSV, RIPE_RESULTS, SEED, VALIDATION_DATA, hostname, load_domains,
                               probe_ids, resolve)

RANKED_CSV = os.path.join(VALIDATION_DATA, "ranked_domains.csv")
TARGET = 30

MEASUREMENT_FIELDS = ['country', 'domain', 'hostname', 'measurement_id', 'created']
RESULT_FIELDS = ['country', 'rank', 'in_sample', 'source', 'domain', 'dst_ip', 'sha256', 'serial', 'spki_sha256', 'issuer',
                 'san_hash', 'match_level', 'serial_match', 'key_match', 'issuer_match', 'issuer_org_match']
SUMMARY_FIELDS = ['country', 'exit_ip', 'tried', 'comparable', 'no_vpn_cert', 'no_probe_cert', 'sample', 'vpn_certs', 'exact', 'equivalent',
                  'mismatch', 'exact_rate', 'pass_rate', 'serial_match', 'key_match', 'issuer_match',
                  'all_three_match', 'issuer_org_match', 'differing_domains', 'other_issuer_org_domains', 'note']


def _now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def rank_domains(sample: str = DOMAINS_CSV, ripe_results: str = RIPE_RESULTS, out: str = RANKED_CSV,
                 seed: int = SEED) -> None:
    """Per country: the validation domains, then the rest of the May sample, shuffled."""
    first = load_domains(sample)
    pool: Dict[str, set] = defaultdict(set)
    for row in _read_csv(ripe_results):
        if row['fail_code'] == '0':
            pool[row['country']].add(row['domain'])
    rng = random.Random(seed)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['country', 'rank', 'domain'])
        for country in COUNTRIES:
            rest = sorted(pool[country] - set(first[country]))
            rng.shuffle(rest)
            writer.writerows([country, i + 1, d] for i, d in enumerate(first[country] + rest))
    logging.info(f"validate_tls.rank_domains(): wrote {out}")


def load_ranked(path: str = RANKED_CSV) -> Dict[str, List[str]]:
    ranked: Dict[str, List[str]] = defaultdict(list)
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            ranked[row['country']].append(row['domain'])
    return ranked


def _read_csv(path: str) -> List[dict]:
    if not os.path.exists(path):
        return []
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def next_batch(ranked: List[str], tried: int, comparable: Optional[int], target: int = TARGET) -> List[str]:
    """The first `target` domains, or the next ones needed to reach `target` comparable."""
    need = target if not tried else target - (comparable or 0)
    return ranked[tried:tried + max(need, 0)]


def kickoff(countries: List[str], ranked: Dict[str, List[str]], measurements_file: str, summary_file: str,
            vpn_file: str, api_key: str, bill_to: str, resume: bool, wait_timeout: int, vpn_side: bool,
            host_ip: Optional[str]) -> None:
    if not resume or not os.path.exists(measurements_file):
        with open(measurements_file, 'w', newline='', encoding='utf-8') as f:
            csv.writer(f).writerow(MEASUREMENT_FIELDS)
    measured = _read_csv(measurements_file)
    summary = {r['country']: r for r in _read_csv(summary_file)}

    for country in countries:
        order = {d: i + 1 for i, d in enumerate(ranked.get(country, []))}
        tried = max((order.get(m['domain'], 0) for m in measured if m['country'] == country), default=0)
        comparable = None
        if tried:
            s = summary.get(country)
            if not s or int(s['tried']) != tried:
                logging.error(f"validate_tls.kickoff(): {country}: summary missing or stale; run collect and analyze first")
                continue
            comparable = int(s['comparable'])
        batch = next_batch(ranked.get(country, []), tried, comparable)
        probes = probe_ids(country)
        if not probes or not batch:
            logging.info(f"validate_tls.kickoff(): nothing to do for {country}: {len(probes)} probes, "
                         f"{tried} tried, {comparable} comparable, {len(batch)} to measure")
            continue
        hostnames = [(tried + i + 1, d, hostname(d)) for i, d in enumerate(batch)]

        exit_ip = None
        if vpn_side:
            exit_ip = vpn.get_ip()
            if not exit_ip or (host_ip and exit_ip == host_ip):
                logging.error(f"validate_tls.kickoff(): {country}: exit IP {exit_ip} equals host IP; VPN not routing")
                continue

        # Probe and VPN sides back to back.
        atlas.wait_for_capacity(api_key, len(hostnames))
        rows = []
        for _, domain, host in hostnames:
            mid = atlas.create_sslcert(host, probes, api_key, bill_to, f"VPN validation certs {country} {host}")
            if mid is None:
                logging.error(f"validate_tls.kickoff(): failed to create sslcert for {host} ({country})")
                continue
            rows.append([country, domain, host, mid, _now()])
            # Written per row so an interrupted batch keeps its measurement IDs.
            with open(measurements_file, 'a', newline='', encoding='utf-8') as f:
                csv.writer(f).writerow(rows[-1])

        if vpn_side:
            with open(vpn_file, 'a', encoding='utf-8') as f:
                for _, domain, host in hostnames:
                    dst_ip = resolve(host)
                    pem = certs.fetch_leaf_pem(dst_ip, host) if dst_ip else None
                    f.write(json.dumps({'country': country, 'domain': domain, 'hostname': host,
                                        'exit_ip': exit_ip, 'dst_ip': dst_ip, 'created': _now(),
                                        'pem': pem}) + '\n')
            logging.info(f"validate_tls.kickoff(): {country} ({exit_ip}) VPN-side certificates done")

        meta = atlas.wait_for([r[3] for r in rows], timeout=wait_timeout, api_key=api_key)
        spent = sum(atlas.credits_spent(m) for m in meta.values())
        logging.info(f"validate_tls.kickoff(): {country} ranks {hostnames[0][0]}-{hostnames[-1][0]}: "
                     f"{len(rows)} sslcert measurements, {spent} credits")


def collect(measurements_file: str, atlas_file: str) -> None:
    with open(measurements_file, newline='', encoding='utf-8') as f:
        measurements = list(csv.DictReader(f))
    with open(atlas_file, 'w', encoding='utf-8') as out:
        for m in measurements:
            results = atlas.get_results(int(m['measurement_id']))
            if not results:
                logging.warning(f"validate_tls.collect(): no results for {m['measurement_id']} ({m['country']} {m['hostname']})")
            for r in results:
                out.write(json.dumps({'country': m['country'], 'domain': m['domain'], 'result': r}) + '\n')
    logging.info(f"validate_tls.collect(): wrote {atlas_file}")


def _read_jsonl(path: str) -> List[dict]:
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def _san_hash(info: Optional[dict]) -> str:
    return hashlib.sha256('\n'.join(info['sans']).encode()).hexdigest()[:16] if info else ''


def analyze(measurements_file: str, atlas_file: str, vpn_file: str, out_dir: str,
            ranked: Dict[str, List[str]], target: int = TARGET) -> None:
    # country -> domain -> source -> (dst_ip, cert info or None)
    certs_by: Dict[str, Dict[str, Dict[str, tuple]]] = defaultdict(lambda: defaultdict(dict))
    exit_ips: Dict[str, str] = {}
    for rec in _read_jsonl(atlas_file):
        r = rec['result']
        leaf = (r.get('cert') or [None])[0]
        certs_by[rec['country']][rec['domain']][str(r['prb_id'])] = (r.get('dst_addr'), certs.cert_info(leaf) if leaf else None)
    for rec in _read_jsonl(vpn_file):
        certs_by[rec['country']][rec['domain']]['vpn'] = (rec.get('dst_ip'), certs.cert_info(rec['pem']) if rec.get('pem') else None)
        if rec.get('exit_ip'):
            exit_ips[rec['country']] = rec['exit_ip']
    ranks: Dict[str, Dict[str, int]] = defaultdict(dict)
    for m in _read_csv(measurements_file):
        order = ranked.get(m['country'], [])
        ranks[m['country']][m['domain']] = order.index(m['domain']) + 1 if m['domain'] in order else len(order) + 1

    result_rows, summary_rows = [], []
    for country in sorted(ranks):
        levels, fields, differing, other_org = [], [], [], []
        comparable = no_vpn = no_probe = 0
        for domain, rank in sorted(ranks[country].items(), key=lambda kv: kv[1]):
            by_src = certs_by[country].get(domain, {})
            vpn_info = by_src.get('vpn', (None, None))[1]
            probe_infos = [info for src, (_, info) in by_src.items() if src != 'vpn']
            is_comparable = vpn_info is not None and any(probe_infos)
            comparable += is_comparable
            no_vpn += vpn_info is None
            no_probe += vpn_info is not None and not any(probe_infos)
            in_sample = is_comparable and comparable <= target
            for src, (dst_ip, info) in sorted(by_src.items()):
                level = fm = None
                if src == 'vpn' and in_sample:
                    level = certs.match_level(info, probe_infos)
                    fm = certs.field_matches(info, probe_infos)
                    levels.append(level)
                    if fm is not None:
                        fields.append(fm)
                        if not all(fm[f] for f in ('serial', 'spki_sha256', 'issuer')):
                            differing.append(domain)
                        if not fm['issuer_org']:
                            other_org.append(domain)
                result_rows.append({'country': country, 'rank': rank, 'in_sample': in_sample, 'source': src,
                                    'domain': domain, 'dst_ip': dst_ip,
                                    **{k: (info or {}).get(k, '') for k in ('sha256', 'serial', 'spki_sha256', 'issuer')},
                                    'san_hash': _san_hash(info), 'match_level': level,
                                    'serial_match': fm['serial'] if fm else None,
                                    'key_match': fm['spki_sha256'] if fm else None,
                                    'issuer_match': fm['issuer'] if fm else None,
                                    'issuer_org_match': fm['issuer_org'] if fm else None})
        scored = [l for l in levels if l is not None]
        n = len(scored)
        summary = {'country': country, 'exit_ip': exit_ips.get(country, ''), 'tried': max(ranks[country].values()),
                   'comparable': comparable, 'no_vpn_cert': no_vpn, 'no_probe_cert': no_probe, 'sample': n,
                   'vpn_certs': sum(1 for by_src in certs_by[country].values() if by_src.get('vpn', (None, None))[1]),
                   'exact': scored.count(certs.EXACT),
                   'equivalent': scored.count(certs.EQUIVALENT), 'mismatch': scored.count(certs.MISMATCH),
                   'exact_rate': round(scored.count(certs.EXACT) / n, 3) if n else None,
                   'pass_rate': round(sum(l in (certs.EXACT, certs.EQUIVALENT) for l in scored) / n, 3) if n else None}
        nf = len(fields)
        summary.update({
            'serial_match': f"{sum(f['serial'] for f in fields)}/{nf}",
            'key_match': f"{sum(f['spki_sha256'] for f in fields)}/{nf}",
            'issuer_match': f"{sum(f['issuer'] for f in fields)}/{nf}",
            'all_three_match': f"{sum(all(f[k] for k in ('serial', 'spki_sha256', 'issuer')) for f in fields)}/{nf}",
            'issuer_org_match': f"{sum(f['issuer_org'] for f in fields)}/{nf}",
            'differing_domains': ' '.join(differing),
            'other_issuer_org_domains': ' '.join(other_org),
        })
        if not any('vpn' in by_src for by_src in certs_by[country].values()):
            summary['note'] = 'no VPN-side certificates (probes only)'
        summary_rows.append(summary)

    for name, fields, rows in (('tls_results.csv', RESULT_FIELDS, result_rows),
                               ('tls_summary.csv', SUMMARY_FIELDS, summary_rows)):
        with open(os.path.join(out_dir, name), 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
    logging.info(f"validate_tls.analyze(): wrote tls_results.csv and tls_summary.csv in {out_dir}")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    parser = argparse.ArgumentParser(description="VPN validation: TLS certificate comparison")
    parser.add_argument("-l", "--log-file", required=True, metavar="FILE")
    parser.add_argument("-o", "--out-dir", required=True, metavar="DIR")
    sub = parser.add_subparsers(dest='cmd', required=True)
    sub.add_parser('rank', help="Write ranked_domains.csv")

    kp = sub.add_parser('kickoff', help="Fetch certificates via Atlas and the connected VPN")
    kp.add_argument("-c", "--countries", nargs='+', required=True, metavar="COUNTRY")
    kp.add_argument("-k", "--api-key", default=os.environ.get("RIPE_API_KEY"), metavar="KEY")
    kp.add_argument("--bill-to", default=os.environ.get("RIPE_BILL_TO"), metavar="EMAIL",
                    help="Atlas account to bill (default: the key's owner)")
    kp.add_argument("--probes-only", action='store_true', help="Atlas side only")
    kp.add_argument("--host-ip", metavar="IP", help="Abort if the exit IP equals this IP")
    kp.add_argument("--wait-timeout", type=int, default=300, metavar="SECONDS")
    kp.add_argument("--resume", action='store_true')
    kp.add_argument("--connect", action='store_true', help="Connect the country's VPN first, disconnect after")
    sub.add_parser('collect', help="Fetch Atlas results")
    sub.add_parser('analyze', help="Compare certificates per country")

    args = parser.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    fh = logging.FileHandler(args.log_file)
    fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    logging.getLogger().addHandler(fh)
    if args.cmd == 'analyze':  # quiet on the console; the log file still gets INFO
        logging.getLogger().handlers[0].setLevel(logging.WARNING)

    measurements = os.path.join(args.out_dir, 'tls_measurements.csv')
    vpn_file = os.path.join(args.out_dir, 'tls_vpn.jsonl')
    atlas_file = os.path.join(args.out_dir, 'tls_atlas.jsonl')
    summary_file = os.path.join(args.out_dir, 'tls_summary.csv')

    if args.cmd == 'rank':
        rank_domains()
    elif args.cmd == 'kickoff':
        if not args.api_key:
            parser.error("RIPE Atlas API key required: pass -k/--api-key or set RIPE_API_KEY")
        unknown = [c for c in args.countries if c not in COUNTRIES]
        if unknown:
            parser.error(f"unknown countries: {unknown}")
        if not args.probes_only and len(args.countries) != 1:
            parser.error("the VPN side needs exactly one -c COUNTRY (the connected VPN); or use --probes-only")
        if args.connect and not vpn.connect(args.countries[0])[0]:
            parser.exit(1, f"could not connect the VPN for {args.countries[0]}\n")
        try:
            kickoff(args.countries, load_ranked(), measurements, summary_file, vpn_file, args.api_key, args.bill_to,
                    args.resume, args.wait_timeout, not args.probes_only, args.host_ip)
        finally:
            if args.connect:
                vpn.disconnect(args.countries[0])
    elif args.cmd == 'collect':
        collect(measurements, atlas_file)
    else:
        analyze(measurements, atlas_file, vpn_file, args.out_dir, load_ranked())


if __name__ == "__main__":
    main()

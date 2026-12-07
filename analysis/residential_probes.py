"""Rerun of the RIPE validations on probes in residential (access ISP) networks.

Probe class:
- From ASdb (asdb.stanford.edu, account needed, not included; rerun/rwanda fall back to
  the labels saved in probes.csv).
- Combined with the probe's RIPE user tags.
- Residential: ASdb lists the AS as an ISP with no hosting label, and the probe has no datacenter RIPE tag.

  python analysis/residential_probes.py select         # residential probes for the reruns
  python analysis/residential_probes.py rerun RIB.dat  # analyze the DNS rerun (results/Ripe/rerun/)
  python analysis/residential_probes.py rwanda RIB.dat # Rwanda's original run (no longer rerunnable)

RIBs: external-data/asn_20261104.dat (rerun), external-data/asn_20260529.dat (rwanda).
"""
import argparse
import collections
import csv
import gzip
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pyasn

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RIPE_DIR = os.path.join(REPO, 'results', 'Ripe')
CACHE = os.path.join(REPO, 'scratch', 'residential')
ASDB = os.path.join(REPO, '2026-03_categorized_ases.csv')

ATLAS = 'https://atlas.ripe.net/api/v2'
HOSTING = {'Hosting and Cloud Provider', 'Hosting, Cloud Provider, Data Center, Server Colocation'}
ACCESS = {'Internet Service Provider (ISP)'}
DC_TAGS = ('datacent', 'data-cent', 'datacenter', 'colo', 'cloud', 'vps', 'hosting', 'server')
CC = {'United Arab Emirates': 'AE', 'Azerbaijan': 'AZ', 'Bahrain': 'BH', 'Belarus': 'BY', 'Egypt': 'EG',
      'Kazakhstan': 'KZ', 'Pakistan': 'PK', 'Russia': 'RU', 'Rwanda': 'RW', 'Saudi Arabia': 'SA',
      'Thailand': 'TH', 'Turkey': 'TR', 'Uzbekistan': 'UZ', 'Venezuela': 'VE', 'Vietnam': 'VN', 'China': 'CN'}
PROBE_FIELDS = ['probe_id', 'country', 'asn', 'as_name', 'class', 'asdb_labels', 'user_tags']


def get_json(url, key=None):
    headers = {'Authorization': f'Key {key}'} if key else {}
    for attempt in range(4):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=120))
        except Exception:  # pylint: disable=broad-exception-caught
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def cached(name, fn):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        return json.load(open(path))
    os.makedirs(CACHE, exist_ok=True)
    data = fn()
    json.dump(data, open(path, 'w'))
    return data


def fetch_probes(ids):
    out = {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), 200):
        url = (f'{ATLAS}/probes/?id__in={",".join(map(str, ids[i:i + 200]))}'
               '&page_size=500&fields=id,asn_v4,country_code,tags')
        while url:
            page = get_json(url)
            out.update({str(p['id']): p for p in page['results']})
            url = page['next']
    return out


def as_names(asns):
    def one(a):
        return str(a), get_json(f'https://stat.ripe.net/data/as-overview/data.json?resource=AS{a}')['data']['holder']
    with ThreadPoolExecutor(8) as ex:
        return dict(ex.map(one, sorted(set(asns))))


def load_asdb():
    """ASN -> ASdb labels. Without the ASdb CSV, use the labels saved in probes.csv."""
    out = {}
    if not os.path.exists(ASDB):
        for d in (RERUN_DIR, RWANDA_DIR):
            for r in csv.DictReader(open(os.path.join(d, 'probes.csv'))):
                if r['asdb_labels']:
                    out[int(r['asn'])] = set(r['asdb_labels'].split(';'))
        return out
    for row in csv.reader(open(ASDB)):
        if row and row[0] != 'ASN':
            out[int(row[0][2:])] = {row[i + 1] for i in range(1, len(row) - 1, 2)}
    return out


def user_tags(probe):
    return [t['slug'] for t in probe.get('tags', []) if not t['slug'].startswith('system')]


def classify(asn, name, tags, asdb):
    """residential / datacenter / mixed / other / unknown."""
    labels = asdb.get(asn)
    if any(k in t for t in tags for k in DC_TAGS):
        return 'datacenter'
    if labels is None:
        return 'unknown'
    hosting, access = bool(labels & HOSTING), bool(labels & ACCESS)
    if hosting:
        return 'mixed' if access else 'datacenter'
    return 'residential' if access else 'other'


def probe_row(pid, country, asn, names, probes, asdb):
    tags = user_tags(probes.get(pid, {}))
    return {'probe_id': pid, 'country': country, 'asn': asn, 'as_name': names.get(str(asn)),
            'class': classify(asn, names.get(str(asn)), tags, asdb),
            'asdb_labels': ';'.join(sorted(l for l in asdb.get(asn, ()) if l)), 'user_tags': ';'.join(tags)}


def write_csv(path, fields, rows):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def summarize(rows, probe_rows, path, cols):
    classes = ['residential', 'mixed', 'datacenter', 'other', 'unknown']
    pc = collections.defaultdict(collections.Counter)
    for p in probe_rows:
        pc[p['country']][p['class']] += 1
    agg = collections.defaultdict(collections.Counter)
    for r in rows:
        agg[r['country']]['rows'] += 1
        for c in cols:
            agg[r['country']][c] += bool(r[c])
    out = []
    for country in sorted(agg):
        out.append({'country': country, **{f'probes_{c}': pc[country][c] for c in classes},
                    'rows': agg[country]['rows'], **{c: agg[country][c] for c in cols}})
    total = {'country': 'TOTAL'}
    for k in out[0]:
        if k != 'country':
            total[k] = sum(o[k] for o in out)
    write_csv(path, list(out[0]), out + [total])


RERUN_PROBES = os.path.join(REPO, 'external-data', 'validation', 'residential_probes.json')
RERUN_PER_COUNTRY = 10
# Second opinion: drop ASes bgp.tools tags as hosting/VPN without an eyeball (home/mobile) tag.
BGPTOOLS_HOSTING = {'Server Hosting', 'VPN Host'}
BGPTOOLS_EYEBALL = {'Home ISP', 'Mobile Data/Carrier'}
# Hand-excluded ASes that ASdb labels ISP, by AS name.
MANUAL_EXCLUDE = {3491: 'PCCW Global: transit backbone', 44578: 'ITGLOBAL.COM: IT/cloud provider',
                  209974: 'ITGLOBAL.COM: IT/cloud provider', 209283: 'ITGLOBAL.COM: IT/cloud provider',
                  62425: 'KuzeyDC: datacenter', 45773: 'PERN: academic network'}


def bgptools_tags(asn):
    req = urllib.request.Request(f'https://bgp.tools/as/{asn}', headers={'User-Agent': 'academic-research-script'})
    for attempt in range(3):
        try:
            html = urllib.request.urlopen(req, timeout=60).read().decode()
            time.sleep(2)
            return re.findall(r'class="taglist">\s*([^<]+?)\s*</span>', html)
        except Exception:  # pylint: disable=broad-exception-caught
            time.sleep(5 * (attempt + 1))
    return None


def bgptools_hosting(tags):
    return bool(tags) and bool(set(tags) & BGPTOOLS_HOSTING) and not set(tags) & BGPTOOLS_EYEBALL


def select(n=RERUN_PER_COUNTRY):
    """Up to n connected residential probes per country: one per ASN first, ipv4-works preferred."""
    asdb, out = load_asdb(), {}
    for country, cc in sorted(CC.items()):
        if country == 'Rwanda':
            continue
        cands = list(get_json(f'{ATLAS}/probes/?country_code={cc}&status=1&is_anchor=false&page_size=500'
                              '&fields=id,asn_v4,tags,status')['results'])
        names = as_names(p['asn_v4'] for p in cands if p['asn_v4'])
        res = [p for p in cands if p['asn_v4'] and p['asn_v4'] not in MANUAL_EXCLUDE and
               classify(p['asn_v4'], names.get(str(p['asn_v4'])), user_tags(p), asdb) == 'residential']
        tags = cached('bgptools_tags.json', dict)
        for a in {p['asn_v4'] for p in res} - set(map(int, tags)):
            tags[str(a)] = bgptools_tags(a)
        json.dump(tags, open(os.path.join(CACHE, 'bgptools_tags.json'), 'w'))
        res = [p for p in res if not bgptools_hosting(tags[str(p['asn_v4'])])]
        works = lambda p: any(t['slug'] == 'system-ipv4-works' for t in p['tags'])
        ranked = sorted(res, key=lambda p: (not works(p), p['status'].get('since') or '', p['id']))
        chosen, seen = [], set()
        for p in ranked:
            if len(chosen) < n and p['asn_v4'] not in seen:
                chosen.append(p)
                seen.add(p['asn_v4'])
        chosen += [p for p in ranked if p not in chosen][:n - len(chosen)]
        out[country] = {'cc': cc, 'probes': [{'id': p['id'], 'asn': p['asn_v4'], 'as_name': names.get(str(p['asn_v4'])),
                                              'bgptools_tags': tags[str(p['asn_v4'])],
                                              'ipv4_works_tag': works(p)} for p in chosen]}
        print(f"{country:22} {len(chosen):>2} of {len(res)} residential "
              f"({len(cands)} connected), {len({p['asn_v4'] for p in chosen})} ASNs")
    json.dump(out, open(RERUN_PROBES, 'w'), indent=2)


RERUN_DIR = os.path.join(RIPE_DIR, 'rerun')


def rerun(rib_path, out_dir=None):
    """Per row: does a residential probe resolve the domain to the VPN's IP or AS?"""
    out_dir = out_dir or RERUN_DIR
    rib, asdb = pyasn.pyasn(rib_path), load_asdb()
    meas = list(csv.DictReader(open(os.path.join(RERUN_DIR, 'measurements.csv'))))
    results = collections.defaultdict(list)
    for line in gzip.open(os.path.join(RERUN_DIR, 'results.jsonl.gz'), 'rt'):
        r = json.loads(line)
        results[r['measurement_id']].append(r['result'])
    probes = fetch_probes(r['prb_id'] for v in results.values() for r in v)

    def asn(ip):
        return rib.lookup(ip)[0] if ip else None

    probe_asn, country_of = {}, {}
    for m in meas:
        for r in results.get(m['measurement_id'], []):
            probe_asn.setdefault(str(r['prb_id']), asn(r.get('from')) or probes[str(r['prb_id'])]['asn_v4'])
            country_of.setdefault(str(r['prb_id']), m['country'])
    names = as_names(a for a in probe_asn.values() if a)
    prows = {p: probe_row(p, country_of[p], a, names, probes, asdb) for p, a in probe_asn.items()}
    write_csv(os.path.join(out_dir, 'probes.csv'), PROBE_FIELDS,
              sorted(prows.values(), key=lambda r: (r['country'], int(r['probe_id']))))
    rows = []
    for m in meas:
        if not m['measurement_id']:
            continue
        vpn_ip = m['vpn_ip'] or None
        vpn_asn = asn(vpn_ip)
        ans = [(prows[str(r['prb_id'])]['class'], r['dst_addr'], asn(r['dst_addr']))
               for r in results.get(m['measurement_id'], []) if r.get('dst_addr')]
        res = [a for a in ans if a[0] == 'residential']

        def comparable(a):
            return vpn_ip is not None and any(ip == vpn_ip or (vpn_asn is not None and x is not None)
                                              for _, ip, x in a)

        def match(a):
            return vpn_ip is not None and any(ip == vpn_ip or (vpn_asn is not None and x == vpn_asn)
                                              for _, ip, x in a)
        rows.append({'country': m['country'], 'domain': m['domain'], 'measurement_ids': m['measurement_id'],
                     'vpn_ip': vpn_ip, 'vpn_asn': vpn_asn, 'exit_ip': m['exit_ip'],
                     'probes_answered': len(ans), 'comparable': comparable(ans), 'match_any': match(ans),
                     'residential_answered': bool(res), 'residential_comparable': comparable(res),
                     'match_residential': match(res),
                     'vpn_only': vpn_ip is not None and not res})
    write_csv(os.path.join(out_dir, 'residential_rows.csv'), list(rows[0]), rows)
    summarize(rows, prows.values(), os.path.join(out_dir, 'residential_summary.csv'),
              ['comparable', 'match_any', 'residential_comparable', 'match_residential', 'vpn_only'])


RWANDA_DIR = os.path.join(RIPE_DIR, 'rwanda')


def rwanda(rib_path, out_dir=None):
    """Rwanda's original DNS/ASN validation, restricted to residential probes."""
    out_dir = out_dir or RWANDA_DIR
    rib, asdb = pyasn.pyasn(rib_path), load_asdb()
    ids = collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(RWANDA_DIR, 'measurement_ids.csv'))):
        ids[r['domain']].append(r['measurement_id'])

    def one(mid):
        return mid, get_json(f'{ATLAS}/measurements/{mid}/results/?format=json')
    with ThreadPoolExecutor(8) as ex:
        results = dict(ex.map(one, sorted({m for v in ids.values() for m in v})))
    probes = fetch_probes(r['prb_id'] for v in results.values() for r in v)

    def asn(ip):
        return rib.lookup(ip)[0] if ip else None

    probe_asn = {}
    for v in results.values():
        for r in v:
            probe_asn.setdefault(str(r['prb_id']), asn(r.get('from')) or probes[str(r['prb_id'])]['asn_v4'])
    names = as_names(a for a in probe_asn.values() if a)
    prows = {p: probe_row(p, 'Rwanda', a, names, probes, asdb) for p, a in probe_asn.items()}
    write_csv(os.path.join(out_dir, 'probes.csv'), PROBE_FIELDS, sorted(prows.values(), key=lambda r: int(r['probe_id'])))
    rows = []
    for row in csv.DictReader(open(os.path.join(RIPE_DIR, 'ripe_results.csv'))):
        if row['country'] != 'Rwanda' or row['fail_code'] != '0':
            continue
        vpn_ip = row['ip (VPN)'] or None
        vpn_asn = asn(vpn_ip)
        # A row resubmitted more than once counts only if every submission agrees.
        per_mid = [[(r['dst_addr'], asn(r['dst_addr'])) for r in results[m]
                    if r.get('dst_addr') and prows[str(r['prb_id'])]['class'] == 'residential']
                   for m in ids.get(row['domain'], [])]

        def comparable(a):
            return vpn_ip is not None and any(ip == vpn_ip or (vpn_asn is not None and x is not None) for ip, x in a)

        def match(a):
            return vpn_ip is not None and any(ip == vpn_ip or (vpn_asn is not None and x == vpn_asn) for ip, x in a)
        rows.append({'country': 'Rwanda', 'domain': row['domain'], 'measurement_ids': ';'.join(ids.get(row['domain'], [])),
                     'vpn_ip': vpn_ip, 'vpn_asn': vpn_asn,
                     'residential_comparable': bool(per_mid) and all(comparable(a) for a in per_mid),
                     'match_residential': bool(per_mid) and all(match(a) for a in per_mid)})
    write_csv(os.path.join(out_dir, 'residential_rows.csv'), list(rows[0]), rows)
    summarize(rows, prows.values(), os.path.join(out_dir, 'residential_summary.csv'),
              ['residential_comparable', 'match_residential'])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('step', choices=['select', 'rerun', 'rwanda'])
    p.add_argument('rib', nargs='?', help='pyasn routing table for the measurement date')
    p.add_argument('--out', help='output dir (default: results/Ripe/<step>/)')
    args = p.parse_args()
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    if args.step == 'rerun':
        rerun(args.rib, args.out)
    elif args.step == 'rwanda':
        rwanda(args.rib, args.out)
    else:
        select()


if __name__ == '__main__':
    main()

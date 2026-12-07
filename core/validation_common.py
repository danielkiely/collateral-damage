"""Shared constants and helpers for VPN validation."""

import csv
import json
import logging
import os
import random
import socket
import time
from collections import defaultdict
from typing import Dict, List, Optional
from urllib.parse import urlparse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALIDATION_DATA = os.path.join(REPO, "external-data", "validation")
PROBES_JSON = os.environ.get("PROBES_JSON") or os.path.join(VALIDATION_DATA, "probes.json")
DOMAINS_CSV = os.path.join(VALIDATION_DATA, "validation_domains.csv")
RIPE_RESULTS = os.path.join(REPO, "results", "Ripe", "ripe_results.csv")

# China is measured through the Hong Kong exit.
COUNTRIES: Dict[str, str] = {
    'United Arab Emirates': 'AE', 'Azerbaijan': 'AZ', 'Bahrain': 'BH',
    'Belarus': 'BY', 'China': 'CN', 'Egypt': 'EG', 'Kazakhstan': 'KZ',
    'Pakistan': 'PK', 'Russia': 'RU', 'Rwanda': 'RW', 'Saudi Arabia': 'SA',
    'Thailand': 'TH', 'Turkey': 'TR', 'Uzbekistan': 'UZ', 'Venezuela': 'VE',
    'Vietnam': 'VN',
}

DOMAINS_PER_COUNTRY = 30
SEED = 2026
# Probes missing from probes.json because they are intermittently connected.
PINNED_PROBES = {'Rwanda': [1017216]}


def sample_domains(ripe_results: str = RIPE_RESULTS, out: str = DOMAINS_CSV,
                   n: int = DOMAINS_PER_COUNTRY, seed: int = SEED) -> None:
    """`n` random domains per country from the successful RIPE validation rows."""
    pool: Dict[str, List[str]] = defaultdict(list)
    with open(ripe_results, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            if row['fail_code'] == '0' and row['country'] in COUNTRIES:
                pool[row['country']].append(row['domain'])
    rng = random.Random(seed)
    with open(out, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['country', 'domain'])
        for country in COUNTRIES:
            for d in rng.sample(sorted(set(pool[country])), min(n, len(set(pool[country])))):
                writer.writerow([country, d])


def load_domains(path: str = DOMAINS_CSV) -> Dict[str, List[str]]:
    domains: Dict[str, List[str]] = defaultdict(list)
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            domains[row['country']].append(row['domain'])
    return domains


def hostname(domain: str) -> Optional[str]:
    return urlparse(domain).hostname if '://' in domain else domain


def probe_ids(country: str) -> List[int]:
    with open(PROBES_JSON, encoding='utf-8') as f:
        probes = json.load(f)
    return [p['id'] for p in probes.get(country, {}).get('probes', [])] or PINNED_PROBES.get(country, [])


def resolve(host: str, attempts: int = 3) -> Optional[str]:
    """Resolve with the system resolver (the VPN's when connected)."""
    for attempt in range(attempts):
        try:
            return socket.gethostbyname(host)
        except socket.gaierror as e:
            logging.warning(f"validation_common.resolve(): {host}: {e} (attempt {attempt + 1}/{attempts})")
            time.sleep(2)
    return None

import argparse
import csv
import ipaddress
import json
import logging
import os
import random
import socket
import subprocess
import time
import urllib
from enum import IntEnum
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import pyasn
import vpn


class FailCode(IntEnum):
    SUCCESS = 0
    RIPE_RESOLUTION_FAILED = 1
    VPN_RESOLUTION_FAILED = 2
    UNKNOWN_ERROR = 3


class Kickoff:
    def __init__(self, api_key: str, bill_to: str, domains_file: str = None, id_file: str = None):
        self.api_key = api_key
        self.bill_to = bill_to
        self.domains_file = domains_file
        self.id_file = id_file
        self.codes = {
            'China': 'CN', 'Russia': 'RU', 'Vietnam': 'VN', 'Belarus': 'BY',
            'Saudi Arabia': 'SA', 'Uzbekistan': 'UZ', 'Ethiopia': 'ET',
            'Pakistan': 'PK', 'Bahrain': 'BH', 'Egypt': 'EG',
            'Venezuela': 'VE', 'Turkey': 'TR', 'United Arab Emirates': 'AE',
            'Kazakhstan': 'KZ', 'Azerbaijan': 'AZ', 'Rwanda': 'RW',
            'Thailand': 'TH', 'Taiwan': 'TW', 'Hong Kong': 'HK',
        }

    def country_code(self, country: str) -> Optional[str]:
        code = self.codes.get(country)
        if not code:
            logging.error(
                f"Kickoff.country_code(): no country code for '{country}'")
        return code

    def record_measurement(self, country: str, hostname: str, scheme: str) -> Optional[Dict]:
        code = self.country_code(country)
        if not code:
            return None

        port = 80 if scheme == 'http' else 443
        data = {
            "definitions": [{
                "type": "sslcert",
                "af": 4,
                "resolve_on_probe": True,
                "description": f"TLS measurement of {hostname}",
                "port": port,
                "skip_dns_check": False,
                "target": hostname,
                "hostname": hostname,
            }],
            "probes": [{
                "type": "country",
                "value": code,
                "requested": 5,
            }],
            "is_oneoff": True,
        }
        if self.bill_to:
            data["bill_to"] = self.bill_to

        command = [
            "curl", "-s",
            "-H", f"Authorization: Key {self.api_key}",
            "-H", "Content-Type: application/json",
            "-X", "POST",
            "-d", json.dumps(data),
            "https://atlas.ripe.net/api/v2/measurements/",
        ]

        try:
            result = subprocess.run(
                command, capture_output=True, text=True, check=True)
            return json.loads(result.stdout)
        except subprocess.CalledProcessError as e:
            logging.error(
                f"Kickoff.record_measurement(): curl failed for {hostname} in {country}: {e.stderr}")
            return None
        except json.JSONDecodeError as e:
            logging.error(
                f"Kickoff.record_measurement(): JSON decode error for {hostname} in {country}: {e}")
            return None

    def kickoff_experiment(self, country: str, hostname: str, scheme: str,
                           attempts: int = 3) -> Optional[int]:
        """Submit one measurement, retrying up to `attempts` times on failure."""
        for attempt in range(attempts):
            result = self.record_measurement(country, hostname, scheme)
            if result and result.get('error', {}).get('status') == 400:
                logging.error(
                    f"Kickoff.kickoff_experiment(): RIPE 400 for {hostname} in {country}: {result['error']}")
                return None  # 400s are permanent; don't retry

            if result:
                try:
                    return result['measurements'][0]
                except (KeyError, IndexError, TypeError) as e:
                    logging.error(
                        f"Kickoff.kickoff_experiment(): unexpected response for {hostname} in {country}: {e}. Response: {result}")

            if attempt < attempts - 1:
                delay = 5 * (attempt + 1)
                logging.warning(
                    f"Kickoff.kickoff_experiment(): attempt {attempt + 1}/{attempts} failed for {hostname}, retrying in {delay}s")
                time.sleep(delay)

        logging.error(
            f"Kickoff.kickoff_experiment(): all {attempts} attempts failed for {hostname} in {country}")
        return None

    def output_ids(self, measurement_id: int, country: str, domain: str, is_secrank: bool = False) -> None:
        with open(self.id_file, 'a', newline='', encoding="utf-8") as f:
            csv.writer(f).writerow(
                [country, domain, measurement_id, is_secrank])

    def kickoff_experiments(self) -> None:
        with open(self.id_file, 'w', newline='', encoding="utf-8") as f:
            csv.writer(f).writerow(
                ['country', 'domain', 'measurement_id', 'is_secrank'])

        limit = 90
        i = 1

        with open(self.domains_file, 'r', newline='', encoding="utf-8") as f:
            for row in csv.reader(f):
                country, is_secrank = vpn.detect_secrank(row[0])
                for domain in row[1:]:
                    if i > limit:
                        logging.info(
                            "Kickoff.kickoff_experiments(): rate limit reached, sleeping 10 minutes")
                        time.sleep(600)
                        i = 1
                    parsed = urlparse(domain)
                    hostname = parsed.hostname
                    if not hostname:
                        logging.error(
                            f"Kickoff.kickoff_experiments(): no hostname in '{domain[:40]}'")
                        continue
                    logging.info(
                        f"Kickoff.kickoff_experiments(): {hostname} ({country})")
                    measurement_id = self.kickoff_experiment(
                        country, hostname, parsed.scheme)
                    if measurement_id is None:
                        logging.warning(
                            f"Kickoff.kickoff_experiments(): giving up on {hostname}, not recording")
                        continue
                    self.output_ids(measurement_id, country,
                                    domain, is_secrank)
                    i += 1

    def topup_experiments(self, domains_file: str, sample_file: str, id_file: str, target: int = 100) -> None:
        # Already-submitted domains per country
        submitted: dict[str, set] = {}
        with open(id_file, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                submitted.setdefault(row['country'], set()).add(row['domain'])

        # Domains already tried (successful + 400s) — from the sample file
        tried: dict[str, set] = {}
        with open(sample_file, encoding="utf-8") as f:
            for row in csv.reader(f):
                if not row:
                    continue
                country, _ = vpn.detect_secrank(row[0])
                tried.setdefault(country, set()).update(row[1:])

        # Full domain pool
        full: dict[str, tuple[list, bool]] = {}
        with open(domains_file, encoding="utf-8") as f:
            for row in csv.reader(f):
                if not row:
                    continue
                country, is_secrank = vpn.detect_secrank(row[0])
                if country not in full:
                    full[country] = (row[1:], is_secrank)

        limit = 90
        i = 1

        for country in sorted(submitted.keys()):
            current = len(submitted[country])
            shortfall = target - current
            if shortfall <= 0:
                logging.info(
                    f"Kickoff.topup_experiments(): {country} already at {current}, skipping")
                continue

            if country not in full:
                logging.error(
                    f"Kickoff.topup_experiments(): no domain pool for {country}")
                continue

            all_domains, is_secrank = full[country]
            country_tried = tried.get(country, set())
            candidates = [d for d in all_domains if d not in country_tried]
            random.shuffle(candidates)

            logging.info(
                f"Kickoff.topup_experiments(): {country} at {current}, needs +{shortfall}, "
                f"{len(candidates)} untried candidates"
            )

            added = 0
            for domain in candidates:
                if added >= shortfall:
                    break

                if i > limit:
                    logging.info(
                        "Kickoff.topup_experiments(): rate limit reached, sleeping 10 minutes")
                    time.sleep(600)
                    i = 1

                parsed = urlparse(domain)
                hostname = parsed.hostname
                if not hostname:
                    logging.error(
                        f"Kickoff.topup_experiments(): no hostname in '{domain[:40]}'")
                    continue

                logging.info(
                    f"Kickoff.topup_experiments(): {hostname} ({country}) [topup]")
                measurement_id = self.kickoff_experiment(
                    country, hostname, parsed.scheme)
                if measurement_id is None:
                    logging.warning(
                        f"Kickoff.topup_experiments(): {hostname} rejected, trying next candidate")
                    continue

                self.output_ids(measurement_id, country, domain, is_secrank)
                i += 1
                added += 1

            if added < shortfall:
                logging.warning(
                    f"Kickoff.topup_experiments(): {country} only added {added}/{shortfall} "
                    f"(ran out of candidates)"
                )
            else:
                logging.info(
                    f"Kickoff.topup_experiments(): {country} topped up +{added}")


class Collect:
    # (country, domain, provider) tuples queued for measurement retry
    _RetryItem = Tuple[str, str, str]

    def __init__(self, id_file: str, output_file: str, asn_file: str,
                 kickoff: Kickoff = None, retry_wait: int = 300):
        self.id_file = id_file
        self.output_file = output_file
        self.asn_file = asn_file
        self.kickoff = kickoff      # if set, RIPE failures trigger a re-submission
        self.retry_wait = retry_wait

    @staticmethod
    def get_ip_vpn(domain: str) -> Optional[str]:
        hostname = urllib.parse.urlparse(domain).hostname
        for attempt in range(3):
            try:
                return socket.gethostbyname(hostname)
            except socket.gaierror as e:
                logging.error(
                    f"Collect.get_ip_vpn(): cannot resolve {hostname}: {e}")
                if attempt < 2:
                    time.sleep(2)
        logging.error(f"Collect.get_ip_vpn(): gave up on {hostname}")
        return None

    @staticmethod
    def sanity_check_ip(ip_vpn: str, addresses: List[Optional[str]], prefix: int = 24) -> bool:
        if not ip_vpn:
            logging.error("Collect.sanity_check_ip(): no VPN IP")
            return False
        net_vpn = ipaddress.ip_network(f"{ip_vpn}/{prefix}", strict=False)
        for ip in (addresses or []):
            if ip and ipaddress.ip_network(f"{ip}/{prefix}", strict=False) == net_vpn:
                return True
        return False

    def sanity_check_asn(self, ip_vpn: str, addresses: List[Optional[str]]) -> Tuple[bool, Optional[List]]:
        try:
            db = pyasn.pyasn(self.asn_file)
            if not ip_vpn:
                logging.error("Collect.sanity_check_asn(): no VPN IP")
                return False, None
            asn_vpn = db.lookup(ip_vpn)[0]
            ripe_asns = [
                db.lookup(ip)[0] if ip else None for ip in (addresses or [])]
            matched = any(asn_vpn == a for a in ripe_asns)
            return matched, [asn_vpn] + ripe_asns
        except Exception as e:  # pylint: disable=broad-exception-caught
            logging.error(f"Collect.sanity_check_asn(): {e}")
            return False, None

    def collect_addresses(self, measurement_id: int) -> List[Optional[str]]:
        addresses = []
        try:
            result = subprocess.run(
                ['curl', '-s',
                    f'https://atlas.ripe.net/api/v2/measurements/{measurement_id}/results/?format=txt'],
                capture_output=True, text=True, check=True,
            )
            for i, line in enumerate(result.stdout.strip().split('\n')):
                if not line:
                    continue
                data = json.loads(line)
                if 'dst_addr' in data:
                    addresses.append(data['dst_addr'])
                else:
                    logging.warning(
                        f"Collect.collect_addresses(): no dst_addr in probe {i} for measurement {measurement_id}")
        except subprocess.CalledProcessError as e:
            logging.error(
                f"Collect.collect_addresses(): curl failed for measurement {measurement_id}: {e}")
        except json.JSONDecodeError as e:
            logging.error(
                f"Collect.collect_addresses(): JSON error for measurement {measurement_id}: {e}")

        while len(addresses) < 5:
            addresses.append(None)
        return addresses

    def _compute_result(self, country: str, domain: str, measurement_id: int,
                        provider: str) -> Tuple[list, FailCode]:
        """Compute the output row for one domain. Does not write to disk."""
        ip_vpn = self.get_ip_vpn(domain)
        if not ip_vpn:
            row = [country, domain] + ['N/A'] * 14 + \
                [provider, int(FailCode.VPN_RESOLUTION_FAILED)]
            return row, FailCode.VPN_RESOLUTION_FAILED

        ips_ripe = self.collect_addresses(measurement_id)
        ip_check = self.sanity_check_ip(ip_vpn, ips_ripe)
        asn_check, asns = self.sanity_check_asn(ip_vpn, ips_ripe)

        fail_code = FailCode.RIPE_RESOLUTION_FAILED if all(
            ip is None for ip in ips_ripe) else FailCode.SUCCESS
        if asns is None:
            asns = ['N/A'] * 6

        row = [
            country, domain, ip_vpn, asns[0],
            ips_ripe[0], asns[1], ips_ripe[1], asns[2],
            ips_ripe[2], asns[3], ips_ripe[3], asns[4],
            ips_ripe[4], asns[5],
            ip_check, asn_check, provider, int(fail_code),
        ]
        return row, fail_code

    def _write_row(self, row: list) -> None:
        with open(self.output_file, 'a', newline='', encoding="utf-8") as f:
            csv.writer(f).writerow(row)

    def _vpn_pass(self, items: List[Tuple[str, str, int, str]]) -> List['_RetryItem']:
        """
        Process a list of (country, domain, measurement_id, provider) items while
        managing VPN connections. Writes successful rows immediately; returns a list
        of (country, domain, provider) tuples that hit RIPE_RESOLUTION_FAILED.
        """
        current_country = None
        connected = False
        provider = None
        skip_country = None
        ripe_failures = []

        for country, domain, measurement_id, _ in items:
            if country != current_country:
                if current_country:
                    vpn.disconnect(current_country)
                current_country = country
                connected, provider = vpn.connect(country)
                if not connected:
                    logging.error(
                        f"Collect._vpn_pass(): VPN failed for {country}, skipping all {country} domains")
                    skip_country = country
                else:
                    skip_country = None

            if skip_country == country:
                continue

            row, fail_code = self._compute_result(
                country, domain, measurement_id, provider)
            logging.info(
                f"Collect._vpn_pass(): {domain} ({country}) -> {fail_code.name}")

            if fail_code == FailCode.RIPE_RESOLUTION_FAILED and self.kickoff:
                ripe_failures.append((country, domain, provider))
            else:
                self._write_row(row)

        if current_country and skip_country != current_country:
            vpn.disconnect(current_country)

        return ripe_failures

    def _resubmit_and_collect(self, failures: List['_RetryItem']) -> None:
        """Re-submit failed measurements, wait, then collect and write results."""
        logging.info(
            f"Collect._resubmit_and_collect(): re-submitting {len(failures)} failed measurements")

        retry_items = []
        for country, domain, provider in failures:
            parsed = urlparse(domain)
            hostname = parsed.hostname
            if not hostname:
                logging.error(
                    f"Collect._resubmit_and_collect(): no hostname in '{domain[:40]}'")
                continue
            new_id = self.kickoff.kickoff_experiment(
                country, hostname, parsed.scheme)
            if new_id:
                retry_items.append((country, domain, new_id, provider))
                logging.info(
                    f"Collect._resubmit_and_collect(): re-submitted {hostname} ({country}) -> id {new_id}")
            else:
                logging.warning(
                    f"Collect._resubmit_and_collect(): re-submission failed for {hostname}, writing failure")
                self._write_row([country, domain] + ['N/A'] * 14 +
                                [provider, int(FailCode.RIPE_RESOLUTION_FAILED)])

        if not retry_items:
            return

        logging.info(
            f"Collect._resubmit_and_collect(): waiting {self.retry_wait}s for measurements to complete")
        time.sleep(self.retry_wait)

        # second VPN pass; don't recurse on further failures
        current_country = None
        connected = False
        provider = None

        for country, domain, measurement_id, provider_hint in retry_items:
            if country != current_country:
                if current_country:
                    vpn.disconnect(current_country)
                current_country = country
                connected, provider = vpn.connect(country)

            if not connected:
                logging.error(
                    f"Collect._resubmit_and_collect(): VPN failed for {country} on retry pass")
                self._write_row([country, domain] + ['N/A'] * 14 +
                                [provider_hint, int(FailCode.RIPE_RESOLUTION_FAILED)])
                continue

            row, fail_code = self._compute_result(
                country, domain, measurement_id, provider)
            logging.info(
                f"Collect._resubmit_and_collect(): retry {domain} ({country}) -> {fail_code.name}")
            self._write_row(row)

        if current_country:
            vpn.disconnect(current_country)

    def collect_results(self) -> None:
        with open(self.output_file, 'w', newline='', encoding="utf-8") as f:
            csv.writer(f).writerow([
                'country', 'domain', 'ip (VPN)', 'asn (VPN)',
                'ip1 (Ripe)', 'asn1 (Ripe)', 'ip2 (Ripe)', 'asn2 (Ripe)',
                'ip3 (Ripe)', 'asn3 (Ripe)', 'ip4 (Ripe)', 'asn4 (Ripe)',
                'ip5 (Ripe)', 'asn5 (Ripe)', '/24?', 'same asn?', 'Provider', 'fail_code',
            ])

        items = []
        with open(self.id_file, 'r', newline='', encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)
            for row in reader:
                items.append((row[0], row[1], int(float(row[2])), None))

        ripe_failures = self._vpn_pass(items)

        if ripe_failures and self.kickoff:
            self._resubmit_and_collect(ripe_failures)
        elif ripe_failures:
            logging.warning(
                f"Collect.collect_results(): {len(ripe_failures)} RIPE failures not retried (no API key provided to collect)")
            for country, domain, provider in ripe_failures:
                self._write_row([country, domain] + ['N/A'] * 14 +
                                [provider, int(FailCode.RIPE_RESOLUTION_FAILED)])


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s - %(levelname)s - %(message)s")

    parser = argparse.ArgumentParser(
        description="RIPE Atlas TLS measurement experiment")
    subparsers = parser.add_subparsers(dest='purpose', required=True)

    kp = subparsers.add_parser(
        'kickoff', help="Submit RIPE Atlas measurements and record IDs")
    kp.add_argument("-l", "--log-file", required=True, metavar="FILE")
    kp.add_argument("-d", "--domains", required=True, metavar="FILE",
                    help="Input domains CSV (country,url,...)")
    kp.add_argument("-o", "--id-file", required=True, metavar="FILE",
                    help="Output CSV for measurement IDs")
    kp.add_argument("-k", "--api-key", default=os.environ.get("RIPE_API_KEY"), metavar="KEY",
                    help="RIPE Atlas API key (or set RIPE_API_KEY env var)")
    kp.add_argument("--bill-to", default=os.environ.get("RIPE_BILL_TO"), metavar="EMAIL",
                    help="RIPE Atlas account email for billing credits")

    tp = subparsers.add_parser(
        'topup', help="Top up each country to --target measurements")
    tp.add_argument("-l", "--log-file", required=True, metavar="FILE")
    tp.add_argument("-d", "--domains", required=True, metavar="FILE",
                    help="Full domains CSV (not the sample)")
    tp.add_argument("-s", "--sample", required=True, metavar="FILE",
                    help="Sample CSV used in kickoff (marks already-tried domains)")
    tp.add_argument("-i", "--id-file", required=True, metavar="FILE",
                    help="Existing measurement IDs CSV to read and append to")
    tp.add_argument("-k", "--api-key", default=os.environ.get("RIPE_API_KEY"), metavar="KEY",
                    help="RIPE Atlas API key (or set RIPE_API_KEY env var)")
    tp.add_argument(
        "--bill-to", default=os.environ.get("RIPE_BILL_TO"), metavar="EMAIL")
    tp.add_argument("--target", type=int, default=100, metavar="N",
                    help="Target number of successful measurements per country (default: 100)")

    cp = subparsers.add_parser(
        'collect', help="Fetch RIPE results and write output CSV")
    cp.add_argument("-l", "--log-file", required=True, metavar="FILE")
    cp.add_argument("-i", "--id-file", required=True, metavar="FILE",
                    help="Input CSV of measurement IDs (from kickoff)")
    cp.add_argument("-r", "--results-file", required=True, metavar="FILE",
                    help="Output results CSV")
    cp.add_argument("-a", "--asn-file", required=True, metavar="FILE",
                    help="pyasn .dat file for ASN lookups")
    cp.add_argument("-k", "--api-key", default=os.environ.get("RIPE_API_KEY"), metavar="KEY",
                    help="RIPE Atlas API key for retrying failed measurements (or RIPE_API_KEY env var)")
    cp.add_argument("--bill-to", default=os.environ.get("RIPE_BILL_TO"), metavar="EMAIL",
                    help="RIPE Atlas account email (used when retrying)")
    cp.add_argument("--retry-wait", type=int, default=300, metavar="SECONDS",
                    help="Seconds to wait after re-submitting failed measurements (default: 300)")

    args = parser.parse_args()

    fh = logging.FileHandler(args.log_file)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s"))
    logging.getLogger().addHandler(fh)

    if args.purpose == 'kickoff':
        if not args.api_key:
            parser.error(
                "RIPE Atlas API key required: pass -k/--api-key or set RIPE_API_KEY")
        Kickoff(args.api_key, args.bill_to, args.domains,
                args.id_file).kickoff_experiments()
    elif args.purpose == 'topup':
        if not args.api_key:
            parser.error(
                "RIPE Atlas API key required: pass -k/--api-key or set RIPE_API_KEY")
        Kickoff(args.api_key, args.bill_to, id_file=args.id_file).topup_experiments(
            args.domains, args.sample, args.id_file, args.target
        )
    else:
        kickoff = Kickoff(args.api_key, args.bill_to) if args.api_key else None
        if not kickoff:
            logging.warning(
                "collect: no API key provided — RIPE failures will not be retried")
        try:
            Collect(args.id_file, args.results_file, args.asn_file,
                    kickoff=kickoff, retry_wait=args.retry_wait).collect_results()
        except Exception as e:  # pylint: disable=broad-exception-caught
            logging.error(f"collect_results() failed: {e}")


if __name__ == "__main__":
    main()

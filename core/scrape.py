"""
Main web-objects experiment.

For each country it VPN-connects to the matching vantage, then runs a pool of
undetected-Chromium browsers that visit the top domains, extract embedded web
objects (iframes/imgs/scripts/...), resolve their IPs from inside the tunnel,
and record which cloud-provider ranges those IPs fall in.
"""
import asyncio
import csv
import logging
import os
import time
import urllib.parse
from typing import Dict, List, Optional, Tuple

import nodriver as uc
from tqdm import tqdm

from core import vpn
from core.browser import async_resolve, restart_slot, start_pool, stop_pool
from core.ipchecker import IPChecker

POOL_SIZE = int(os.environ.get("POOL_SIZE", 12))  # concurrent browsers per country
RESTART_EVERY = 50        # restart a slot's browser after this many domains
MAX_ATTEMPTS = 2          # tries per domain before giving up
DOMAIN_HARD_TIMEOUT = 45  # max wall-clock seconds per attempt before we restart the slot
RESOLVE_TIMEOUT = 10      # max seconds to resolve a single web-object hostname

OUTPUT_ORDER = ['domain', 'country', 'provider', 'url', 'ip',
                'covered by', 'tag', 'attr', 'vpn ip', 'secrank?']


async def get_url_ip_data(tab: uc.Tab) -> List[Dict]:
    """
    Return resolved web objects on the page that commonly carry URLs.
    """
    candidates: List[Tuple[str, str, str]] = []  # (abs_url, tag, attr)
    all_assets = await tab.query_selector_all(selector="iframe,img,script,meta,source,video")
    for asset in all_assets:
        for k, v in asset.attrs.items():
            if k in ("src", "data-src", "data-background"):  # tags/attrs that carry object URLs
                if "#" in v:
                    continue
                if not any(_ in v for _ in ("http", "//", "/")):
                    continue
                abs_url = urllib.parse.urljoin("/".join(tab.url.rsplit("/")[:3]), v)
                if not abs_url.startswith(("http", "//", "ws")):
                    continue
                candidates.append((abs_url, asset.tag, k))

    # Resolve each distinct hostname once, concurrently.
    hosts = {}
    for abs_url, _, _ in candidates:
        host = urllib.parse.urlparse(abs_url).hostname
        if host:
            hosts.setdefault(host, "")

    async def _resolve(host: str) -> Tuple[str, str]:
        try:
            return host, await asyncio.wait_for(async_resolve(host), timeout=RESOLVE_TIMEOUT)
        except asyncio.TimeoutError:
            return host, ""

    for result in await asyncio.gather(*[_resolve(h) for h in hosts], return_exceptions=True):
        if isinstance(result, tuple):
            host, ip = result
            hosts[host] = ip

    res: List[Dict] = []
    seen = set()
    for abs_url, tag, attr in candidates:
        host = urllib.parse.urlparse(abs_url).hostname
        ip = hosts.get(host, "") if host else ""
        if ip and ip not in seen:
            seen.add(ip)
            res.append({'url': abs_url, 'ip': ip, 'tag': tag, 'attr': attr})
    return res


async def get_web_object_data(domain: str, country: str,
                              browser: uc.Browser) -> Tuple[Optional[List[Dict]], str]:
    """
    Fetch the page, wait for web objects to load in, and return their URLs/IPs.
    Returns (rows, status); rows may be an empty list on a page with no objects.
    """
    status = 'success'
    try:
        # Same loading logic as the screenshot sweep: navigate, let content settle,
        # wait for <body>, then read the DOM.
        tab = await asyncio.wait_for(browser.get(domain), timeout=20)
        await asyncio.sleep(3)
        await asyncio.wait_for(tab.select('body'), timeout=20)

        url_ip_data = await get_url_ip_data(tab)
        return url_ip_data, status

    except asyncio.TimeoutError:
        logging.error(f"[TIMEOUT] get_web_object_data(): timeout on {domain} for {country}")
        return None, "timeout"
    except Exception as e:
        logging.error(f"[ERROR] get_web_object_data(): {domain} for {country}: "
                      f"{type(e).__name__}: {e}")
        return None, f"error_{type(e).__name__}"


async def scrape_domain(browser: uc.Browser, domain: str, country: str, vpn_ip: str,
                        checkers: List[IPChecker], is_secrank: bool = False) -> Tuple[List[Dict], str]:
    """
    Get the web objects for one domain and annotate each with the cloud provider
    (if any) whose ranges its IP falls in. Returns (rows, status); the caller is
    responsible for writing the rows out. Does NOT write anything itself, so the
    single CSV writer can be guarded by one lock across the pool.
    """
    data, status = await get_web_object_data(domain, country, browser)
    if status != 'success':
        return [], status

    rows = data or []
    for row in rows:
        ip_address = row['ip']
        provider_found = False
        for checker in checkers:
            try:
                hit, network = checker.check_ip(ip_address)
            except ValueError:
                hit, network = False, None
            if hit:
                provider_found = True
                row.update({'country': country, 'vpn ip': vpn_ip, 'domain': domain,
                            'provider': checker.provider, 'covered by': network,
                            'secrank?': is_secrank})
                break
        if not provider_found:
            row.update({'country': country, 'vpn ip': vpn_ip, 'domain': domain,
                        'provider': None, 'covered by': None, 'secrank?': is_secrank})
    return rows, status


def _done_path(output_csv: str) -> str:
    """Side file recording which websites-CSV row labels completed successfully."""
    return output_csv + ".done"


def _load_done_labels(output_csv: str) -> set:
    path = _done_path(output_csv)
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return {line.strip() for line in f if line.strip()}


def _mark_done(output_csv: str, label: str) -> None:
    with open(_done_path(output_csv), "a") as f:
        f.write(label + "\n")
        f.flush()


async def scrape(websites_file: str, output_file: str, resume: bool = False,
                 no_vpn: bool = False) -> None:
    """
    Top level: loop through each country/domain row, gather web-object IP data,
    and write it out

    :param websites_file: CSV of countries and their top-1000 domains per row
    :param output_file:   final CSV of all scraped web objects
    :param resume:        continue a prior run instead of overwriting
    :param no_vpn:        crawl from the host's own connection
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)

    # initialize IPCheckers for the 6 major cloud providers
    checkers = [IPChecker("aws"), IPChecker("azure"), IPChecker("googlecloud"),
                IPChecker("ibm"), IPChecker("cloudflare"), IPChecker("fastly")]

    skip_labels = set()
    if resume:
        skip_labels = _load_done_labels(output_file)
        if skip_labels:
            logging.info(f"[RESUME] skipping {len(skip_labels)} already-complete rows: "
                         f"{sorted(skip_labels)}")
        else:
            logging.info(f"[RESUME] no {_done_path(output_file)} found; starting fresh")

    writer_lock = asyncio.Lock()
    overall_start = time.time()

    open_mode = "a" if resume and os.path.exists(output_file) and os.path.getsize(output_file) > 0 else "w"
    with open(output_file, open_mode, newline='') as f_out:
        writer = csv.writer(f_out)
        if open_mode == "w":
            writer.writerow(OUTPUT_ORDER)
            f_out.flush()

        with open(websites_file, 'r', newline='') as csvfile:
            for row in csv.reader(csvfile):
                if not row:
                    continue
                label = row[0]
                if label in skip_labels:
                    logging.info(f"[RESUME] skipping {label} (already complete)")
                    continue

                country, is_secrank = vpn.detect_secrank(label)
                domains = row[1:]
                country_start = time.time()

                if no_vpn:
                    vpn_ip = ""
                    logging.info(f"[NO-VPN] skipping VPN for {country}")
                else:
                    local_ip = vpn.get_ip()
                    if local_ip is None:
                        logging.error(f"[VPN] cannot determine local IP before connecting for "
                                      f"{country}; skipping")
                        continue
                    logging.info(f"[VPN] connecting for {country} (current IP: {local_ip})")
                    connected, provider = vpn.connect(country, local_ip)
                    if not connected:
                        logging.error(f"[VPN] failed to connect for {country}, skipping")
                        continue
                    vpn_ip = vpn.get_ip()
                    if vpn_ip is None:
                        logging.warning(f"[VPN] connected via {provider} for {country} but could not "
                                        "read tunnel IP; recording empty vpn ip")
                        vpn_ip = ""
                    logging.info(f"[VPN] connected via {provider} for {country} (vpn ip: {vpn_ip})")

                logging.info(f"[POOL] starting {POOL_SIZE} browsers for {country}")
                browsers: list = []
                try:
                    browsers = await start_pool(POOL_SIZE)
                    browser_locks = [asyncio.Lock() for _ in range(POOL_SIZE)]
                    browser_counts = [0] * POOL_SIZE

                    counts = {"ok": 0, "timeout": 0, "error": 0}
                    pbar = tqdm(total=len(domains), desc=f"{country:20s}", leave=True)

                    def update_pbar(status: str):
                        if status == "success":
                            counts["ok"] += 1
                        elif status.startswith("timeout"):
                            counts["timeout"] += 1
                        else:
                            counts["error"] += 1
                        pbar.set_postfix(ok=counts["ok"], timeout=counts["timeout"], err=counts["error"])
                        pbar.update(1)

                    tasks = []
                    for idx, domain in enumerate(domains):
                        i_b = idx % POOL_SIZE

                        async def wrapped(domain=domain, i_b=i_b):
                            async with browser_locks[i_b]:
                                rows, status = [], "init"
                                for attempt in range(1, MAX_ATTEMPTS + 1):
                                    try:
                                        rows, status = await asyncio.wait_for(
                                            scrape_domain(browsers[i_b], domain, country,
                                                          vpn_ip, checkers, is_secrank),
                                            timeout=DOMAIN_HARD_TIMEOUT,
                                        )
                                    except asyncio.TimeoutError:
                                        rows, status = [], "timeout_hard"
                                        logging.error(f"[HARD TIMEOUT] {domain} attempt {attempt}")
                                    except Exception as e:
                                        rows, status = [], f"error_{type(e).__name__}"
                                        logging.error(f"[WRAPPED ERROR] {domain} attempt {attempt}: {e}")
                                    if status == "success":
                                        break
                                    if attempt < MAX_ATTEMPTS:
                                        logging.info(f"[RETRY {attempt}] {domain} — restarting "
                                                     f"slot {i_b} (was: {status})")
                                        await restart_slot(browsers, i_b)
                                        browser_counts[i_b] = 0

                                if rows:
                                    async with writer_lock:
                                        for r in rows:
                                            writer.writerow([r[key] for key in OUTPUT_ORDER])
                                        f_out.flush()

                                browser_counts[i_b] += 1
                                if browser_counts[i_b] >= RESTART_EVERY:
                                    logging.info(f"[PERIODIC RESTART] slot {i_b} after "
                                                 f"{RESTART_EVERY} domains")
                                    await restart_slot(browsers, i_b)
                                    browser_counts[i_b] = 0
                            update_pbar(status)
                            return status

                        tasks.append(asyncio.create_task(wrapped()))

                    results = await asyncio.gather(*tasks, return_exceptions=True)
                    pbar.close()
                    for r in results:
                        if isinstance(r, Exception):
                            logging.error(f"[TASK ERROR] {r}")

                    elapsed = time.time() - country_start
                    h, rem = divmod(int(elapsed), 3600)
                    m, s = divmod(rem, 60)
                    logging.info(f"[DONE] {country}: {counts['ok']} ok / {counts['timeout']} "
                                 f"timeout / {counts['error']} error — {h}h {m}m {s}s")
                    _mark_done(output_file, label)
                except Exception as e:
                    logging.error(f"[COUNTRY ABORT] {country}: {type(e).__name__}: {e}")
                finally:
                    await stop_pool(browsers)
                    if not no_vpn:
                        vpn.disconnect(country)
                        logging.info(f"[VPN] disconnected for {country}")

    elapsed = time.time() - overall_start
    h, rem = divmod(int(elapsed), 3600)
    m, s = divmod(rem, 60)
    logging.info(f"[DONE] total runtime: {h}h {m}m {s}s")

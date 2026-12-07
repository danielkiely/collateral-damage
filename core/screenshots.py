import argparse
import asyncio
import atexit
import csv
import logging
import os
import shutil
import signal
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import nodriver as uc
from nodriver.core import util as _nd_util
from PIL import Image, ImageStat
from tqdm import tqdm

from core import vpn

atexit.unregister(_nd_util.deconstruct_browser)

ERROR_SIGNALS = [
    "403 Forbidden",
    "404 Not Found",
    "This site can't be reached",
    "Your connection is not private",
    "DNS_PROBE_FINISHED_NXDOMAIN",
    "ERR_CERT_COMMON_NAME_INVALID",
]

SCREENSHOT_MIN_BYTES = 5 * 1024  # screenshots smaller than 5 KB are treated as blank
BLANK_STDDEV_THRESHOLD = 9.0  # per-channel pixel stddev below this = uniform-color screenshot
DOMAIN_HARD_TIMEOUT = 45  # max wall-clock seconds per attempt before we give up and restart the slot
STOP_TIMEOUT = 5  # max seconds to wait for browser.stop() before SIGKILL

# Phrases that indicate a bot-wall / verification interstitial rather than the real page.
CHALLENGE_PHRASES = (
    "challenge", "captcha",
    "just a moment",
    "verifying you are human",
    "checking your browser",
    "cloudflare ray id",
    "ddos protection",
)


def _collect_descendants(pid: int) -> list[int]:
    out, stack = [], [pid]
    while stack:
        cur = stack.pop()
        try:
            with open(f"/proc/{cur}/task/{cur}/children") as f:
                kids = [int(x) for x in f.read().split()]
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            kids = []
        out.extend(kids)
        stack.extend(kids)
    return out


def _hard_kill(pid: int):
    if not pid:
        return
    for p in _collect_descendants(pid) + [pid]:
        try:
            os.kill(p, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


async def _stop_browser(browser):
    """Stop one browser, SIGKILL if stop() hangs, then delete its /tmp profile dir."""
    pid, profile_dir = None, None
    try:
        pid = browser._process.pid
    except Exception:
        pass
    try:
        profile_dir = browser.config.user_data_dir
    except Exception:
        pass
    try:
        await asyncio.wait_for(asyncio.to_thread(browser.stop), timeout=STOP_TIMEOUT)
    except Exception:
        pass
    _hard_kill(pid)
    if profile_dir and os.path.basename(profile_dir).startswith("uc_"):
        shutil.rmtree(profile_dir, ignore_errors=True)


async def restart_slot(browsers, i_b):
    """Tear down slot i_b's browser and start a fresh one."""
    await _stop_browser(browsers[i_b])
    browsers[i_b] = await uc.start(headless=False, no_sandbox=True)


async def stop_browser_pool(browsers):
    """Stop every browser in the pool."""
    for b in browsers:
        await _stop_browser(b)


async def async_resolve(host: str) -> str:
    try:
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, None, family=0, type=0, proto=0, flags=0)
        for _, _, _, _, sockaddr in infos:
            ip = sockaddr[0]
            if ip:
                return ip
    except Exception:
        pass
    return ""


def sanitize_url(url: str) -> str:
    return url.replace('://', '__').replace('/', '_')


async def wait_for_ready(tab, timeout: float = 10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            state = await tab.evaluate("document.readyState")
            if state in ("interactive", "complete"):
                return
        except Exception:
            pass
        await asyncio.sleep(0.5)


def _is_blank_image(path: str) -> bool:
    """True if the PNG is a uniform-color frame (no rendered content)."""
    try:
        with Image.open(path) as img:
            rgb = img.convert("RGB")
            if all(mn == mx for mn, mx in rgb.getextrema()):
                return True  # perfectly uniform
            try:
                stddev = ImageStat.Stat(rgb).stddev
            except ValueError:
                return True  # near-uniform; PIL variance underflowed
        return max(stddev) < BLANK_STDDEV_THRESHOLD
    except Exception:
        return False


async def take_screenshot(tab, path: str) -> bool:
    """Save screenshot and return True if it has visible content."""
    await asyncio.wait_for(tab.save_screenshot(path, full_page=False), timeout=30)
    if not os.path.exists(path) or os.path.getsize(path) < SCREENSHOT_MIN_BYTES:
        return False
    if _is_blank_image(path):
        return False
    return True


async def process_domain(browser, domain, screenshot_dir) -> tuple:
    resolved_url = ""
    ip = ""
    status = "success"
    challenge = False

    try:
        tab = await asyncio.wait_for(browser.get(f"{domain}"), timeout=20)
        await wait_for_ready(tab)
        await asyncio.wait_for(tab.select('body'), timeout=20)

        page_text = await asyncio.wait_for(
            tab.evaluate("(document.body.innerText || '').slice(0, 5000)"), timeout=15)
        page_title = await asyncio.wait_for(
            tab.evaluate("document.title || ''"), timeout=15)
        resolved_url = tab.url

        for sig in ERROR_SIGNALS:
            if sig.lower() in page_text.lower() or sig.lower() in page_title.lower():
                logging.warning(f"[PAGE ERROR] {domain} — matched '{sig}' — Title: '{page_title}'")
                status = sig
                break

        challenge_hay = f"{resolved_url} {page_title} {page_text}".lower()
        matched_phrase = next((p for p in CHALLENGE_PHRASES if p in challenge_hay), None)
        if matched_phrase:
            logging.warning(f"Challenge detected for {domain} (matched '{matched_phrase}').")
            challenge = True

        host = urlparse(resolved_url).hostname or domain
        ip = await async_resolve(host)

        logging.info(f"[OK] {domain} → {resolved_url} ({ip})")

        os.makedirs(screenshot_dir, exist_ok=True)
        screenshot_path = os.path.join(screenshot_dir, f"{sanitize_url(domain)}.png")

        ok = await take_screenshot(tab, screenshot_path)
        if not ok:
            logging.warning(f"[SCREENSHOT BLANK] {domain} — scrolling + waiting before retry")
            try:
                await asyncio.wait_for(
                    tab.evaluate("window.scrollBy(0, 200); window.scrollBy(0, -200);"),
                    timeout=10,
                )
            except Exception:
                pass
            await asyncio.sleep(3)
            ok = await take_screenshot(tab, screenshot_path)
            if not ok:
                # Reflect a known cause in status; otherwise mark generic blank.
                if status == "success":
                    if challenge:
                        status = "challenge_page"
                    else:
                        status = "screenshot_blank"
                logging.error(f"[SCREENSHOT FAILED] {domain} — still blank ({status})")

    except asyncio.TimeoutError:
        status = "timeout"
        logging.error(f"[TIMEOUT] {domain}")

    except Exception as e:
        if "Could not find node" in str(e):
            status = "error_node_gone"
        else:
            status = f"error_{type(e).__name__}"
        logging.error(f"[ERROR] {domain}: {e}")

    return status, resolved_url, ip, challenge


def _done_path(output_csv: str) -> str:
    """Side file recording which domains.csv row labels completed successfully."""
    return output_csv + ".done"

def _load_done_labels(output_csv: str) -> set[str]:
    path = _done_path(output_csv)
    if not os.path.exists(path):
        return set()
    with open(path) as f:
        return {line.strip() for line in f if line.strip()}

def _mark_done(output_csv: str, label: str) -> None:
    with open(_done_path(output_csv), "a") as f:
        f.write(label + "\n")
        f.flush()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-r", "--run",            type=str, required=True)
    parser.add_argument("-d", "--domains",        type=str, required=True)
    parser.add_argument("-o", "--output",         type=str, required=True)
    parser.add_argument("-s", "--screenshot_dir", type=str, required=True)
    parser.add_argument("-l", "--log_file",       type=str, required=True)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--no-vpn", action="store_true")
    parser.add_argument("--country", type=str, default=None)
    args = parser.parse_args()

    for path in (args.log_file, args.output):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    os.makedirs(args.screenshot_dir, exist_ok=True)

    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    fh = logging.FileHandler(args.log_file)
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%H:%M:%S"))

    logger.handlers = [fh, ch]

    for noisy in ("websockets", "websockets.client", "websockets.server",
                  "websockets.protocol", "nodriver", "uc", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.info(f"[RUN] {args.run}")
    writer_lock = asyncio.Lock()
    start = time.time()

    skip_labels: set[str] = set()
    if args.resume:
        skip_labels = _load_done_labels(args.output)
        if skip_labels:
            logging.info(f"[RESUME] skipping {len(skip_labels)} already-complete rows from "
                         f"{_done_path(args.output)}: {sorted(skip_labels)}")
        else:
            logging.info(f"[RESUME] no {_done_path(args.output)} found; starting fresh")

    open_mode = "a" if args.resume and os.path.exists(args.output) and os.path.getsize(args.output) > 0 else "w"
    with open(args.output, open_mode, newline="") as f_out:
        writer = csv.writer(f_out)
        if open_mode == "w":
            writer.writerow(["time", "country", "domain", "resolved_url", "ip", "status", "challenge?"])
            f_out.flush()

        POOL_SIZE = int(os.environ.get("POOL_SIZE", 12))
        RESTART_EVERY = 50

        with open(args.domains) as f_in:
            reader = csv.reader(f_in)
            for row in reader:
                if row and row[0] in skip_labels:
                    logging.info(f"[RESUME] skipping {row[0]} (already in output)")
                    continue
                if args.country is not None and (not row or row[0] != args.country):
                    continue
                country, _ = vpn.detect_secrank(row[0])
                domains = row[1:]
                temp_start = time.time()

                if args.no_vpn:
                    logging.info(f"[NO-VPN] skipping VPN for {country}")
                else:
                    local_ip = vpn.get_ip()
                    if local_ip is None:
                        logging.error(f"[VPN] cannot determine local IP before connecting for {country} "
                                      "(network or DNS issue); skipping")
                        continue
                    logging.info(f"[VPN] connecting for {country} (current IP: {local_ip})")
                    connected, provider = vpn.connect(country, local_ip)
                    if not connected:
                        logging.error(f"[VPN] failed to connect for {country}, skipping")
                        continue
                    logging.info(f"[VPN] connected via {provider} for {country}")

                logging.info(f"[POOL] starting {POOL_SIZE} browsers for {country}")
                browsers: list = []
                try:
                    for slot in range(POOL_SIZE):
                        for attempt in range(1, 4):
                            try:
                                browsers.append(await uc.start(headless=False, no_sandbox=True))
                                break
                            except Exception as e:
                                logging.error(f"[POOL INIT] slot {slot} attempt {attempt} failed: {e}")
                                await asyncio.sleep(2)
                        else:
                            raise RuntimeError(f"could not start browser pool slot {slot} after 3 attempts")
                    browser_locks = [asyncio.Lock() for _ in range(POOL_SIZE)]
                    browser_counts = [0] * POOL_SIZE

                    counts = {"ok": 0, "timeout": 0, "error": 0}
                    pbar = tqdm(total=len(domains), desc=f"{country:20s}", leave=True)

                    def update_pbar(status: str):
                        if status == "success":
                            counts["ok"] += 1
                        elif status == "timeout":
                            counts["timeout"] += 1
                        else:
                            counts["error"] += 1
                        pbar.set_postfix(ok=counts["ok"], timeout=counts["timeout"], err=counts["error"])
                        pbar.update(1)

                    tasks = []
                    for idx, domain in enumerate(domains):
                        screenshot_dir_country = os.path.join(args.screenshot_dir, country)
                        i_b = idx % POOL_SIZE

                        async def wrapped(domain=domain, i_b=i_b,
                                          screenshot_dir_country=screenshot_dir_country):
                            async with browser_locks[i_b]:
                                status, resolved_url, ip, challenge = "init", "", "", False
                                MAX_ATTEMPTS = 2
                                for attempt in range(1, MAX_ATTEMPTS + 1):
                                    try:
                                        status, resolved_url, ip, challenge = await asyncio.wait_for(
                                            process_domain(browsers[i_b], domain, screenshot_dir_country),
                                            timeout=DOMAIN_HARD_TIMEOUT,
                                        )
                                    except asyncio.TimeoutError:
                                        status = "timeout_hard"
                                        logging.error(f"[HARD TIMEOUT] {domain} attempt {attempt}")
                                    except Exception as e:
                                        status = f"error_{type(e).__name__}"
                                        logging.error(f"[WRAPPED ERROR] {domain} attempt {attempt}: {e}")
                                    if status == "success" or status in ERROR_SIGNALS:
                                        break
                                    if attempt < MAX_ATTEMPTS:
                                        logging.info(f"[RETRY {attempt}] {domain} — restarting slot {i_b} (was: {status})")
                                        await restart_slot(browsers, i_b)
                                        browser_counts[i_b] = 0
                                async with writer_lock:
                                    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                                    writer.writerow([now, country, domain, resolved_url, ip, status, challenge])
                                    f_out.flush()
                                browser_counts[i_b] += 1
                                if browser_counts[i_b] >= RESTART_EVERY:
                                    logging.info(f"[PERIODIC RESTART] slot {i_b} after {RESTART_EVERY} domains")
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

                    elapsed = time.time() - temp_start
                    h, rem = divmod(int(elapsed), 3600)
                    m, s = divmod(rem, 60)
                    logging.info(
                        f"[DONE] {country}: {counts['ok']} ok / {counts['timeout']} timeout / "
                        f"{counts['error']} error — {h}h {m}m {s}s"
                    )
                    _mark_done(args.output, row[0])
                except Exception as e:
                    logging.error(f"[COUNTRY ABORT] {country}: {type(e).__name__}: {e}")
                finally:
                    await stop_browser_pool(browsers)
                    if not args.no_vpn:
                        vpn.disconnect(country)
                        logging.info(f"[VPN] disconnected for {country}")

    elapsed = time.time() - start
    h, rem = divmod(int(elapsed), 3600)
    m, s = divmod(rem, 60)
    logging.info(f"[DONE] total runtime: {h}h {m}m {s}s")


if __name__ == "__main__":
    uc.loop().run_until_complete(main())

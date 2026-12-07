"""Minimal RIPE Atlas v2 API client."""

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Iterator, List, Optional

API = "https://atlas.ripe.net/api/v2"

# Status ids >= 4 are terminal; 0-2 are running.
TERMINAL_STATUS = 4
RUNNING_STATUSES = "0,1,2"
CONCURRENT_LIMIT = 100
TOO_MANY_CONCURRENT = 102
# Atlas-wide limit of 25 concurrent measurements per target.
TARGET_BACKOFF_S = 60
TARGET_RETRIES = 10


def _request(url: str, data: Optional[dict] = None, api_key: Optional[str] = None,
             attempts: int = 3, method: Optional[str] = None,
             errors: Optional[list] = None) -> Optional[dict]:
    """JSON request with retries. On 4xx, returns None and appends the error body to `errors`."""
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Key {api_key}"
    body = json.dumps(data).encode() if data is not None else None
    for attempt in range(attempts):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")
            if 400 <= e.code < 500:
                logging.error(
                    f"atlas._request(): HTTP {e.code} for {url}: {detail}")
                if errors is not None:
                    try:
                        errors.append(json.loads(detail))
                    except json.JSONDecodeError:
                        errors.append({"detail": detail})
                return None
            logging.warning(
                f"atlas._request(): HTTP {e.code} for {url} (attempt {attempt + 1}/{attempts})")
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            logging.warning(
                f"atlas._request(): {type(e).__name__} for {url} (attempt {attempt + 1}/{attempts}): {e}")
        if attempt < attempts - 1:
            time.sleep(5 * (attempt + 1))
    logging.error(
        f"atlas._request(): all {attempts} attempts failed for {url}")
    return None


def _paginate(url: str) -> Iterator[dict]:
    while url:
        page = _request(url)
        if page is None:
            return
        yield from page.get("results", [])
        url = page.get("next")


def get_probes(country_code: str) -> List[dict]:
    """Connected, non-anchor probes in a country."""
    params = urllib.parse.urlencode({
        "country_code": country_code, "status": 1, "is_anchor": "false", "page_size": 500,
    })
    return list(_paginate(f"{API}/probes/?{params}"))


def create_measurement(definition: dict, probe_ids: List[int], api_key: str, bill_to: Optional[str],
                       retries: int = 3) -> Optional[int]:
    """Create a one-off measurement, retrying on concurrency limits. Returns its id."""
    target = definition.get("target")
    data = {
        "definitions": [definition],
        "probes": [{"type": "probes", "value": ",".join(map(str, probe_ids)),
                    "requested": len(probe_ids)}],
        "is_oneoff": True,
    }
    if bill_to:
        data["bill_to"] = bill_to
    account_attempts, target_attempts = 0, 0
    while True:
        errors: list = []
        resp = _request(f"{API}/measurements/", data=data, api_key=api_key, errors=errors)
        if resp is None and errors and _is_target_limit_error(errors[0]) and target_attempts < TARGET_RETRIES:
            target_attempts += 1
            logging.warning(f"atlas.create_measurement(): too many measurements toward {target} (Atlas-wide), "
                            f"retry {target_attempts}/{TARGET_RETRIES} in {TARGET_BACKOFF_S}s")
            time.sleep(TARGET_BACKOFF_S)
            continue
        if (resp is None and errors and _is_concurrency_error(errors[0])
                and not _is_target_limit_error(errors[0]) and account_attempts < retries):
            account_attempts += 1
            logging.warning(f"atlas.create_measurement(): concurrency limit hit for {target}, waiting for capacity")
            wait_for_capacity(api_key, 1)
            continue
        try:
            return resp["measurements"][0]
        except (KeyError, IndexError, TypeError):
            logging.error(
                f"atlas.create_measurement(): unexpected response for {target}: {resp}")
            return None


def _is_target_limit_error(err: dict) -> bool:
    return "same target" in json.dumps(err).lower()


def _is_concurrency_error(err: dict) -> bool:
    return "concurrent" in json.dumps(err).lower()


def running_count(api_key: str) -> Optional[int]:
    """Number of the account's running measurements."""
    params = urllib.parse.urlencode({"status__in": RUNNING_STATUSES, "page_size": 1})
    resp = _request(f"{API}/measurements/my/?{params}", api_key=api_key)
    return resp.get("count") if resp else None


def wait_for_capacity(api_key: str, needed: int, limit: int = CONCURRENT_LIMIT,
                      poll: int = 30, timeout: int = 3600) -> None:
    """Wait until `needed` more measurements fit under the concurrency limit."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        running = running_count(api_key)
        if running is None:
            logging.warning("atlas.wait_for_capacity(): could not read running count; proceeding")
            return
        if running + needed <= limit:
            return
        logging.info(f"atlas.wait_for_capacity(): {running} running, need {needed} more (limit {limit})")
        time.sleep(poll)
    logging.warning("atlas.wait_for_capacity(): timed out waiting for capacity; proceeding")


def stop(measurement_id: int, api_key: str) -> bool:
    """Stop a measurement; one that already finished counts as stopped."""
    errors: list = []
    if _request(f"{API}/measurements/{measurement_id}/", api_key=api_key, method="DELETE",
                errors=errors) is not None:
        return True
    return bool(errors) and "cannot be stopped" in json.dumps(errors[0]).lower()


def create_sslcert(hostname: str, probe_ids: List[int], api_key: str, bill_to: Optional[str],
                   description: str, retries: int = 3) -> Optional[int]:
    """One-off IPv4 sslcert measurement, resolved on each probe."""
    return create_measurement({"type": "sslcert", "af": 4, "target": hostname, "hostname": hostname,
                               "port": 443, "resolve_on_probe": True, "description": description},
                              probe_ids, api_key, bill_to, retries)


def get_measurement(measurement_id: int) -> Optional[dict]:
    return _request(f"{API}/measurements/{measurement_id}/")


def wait_for(measurement_ids: List[int], timeout: int = 1200, poll: int = 30,
             api_key: Optional[str] = None) -> Dict[int, dict]:
    """
    Poll until every measurement is done (terminal, or all probes reported). Returns id -> metadata.
    With `api_key`, stops finished one-offs, which Atlas otherwise leaves running.
    """
    pending = set(measurement_ids)
    meta: Dict[int, dict] = {}
    deadline = time.time() + timeout
    while pending and time.time() < deadline:
        for mid in list(pending):
            m = get_measurement(mid)
            if not m:
                continue
            meta[mid] = m
            scheduled = m.get("probes_scheduled") or 0
            terminal = ((m.get("status") or {}).get("id") or 0) >= TERMINAL_STATUS
            if terminal or (scheduled and len(get_results(mid)) >= scheduled):
                pending.discard(mid)
                if not terminal and api_key:
                    stop(mid, api_key)
        if pending:
            logging.info(
                f"atlas.wait_for(): {len(pending)}/{len(measurement_ids)} still running")
            time.sleep(poll)
    if pending:
        logging.warning(
            f"atlas.wait_for(): timed out with {len(pending)} still running: {sorted(pending)}")
    return meta


def credits_spent(meta: dict) -> int:
    """Credits spent by a measurement."""
    return (meta.get("credits_per_result") or 0) * (meta.get("participant_count") or 0)


def get_results(measurement_id: int) -> List[dict]:
    resp = _request(f"{API}/measurements/{measurement_id}/results/")
    return resp if isinstance(resp, list) else []

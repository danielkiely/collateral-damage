"""Select the fixed in-country RIPE Atlas probes (probes.json)."""

import argparse
import json
import logging
import os
from typing import Dict, List

import atlas
from validation_common import COUNTRIES, PROBES_JSON

PROBES_PER_COUNTRY = 5


def _ipv4_works(p: dict) -> bool:
    return any(t.get("slug") == "system-ipv4-works" for t in p.get("tags", []))


def select_probes(candidates: List[dict], n: int = PROBES_PER_COUNTRY) -> List[dict]:
    """Up to n probes, one per ASN first, preferring ipv4-works and the longest connected."""
    tagged = [p for p in candidates if _ipv4_works(p)]
    if len(tagged) >= n:
        candidates = tagged
    ranked = sorted(candidates, key=lambda p: (not _ipv4_works(p), p.get("status", {}).get("since") or "", p["id"]))
    chosen, seen_asns = [], set()
    for p in ranked:
        if len(chosen) < n and p.get("asn_v4") not in seen_asns:
            chosen.append(p)
            seen_asns.add(p.get("asn_v4"))
    for p in ranked:
        if len(chosen) < n and p not in chosen:
            chosen.append(p)
    return chosen


def _probe_record(p: dict) -> dict:
    return {"id": p["id"], "asn": p.get("asn_v4"), "ipv4_works_tag": _ipv4_works(p),
            "coords": p["geometry"]["coordinates"]}


def report(country_probes: Dict[str, List[dict]]) -> str:
    lines = ["== In-country probes =="]
    for country, probes in sorted(country_probes.items()):
        asns = {p["asn"] for p in probes}
        untagged = sum(not p["ipv4_works_tag"] for p in probes)
        flag = "" if len(probes) >= PROBES_PER_COUNTRY else "   <-- SHORT"
        note = f", {untagged} without ipv4-works tag" if untagged else ""
        lines.append(f"  {country:22s} {len(probes)} probes, {len(asns)} distinct ASNs{note}{flag}")
    return "\n".join(lines) + "\n"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    parser = argparse.ArgumentParser(description="Select the fixed in-country RIPE Atlas probe sets")
    parser.add_argument("--probes-out", default=PROBES_JSON, metavar="FILE")
    args = parser.parse_args()

    country_probes: Dict[str, List[dict]] = {}
    for country, cc in COUNTRIES.items():
        country_probes[country] = [_probe_record(p) for p in select_probes(atlas.get_probes(cc))]
        logging.info(f"select_vantages: {country} ({cc}) -> {[p['id'] for p in country_probes[country]]}")

    os.makedirs(os.path.dirname(args.probes_out), exist_ok=True)
    with open(args.probes_out, "w", encoding="utf-8") as f:
        json.dump({c: {"cc": COUNTRIES[c], "probes": p} for c, p in country_probes.items()}, f, indent=2)
    print(report(country_probes))


if __name__ == "__main__":
    main()

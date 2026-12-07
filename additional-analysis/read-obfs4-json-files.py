#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path
from typing import Dict, Iterable, Optional, Set, Tuple

import duckdb


# -----------------------------
# Parsing helpers
# -----------------------------

def load_bridge_ip_port_mapping(bridges_file: str, con) -> Dict[str, int]:
    """
    Load the bridges-obfs4.txt file, create a mapping of IP addresses to port numbers,
    and insert them into the obfs4bridges table.
    """
    ip_port_mapping: Dict[str, int] = {}
    ip_port_pattern = r'obfs4\s+(\d+\.\d+\.\d+\.\d+):(\d+)'

    p = Path(bridges_file)
    if not p.exists():
        print(f"Warning: Bridges file {bridges_file} not found")
        return ip_port_mapping

    with p.open('r', encoding='utf-8') as f:
        for line in f:
            m = re.search(ip_port_pattern, line.strip())
            if not m:
                continue
            ip, port_s = m.group(1), m.group(2)
            try:
                port = int(port_s)
            except ValueError:
                continue
            ip_port_mapping[ip] = port
            con.execute(
                "INSERT INTO obfs4bridges (ip, port) VALUES (?, ?)",
                [ip, port],
            )
    return ip_port_mapping


def _service_name(svc: dict) -> Optional[str]:
    return svc.get("_decoded") or svc.get("service_name") or svc.get("extended_service_name")


def _as_int(x) -> Optional[int]:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _boolish(x) -> Optional[bool]:
    if isinstance(x, bool):
        return x
    if isinstance(x, (int,)):
        return bool(x)
    if isinstance(x, str):
        s = x.strip().lower()
        if s in {"true", "yes", "1"}:
            return True
        if s in {"false", "no", "0"}:
            return False
    return None


def _normalize_dn(obj: dict) -> str:
    """
    Make a simple, comparable string from a DN-like dict, if present.
    """
    if not isinstance(obj, dict) or not obj:
        return ""
    # Keep key order stable for comparison; lower-case keys/values for robustness
    parts = []
    for k in sorted(obj.keys()):
        v = obj.get(k)
        if isinstance(v, str):
            parts.append(f"{k.lower()}={v.strip().lower()}")
        elif isinstance(v, (list, tuple)):
            parts.append(f"{k.lower()}=" + ",".join(str(i).strip().lower() for i in v if i))
        else:
            parts.append(f"{k.lower()}={str(v).strip().lower()}")
    return "/".join(parts)


def _derive_self_signed(leaf: dict, validation: dict) -> Optional[bool]:
    """
    Try multiple strategies to determine self-signed:
    1) explicit flag if present (rare)
    2) validation.browser_trusted == False does NOT imply self-signed, but if there is an explicit self-signed flag, use it
    3) subject == issuer comparison as fallback
    """
    # 1) explicit fields commonly seen in some datasets
    explicit = leaf.get("self_signed")
    b = _boolish(explicit)
    if b is not None:
        return b

    # Some datasets use validation.self_signed (less common); prefer if present
    if isinstance(validation, dict):
        v_self = _boolish(validation.get("self_signed"))
        if v_self is not None:
            return v_self

    # 3) subject vs issuer equality (common fallback)
    subject = leaf.get("subject") or {}
    issuer = leaf.get("issuer") or {}
    subj_norm = _normalize_dn(subject)
    issuer_norm = _normalize_dn(issuer)
    if subj_norm and issuer_norm:
        return subj_norm == issuer_norm

    # Unknown
    return None


def _iter_cert_info(svc: dict) -> Iterable[Tuple[str, bool]]:
    """
    Yield (domain, self_signed) pairs from the service's TLS certs.
    Looks in common Censys host JSON locations.
    """
    tls = svc.get("tls") or {}
    certs = tls.get("certificates") or {}
    leaf = certs.get("leaf_data") or {}
    validation = certs.get("validation") or {}

    # Compute self-signed once per leaf cert
    self_signed = _derive_self_signed(leaf, validation)
    # Default to False if undetermined (keeps schema boolean and predictable)
    if self_signed is None:
        self_signed = False

    # SANs
    names = leaf.get("names") or []
    for n in names:
        if isinstance(n, str) and n.strip():
            yield n.strip().lower(), bool(self_signed)

    # Common Name
    subj = leaf.get("subject") or {}
    cn = subj.get("common_name")
    if isinstance(cn, str) and cn.strip():
        yield cn.strip().lower(), bool(self_signed)


def _is_http_service(svc: dict) -> bool:
    """
    Heuristic to detect HTTP services regardless of transport.
    """
    name = (_service_name(svc) or "").upper()
    if "HTTP" in name:
        return True
    if "http" in svc:
        return True
    # Some datasets flag protocol stacks; accept known hints
    proto = (svc.get("transport_protocol") or "").lower()
    if proto in {"http"}:
        return True
    return False


# -----------------------------
# Main extraction
# -----------------------------

def get_services(json_obj: dict, ip_port_mapping: Dict[str, int], con) -> None:
    for ip, ip_obj in json_obj.items():
        services = ip_obj.get("services") or []
        obfs4_port = ip_port_mapping.get(ip)

        print(f"\tprocessing IP {ip}")
        if obfs4_port is not None:
            print(f"\t\tobfs4 running on port {obfs4_port}")
        else:
            print("\t\t(no obfs4 port in mapping for this IP)")

        for svc in services:
            port = _as_int(svc.get("port"))
            if port is None:
                continue

            # Skip the obfs4 port for this IP if known.
            if obfs4_port is not None and port == obfs4_port:
                continue

            name = _service_name(svc) or (svc.get("transport_protocol") or "unknown")
            con.execute(
                "INSERT INTO serviceports (ip, port, name) VALUES (?, ?, ?)",
                [ip, port, str(name)],
            )
            tp = svc.get("transport_protocol", "unknown")
            print(f"\t\thas service {name} on port {tp}/{port}")

            # HTTP → extract cert names
            if _is_http_service(svc):
                seen: Set[str] = set()
                for domain, self_signed in _iter_cert_info(svc):
                    if not domain:
                        continue
                    if domain in seen:
                        continue
                    seen.add(domain)
                    con.execute(
                        "INSERT OR IGNORE INTO http_domains (proxyip, proxyport, domainname, self_signed) VALUES (?, ?, ?, ?)",
                        [ip, port, domain, bool(self_signed)],
                    )


# -----------------------------
# CLI / Orchestration
# -----------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Process obfs4 JSON files.")
    parser.add_argument("-d", "--directory", required=True, help="Directory containing JSON files")
    parser.add_argument(
        "-b",
        "--bridges",
        default="external-data/obfs4/bridges-obfs4-ipport.txt",
        help="obfs4 bridge list (default: external-data/obfs4/bridges-obfs4-ipport.txt)",
    )
    parser.add_argument("-D", "--database", default="obfs4.duckdb", help="duckdb output file")
    args = parser.parse_args()

    data_dir = Path(args.directory)
    if not data_dir.is_dir():
        print(f"Error: directory {data_dir} does not exist or is not a directory.")
        return 1

    with duckdb.connect(args.database) as con:
        # Re-create tables fresh each run
        con.sql("DROP TABLE IF EXISTS obfs4bridges")
        con.sql("DROP TABLE IF EXISTS serviceports")
        con.sql("DROP TABLE IF EXISTS http_domains")

        con.sql("CREATE TABLE obfs4bridges (ip VARCHAR(64), port INT)")
        con.sql("CREATE TABLE serviceports (ip VARCHAR(64), port INT, name VARCHAR(255))")
        con.sql("""
            CREATE TABLE http_domains (
                proxyip VARCHAR(64),
                proxyport INT,
                domainname VARCHAR(255),
                self_signed BOOLEAN
            )
        """)
        # De-dup domain rows for same (ip,port,domain)
        con.sql("CREATE UNIQUE INDEX IF NOT EXISTS http_domains_unique ON http_domains(proxyip, proxyport, domainname)")

        print(f"Loading bridge IP-port mapping from {args.bridges}")
        ip_port_mapping = load_bridge_ip_port_mapping(args.bridges, con)
        print(f"Loaded {len(ip_port_mapping)} bridge entries")

        for path in sorted(data_dir.glob("*.json")):
            print(f"\nProcessing {path}")
            try:
                with path.open("r", encoding="utf-8") as f:
                    j = json.load(f)
            except json.JSONDecodeError as e:
                print(f"\tWarning: failed to parse {path.name}: {e}")
                continue
            if not isinstance(j, dict):
                print(f"\tWarning: top-level JSON in {path.name} is not an object; skipping.")
                continue
            get_services(json_obj=j, ip_port_mapping=ip_port_mapping, con=con)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

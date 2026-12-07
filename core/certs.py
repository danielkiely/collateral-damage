"""Fetch, parse and compare TLS leaf certificates."""

import base64
import hashlib
import logging
import socket
import ssl
import subprocess
from typing import Dict, List, Optional

EXACT, EQUIVALENT, MISMATCH = 1, 2, 3


def fetch_leaf_pem(ip: str, hostname: str, timeout: float = 10.0) -> Optional[str]:
    """Leaf certificate (PEM) at ip:443 for SNI `hostname`, unvalidated."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((ip, 443), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=hostname) as tls:
                der = tls.getpeercert(binary_form=True)
    except (OSError, ssl.SSLError) as e:
        logging.warning(f"certs.fetch_leaf_pem(): {hostname} @ {ip}: {type(e).__name__}: {e}")
        return None
    return ssl.DER_cert_to_PEM_cert(der) if der else None


def parse_openssl_output(output: str) -> dict:
    """Serial, issuer, SANs and SPKI SHA-256 from `openssl x509` output."""
    serial, issuer, sans, in_san, key_lines, in_key = None, None, [], False, [], False
    for line in output.splitlines():
        stripped = line.strip()
        if stripped.startswith('serial='):
            serial = stripped[len('serial='):].strip().upper()
        elif stripped.startswith('issuer='):
            issuer = stripped[len('issuer='):].strip()
        elif 'Subject Alternative Name' in stripped:
            in_san = True
        elif stripped == '-----BEGIN PUBLIC KEY-----':
            in_key, in_san = True, False
        elif stripped == '-----END PUBLIC KEY-----':
            in_key = False
        elif in_key:
            key_lines.append(stripped)
        elif in_san and stripped:
            sans += [s.strip() for s in stripped.split(',') if s.strip()]
            in_san = False
    spki = hashlib.sha256(base64.b64decode(''.join(key_lines))).hexdigest() if key_lines else None
    return {'serial': serial, 'issuer': issuer, 'issuer_org': issuer_org(issuer), 'sans': sorted(set(sans)),
            'spki_sha256': spki}


def issuer_org(issuer: Optional[str]) -> Optional[str]:
    """The O= part of an RFC 2253 issuer DN."""
    for part in (issuer or '').split(','):
        if part.strip().startswith('O='):
            return part.strip()[2:]
    return None


def cert_info(pem: str) -> Optional[dict]:
    """Parsed fields of one PEM certificate, or None."""
    try:
        der = ssl.PEM_cert_to_DER_cert(pem)
    except ValueError as e:
        logging.warning(f"certs.cert_info(): bad PEM: {e}")
        return None
    out = subprocess.run(['openssl', 'x509', '-noout', '-serial', '-issuer', '-ext', 'subjectAltName',
                          '-pubkey', '-nameopt', 'RFC2253'], input=pem, capture_output=True, text=True)
    if out.returncode != 0:
        logging.warning(f"certs.cert_info(): openssl failed: {out.stderr.strip()[:200]}")
        return None
    return {'sha256': hashlib.sha256(der).hexdigest(), **parse_openssl_output(out.stdout)}


FIELDS = ('serial', 'spki_sha256', 'issuer', 'issuer_org')


def field_matches(candidate: Optional[dict], others: List[dict]) -> Optional[Dict[str, bool]]:
    """Per field, whether any of `others` has the same value. None if nothing to compare."""
    others = [o for o in others if o]
    if not candidate or not others:
        return None
    return {f: any(o.get(f) == candidate.get(f) for o in others) for f in FIELDS}


def match_level(candidate: Optional[dict], others: List[dict]) -> Optional[int]:
    """1 exact (same fingerprint), 2 same issuer and SANs, 3 mismatch. None if nothing to compare."""
    others = [o for o in others if o]
    if not candidate or not others:
        return None
    if any(o['sha256'] == candidate['sha256'] for o in others):
        return EXACT
    if any(o['issuer'] == candidate['issuer'] and o['sans'] == candidate['sans'] for o in others):
        return EQUIVALENT
    return MISMATCH

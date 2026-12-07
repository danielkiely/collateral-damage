#!/usr/bin/env bash
set -euo pipefail

# Usage: ./verify-bridges-with-pop-domains.sh bridges-with-pop-domains.csv > verified-bridges-with-pop-domains.csv
# Output CSV columns: proxyip,domainname,protocol,status_code

INPUT="${1:-}"
if [[ -z "${INPUT}" || ! -f "${INPUT}" ]]; then
  echo "Usage: $0 path/to/input.csv" >&2
  exit 1
fi

# Print CSV header for successes
echo "proxyip,domainname,protocol,status_code"

# Function: hit a URL via IP with the desired Host, return HTTP status (or empty on failure)
curl_check() {
  local proto="$1" ip="$2" host="$3" port="$4"
  # -m/--connect-timeout: keep things snappy
  # --resolve: force host:port to the given IP (sets SNI for HTTPS too)
  curl -m 8 --connect-timeout 4 -sS -o /dev/null \
    -H "Host: ${host}" \
    -A "reachability-check/1.0" \
    --write-out '%{http_code}' \
    --resolve "${host}:${port}:${ip}" \
    "${proto}://${host}/" 2>/dev/null || true
}

# Read CSV (proxyip,domainname,rank), skip header
# Assumes no embedded commas in fields
tail -n +2 "$INPUT" | tr -d '\r' | while IFS=',' read -r proxyip domainname rank; do
  # skip blank lines
  [[ -z "${proxyip:-}" || -z "${domainname:-}" ]] && continue

  # Try HTTPS first (port 443), then HTTP (port 80)
  status_https="$(curl_check https "$proxyip" "$domainname" 443)"
  # Consider 200–399 a success (OK/redirect)
  if [[ "$status_https" =~ ^[23][0-9][0-9]$ ]]; then
    echo "${proxyip},${domainname},https,${status_https}"
    continue
  fi

  status_http="$(curl_check http "$proxyip" "$domainname" 80)"
  if [[ "$status_http" =~ ^[23][0-9][0-9]$ ]]; then
    echo "${proxyip},${domainname},http,${status_http}"
  fi
done

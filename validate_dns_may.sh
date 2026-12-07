#!/usr/bin/env bash
# First DNS validation (May 2026): RIPE Atlas DNS measurements vs. the VPN exit.
#   kickoff  measure the domains in SAMPLE (a per-country sample made with utils/sample_domains.py)
#   topup    top countries up to the target with more domains from DOMAINS
#   collect  fetch results and compare ASes

set -euo pipefail

cleanup() {
    sudo pkill openvpn 2>/dev/null || true
}
trap cleanup EXIT INT TERM

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$SCRIPT_DIR/.venv/bin/python"
RIPE_PY="$SCRIPT_DIR/core/validate_dns_may.py"

DOMAINS="${DOMAINS:-$SCRIPT_DIR/external-data/domain_lists/domains.csv}"
SAMPLE="${SAMPLE:-$SCRIPT_DIR/external-data/domain_lists/domains_sample.csv}"
IDS_FILE="${IDS_FILE:-$SCRIPT_DIR/scratch/ripe/measurement_ids.csv}"
RESULTS_FILE="${RESULTS_FILE:-$SCRIPT_DIR/scratch/ripe/ripe_results.csv}"
ASN_FILE="${ASN_FILE:-$SCRIPT_DIR/external-data/asn.dat}"
LOG_FILE="${LOG_FILE:-$SCRIPT_DIR/scratch/ripe/ripe.log}"

PHASE="${1:-}"
if [[ -z "$PHASE" ]]; then
    echo "Usage: $0 {kickoff|topup|collect} [extra args for validate_dns_may.py]"
    exit 1
fi
shift

mkdir -p "$(dirname "$LOG_FILE")"

if [[ "$PHASE" == "kickoff" ]]; then
    if [[ -z "${RIPE_API_KEY:-}" ]]; then
        echo "Error: RIPE_API_KEY is not set." >&2
        exit 1
    fi
    mkdir -p "$(dirname "$IDS_FILE")"
    "$PYTHON" "$RIPE_PY" kickoff \
        -d "$SAMPLE" \
        -o "$IDS_FILE" \
        -l "$LOG_FILE" \
        -k "$RIPE_API_KEY" \
        "$@"
    echo ""
    echo "Kickoff complete. Measurement IDs: $IDS_FILE"

elif [[ "$PHASE" == "topup" ]]; then
    if [[ -z "${RIPE_API_KEY:-}" ]]; then
        echo "Error: RIPE_API_KEY is not set." >&2
        exit 1
    fi
    if [[ ! -f "$IDS_FILE" ]]; then
        echo "Error: IDs file not found: $IDS_FILE" >&2
        echo "Run ./validate_dns_may.sh kickoff first." >&2
        exit 1
    fi
    echo "  full domains : $DOMAINS"
    echo "  sample file  : $SAMPLE"
    echo "  IDs file     : $IDS_FILE"
    "$PYTHON" "$RIPE_PY" topup \
        -d "$DOMAINS" \
        -s "$SAMPLE" \
        -i "$IDS_FILE" \
        -l "$LOG_FILE" \
        -k "$RIPE_API_KEY" \
        "$@"
    echo ""
    echo "Topup complete. IDs file: $IDS_FILE"
    echo "Run: ./validate_dns_may.sh collect"

elif [[ "$PHASE" == "collect" ]]; then
    if [[ ! -f "$IDS_FILE" ]]; then
        echo "Error: IDs file not found: $IDS_FILE" >&2
        echo "Run ./validate_dns_may.sh kickoff first." >&2
        exit 1
    fi
    mkdir -p "$(dirname "$RESULTS_FILE")"
    COLLECT_ARGS=()
    if [[ -n "${RIPE_API_KEY:-}" ]]; then
        COLLECT_ARGS+=(-k "$RIPE_API_KEY")
    else
        echo "Warning: RIPE_API_KEY not set — RIPE failures will not be retried." >&2
    fi
    "$PYTHON" "$RIPE_PY" collect \
        -i "$IDS_FILE" \
        -r "$RESULTS_FILE" \
        -a "$ASN_FILE" \
        -l "$LOG_FILE" \
        "${COLLECT_ARGS[@]}" \
        "$@"
    echo ""
    echo "Collect complete. Results: $RESULTS_FILE"

else
    echo "Unknown phase '$PHASE'. Use 'kickoff', 'topup' or 'collect'." >&2
    exit 1
fi

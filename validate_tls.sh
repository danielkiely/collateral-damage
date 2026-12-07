#!/usr/bin/env bash
# TLS certificate comparison. Connect to one country's VPN before kickoff.
#
#   ./validate_tls.sh kickoff -c Turkey --host-ip <host IP>   # needs RIPE_API_KEY
#   ./validate_tls.sh collect
#   ./validate_tls.sh analyze
#   ./validate_tls.sh all          # every country in $PROBES_JSON: connect, kickoff, collect, analyze, top up

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="$SCRIPT_DIR/.venv/bin/python"

OUT_DIR="${OUT_DIR:-$SCRIPT_DIR/scratch/validation/certs}"
LOG_FILE="${LOG_FILE:-$OUT_DIR/certs.log}"
RESUME="${RESUME:-1}"

PHASE="${1:-}"
if [[ -z "$PHASE" ]]; then
    echo "Usage: $0 {kickoff|collect|analyze} [extra args]"
    exit 1
fi
shift

mkdir -p "$OUT_DIR"
VALIDATE_TLS=("$PYTHON" "$SCRIPT_DIR/core/validate_tls.py" -l "$LOG_FILE" -o "$OUT_DIR")

case "$PHASE" in
    kickoff)
        if [[ -z "${RIPE_API_KEY:-}" ]]; then
            echo "Error: RIPE_API_KEY is not set." >&2
            exit 1
        fi
        RESUME_ARGS=()
        [[ "$RESUME" == "1" ]] && RESUME_ARGS+=(--resume)
        "${VALIDATE_TLS[@]}" kickoff "${RESUME_ARGS[@]}" "$@"
        ;;
    all)
        [[ -n "${RIPE_API_KEY:-}" && -n "${PROBES_JSON:-}" ]] || { echo "Error: set RIPE_API_KEY and PROBES_JSON." >&2; exit 1; }
        HOST_IP=$(curl -s --max-time 10 https://api.ipify.org)
        [[ -n "$HOST_IP" ]] || { echo "Error: cannot determine the host IP." >&2; exit 1; }
        mapfile -t COUNTRIES < <("$PYTHON" -c "import json, os; print('\n'.join(sorted(json.load(open(os.environ['PROBES_JSON'])))))")
        # Round 1 measures 30 domains per country; rounds 2-3 top up countries short of 30 comparable.
        for round in 1 2 3; do
            for c in "${COUNTRIES[@]}"; do
                "${VALIDATE_TLS[@]}" kickoff --resume --connect -c "$c" --host-ip "$HOST_IP" || echo "kickoff failed: $c" >&2
            done
            "${VALIDATE_TLS[@]}" collect
            "${VALIDATE_TLS[@]}" analyze
        done
        ;;
    collect|analyze)
        "${VALIDATE_TLS[@]}" "$PHASE" "$@"
        ;;
    *)
        echo "Unknown phase '$PHASE'." >&2
        exit 1
        ;;
esac

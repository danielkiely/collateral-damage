#!/usr/bin/env bash
# Main web-objects experiment
set -euo pipefail

if [ "${FULL_CRAWL:-0}" != "1" ]; then
    echo "This runs the full crawl over the study's domain lists, which include adult," >&2
    echo "gambling and piracy sites. It is not part of the artifact evaluation (see demo/)." >&2
    echo "To run it anyway: FULL_CRAWL=1 $0 $*" >&2
    exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")"

PYTHON=".venv/bin/python"
if [ ! -x "$PYTHON" ]; then
    echo "[error] $PYTHON not found; create .venv and pip install -r requirements.txt" >&2
    exit 1
fi

DOMAINS="${DOMAINS:-external-data/domain_lists/domains.csv}"
OUTPUT="${OUTPUT:-scratch/main/web_objects.csv}"
LOG_FILE="${LOG_FILE:-scratch/main/main.log}"

if [ ! -f "$DOMAINS" ]; then
    echo "[error] domains file not found: $DOMAINS" >&2
    exit 1
fi

RESUME_FLAG="--resume"
if [ "${RESUME:-1}" = "0" ]; then
    RESUME_FLAG=""
    echo "[run] RESUME=0 — fresh run, overwriting $OUTPUT"
fi

mkdir -p "$(dirname "$OUTPUT")" "$(dirname "$LOG_FILE")"

sudo -v

cleanup() {
    sudo pkill openvpn 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[run] domains=$DOMAINS output=$OUTPUT log=$LOG_FILE"
xvfb-run -a -s "-screen 0 1280x1024x24" "$PYTHON" run.py \
    -w "$DOMAINS" \
    -o "$OUTPUT" \
    -l "$LOG_FILE" \
    $RESUME_FLAG

echo "[done] output: $OUTPUT"

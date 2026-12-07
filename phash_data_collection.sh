#!/usr/bin/env bash
set -euo pipefail

if [ "${FULL_CRAWL:-0}" != "1" ]; then
    echo "This runs the full crawl over the study's domain lists, which include adult," >&2
    echo "gambling and piracy sites. It is not part of the artifact evaluation (see demo/)." >&2
    echo "To run it anyway: FULL_CRAWL=1 $0 $*" >&2
    exit 1
fi

DOMAINS="external-data/domain_lists/domains.csv"
SCRATCH="scratch"

providers=("ec2" "azure" "cloudflare" "cloudfront" "fastly" "googlecloud")

sudo -v

find /tmp -maxdepth 1 -name 'uc_*' -mmin +60 -exec rm -rf {} + 2>/dev/null || true

cleanup() {
    ./firewall_down.sh || true
    sudo pkill openvpn 2>/dev/null || true
}
trap cleanup EXIT INT TERM

for p in "${providers[@]}"; do
    RUN_NAME="$p"
    OUTDIR="$SCRATCH/$RUN_NAME"
    SENTINEL="$OUTDIR/.complete"
    IPV4="external-data/ip_lists/csv-files/${RUN_NAME}_ip_v4.csv"
    IPV6="external-data/ip_lists/csv-files/${RUN_NAME}_ip_v6.csv"

    if [ -f "$SENTINEL" ]; then
        echo "[skip] $RUN_NAME — sentinel $SENTINEL exists"
        continue
    fi

    mkdir -p "$OUTDIR"
    echo "[run] $RUN_NAME — loading firewall"
    ./firewall_up.sh "$IPV4" "$IPV6"

    xvfb-run -a -s "-screen 0 1280x1024x24" python core/screenshots.py \
        -r "$RUN_NAME" \
        -d "$DOMAINS" \
        -o "$OUTDIR/screenshots_$RUN_NAME.csv" \
        -s "$OUTDIR" \
        -l "$OUTDIR/screenshots_$RUN_NAME.log" \
        --resume

    ./firewall_down.sh
    touch "$SENTINEL"
    echo "[done] $RUN_NAME"
done

echo "[all done]"

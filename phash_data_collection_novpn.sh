#!/usr/bin/env bash
# No-VPN control experiment for a single country.
set -euo pipefail

if [ "${FULL_CRAWL:-0}" != "1" ]; then
    echo "This runs the full crawl over the study's domain lists, which include adult," >&2
    echo "gambling and piracy sites. It is not part of the artifact evaluation (see demo/)." >&2
    echo "To run it anyway: FULL_CRAWL=1 $0 $*" >&2
    exit 1
fi

DOMAINS="external-data/domain_lists/domains.csv"
COUNTRY="${1:-Russia}"
IFACE="${FILTER_IFACE:-$(ip route show default | awk '{print $5; exit}')}"

slug="$(echo "$COUNTRY" | tr '[:upper:] ' '[:lower:]_')"
if [ "$COUNTRY" = "Russia" ]; then
    SCRATCH="${2:-scratch/novpn}"
else
    SCRATCH="${2:-scratch/novpn_${slug}}"
fi

if ! cut -d, -f1 "$DOMAINS" | grep -qxF "$COUNTRY"; then
    echo "Country label '$COUNTRY' not found as a row in $DOMAINS (column 1)." >&2
    exit 1
fi
echo "[config] country='$COUNTRY' scratch='$SCRATCH' iface='$IFACE'"

runs=("baseline1" "baseline2" "ec2" "azure" "cloudflare" "cloudfront" "fastly" "googlecloud")
baselines=("baseline1" "baseline2")

is_baseline() {
    local r="$1"
    for b in "${baselines[@]}"; do
        [ "$r" = "$b" ] && return 0
    done
    return 1
}

sudo -v

cleanup() {
    ./firewall_down.sh 2>/dev/null || true
    sudo pkill openvpn 2>/dev/null || true
}
trap cleanup EXIT INT TERM

for r in "${runs[@]}"; do
    OUTDIR="$SCRATCH/$r"
    SENTINEL="$OUTDIR/.complete"

    if [ -f "$SENTINEL" ]; then
        echo "[skip] $r — sentinel $SENTINEL exists"
        continue
    fi

    mkdir -p "$OUTDIR"

    if is_baseline "$r"; then
        echo "[run] $r — no firewall, no VPN"
    else
        IPV4="external-data/ip_lists/csv-files/${r}_ip_v4.csv"
        IPV6="external-data/ip_lists/csv-files/${r}_ip_v6.csv"
        echo "[run] $r — loading firewall on $IFACE"
        FILTER_IFACE="$IFACE" ./firewall_up.sh "$IPV4" "$IPV6"
    fi

    xvfb-run -a -s "-screen 0 1280x1024x24" .venv/bin/python core/screenshots.py \
        -r "$r" \
        -d "$DOMAINS" \
        -o "$OUTDIR/screenshots_$r.csv" \
        -s "$OUTDIR" \
        -l "$OUTDIR/screenshots_$r.log" \
        --no-vpn \
        --country "$COUNTRY" \
        --resume

    if ! is_baseline "$r"; then
        ./firewall_down.sh
    fi

    touch "$SENTINEL"
    echo "[done] $r"
done

echo "[all done]"

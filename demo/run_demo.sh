#!/usr/bin/env bash
# Small end-to-end crawl without a VPN: web objects, then screenshots with and
# without Cloudflare blocked, then pHash. Run inside the Docker image with
# --cap-add NET_ADMIN (needed for nftables).
set -euo pipefail
cd "$(dirname "$0")/.."

DOMAINS=demo/domains.csv
export POOL_SIZE="${POOL_SIZE:-2}"
OUT=out/demo
IFACE="${FILTER_IFACE:-eth0}"
XVFB=(xvfb-run -a -s "-screen 0 1280x1024x24")
mkdir -p "$OUT"

trap './firewall_down.sh >/dev/null 2>&1 || true' EXIT

echo "== 1. Web objects"
"${XVFB[@]}" python run.py --no-vpn -w "$DOMAINS" -o "$OUT/web_objects.csv" -l "$OUT/web_objects.log"

echo "== 2. Screenshots"
for run in baseline1 baseline2 cloudflare; do
    if [ "$run" = cloudflare ]; then
        FILTER_IFACE="$IFACE" ./firewall_up.sh \
            external-data/ip_lists/csv-files/cloudflare_ip_v4.csv \
            external-data/ip_lists/csv-files/cloudflare_ip_v6.csv
    fi
    "${XVFB[@]}" python core/screenshots.py --no-vpn --country Demo -r "$run" -d "$DOMAINS" \
        -o "$OUT/screenshots/$run.csv" -s "$OUT/screenshots/$run" -l "$OUT/screenshots/$run.log"
    [ "$run" = cloudflare ] && ./firewall_down.sh
    touch "$OUT/screenshots/$run/.complete"
done

echo "== 3. pHash"
python analysis/phash.py -m "$OUT/screenshots" -o "$OUT/phash_results.csv" -l "$OUT/phash.log"
python -c "from analysis import plots; plots.save_phash_cdfs('$OUT/phash_results.csv', '$OUT')"

echo "Done. Outputs in $OUT/"

#!/usr/bin/env bash
if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <date> (e.g. 202603)"
    exit 1
fi

DATE=$1
OUTDIR="external-data/CrUX"
BASE_URL="https://raw.githubusercontent.com/InternetHealthReport/crux-top-lists-country/main/data/country"

COUNTRIES=(ae az bh by cn eg et hk kz pk ru rw sa th tr tw uz ve vn)

for code in "${COUNTRIES[@]}"; do
    url="${BASE_URL}/${code}/${DATE}.csv.gz"
    outfile="${OUTDIR}/${DATE}_${code}.csv"

    echo "Downloading ${code}..."
    curl -Lf "$url" | gunzip > "$outfile"

    if [ $? -ne 0 ]; then
        echo "Failed: ${code}"
        rm -f "$outfile"
    fi
done

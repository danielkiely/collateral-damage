#!/usr/bin/env bash
# Regenerate the paper's figures and tables from the data in results/ and
# additional-analysis/. Outputs go to out/. Run inside the Docker image.
# Table 4 queries the public RIPE Atlas and RIPEstat APIs (no key needed).
set -euo pipefail
cd "$(dirname "$0")"
OUT=out
mkdir -p "$OUT"

check() {  # check <generated> <committed>
    if diff -q --strip-trailing-cr "$1" "$2" >/dev/null; then echo "  OK: $1 matches $2"; else echo "  DIFFERS: $1 vs $2"; fi
}

echo "== Figures 2-5 (web objects)"
python -m analysis.make_webobj_figures --input results/WebObjects/web_objects.csv --out "$OUT/webobjects"

echo "== Figures 6-9, Table 3 (pHash)"
python -m analysis.make_phash_figures --out "$OUT/phash"
check "$OUT/phash/table_3.csv" results/Screenshots/table_3.csv

echo "== Table 4 (DNS/ASN validation)"
python analysis/residential_probes.py rerun external-data/asn_20261104.dat --out "$OUT/table4/rerun"
python analysis/residential_probes.py rwanda external-data/asn_20260529.dat --out "$OUT/table4/rwanda"
for d in rerun rwanda; do
    check "$OUT/table4/$d/residential_summary.csv" "results/Ripe/$d/residential_summary.csv"
done
python - "$OUT"/table4/{rerun,rwanda}/residential_summary.csv <<'PY'
import sys, pandas as pd
df = pd.concat(pd.read_csv(f) for f in sys.argv[1:])
df = df[df.country != "TOTAL"].sort_values("country")
for _, r in df.iterrows():
    print(f"  {r.country:22s} {100 * r.match_residential / r.residential_comparable:5.1f}%")
PY

echo "== Tables 5-6 (TLS certificates)"
mkdir -p "$OUT/certs"
cp results/Certs/rerun/tls_measurements.csv results/Certs/rerun/tls_vpn.jsonl "$OUT/certs/"
gunzip -c results/Certs/rerun/tls_atlas.jsonl.gz > "$OUT/certs/tls_atlas.jsonl"
python core/validate_tls.py -l "$OUT/certs/certs.log" -o "$OUT/certs" analyze
check "$OUT/certs/tls_summary.csv" results/Certs/rerun/tls_summary.csv
python -c "import pandas as pd; print(pd.read_csv('$OUT/certs/tls_summary.csv')[['country', 'all_three_match', 'issuer_match', 'issuer_org_match']].to_string(index=False))"

echo "== Section 5, Appendix B"
python additional-analysis/tables.py | tee "$OUT/additional_tables.txt"

echo "== Section 5.3: web objects from cdn.sstatic.net (Snowflake's front)"
python -c "import pandas as pd; print(pd.read_csv('results/WebObjects/web_objects.csv').url.str.contains('cdn.sstatic.net', regex=False).sum())"

echo "Done. Outputs in $OUT/"

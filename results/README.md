# Results

## WebObjects/ (Section 6.2.1, Figures 2-5)

`web_objects.csv`: one row per embedded object (iframe, img, script, meta, source, video) on
each country's top sites, crawled in May 2026.

| Column | Meaning |
|---|---|
| `domain`, `country` | Site and country list it came from |
| `url`, `ip`, `tag`, `attr` | Object URL, resolved IP, HTML tag and attribute |
| `provider`, `covered by` | Provider whose published range contains `ip`, and the matching CIDR (empty if none) |
| `vpn ip` | VPN exit IP used for the crawl |
| `secrank?` | `True` if the site came from the SecRank list (China) |

In Belarus rows, `vpn ip` is `host`: the crawler read its IP before the VPN's routes came up
and recorded the host's own address, which we removed. We manually confirmed that the crawl
itself went through the VPN.

Hong Kong, Taiwan and Ethiopia rows are not in the paper and are dropped by the figure script.
`aws` rows are split into EC2 and CloudFront by `analysis/make_webobj_figures.py`.

## Screenshots/ (Section 6.2.2, Figures 6-9, Table 3)

- `phash_results.csv`: per site, the pHash distance between the two unblocked screenshots
  (`pHashDifference_baseline`) and between the first unblocked screenshot and the one taken
  with each provider blocked. 64 means the page did not load.
- `phash_russia_novpn.csv`, `phash_saudi_arabia_novpn.csv`: the same, crawled without a VPN.
  These replace the VPN rows for Russia and Saudi Arabia in the paper.
- `fotn_scores.csv`: Freedom on the Net scores.
- `table_3.csv`, `difference_areas_under_curve.csv`, `*_freedom_trend.pdf`, `phash_graphs/`:
  outputs of `analysis/make_phash_figures.py`.

## Ripe/ (Appendix A, Table 4)

- `ripe_results.csv`: the May 2026 DNS comparison (VPN vs. five RIPE Atlas probes per
  country). `fail_code`: 0 success, 1 probes failed to resolve, 2 VPN failed to resolve.
- `rerun/`: the November 2026 rerun on residential probes, used for Table 4.
  `measurements.csv` (Atlas measurement IDs and the VPN's answer), `results.jsonl.gz` (raw
  Atlas results), `probes.csv` (probe classification), `residential_rows.csv` (per domain),
  `residential_summary.csv` (per country).
- `rwanda/`: Rwanda's May run restricted to its one residential probe (the exit was retired
  before the rerun).

## Certs/rerun/ (Appendix A, Tables 5 and 6)

TLS certificates from residential probes and the VPN exits, November 2026.
`tls_measurements.csv` (Atlas IDs), `tls_atlas.jsonl.gz` (raw Atlas results),
`tls_vpn.jsonl` (certificates fetched through the VPN), `tls_results.csv` (per domain and
source), `tls_summary.csv` (per country, including the exit IP).

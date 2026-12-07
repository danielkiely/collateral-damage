# External data

| Path | Contents | Source |
|---|---|---|
| `CrUX/202603_<cc>.csv` | Per-country CrUX top sites, March 2026 | [crux-top-lists-country](https://github.com/InternetHealthReport/crux-top-lists-country) (`utils/download_crux.sh`) |
| `SecRank/` | SecRank lists for China | [secrank.cn](https://secrank.cn/) |
| `domain_lists/domains.csv` | Top 1,000 sites per country, one row each: `Country,url1,url2,...`. China rows use SecRank (`China secrank`) | Built with `utils/crux_processing.py`, `utils/secrank.py` |
| `ip_lists/raw-data/` | Provider IP ranges as published | AWS [ip-ranges.json](https://ip-ranges.amazonaws.com/ip-ranges.json) (2026-04-28), Azure [Service Tags](https://www.microsoft.com/en-us/download/details.aspx?id=56519) (2026-05-27), Google Cloud [cloud.json](https://www.gstatic.com/ipranges/cloud.json) (2026-05-27), [Cloudflare](https://www.cloudflare.com/ips/), [Fastly](https://api.fastly.com/public-ip-list) |
| `ip_lists/csv-files/` | The same ranges as CSV, used by the crawler and `firewall_up.sh`. `ec2_*` and `cloudfront_*` are the AWS ranges with service `EC2`/`EC2_INSTANCE_CONNECT` and `CLOUDFRONT`/`CLOUDFRONT_ORIGIN_FACING`. `ibm.csv` was also checked, but no crawled object matched it, so IBM is not in the paper | `utils/createipcsv.py` |
| `asn_20260529.dat`, `asn_20261104.dat` | IP-to-AS tables for the May and November DNS validation runs | RouteViews |
| `asn.dat` | IP-to-AS table used by `core/validate_dns_may.py` | RouteViews |
| `validation/` | RIPE Atlas probes and domains used for validation | `core/select_vantages.py`, `analysis/residential_probes.py select`, `core/validate_tls.py rank` |

The DNS validation (Appendix A) checks whether a domain resolves to the same autonomous system (AS)
from the VPN exit as from in-country RIPE Atlas probes. The `asn_*.dat` files map an IP address to
the AS that announces it. They are BGP routing tables (RIBs) from
[RouteViews](https://www.routeviews.org/), converted with
[pyasn](https://github.com/hadiasghari/pyasn). Each one is dated to match its measurement run,
since IP-to-AS mappings change over time.

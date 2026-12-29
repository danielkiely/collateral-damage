# Additional analysis (Section 5, Appendix B)

`python tables.py` prints the CrUX domains found in each edge network (Table 2).

The WebTunnel numbers (Section 5.1), Table 8 (services next to obfs4 bridges) and the CrUX
domains co-hosted with obfs4 bridges (Appendix B) are not reproducible from this repository.
They need the bridges' network addresses, which we do not publish (see the paper's Ethical
Considerations appendix). The scripts that collected and analyzed that data are included:
`tables.py` runs the WebTunnel and Table 8 queries if `webtunnel_test_results.csv`, or
`obfs4-info.tar.gz` and `external-data/obfs4/bridges-obfs4-ipport.txt`, are placed here, and
otherwise prints a notice.

| File | Contents |
|---|---|
| `netshuffle-domains/<network>.csv` | Domains in TLS certificates served from each edge network's address space (`get-webhosts-in-IP-range.py`, Censys) |
| `crux-list/202505-domains.csv` | CrUX global top million, May 2025 |
| `external-data/tranco/top-1m.csv` | Tranco list 5X8JN, July 2025 (used for Section 5.1) |

| Script | Functionality |
|---|---|
| `test-webtunnel.py` | Connect to each WebTunnel bridge listed by the [Tor Bridges Collector](https://github.com/scriptzteam/Tor-Bridges-Collector); needs `tor` |
| `grab-obfs4-data-from-censys.py` | Fetch Censys host records for the obfs4 bridge IPs |
| `read-obfs4-json-files.py` | Load those records into DuckDB to count services (Table 8) |
| `verify-bridges-with-pop-domains.sh` | Check which HTTPS services naming a CrUX domain answered |
| `get-webhosts-in-IP-range.py` | Collect the edge-network certificates (Table 2) |

`get-webhosts-in-IP-range.py` needs `CENSYS_PAT` and `CENSYS_ORG_ID`.
`grab-obfs4-data-from-censys.py` used the Censys Legacy Search API, which no longer exists.

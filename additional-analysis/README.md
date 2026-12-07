# Additional analysis (Section 5, Appendix B)

`python tables.py` prints the WebTunnel numbers (Section 5.1) and the CrUX domains found in each
edge network (Table 2).

Table 8 (services next to obfs4 bridges) is not reproducible from this repository. It needs the
list of obfs4 bridge IP:port pairs from the Tor Bridges Collector, which we do not publish (see the
paper's Ethical Considerations appendix). `tables.py` computes Table 8 if that list is placed at
`external-data/obfs4/bridges-obfs4-ipport.txt`.

| File | Contents |
|---|---|
| `webtunnel_test_results.csv` | Result of connecting to each of the 313 listed WebTunnel bridges, July 2025 (`test-webtunnel.py`) |
| `netshuffle-domains/<network>.csv` | Domains in TLS certificates served from each edge network's address space (`get-webhosts-in-IP-range.py`, Censys) |
| `obfs4-info.tar.gz` | Censys host records for obfs4 bridge IPs, July 2025 (`grab-obfs4-data-from-censys.py`) |
| `bridges-with-pop-domains.csv` | HTTPS services on obfs4 bridges whose certificate names a CrUX domain |
| `verified-bridges-with-pop-domains.csv` | The subset that answered (`verify-bridges-with-pop-domains.sh`) |
| `crux-list/202505-domains.csv` | CrUX global top million, May 2025 |
| `external-data/tranco/top-1m.csv` | Tranco list 5X8JN, July 2025 |

`get-webhosts-in-IP-range.py` needs `CENSYS_PAT` and `CENSYS_ORG_ID`.
`grab-obfs4-data-from-censys.py` used the Censys Legacy Search API, which no longer exists.
`test-webtunnel.py` reads `external-data/webtunnel/bridges-webtunnel` from the
[Tor Bridges Collector](https://github.com/scriptzteam/Tor-Bridges-Collector) and needs `tor`.

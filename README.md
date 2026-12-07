# Evaluating the Collateral Damage Argument

Code and data for the PETS 2027 paper *Evaluating the Collateral Damage Argument*
(Daniel Kiely and Micah Sherr).

This work evaluates the collateral damage argument: the belief that censors avoid blocking
censorship resistance systems (CRSes) due to the political, economic, and social costs of
disrupting popular services. We measure what a censor would lose by blocking the
infrastructure that CRSes rely on:

- **Edge-based CRSes (Section 5):** Measures which popular sites share infrastructure with WebTunnel
  bridges and with the edge networks used by NetShuffle and Conjure, and which services run
  next to obfs4 bridges (Appendix B).
- **Service-based CRSes (Section 6):** Measures how much of the popular web would break if a CDN or cloud
  provider were blocked. We crawl each censored country's top 1,000 sites through a VPN exit in
  that country, record which embedded objects are hosted on popular cloud and CDN providers, and
  screenshot each site with and without that provider blocked.

The paper: *link to come*.

See [ARTIFACT-APPENDIX.md](ARTIFACT-APPENDIX.md) for the artifact evaluation: setup, which
script produces each figure and table, and limitations.

## Quick start

```bash
docker build -t collateral-damage .
docker run --rm -v "$PWD":/artifact collateral-damage ./reproduce.sh              # all figures/tables -> out/
docker run --rm --shm-size=2g --cap-add NET_ADMIN -v "$PWD":/artifact \
    collateral-damage demo/run_demo.sh                                           # small crawl -> out/demo/
```

## Layout

| Path | Contents |
|---|---|
| `run.py`, `run.sh`, `core/scrape.py` | Web-object crawl (Section 6.2.1). |
| `core/screenshots.py`, `phash_data_collection.sh`, `firewall_{up,down}.sh` | Screenshot crawl with a provider blocked by nftables (Section 6.2.2). |
| `phash_data_collection_novpn.sh` | Same screenshot crawl without a VPN (Russia, Saudi Arabia). |
| `core/vpn.py` | OpenVPN connection per country. |
| `core/ipchecker.py` | Maps an IP to a provider's published ranges. |
| `core/validate_dns.py`, `analysis/residential_probes.py` | VPN validation, DNS (Appendix A, Table 4). |
| `validate_tls.sh`, `core/validate_tls.py` | VPN validation, TLS (Appendix A, Tables 5 and 6). |
| `validate_dns_may.sh`, `core/validate_dns_may.py` | First DNS validation (May 2026). Used for Rwanda (Table 4) because Rwanda could not be rerun. |
| `analysis/` | pHash computation and the figures/tables. |
| `additional-analysis/` | WebTunnel, edge networks and obfs4 (Section 5, Appendix B). |
| `external-data/` | Inputs: top-site lists, provider IP ranges, IP-to-AS tables, probe lists. |
| `results/` | Collected data and the paper's outputs. |
| `demo/` | Small no-VPN crawl for testing. |
| `utils/` | Scripts that built the domain and IP-range lists. |

## License

Code: MIT ([LICENSE](LICENSE)). Data we collected: CC BY 4.0. Third-party data
(CrUX, SecRank, Tranco, provider IP lists, RouteViews routing tables) keeps its original terms.

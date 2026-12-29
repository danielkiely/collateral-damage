# Artifact Appendix

Paper title: **Evaluating the Collateral Damage Argument**

Requested Badge(s):
  - [x] **Available**
  - [x] **Functional**
  - [ ] **Reproduced**

## Description

Daniel Kiely and Micah Sherr. *Evaluating the Collateral Damage Argument.* Proceedings on
Privacy Enhancing Technologies (PoPETs), 2027.

The artifact contains:

- The crawler used in Section 5.3 and Section 6: it visits each country's top 1,000 sites through a VPN exit
  in that country, records embedded web objects and the provider hosting each object, and takes
  screenshots while a provider's IP ranges are blocked with nftables.
- The VPN validation code (Appendix A): DNS and TLS-certificate comparisons against
  residential RIPE Atlas probes.
- The collected data behind the figures and tables in Sections 5 and 6 and Appendices A and B,
  except the Tor bridge data (see below).
- Scripts that regenerate those figures and tables from the data.

### Security/Privacy Issues and Ethical Concerns

- `demo/run_demo.sh` adds an nftables table (`inet collateral`) that drops traffic to
  Cloudflare. Run inside Docker, it only affects the container. Run on a host, it affects the
  host until `./firewall_down.sh` (the script removes it on exit).
- The demo visits ten popular, benign sites (`demo/domains.csv`). The full domain lists
  (`external-data/domain_lists/domains.csv`) contain adult, gambling and piracy sites that are
  popular in the studied countries.
- We do not publish network addresses or other identifying information for Tor bridges, as
  described in the paper's Ethical Considerations appendix. This covers the WebTunnel test
  results (Section 5.1) and the obfs4 bridge list, Censys host records and co-hosted services
  (Table 8 and Appendix B). The scripts that collected and analyzed them are included.

## Basic Requirements

### Hardware Requirements

Can run on a laptop; no GPU or other special hardware. We tested the evaluation on a MacBook
Pro (Apple M2 Max, 32 GB RAM) with Docker Desktop's default limits (12 CPUs, 8 GB memory).

The full crawl and validation ran on a Linux server: Intel Xeon E5-2620 v4 (8 cores, 16
threads), 32 GB RAM, 1 Gbit/s Ethernet, Ubuntu 26.04, 12 concurrent Chrome instances.

### Software Requirements

1. OS: any OS that runs Docker. The image is Debian 12 (bookworm), `linux/amd64`. We tested
   on macOS 26.6, where the image runs under emulation and Docker prints a platform warning,
   which is expected,
   and natively on Ubuntu 22.04. The full crawl and validation (not needed for this evaluation) ran on
   Ubuntu 26.04 and need Linux, because they use OpenVPN and nftables.
2. OS packages: installed in the image by the `Dockerfile`: Chrome for Testing 127.0.6533.119
   (the version in the paper), Xvfb 21.1.7, nftables 1.0.6, and TeX Live 2022 for figure fonts.
3. Packaging: Docker (tested with Docker Engine 28.3 and 29.4). The base image is pinned by
   digest. On Linux, the user needs access to the Docker daemon: membership in the `docker`
   group (`sudo usermod -aG docker $USER`, then log in again or run `newgrp docker`), or run the
   commands with `sudo`.
4. Interpreter: Python 3.12 (3.12.16 in the image).
5. Python packages: pinned in `requirements.txt`. The full crawl and validation also need
   commercial VPN accounts, a RIPE Atlas API key and a Censys API key.
6. Machine learning models: none.
7. Datasets: all included in the repository (see `external-data/README.md` and
   `results/README.md`).

### Estimated Time and Storage Consumption

- Docker build: about 10 minutes and a 3.9 GB image on macOS (Docker Desktop); about 3 minutes
  and 2.5 GB on native Linux.
- `reproduce.sh`: about 6 minutes.
- `demo/run_demo.sh`: about 5 minutes.
- Repository: about 450 MB (clone).

## Environment

### Accessibility

https://github.com/danielkiely/collateral-damage/tree/v1.2

### Set Up the Environment

```bash
git clone https://github.com/danielkiely/collateral-damage.git
cd collateral-damage
git checkout v1.2
docker build -t collateral-damage .
```

### Testing the Environment

```bash
docker run --rm -v "$PWD":/artifact collateral-damage python -m pytest -q tests
```

Expected output: `17 passed`.

## Artifact Evaluation

### Main Results and Claims

#### Main Result 1: Less free countries, such as China and Russia, tend to face less collateral damage from blocking foreign CDNs and clouds

We observe a tendency for countries with less Internet freedom to see less visible breakage
when a foreign CDN or cloud provider is blocked (Figures 6 and 7). China and Russia, whose
popular sites largely use domestic providers, are the clearest examples. In most other
countries the damage is substantial: in 10 of the 16 countries, over 50% of the top sites rely
on at least one of these U.S.-based providers, Cloudflare most of all.

We measure the damage three ways, for each country and provider:

- **Web objects:** the percentage of embedded objects (images, scripts, etc.) on the country's
  top 1,000 sites that are hosted on the provider (Section 6.2.1, Figures 2 and 4).
- **Sites:** the percentage of the top 1,000 sites that load at least one object from the
  provider (Section 6.2.1, Figures 3 and 5).
- **Visible breakage:** how much the sites' front pages change when the provider is blocked,
  measured with pHash (Section 6.2.2, Figures 8 and 9, Table 3).

[Experiment 1](#experiment-1-regenerate-the-papers-figures-and-tables) regenerates these
figures and Table 3 from our data. [Experiment 2](#experiment-2-small-crawl-without-a-vpn)
runs the same pipeline on ten sites.

#### Main Result 2: Blocking edge-based CRSes causes little collateral damage

No listed WebTunnel bridge is on the CrUX top million (Section 5.1). Few popular sites are
hosted in the address space of the 18 edge networks (Table 2). No top site in the 16
countries loads objects from `cdn.sstatic.net`, Snowflake's domain front (Section 5.3).
Few services run next to obfs4 bridges (Table 8).
[Experiment 1](#experiment-1-regenerate-the-papers-figures-and-tables) reproduces Table 2 and
the Section 5.3 count. The WebTunnel and obfs4 results are not reproducible (see
[Limitations](#limitations)).

Section 5.3 uses the same crawl as Section 6.2: we searched the `url` column of
`results/WebObjects/web_objects.csv`, which records the embedded objects (images, scripts,
iframes, etc.) on each country's top 1,000 sites, for `cdn.sstatic.net`. It has no other code
or data. The check, which prints `0`, is:

```bash
python -c "import pandas as pd; print(pd.read_csv('results/WebObjects/web_objects.csv').url.str.contains('cdn.sstatic.net', regex=False).sum())"
```

#### Main Result 3 (validation): The VPN exits see what in-country users see

This validates the measurement method behind Main Result 1 rather than being a finding of its
own (Appendix A). VPN exits and residential RIPE Atlas probes in the same country resolve
domains to the same AS for 99.2% of domains (Table 4), and receive the identical TLS
certificate for 434 of 450 domains (Tables 5 and 6).
[Experiment 1](#experiment-1-regenerate-the-papers-figures-and-tables) recomputes these
tables from the collected measurements.

### Experiments

#### Experiment 1: Regenerate the paper's figures and tables

- Time: 5 human-minutes + 6 compute-minutes.

```bash
docker run --rm -v "$PWD":/artifact collateral-damage ./reproduce.sh
```

This runs the analysis steps below on the collected data (described in `results/README.md`)
and writes the paper's figures and tables to `out/`. It then compares the generated CSVs with
the committed copies in `results/` and prints `OK` or `DIFFERS` for each.

| Paper | Output in `out/` | Script |
|---|---|---|
| Figures 2-5 | `webobjects/*.pdf` | `analysis/make_webobj_figures.py` |
| Figures 6-9, Table 3 | `phash/` | `analysis/make_phash_figures.py` |
| Table 4 | printed; `table4/` | `analysis/residential_probes.py` |
| Tables 5, 6 | printed; `certs/tls_summary.csv` | `core/validate_tls.py analyze` |
| Table 2 | `additional_tables.txt` | `additional-analysis/tables.py` |
| Section 5.3 | printed | `grep` in `reproduce.sh` |

The Table 4 step also fetches probe metadata, and Rwanda's measurement results, from the
public RIPE Atlas and RIPEstat APIs (no key needed).

Table 2 is the printed list after we removed each network's own domains and device-default
certificates such as `routerlogin.net` by hand.

#### Experiment 2: Small crawl without a VPN

- Time: 5 human-minutes + 5 compute-minutes.

```bash
docker run --rm --shm-size=2g --cap-add NET_ADMIN -v "$PWD":/artifact \
    collateral-damage demo/run_demo.sh
```

This runs the paper's pipeline on the ten sites in `demo/domains.csv`, from the reviewer's
own connection:

1. Web-object crawl (`run.py --no-vpn`): writes `out/demo/web_objects.csv`, one row per
   embedded object, with the provider that hosts it (if any).
2. Screenshots twice with no blocking (`baseline1`, `baseline2`), then once with
   Cloudflare's ranges dropped by nftables: `out/demo/screenshots/`.
3. pHash differences (`analysis/phash.py`): `out/demo/phash_results.csv` and the CDF
   `out/demo/Demo_CDN.pdf`.

Expected: the unblocked runs load all or nearly all ten sites (`10 ok` in the log). With
Cloudflare blocked, `www.npmjs.com` and `discord.com`, which are hosted on Cloudflare, time out
and get the maximum score of 64 in the `cloudflare` column. Sites that only embed some
Cloudflare objects may also score high. Other values depend on the reviewer's location and the
sites' content at the time, and under emulation (Apple Silicon) an occasional site can time out
in any run. A site that fails in either baseline is left out of `phash_results.csv`.

**Reviewers should not run the full crawl.** It is the same
code as the demo, run by `run.sh` and `phash_data_collection.sh` over every country's full
domain list, which includes adult, gambling and piracy sites. It also needs the VPN accounts
we no longer have. The scripts refuse to start unless `FULL_CRAWL=1` is set.

### Cleaning Up

On Linux, the container runs as root, so the files it writes (`out/`, `.pytest_cache/`,
`__pycache__/`) are owned by root. To remove them without `sudo`:

```bash
docker run --rm -v "$PWD":/artifact collateral-damage \
    sh -c 'rm -rf out .pytest_cache; find . -name __pycache__ -exec rm -rf {} +'
```

## Limitations

- **Data collection through VPNs cannot be rerun.** These measurements need paid VPN accounts (NordVPN,
  ExpressVPN, PureVPN, Surfshark) and OpenVPN configs on a Linux host. Our accounts have
  expired, and several exits have since been retired, Rwanda's among them. Experiment 2 runs
  the same crawler without a VPN, and the collected data is included.
- **Screenshots from the full crawl are not included.** They are large, and many show adult,
  gambling or piracy sites popular in the studied countries. The pHash scores computed from
  them are in `results/Screenshots/`. Experiment 2 takes its own screenshots of the ten demo
  sites (`out/demo/screenshots/`) and runs `analysis/phash.py` on them.
- **RIPE Atlas measurements need an API key and credits**, and their results depend on when
  they run. The measurement IDs and raw results are included, so the analysis can be rerun.
- **Censys:** `grab-obfs4-data-from-censys.py` used the Censys Legacy Search API, which was
  retired in September 2026. `get-webhosts-in-IP-range.py` uses the Censys Platform API and
  needs a paid token. Their outputs are included.
- **Section 5.1 (WebTunnel), Table 8 and the obfs4 co-hosted domains (Appendix B) are not
  reproducible.** They need Tor bridge addresses, which we do not publish; see the paper's
  Ethical Considerations appendix. `tables.py` prints a notice in their place.
- **Table 7** (MaxMind and RDAP lookups of the exit IPs) was done by hand. The exit IPs are in
  `results/Certs/rerun/tls_summary.csv`.
- In `web_objects.csv`, the `vpn ip` of the Belarus rows is `host`: the crawler read its IP
  before the VPN's routes came up and recorded the host's own address, which we removed. We
  manually confirmed that the crawl itself went through the VPN.
- A live crawl will not reproduce our numbers exactly, because site content and hosting change
  over time.

## Notes on Reusability

- To measure another provider, add its ranges as `external-data/ip_lists/csv-files/<name>_ip_v{4,6}.csv`,
  then add the name to `_PROVIDER_FILES` in `core/ipchecker.py`, the checker list in
  `core/scrape.py`, and `providers` in `phash_data_collection.sh`.
- To measure other countries or lists, use the format of `external-data/domain_lists/domains.csv`
  (`Country,url1,url2,...`) and add an OpenVPN config for each country to `core/vpn.py`.
- `firewall_up.sh` blocks any set of CIDRs on any interface (`FILTER_IFACE`), so it can
  emulate other IP-based blocking.

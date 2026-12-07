"""
Section 5.1 (WebTunnel) and Table 2 (edge networks) from the committed data. Table 8 (obfs4)
needs the obfs4 bridge list, which we do not publish.

    python tables.py      # run from additional-analysis/
"""
import os
import subprocess
import tarfile
import tempfile

import duckdb


def webtunnel():
    print("== WebTunnel (Section 5.1)")
    hosts = """(select result, regexp_extract(bridgeline, 'url=https://([^/]+)/', 1) as host
                from 'webtunnel_test_results.csv')"""
    print(duckdb.sql(f"select result, count(*) n from {hosts} group by result order by result"))
    print("Bridges on the CrUX top 1M:")
    print(duckdb.sql(f"select w.host, c.rank from {hosts} w join 'crux-list/202505-domains.csv' c on c.origin = w.host"))
    print("Bridges on the Tranco top 1M:")
    print(duckdb.sql(f"""select w.host, w.result, t.column0 as rank from {hosts} w
                         join read_csv('external-data/tranco/top-1m.csv', header=false) t on t.column1 = w.host
                         order by rank"""))


def edge_networks():
    print("== Table 2: CrUX domains in each network's TLS certificates")
    print("(the paper drops the organization's own domains and device default certs, e.g. routerlogin.net)")
    duckdb.sql("""
        select regexp_extract(c.filename, '([^/]+)[.]csv', 1) as network, c.domain, min(d.rank) as rank
        from read_csv('netshuffle-domains/*.csv', filename=true) c
        join 'crux-list/202505-domains.csv' d
          on d.origin = c.domain or (c.domain like '*.%' and d.origin like '%' || substr(c.domain, 2))
        group by all order by network, rank""").show(max_rows=200)


def obfs4():
    print("== Table 8: services co-hosted with obfs4 bridges")
    bridges = "external-data/obfs4/bridges-obfs4-ipport.txt"
    if not os.path.exists(bridges):
        print("Not reproducible: needs the obfs4 bridge list, which we do not publish "
              "(see the paper's Ethical Considerations appendix).")
        return
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open("obfs4-info.tar.gz") as t:
            t.extractall(tmp, filter="data")
        db = os.path.join(tmp, "obfs4.duckdb")
        subprocess.run(["python", "read-obfs4-json-files.py", "-d", os.path.join(tmp, "obfs4-info"),
                        "-b", bridges, "-D", db],
                       check=True, stdout=subprocess.DEVNULL)
        con = duckdb.connect(db)
        n = con.sql("select count(*) from obfs4bridges").fetchone()[0]
        print(f"{n} bridges")
        con.sql(f"""select name, count(distinct ip) as count, round(100.0 * count(distinct ip) / {n}, 2) as pct
                    from serviceports group by name order by count desc""").show(max_rows=50)


if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    webtunnel()
    edge_networks()
    obfs4()

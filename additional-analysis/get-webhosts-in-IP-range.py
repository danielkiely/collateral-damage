
"""
This script searches for web-related hostnames within specified CIDR IP ranges using the Censys Platform API.
It collects hostnames from DNS records and TLS certificates, then filters out those ending with a given domain suffix.

(Censys decommissioned its Legacy Search API on September 30, 2026; this uses the censys-platform SDK instead.)

Requires the CENSYS_PAT (personal access token) and CENSYS_ORG_ID environment variables.

Usage:
    -c, --cidr: One or more CIDR ranges to search (space-separated).
    -d, --domain: Domain suffix to filter out from results.
Example:
    python get-webhosts-in-IP-range.py -c "192.168.1.0/24" -d "example.com"

This program was produced with help from ChatGPT and Claude
    """


from censys_platform import SDK
import argparse
import os
import sys


parser = argparse.ArgumentParser(description="Find web-related hostnames in a CIDR range")
parser.add_argument("-c", "--cidr", required=True, nargs="+", help="CIDR range(s) to search (space-separated list)")
parser.add_argument("-d", "--domain", required=True, help="Domain suffix(es) to filter out (space-separated list)")
args = parser.parse_args()

cidr_list = args.cidr
domain_suffix = args.domain.lower()


FIELDS = [
    "host.ip",
    "host.dns.names",
    "host.dns.reverse_dns.names",
    "host.services.port",
    "host.services.cert.names",
    "host.services.cert.parsed.subject.common_name",
    "host.services.cert.parsed.extensions.subject_alt_name.dns_names",
]

sdk = SDK(
    personal_access_token=os.environ["CENSYS_PAT"],
    organization_id=os.environ["CENSYS_ORG_ID"],
    timeout_ms=180000,
)

names = set()

for CIDR in cidr_list:
    q = f'host.ip: "{CIDR}" and host.services.protocol: "HTTP"'
    page_token = None
    num_hosts = 0
    while True:
        body = {"query": q, "page_size": 100, "fields": FIELDS}
        if page_token:
            body["page_token"] = page_token
        result = sdk.global_data.search(search_query_input_body=body).result.result

        for hit in (result.hits or []):
            if not hit.host_v1:
                continue
            doc = hit.host_v1.resource.model_dump(exclude_none=True, exclude_unset=True)
            num_hosts += 1

            # DNS forward & PTR
            for n in (doc.get("dns", {}).get("names") or []):
                names.add(n.lower())
            for n in (doc.get("dns", {}).get("reverse_dns", {}).get("names") or []):
                names.add(n.lower())

            # TLS certificates from any service on the host
            for svc in (doc.get("services") or []):
                cert = svc.get("cert", {})

                # all names (common name + SANs) that Censys extracted from the certificate
                for n in (cert.get("names") or []):
                    names.add(str(n).lower())

                # TLS certificate common name
                tls_cert = cert.get("parsed", {})
                for common_name in (tls_cert.get("subject", {}).get("common_name") or []):
                    names.add(str(common_name).lower())

                # TLS certificate subject alternative names
                san_dns_names = tls_cert.get("extensions", {}).get("subject_alt_name", {}).get("dns_names") or []
                for san_name in san_dns_names:
                    names.add(str(san_name).lower())

        page_token = result.next_page_token
        if not page_token:
            break
    print(f"{CIDR}: {num_hosts} hosts with HTTP services", file=sys.stderr)

# remove entries with expected suffix
names = {n for n in names if not n.endswith(domain_suffix)}

# output results
sorted_list = "\n".join(sorted(names))
print("domain")
print( sorted_list )

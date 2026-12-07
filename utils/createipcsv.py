"""script to create .csv files of ip ranges from data sources for each cloud provider"""
import csv
import json
import argparse


def aws(raw_data_file, ip4_out, ip6_out):
    """
    use **kwargs if restricting services
    """
    with open(raw_data_file) as f:
        data = json.load(f)
    with open(ip4_out, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data['prefixes']:
            writer.writerow([prefix['ip_prefix'], prefix['service']])
    with open(ip6_out, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data['ipv6_prefixes']:
            writer.writerow([prefix['ipv6_prefix'], prefix['service']])

def cloudfront():
    with open('../external-data/ip_lists/raw-data/aws_ips_june27.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/cloudfront_ip_v4.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data['prefixes']:
            if prefix['service'] == 'CLOUDFRONT':
                writer.writerow([prefix['ip_prefix'], prefix['service']])
    with open('../external-data/ip_lists/csv-files/cloudfront_ip_v6.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data['ipv6_prefixes']:
            if prefix['service'] == 'CLOUDFRONT':
                writer.writerow([prefix['ipv6_prefix'], prefix['service']])

def ec2():
    with open('../external-data/ip_lists/raw-data/aws_ips_june27.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/ec2_ip_v4.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data['prefixes']:
            if prefix['service'] == 'EC2':
                writer.writerow([prefix['ip_prefix'], prefix['service']])
    with open('../external-data/ip_lists/csv-files/ec2_ip_v6.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data['ipv6_prefixes']:
            if prefix['service'] == 'EC2':
                writer.writerow([prefix['ipv6_prefix'], prefix['service']])

def azure_cloud():
    with open('../external-data/ip_lists/raw-data/azure_05_27_2026.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/azure_ip_v4.csv', 'w', newline='') as v4_file, \
         open('../external-data/ip_lists/csv-files/azure_ip_v6.csv', 'w', newline='') as v6_file:
        v4_writer = csv.writer(v4_file)
        v6_writer = csv.writer(v6_file)
        v4_writer.writerow(['ipv4_prefix', 'service'])
        v6_writer.writerow(['ipv6_prefix', 'service'])
        for value in data['values']:
            if not value.get('properties'):
                continue
            if not value['properties'].get('addressPrefixes'):
                continue
            if 'AzureCloud' not in value['name']:
                continue
            for prefix in value['properties']['addressPrefixes']:
                if ':' in prefix:
                    v6_writer.writerow([prefix, value['name']])
                else:
                    v4_writer.writerow([prefix, value['name']])

def google_cloud():
    with open('../external-data/ip_lists/raw-data/gcp_05_27_2026.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/googlecloud_ip_v4.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data['prefixes']:
            if prefix.get("ipv4Prefix"):
                writer.writerow([prefix['ipv4Prefix'], prefix['service']])
    with open('../external-data/ip_lists/csv-files/googlecloud_ip_v6.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data['prefixes']:
            if prefix.get("ipv6Prefix"):
                writer.writerow([prefix['ipv6Prefix'], prefix['service']])

def ibm():
    with open('../external-data/ip_lists/raw-data/ibm_ips_june27.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/ibm.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ip_prefix', 'service'])
        for data_center in data['data_centers']:
            for service, details in data_center.items():
                if isinstance(details, list):
                    for detail in details:
                        if 'cidr_blocks' in detail:
                            for prefix in detail['cidr_blocks']:
                                writer.writerow([prefix, service])

def cloudflare():
    with open('../external-data/ip_lists/raw-data/cloudflare_ipv4.txt') as f:
        data = f.readlines()
    with open('../external-data/ip_lists/csv-files/cloudflare_ip_v4.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data:
            writer.writerow([prefix.strip(), 'Cloudflare'])
    with open('../external-data/ip_lists/raw-data/cloudflare_ipv6.txt') as f:
        data = f.readlines()
    with open('../external-data/ip_lists/csv-files/cloudflare_ip_v6.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data:
            writer.writerow([prefix.strip(), 'Cloudflare'])

def fastly():
    with open('../external-data/ip_lists/raw-data/fastly.json') as f:
        data = json.load(f)
    with open('../external-data/ip_lists/csv-files/fastly_ip_v4.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv4_prefix', 'service'])
        for prefix in data['addresses']:
            writer.writerow([prefix, 'Fastly'])
    with open('../external-data/ip_lists/csv-files/fastly_ip_v6.csv', 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['ipv6_prefix', 'service'])
        for prefix in data['ipv6_addresses']:
            writer.writerow([prefix, 'Fastly'])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", "--provider", type=str, required=True,
                        help="aws, cloudfront, ec2, cloudflare, azure, google, ibm, or fastly")
    parser.add_argument("-r", "--raw_data_file", type=str, required=False,
                        help="IP ranges in provider format (only used for aws)")
    parser.add_argument("-f", "--ipv4_out", type=str, required=False,
                        help="Output file for IPv4 ranges (only used for aws)")
    parser.add_argument("-s", "--ipv6_out", type=str, required=False,
                        help="Output file for IPv6 ranges (only used for aws)")

    args = parser.parse_args()

    dispatch = {
        'cloudfront': cloudfront,
        'ec2': ec2,
        'azure': azure_cloud,
        'google': google_cloud,
        'ibm': ibm,
        'cloudflare': cloudflare,
        'fastly': fastly,
    }

    if args.provider == 'aws':
        aws(args.raw_data_file, args.ipv4_out, args.ipv6_out)
    elif args.provider in dispatch:
        dispatch[args.provider]()
    else:
        parser.error(f"unknown provider: {args.provider}")


if __name__ == '__main__':
    main()

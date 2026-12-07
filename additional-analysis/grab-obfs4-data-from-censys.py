import os
import json
import re
import time
from typing import List
from censys.search import CensysHosts


def grab_host_data_in_bulk( h : CensysHosts, ips : List, block_num : int, output_path : str ) -> None :
    print( f"fetching block {block_num}, consisting of {ips}" )
    output_file = output_path + "/obs4-ipv4-bulk-no" + str(block_num) + ".json"
    with open(output_file, "wt") as w:
        host_info = h.bulk_view(ips)
        w.write( json.dumps(host_info, indent=4) )
    return



API_ID = os.getenv("CENSYS_API_ID")
API_SECRET = os.getenv("CENSYS_API_SECRET")
OUTPUT_DIR = "./obfs4-info"
IPV4_PATTERN = r'obfs4\s+(\d+\.\d+\.\d+\.\d+):\d+'

try:
    os.mkdir( OUTPUT_DIR )
except:
    pass

h = CensysHosts( api_id=API_ID, api_secret=API_SECRET )

# Regular expression to extract IP address from obfs4 bridge lines

ips_in_chunk = []
block_num = 0
with open( "external-data/obfs4/bridges-obfs4-ipport.txt") as f:
    for l in f.readlines():    
        match = re.search(IPV4_PATTERN, l)
        if match:
            ip = match.group(1)
            ips_in_chunk += [ip]
            if len(ips_in_chunk) >= 10:
                grab_host_data_in_bulk( h, ips_in_chunk, block_num, OUTPUT_DIR )
                block_num += 1
                ips_in_chunk = []
                time.sleep( 3 )

# deal with remainders
grab_host_data_in_bulk( h, ips_in_chunk, block_num, OUTPUT_DIR )

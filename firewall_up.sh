#!/usr/bin/env bash
# Load nftables rules that drop traffic on tun0 to/from the CIDRs in the given CSVs.
set -euo pipefail

if [ "$#" -lt 2 ]; then
    echo "Usage: $0 <ip_ranges_v4.csv> <ip_ranges_v6.csv>" >&2
    exit 1
fi

V4_CSV="$1"
V6_CSV="$2"

# Interface the firewall filters on. Defaults to tun0 (the VPN)
IFACE="${FILTER_IFACE:-tun0}"

for f in "$V4_CSV" "$V6_CSV"; do
    if [ ! -r "$f" ]; then
        echo "Cannot read $f" >&2
        exit 1
    fi
done

v4_elements=$(tail -n +2 "$V4_CSV" | cut -d, -f1 | paste -sd, -)
v6_elements=$(tail -n +2 "$V6_CSV" | cut -d, -f1 | paste -sd, -)
v4_count=$(tail -n +2 "$V4_CSV" | wc -l)
v6_count=$(tail -n +2 "$V6_CSV" | wc -l)

# Remove any existing table so re-runs are idempotent
sudo nft list table inet collateral >/dev/null 2>&1 \
    && sudo nft delete table inet collateral

# Build the ruleset
script="add table inet collateral
add set inet collateral blocked_v4 { type ipv4_addr; flags interval; auto-merge; }
add set inet collateral blocked_v6 { type ipv6_addr; flags interval; auto-merge; }"

if [ -n "$v4_elements" ]; then
    script+="
add element inet collateral blocked_v4 { $v4_elements }"
fi
if [ -n "$v6_elements" ]; then
    script+="
add element inet collateral blocked_v6 { $v6_elements }"
fi

script+="
add chain inet collateral output { type filter hook output priority 0; policy accept; }
add chain inet collateral input  { type filter hook input  priority 0; policy accept; }
add rule inet collateral output oifname \"$IFACE\" ip  daddr @blocked_v4 drop
add rule inet collateral output oifname \"$IFACE\" ip6 daddr @blocked_v6 drop
add rule inet collateral input  iifname \"$IFACE\" ip  saddr @blocked_v4 drop
add rule inet collateral input  iifname \"$IFACE\" ip6 saddr @blocked_v6 drop"

echo "$script" | sudo nft -f -
echo "Loaded $v4_count v4 + $v6_count v6 CIDRs into table inet collateral (iface: $IFACE)"

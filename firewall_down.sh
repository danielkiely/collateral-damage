#!/usr/bin/env bash
# Tear down the nftables ruleset created by firewall_up.sh
set -euo pipefail

if sudo nft list table inet collateral >/dev/null 2>&1; then
    sudo nft delete table inet collateral
    echo "Tore down table inet collateral"
else
    echo "No table inet collateral to tear down"
fi

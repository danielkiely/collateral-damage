"""
Description: This module provides the IPChecker class, which checks if an IP address
is within the owned ranges of AWS, Azure, GCP, IBM, Fastly, or Cloudflare. It uses CSV
files included in the collateral-damage repo to load the networks.
"""

import csv
import ipaddress
import logging
import os

_CSV_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "external-data", "ip_lists", "csv-files",
)

# provider -> (ipv4 filename, ipv6 filename or None)
_PROVIDER_FILES = {
    "aws":         ("aws_ip_v4.csv", "aws_ip_v6.csv"),
    "azure":       ("azure_ip_v4.csv", "azure_ip_v6.csv"),
    "googlecloud": ("googlecloud_ip_v4.csv", "googlecloud_ip_v6.csv"),
    "ibm":         ("ibm.csv", None),
    "cloudflare":  ("cloudflare_ip_v4.csv", "cloudflare_ip_v6.csv"),
    "fastly":      ("fastly_ip_v4.csv", "fastly_ip_v6.csv"),
}

logger = logging.getLogger(__name__)


class IPChecker:
    def __init__(self, provider: str):
        self.logger = logger
        self.ipv4_networks = []
        self.ipv6_networks = []
        self.provider = provider

        files = _PROVIDER_FILES.get(provider)
        if files is None:
            raise ValueError(
                f"IPChecker: provider {provider!r} is not supported "
                f"(expected one of {sorted(_PROVIDER_FILES)})"
            )

        v4_file, v6_file = files
        self.__load_ip_v4(os.path.join(_CSV_DIR, v4_file))
        if v6_file:
            self.__load_ip_v6(os.path.join(_CSV_DIR, v6_file))

        # Fail loud, not silent: an empty list means every check_ip() for this
        # provider returns False, which would quietly zero out its coverage.
        if not self.ipv4_networks and not self.ipv6_networks:
            self.logger.error(
                f"IPChecker[{provider}]: loaded 0 networks from {_CSV_DIR} — "
                "coverage for this provider will always be False. "
                "Check that the IP-list CSVs exist and are non-empty."
            )
        else:
            self.logger.info(
                f"IPChecker[{provider}]: loaded {len(self.ipv4_networks)} IPv4 + "
                f"{len(self.ipv6_networks)} IPv6 networks"
            )

    def check_ip(self, ip: str) -> (bool, str or None):
        """
        Checks if an IP address is within the owned ranges of a cloud provider.
        :param ip:  string of the IP address to check
        :return tuple of 1. boolean indicating whether the IP address is within the stored networks, and
                 2. string of IP network it is in one (otherwise, None)
        :except ValueError if the IP address is not a valid IP address
        """
        try:
            ip_object = ipaddress.ip_address(ip)
            if ip_object.version == 4:
                for ipv4_network in self.ipv4_networks:
                    if ip_object in ipv4_network:
                        return True, ipv4_network.with_prefixlen
                return False, None
            elif ip_object.version == 6:
                for ipv6_network in self.ipv6_networks:
                    if ip_object in ipv6_network:
                        return True, ipv6_network.with_prefixlen
                return False, None
            else:
                self.logger.error(f"check_ip: IP address {ip} is not IPv4 or IPv6.")
        except ValueError:
            raise ValueError(f"check_ip: The IP address {ip} is not a valid IP address.")

    def __load_ip_v4(self, csv_file: str):
        """
        Loads IPv4 networks from a CSV file that contains only IPv4 addresses
        :param csv_file:
        """
        try:
            with open(csv_file) as f:
                reader = csv.reader(f)
                next(reader)  # skip header
                for row in reader:
                    if row:
                        self.ipv4_networks.append(ipaddress.ip_network(row[0]))
        except (ipaddress.AddressValueError, ValueError) as e:
            self.logger.error(f"IPChecker[{self.provider}]: bad IPv4 row in {csv_file}: {e}")
        except FileNotFoundError as e:
            self.logger.error(f"IPChecker[{self.provider}]: IPv4 list not found: {e}")

    def __load_ip_v6(self, csv_file: str):
        """
        Loads IPv6 networks from a CSV file that contains only IPv6 addresses
        :param csv_file: csv file of IPv6 addresses
        """
        try:
            with open(csv_file) as f:
                reader = csv.reader(f)
                next(reader)  # skip header
                for row in reader:
                    if row:
                        self.ipv6_networks.append(ipaddress.ip_network(row[0]))
        except (ipaddress.AddressValueError, ValueError) as e:
            self.logger.error(f"IPChecker[{self.provider}]: bad IPv6 row in {csv_file}: {e}")
        except FileNotFoundError as e:
            self.logger.error(f"IPChecker[{self.provider}]: IPv6 list not found: {e}")

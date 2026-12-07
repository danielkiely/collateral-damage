"""
This module contains functions to connect to a VPN server using OpenVPN on Linux.
"""

import json
import os
import subprocess
import time
import logging

# openvpn config for vpn server used for each country
endpoints = {
    'United Arab Emirates': 'nordvpn/ae65.nordvpn.com.tcp.ovpn',
    'Azerbaijan': 'nordvpn/az3.nordvpn.com.tcp.ovpn',
    'Bahrain': 'nordvpn/bh3.nordvpn.com.tcp.ovpn',
    'Egypt': 'nordvpn/eg3.nordvpn.com.tcp.ovpn',
    'Ethiopia': 'nordvpn/et3.nordvpn.com.tcp.ovpn',
    'Kazakhstan': 'nordvpn/kz3.nordvpn.com.tcp.ovpn',
    'Pakistan': 'nordvpn/pk3.nordvpn.com.tcp.ovpn',
    'Thailand': 'nordvpn/th59.nordvpn.com.tcp.ovpn',
    'Turkey': 'nordvpn/tr88.nordvpn.com.tcp_2.6.ovpn',
    'Uzbekistan': 'nordvpn/uz3.nordvpn.com.tcp.ovpn',
    'Venezuela': 'nordvpn/ve3.nordvpn.com.tcp.ovpn',
    'Vietnam': 'nordvpn/vn52.nordvpn.com.tcp.ovpn',
    'Taiwan': 'nordvpn/tw230.nordvpn.com.tcp.ovpn',
    'Hong Kong': 'nordvpn/hk334.nordvpn.com.tcp.ovpn',
    'China': 'nordvpn/hk334.nordvpn.com.tcp.ovpn',
    'Russia': 'purevpn/RU-ovpn-tcp.ovpn',
    'Belarus': 'expressvpn/my_expressvpn_belarus_udp.ovpn',
    'Saudi Arabia': 'surfshark/sa-ruh.prod.surfshark.comsurfshark_openvpn_tcp.ovpn'
}


def detect_secrank(text: str) -> (str, bool):
    """
    Parse a domains-CSV row label into (country, is_secrank).
    Accepts either a bare country name (e.g. "Hong Kong") or "<country> secrank".
    """
    suffix = ' secrank'
    if text.endswith(suffix):
        return text[:-len(suffix)], True
    return text, False


_default_route_snapshot: list[str] = []


def _read_default_routes() -> list[str]:
    """Return current default routes as 'via X dev Y ...' strings (no 'default' prefix)."""
    try:
        result = subprocess.run(['ip', 'route', 'show', 'default'],
                                capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError as e:
        logging.warning(f"vpn._read_default_routes: failed: {e}")
        return []
    routes = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith('default '):
            routes.append(line[len('default '):])  # strip leading 'default '
    return routes


def _route_iface_alive(route: str) -> bool:
    """True if the 'dev <iface>' in a route refers to an interface that still exists."""
    parts = route.split()
    if 'dev' not in parts:
        return False
    iface = parts[parts.index('dev') + 1]
    return os.path.exists(f'/sys/class/net/{iface}')


def _refresh_route_snapshot_if_healthy() -> None:
    """If the current default routes look healthy, save them as the recovery snapshot."""
    global _default_route_snapshot
    current = _read_default_routes()
    if current and all(_route_iface_alive(r) for r in current):
        _default_route_snapshot = current


def _restore_default_routes_if_missing() -> None:
    """If we have no usable default route, restore from the snapshot."""
    current = _read_default_routes()
    if current and any(_route_iface_alive(r) for r in current):
        return
    if not _default_route_snapshot:
        logging.error(
            "vpn._restore_default_routes_if_missing: no snapshot to restore from")
        return
    for route in _default_route_snapshot:
        cmd = ['sudo', 'ip', 'route', 'add', 'default'] + route.split()
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            logging.warning(
                f"vpn._restore_default_routes_if_missing: restored 'default {route}'")
        elif 'File exists' in (result.stderr or ''):
            pass  # raced with something else putting the route back
        else:
            logging.error(
                f"vpn._restore_default_routes_if_missing: failed to restore 'default {route}': "
                f"{result.stderr.strip()}"
            )


def get_ip(retries: int = 3, retry_delay: float = 2.0) -> str | None:
    """
    Get the public IP address via ipify. Retries transient failures (curl/DNS).
    Returns None after all retries fail
    """
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            result = subprocess.run(
                ['curl', '-s', '--max-time', '5',
                    'https://api.ipify.org?format=json'],
                capture_output=True, text=True, check=True,
            )
            return json.loads(result.stdout)['ip']
        except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError) as e:
            last_err = e
            if attempt < retries:
                logging.warning(
                    f"vpn.get_ip: attempt {attempt} failed ({type(e).__name__}); retrying")
                time.sleep(retry_delay)
    logging.error(
        f"vpn.get_ip: all {retries} attempts failed ({type(last_err).__name__}: {last_err})")
    return None


def _tun0_has_ipv4() -> bool:
    """True iff the tun0 interface exists and has an inet address assigned."""
    try:
        result = subprocess.run(
            ['ip', '-4', '-o', 'addr', 'show', 'dev', 'tun0'],
            capture_output=True, text=True,
        )
    except FileNotFoundError:
        return False
    return result.returncode == 0 and 'inet ' in result.stdout


def _tun0_routes_traffic() -> bool:
    """True iff an Internet destination is routed via tun0 (some configs add routes after tun0 is up)."""
    result = subprocess.run(['ip', '-4', 'route', 'get', '1.1.1.1'], capture_output=True, text=True)
    return result.returncode == 0 and 'dev tun0' in result.stdout


def verify_connection(local_ip: str = None) -> bool:
    """
    Wait up to 60 seconds for tun0 to have an IPv4 address and carry Internet traffic.
    """
    deadline = time.time() + 60
    while time.time() < deadline:
        if _tun0_has_ipv4() and _tun0_routes_traffic():
            return True
        time.sleep(1)
    logging.error(
        "vpn.py verify_connection(): tun0 did not come up and carry traffic within 60 seconds")
    return False


def _openvpn_is_running() -> bool:
    return subprocess.run(['pgrep', '-x', 'openvpn'], capture_output=True).returncode == 0


def disconnect(country: str = "") -> None:
    result = subprocess.run(['sudo', 'pkill', 'openvpn'])
    if result.returncode == 1:
        # No openvpn was running — still check routes in case a prior crash left things broken
        _restore_default_routes_if_missing()
        return
    if result.returncode != 0:
        logging.error(
            f"vpn.disconnect: pkill exited {result.returncode} in {country}")
        return

    # Wait for openvpn to fully exit (so --down has time to run and routes settle).
    deadline = time.time() + 15
    while time.time() < deadline and _openvpn_is_running():
        time.sleep(0.5)

    if _openvpn_is_running():
        logging.warning(
            "vpn.disconnect: openvpn did not exit on SIGTERM; sending SIGKILL")
        subprocess.run(['sudo', 'pkill', '-KILL', 'openvpn'])
        time.sleep(1)

    logging.info(f"vpn.disconnect: VPN disconnected for {country}")
    _restore_default_routes_if_missing()


def connect_openvpn(provider: str, country: str, server: str, local_ip: str = None) -> bool:
    """
    Connect to a VPN server using OpenVPN on Linux. Routes DNS through the tunnel
    via the systemd-resolved up/down hook so resolutions reflect the censored vantage.
    """
    try:
        config_path = f'/etc/openvpn/{server}'
        auth_file = f'/etc/openvpn/credentials/{provider}.auth'
        if not os.path.exists(config_path):
            logging.error(
                f"vpn.py connect_openvpn(): missing config {config_path}")
            return False
        if not os.path.exists(auth_file):
            logging.error(
                f"vpn.py connect_openvpn(): missing auth {auth_file}")
            return False

        vpn_command = [
            'sudo', 'openvpn',
            '--config', config_path,
            '--log', '/tmp/openvpn.log',
            '--auth-user-pass', auth_file,
            '--auth-nocache',
            '--script-security', '2',
            '--up', '/etc/openvpn/update-systemd-resolved',
            '--down', '/etc/openvpn/update-systemd-resolved',
            '--down-pre',
            '--dhcp-option', 'DOMAIN-ROUTE', '.',
        ]
        subprocess.Popen(vpn_command)

        if verify_connection(local_ip):
            logging.info(
                f"vpn.py connect_openvpn(): Connected to VPN server in {country}")
            return True
        else:
            logging.error(
                f"vpn.py connect_openvpn(): Failed to connect to VPN server in {country}.")
            disconnect(country)  # kill any openvpn processes
            return False

    except Exception as e:
        logging.error(
            f"vpn.py connect_openvpn(): [UNKNOWN EXCEPTION] connecting to {country}: {e}")
        return False


def connect(country: str, local_ip: str = None) -> (bool, str):
    """
    Connect to a VPN server for specified country via OpenVPN.
    :return: tuple. first value indicates whether connection was successful. second value is the name of the provider
    """
    server = endpoints.get(country)
    if not server:
        logging.error(
            f"vpn.py connect(): no VPN endpoint configured for {country}")
        return False, ""
    provider = server.split('/')[0]
    _refresh_route_snapshot_if_healthy()
    disconnect(country)  # ensure no stale tunnel from a prior crash
    connected = connect_openvpn(provider, country, server, local_ip)
    if not connected:
        logging.error(
            f"vpn.py connect(): could not connect to VPN for {country}")
    return connected, provider

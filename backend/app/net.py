"""Client IP resolution behind a controlled proxy.

``request.client.host`` is the TCP peer. Behind Fly, Render or nginx that peer is
the proxy, and a client can put any value in ``X-Forwarded-For``. Reading the
header blindly lets a caller choose the IP that lands in an audit row and in the
login throttle key.

This module trusts the header only when the TCP peer is a configured proxy, and
takes the right-most address that is not itself a trusted proxy (the one the
proxy appended), not the left-most value the client controls.
"""

import ipaddress
import os

from starlette.requests import Request

TRUSTED_PROXY_NETWORKS: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = tuple(
    ipaddress.ip_network(entry.strip())
    for entry in os.getenv("TRUSTED_PROXY_CIDRS", "127.0.0.1/32,::1/128").split(",")
    if entry.strip()
)


def _is_trusted(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return any(address in network for network in TRUSTED_PROXY_NETWORKS)


def _hops(header: str) -> list[str]:
    """Only syntactically valid addresses, left to right."""
    hops: list[str] = []
    for part in header.split(","):
        value = part.strip()
        try:
            ipaddress.ip_address(value)
        except ValueError:
            continue
        hops.append(value)
    return hops


def client_ip(request: Request | None) -> str:
    """The address the audit row and the throttle should record."""
    if request is None or request.client is None:
        return ""
    peer: str = request.client.host
    if not peer or not _is_trusted(peer):
        return peer
    forwarded: str = request.headers.get("x-forwarded-for", "")
    # Walk from the proxy backwards: the first address that is not a trusted
    # proxy is the caller the nearest proxy actually saw.
    for hop in reversed(_hops(forwarded)):
        if not _is_trusted(hop):
            return hop[:64]
    return peer

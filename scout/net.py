"""Try IPv4 addresses before IPv6.

Python's HTTP clients try addresses one at a time. On a network where IPv6 is
advertised but broken, each new connection then stalls for about a minute before
falling back. Reordering keeps IPv6 available for IPv6-only hosts.
"""
import socket

_original = socket.getaddrinfo


def _ipv4_first(*args, **kwargs):
    return sorted(_original(*args, **kwargs), key=lambda info: info[0] != socket.AF_INET)


def prefer_ipv4() -> None:
    socket.getaddrinfo = _ipv4_first

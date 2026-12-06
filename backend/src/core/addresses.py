"""Where does an address lead? For what the server reaches because someone gave it an
address. web_fetch (the model chooses the page): public addresses only, never this server,
the bank's network, a cloud's metadata service, nor one of those hidden inside an IPv6
address. MCP servers (the user chooses): anywhere but the metadata service.

    public_ip("10.0.0.5")                   False
    public_ip("64:ff9b::a00:5")             False (NAT64 of 10.0.0.5)
    await public_host("mcp.linear.app")     True when every address it resolves to is public
    await metadata_host("169.254.169.254")  True
"""

import asyncio
import ipaddress
import socket

NAT64 = ipaddress.ip_network("64:ff9b::/96")  # IPv4 carried in the last 32 bits
LOCAL_NAMES = ("localhost",)
LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def _embedded_v4(addr: ipaddress.IPv6Address) -> ipaddress.IPv4Address | None:
    if addr.ipv4_mapped:
        return addr.ipv4_mapped
    if addr.sixtofour:
        return addr.sixtofour
    if addr.teredo:
        return addr.teredo[1]  # the client's address
    if addr in NAT64:
        return ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
    return None


def _v4(ip: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """The address, or the IPv4 one hidden inside it. A zone (fe80::1%eth0) is dropped."""
    addr = ipaddress.ip_address(ip.split("%")[0])
    if isinstance(addr, ipaddress.IPv6Address) and (inner := _embedded_v4(addr)):
        return inner
    return addr


def public_ip(ip: str) -> bool:
    addr = _v4(ip)
    return addr.is_global and not addr.is_multicast


def local_name(host: str) -> bool:
    host = host.lower().rstrip(".")
    return host in LOCAL_NAMES or host.endswith(LOCAL_SUFFIXES)


async def public_host(host: str, port: int = 443) -> bool | None:
    """True when `host` and every address it resolves to are public; False when one is not;
    None when it doesn't resolve. Numbers in disguise (2130706433, 0x7f.1) resolve to
    what they are, so they are judged as the address they reach."""
    if not host or local_name(host):
        return False
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return None
    return bool(infos) and all(public_ip(str(i[4][0])) for i in infos)


async def metadata_host(host: str, port: int = 443) -> bool:
    """Does `host` lead to a link-local address (169.254.169.254, fe80::, and the like)? That
    is where clouds serve a machine's credentials."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return False  # it won't connect either
    return any(_v4(str(i[4][0])).is_link_local for i in infos)

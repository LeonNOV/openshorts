"""SSRF guard: nothing but globally routable addresses may be fetched.

The old check listed ranges (is_private, is_loopback, ...) and missed
100.64.0.0/10, the carrier-grade NAT block Tailscale assigns: a URL
pointing at another server's tailnet address (SSH, the Coolify API) went
straight through. Link download is removed now, so /api/process refuses
every source URL at submit; this guard still protects webhook/callback
targets and anything else that fetches a caller-supplied address.
"""
import json
import socket
import sys
import types

import pytest

import security_utils
from security_utils import UnsafeURLError, assert_public_url


@pytest.mark.parametrize("ip", [
    "100.101.1.2",          # Tailscale node
    "100.64.0.1",            # CGNAT, first address
    "100.127.255.254",       # CGNAT, last address
    "10.0.0.1", "172.16.0.1", "192.168.1.1",
    "127.0.0.1", "0.0.0.0", "169.254.169.254",
    "192.0.0.1", "198.18.0.1", "224.0.0.1", "255.255.255.255",
    "::1", "fe80::1", "fd7a:115c:a1e0::1",   # Tailscale's IPv6 ULA
    "::ffff:100.101.1.2",   # IPv4-mapped tailnet address
    "::ffff:127.0.0.1",
    "2002:6465:102::1",      # 6to4 wrapping 100.101.1.2
    "64:ff9b::6465:102",     # NAT64 wrapping 100.101.1.2
])
def test_non_global_addresses_are_refused(ip):
    assert security_utils._ip_is_public(ip) is False


@pytest.mark.parametrize("ip", ["8.8.8.8", "142.250.184.14", "2606:4700:4700::1111"])
def test_global_addresses_pass(ip):
    assert security_utils._ip_is_public(ip) is True


@pytest.mark.parametrize("url", [
    "http://100.101.1.2/",
    "http://100.90.3.4:8080/admin",
    "https://[::ffff:100.101.1.2]/",
    "http://[fd7a:115c:a1e0::1]/",
])
def test_literal_tailnet_urls_are_refused(url):
    with pytest.raises(UnsafeURLError):
        assert_public_url(url)


def test_hostname_resolving_to_tailnet_is_refused(monkeypatch):
    """MagicDNS names (``db-host``) or a public name pointed at 100.x."""
    def fake_getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("100.101.1.2", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeURLError):
        assert_public_url("https://videos.example.com/watch.mp4")


def test_hostname_with_one_bad_record_is_refused(monkeypatch):
    def fake_getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0)),
                (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::ffff:100.64.1.1", 0, 0, 0))]
    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeURLError):
        assert_public_url("https://videos.example.com/watch.mp4")


def test_public_hostname_passes(monkeypatch):
    def fake_getaddrinfo(host, port, *a, **k):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.184.14", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    url = "https://www.youtube.com/watch?v=abc"
    assert assert_public_url(url) == url

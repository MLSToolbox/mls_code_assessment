"""
Tests for the SSRF guard on git_url uploads (api/validation.py::_is_safe_git_host).

socket.getaddrinfo is monkeypatched so these don't depend on real DNS/network
access and stay fast and deterministic.
"""
import socket

import pytest

from api.validation import _is_safe_git_host


def _fake_getaddrinfo(ip: str):
    def _impl(hostname, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 0))]
    return _impl


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",        # loopback
        "10.0.0.5",         # RFC1918 private
        "172.16.0.5",       # RFC1918 private
        "192.168.1.5",      # RFC1918 private
        "169.254.169.254",  # link-local / cloud metadata endpoint
        "0.0.0.0",          # unspecified
    ],
)
def test_rejects_internal_and_reserved_addresses(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo(ip))
    assert _is_safe_git_host("https://internal.example/repo.git") is False


def test_allows_public_address(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("140.82.112.3"))  # a GitHub IP
    assert _is_safe_git_host("https://github.com/user/repo.git") is True


def test_rejects_ipv4_mapped_loopback(monkeypatch):
    """::ffff:127.0.0.1 is loopback in disguise and must not slip through."""
    def fake(hostname, port, *args, **kwargs):
        return [(socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('::ffff:127.0.0.1', 0, 0, 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    assert _is_safe_git_host("https://sneaky.example/repo.git") is False


def test_rejects_when_dns_resolution_fails(monkeypatch):
    def fake(hostname, port, *args, **kwargs):
        raise socket.gaierror("name resolution failed")

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    assert _is_safe_git_host("https://does-not-resolve.invalid/repo.git") is False


def test_rejects_url_with_no_hostname():
    assert _is_safe_git_host("https:///repo.git") is False

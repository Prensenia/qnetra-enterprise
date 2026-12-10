"""X-Forwarded-For is trusted only when the TCP peer is a configured proxy.

No database: the resolver is a pure function of the request, so the requests are
whole Starlette Request objects built from a scope, not stand-ins.
"""

from starlette.requests import Request

from app.net import client_ip


def _request(peer: str | None, forwarded: str | None = None) -> Request:
    scope: dict[str, object] = {"type": "http", "headers": []}
    if peer is not None:
        scope["client"] = (peer, 1234)
    if forwarded is not None:
        scope["headers"] = [(b"x-forwarded-for", forwarded.encode())]
    return Request(scope)


def test_header_is_ignored_from_an_untrusted_peer():
    # A direct caller can put anything in the header. The socket address wins.
    assert client_ip(_request("203.0.113.9", "1.1.1.1")) == "203.0.113.9"


def test_header_is_read_from_a_trusted_proxy():
    assert client_ip(_request("127.0.0.1", "198.51.100.4")) == "198.51.100.4"


def test_rightmost_non_proxy_hop_wins():
    # The client-supplied left value must not decide the audit IP; the address
    # the nearest proxy appended is the one it actually saw.
    assert client_ip(_request("127.0.0.1", "1.1.1.1, 198.51.100.4")) == "198.51.100.4"


def test_trusted_proxy_hop_is_skipped():
    assert client_ip(_request("127.0.0.1", "198.51.100.4, 127.0.0.1")) == "198.51.100.4"


def test_malformed_header_falls_back_to_the_peer():
    assert client_ip(_request("127.0.0.1", "not-an-ip")) == "127.0.0.1"


def test_all_proxy_hops_fall_back_to_the_peer():
    assert client_ip(_request("127.0.0.1", "127.0.0.1, ::1")) == "127.0.0.1"


def test_no_peer_means_empty():
    assert client_ip(_request(None)) == ""

"""Chain adapters: BYOK gate, normalization, cache, rate limit, timeout and errors."""

from datetime import datetime, timezone

import httpx
import pytest

from app.chain_adapters import BitqueryAdapter, EtherscanAdapter, TronscanAdapter, clear_cache, fetch_address_transfers

KEY = "test-chain-key-secret-value"


def _unix(year=2026, month=9, day=8, hour=10, minute=34, second=23):
    return int(datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp())


def test_no_key_means_feature_off_and_no_request():
    calls = []
    adapter = EtherscanAdapter(get_fn=lambda *a, **k: calls.append(a) or (200, {}))
    result = adapter.fetch("0xabc123", api_key="")
    assert result["available"] is False
    assert result["error"] == "no_key"
    assert "off" in result["detail"]
    assert result["transfers"] == []
    assert calls == []


def test_etherscan_normalizes_and_caches():
    clear_cache()
    calls = []

    def fake_get(url, params, headers):
        calls.append(params)
        return 200, {
            "status": "1",
            "message": "OK",
            "result": [
                {
                    "hash": "0xtx1",
                    "from": "0xhot",
                    "to": "0xdeposit",
                    "value": "5200000000",
                    "tokenSymbol": "USDT",
                    "tokenDecimal": "6",
                    "timeStamp": str(_unix()),
                    "blockNumber": "123",
                }
            ],
        }

    adapter = EtherscanAdapter(get_fn=fake_get, clock=lambda: 0.0)
    first = adapter.fetch("0xdeposit", api_key=KEY)
    assert first["available"] is True
    assert first["cached"] is False
    assert first["count"] == 1
    transfer = first["transfers"][0]
    assert transfer["tx_hash"] == "0xtx1"
    assert transfer["amount"] == pytest.approx(5200)
    assert transfer["token"] == "USDT"
    assert transfer["timestamp"] == "2026-09-08T10:34:23Z"
    assert transfer["chain"] == "ethereum"
    assert len(calls) == 1
    assert calls[0]["apikey"] == KEY

    second = adapter.fetch("0xdeposit", api_key=KEY)
    assert second["cached"] is True
    assert len(calls) == 1


def test_provider_error_is_scrubbed_of_the_key():
    clear_cache()
    adapter = EtherscanAdapter(
        get_fn=lambda *a, **k: (200, {"status": "0", "message": f"NOTOK key={KEY}", "result": "bad"}), clock=lambda: 0.0
    )
    result = adapter.fetch("0xabc123", api_key=KEY)
    assert result["available"] is False
    assert result["error"] == "provider_error"
    assert KEY not in result["detail"]


def test_timeout_is_a_clear_graceful_error():
    clear_cache()
    adapter = EtherscanAdapter(get_fn=lambda *a, **k: (_ for _ in ()).throw(httpx.ReadTimeout("slow")), clock=lambda: 0.0)
    result = adapter.fetch("0xabc123", api_key=KEY)
    assert result["available"] is False
    assert result["error"] == "timeout"
    assert "8s" in result["detail"]


def test_rate_limit_waits_between_calls():
    clear_cache()
    state = {"now": 0.0}
    slept = []

    def fake_get(url, params, headers):
        return 200, {"status": "1", "result": []}

    def fake_sleep(seconds):
        slept.append(seconds)
        state["now"] += seconds

    adapter = EtherscanAdapter(get_fn=fake_get, clock=lambda: state["now"], sleeper=fake_sleep)
    adapter.min_interval_seconds = 5.0
    adapter.fetch("0xaaa111", api_key=KEY)
    adapter.fetch("0xbbb222", api_key=KEY)
    assert slept == [pytest.approx(5.0)]


def test_tronscan_sends_the_header_and_normalizes_trc20():
    clear_cache()
    seen_headers = []

    def fake_get(url, params, headers):
        seen_headers.append(headers)
        return 200, {
            "data": [
                {
                    "hash": "trontx1",
                    "from": "Tfrom",
                    "to": "Tto",
                    "amount": "5200000",
                    "tokenInfo": {"tokenSymbol": "USDT", "tokenDecimal": 6},
                    "timestamp": _unix() * 1000,
                    "block": 9,
                }
            ]
        }

    adapter = TronscanAdapter(get_fn=fake_get, clock=lambda: 0.0)
    result = adapter.fetch("Tto123456", api_key=KEY)
    assert result["available"] is True
    assert seen_headers[0]["TRON-PRO-API-KEY"] == KEY
    transfer = result["transfers"][0]
    assert transfer["amount"] == pytest.approx(5.2)
    assert transfer["token"] == "USDT"
    assert transfer["chain"] == "tron"
    assert transfer["timestamp"] == "2026-09-08T10:34:23Z"


def test_bitquery_normalizes_and_sends_bearer_token():
    clear_cache()
    seen = []

    def fake_post(url, json_body, headers):
        seen.append({"url": url, "headers": headers, "json": json_body})
        return 200, {
            "data": {
                "EVM": {
                    "Transfers": [
                        {
                            "Transaction": {"Hash": "0xbq1"},
                            "Block": {"Time": "2026-09-08T10:34:23Z"},
                            "Transfer": {
                                "From": "0xfrom",
                                "To": "0xto",
                                "Amount": {"Amount": "250.5"},
                                "Currency": {"Symbol": "USDT"},
                            },
                        }
                    ]
                }
            }
        }

    adapter = BitqueryAdapter(post_fn=fake_post, clock=lambda: 0.0)
    result = adapter.fetch("0xto", api_key=KEY)
    assert result["available"] is True
    assert seen[0]["headers"]["Authorization"] == f"Bearer {KEY}"
    assert seen[0]["json"]["variables"]["address"] == "0xto"
    transfer = result["transfers"][0]
    assert transfer["tx_hash"] == "0xbq1"
    assert transfer["amount"] == pytest.approx(250.5)
    assert transfer["timestamp"] == "2026-09-08T10:34:23Z"


def test_unknown_chain_and_bad_address_fail_before_any_key_read():
    bad_chain = fetch_address_transfers("0xabc123", chain="dogecoin")
    assert bad_chain["available"] is False
    assert bad_chain["error"] == "unsupported_chain"
    bad_address = fetch_address_transfers("bad address", chain="ethereum")
    assert bad_address["error"] == "invalid_address"

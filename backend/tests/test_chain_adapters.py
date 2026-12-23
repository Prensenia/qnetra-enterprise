"""Chain adapters: BYOK gate, normalization, cache, rate limit, timeout and errors."""

from datetime import datetime, timezone

import httpx
import pytest

from app import chain_adapters
from app.chain_adapters import (
    BitqueryAdapter,
    EtherscanAdapter,
    EthplorerAdapter,
    TrongridAdapter,
    TronscanAdapter,
    _tron_hex_to_base58,
    adapter_for,
    clear_cache,
    fetch_address_transfers,
)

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


def _patch_shared_adapter(monkeypatch, name, get_fn):
    adapter = adapter_for(name)
    monkeypatch.setattr(adapter, "_get", get_fn)
    monkeypatch.setattr(adapter, "min_interval_seconds", 0.0)
    monkeypatch.setattr(adapter, "_next_allowed", 0.0)


_USDT_HEX = "41a614f803b6fd780986a42c78ec9c7f77e6ded13c"
_USDT_BASE58 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
_USDT_DATA = "a9059cbb" + "0" * 24 + _USDT_HEX[2:] + "0" * 58 + "4f5880"  # 5.2 USDT


def test_ethplorer_public_parses_native_and_token_transfers():
    clear_cache()
    calls = []
    slept = []

    def fake_get(url, params, headers):
        calls.append({"url": url, "params": params})
        if "getAddressTransactions" in url:
            return 200, [
                {
                    "timestamp": _unix(),
                    "from": "0xfrom",
                    "to": "0xto",
                    "hash": "0xnative",
                    "value": 1.5,
                    "rawValue": "1500000000000000000",
                    "success": True,
                    "usdPrice": 2000,
                }
            ]
        return 200, {
            "operations": [
                {
                    "timestamp": _unix(),
                    "transactionHash": "0xtoken",
                    "tokenInfo": {"symbol": "USDT", "decimals": 6},
                    "type": "transfer",
                    "value": "2500000",
                    "from": "0xfrom",
                    "to": "0xother",
                }
            ]
        }

    adapter = EthplorerAdapter(get_fn=fake_get, clock=lambda: 0.0, sleeper=slept.append)
    result = adapter.fetch_public("0xabc123", limit=10)
    assert result["available"] is True
    assert result["provider"] == "ethplorer"
    assert result["count"] == 2
    assert len(calls) == 2
    assert all(call["params"]["apiKey"] == "freekey" for call in calls)
    assert calls[1]["params"]["type"] == "transfer"
    assert slept == [pytest.approx(1.0)]
    native = next(t for t in result["transfers"] if t["tx_hash"] == "0xnative")
    assert native["amount"] == pytest.approx(1.5)
    assert native["token"] == "ETH"
    assert native["timestamp"] == "2026-09-08T10:34:23Z"
    token = next(t for t in result["transfers"] if t["tx_hash"] == "0xtoken")
    assert token["amount"] == pytest.approx(2.5)
    assert token["token"] == "USDT"
    assert token["to"] == "0xother"
    assert token["chain"] == "ethereum"


def test_trongrid_public_parses_trx_and_trc20():
    assert _tron_hex_to_base58(_USDT_HEX) == _USDT_BASE58
    clear_cache()
    seen = []

    def fake_get(url, params, headers):
        seen.append({"url": url, "headers": headers, "params": params})
        return 200, {
            "data": [
                {
                    "txID": "trx1",
                    "blockNumber": 10,
                    "block_timestamp": _unix() * 1000,
                    "raw_data": {
                        "contract": [
                            {
                                "type": "TransferContract",
                                "parameter": {
                                    "value": {
                                        "owner_address": _USDT_HEX,
                                        "to_address": _USDT_HEX,
                                        "amount": 2000000,
                                    }
                                },
                            }
                        ]
                    },
                },
                {
                    "txID": "trc20tx",
                    "blockNumber": 11,
                    "block_timestamp": (_unix() + 60) * 1000,
                    "raw_data": {
                        "contract": [
                            {
                                "type": "TriggerSmartContract",
                                "parameter": {
                                    "value": {
                                        "owner_address": _USDT_HEX,
                                        "contract_address": _USDT_HEX,
                                        "data": _USDT_DATA,
                                    }
                                },
                            }
                        ]
                    },
                },
            ]
        }

    adapter = TrongridAdapter(get_fn=fake_get, clock=lambda: 0.0, sleeper=lambda s: None)
    result = adapter.fetch_public(_USDT_BASE58, limit=5)
    assert result["available"] is True
    assert result["provider"] == "trongrid"
    assert seen[0]["headers"] is None
    assert seen[0]["url"].endswith(f"/accounts/{_USDT_BASE58}/transactions")
    assert result["count"] == 2
    native = result["transfers"][0]
    assert native["tx_hash"] == "trx1"
    assert native["amount"] == pytest.approx(2.0)
    assert native["token"] == "TRX"
    assert native["from"] == _USDT_BASE58
    assert native["block"] == "10"
    assert native["timestamp"] == "2026-09-08T10:34:23Z"
    token = result["transfers"][1]
    assert token["tx_hash"] == "trc20tx"
    assert token["amount"] == pytest.approx(5.2)
    assert token["token"] == "USDT"
    assert token["to"] == _USDT_BASE58
    assert token["timestamp"] == "2026-09-08T10:35:23Z"


def test_trongrid_429_is_rate_limited():
    clear_cache()
    adapter = TrongridAdapter(get_fn=lambda *a, **k: (429, {"error": "rate"}), clock=lambda: 0.0, sleeper=lambda s: None)
    adapter.min_interval_seconds = 0.0
    result = adapter.fetch_public(_USDT_BASE58)
    assert result["available"] is False
    assert result["error"] == "rate_limited"
    assert "HTTP 429" in result["detail"]


def test_trongrid_public_uses_tronscan_public_backup(monkeypatch):
    clear_cache()
    monkeypatch.setattr(chain_adapters, "resolve_chain_key", lambda provider: ("", "none"))
    trongrid_calls = []
    tronscan_calls = []

    def fake_trongrid(url, params, headers):
        trongrid_calls.append(url)
        return 429, {"error": "rate"}

    def fake_tronscan(url, params, headers):
        tronscan_calls.append(headers)
        return 200, {
            "data": [
                {
                    "hash": "backup1",
                    "ownerAddress": _USDT_BASE58,
                    "toAddress": _USDT_BASE58,
                    "amount": "3000000",
                    "timestamp": _unix() * 1000,
                    "block": 7,
                }
            ]
        }

    _patch_shared_adapter(monkeypatch, "trongrid", fake_trongrid)
    _patch_shared_adapter(monkeypatch, "tronscan", fake_tronscan)
    result = fetch_address_transfers(_USDT_BASE58, chain="tron")
    assert result["available"] is True
    assert result["provider"] == "tronscan"
    assert result["key_source"] == "public"
    assert result["count"] == 1
    assert result["transfers"][0]["amount"] == pytest.approx(3.0)
    assert len(trongrid_calls) == 1
    assert tronscan_calls == [None]


def test_trongrid_public_is_used_without_backup_on_success(monkeypatch):
    clear_cache()
    monkeypatch.setattr(chain_adapters, "resolve_chain_key", lambda provider: ("", "none"))
    tronscan_calls = []

    def fake_trongrid(url, params, headers):
        return 200, {"data": []}

    def fake_tronscan(url, params, headers):
        tronscan_calls.append(url)
        return 200, {"data": []}

    _patch_shared_adapter(monkeypatch, "trongrid", fake_trongrid)
    _patch_shared_adapter(monkeypatch, "tronscan", fake_tronscan)
    result = fetch_address_transfers(_USDT_BASE58, chain="tron")
    assert result["available"] is True
    assert result["provider"] == "trongrid"
    assert result["key_source"] == "public"
    assert tronscan_calls == []


def test_tronscan_parses_real_contract_call_shape():
    clear_cache()

    def fake_get(url, params, headers):
        return 200, {
            "data": [
                {
                    "hash": "real1",
                    "ownerAddress": _USDT_BASE58,
                    "toAddress": _USDT_BASE58,
                    "amount": "1500000",
                    "timestamp": _unix() * 1000,
                    "block": 5,
                },
                {
                    "hash": "real2",
                    "ownerAddress": _USDT_BASE58,
                    "toAddress": "",
                    "amount": "0",
                    "timestamp": _unix() * 1000,
                    "block": 6,
                    "tokenInfo": {"tokenAbbr": "USDT", "tokenDecimal": 6},
                    "contractData": {
                        "owner_address": _USDT_HEX,
                        "contract_address": _USDT_HEX,
                        "data": _USDT_DATA,
                    },
                },
                {
                    "hash": "real3",
                    "ownerAddress": _USDT_BASE58,
                    "toAddress": "",
                    "amount": "0",
                    "timestamp": _unix() * 1000,
                    "block": 7,
                    "contractData": {
                        "contract_address": "41" + "11" * 20,
                        "data": _USDT_DATA,
                    },
                },
            ]
        }

    adapter = TronscanAdapter(get_fn=fake_get, clock=lambda: 0.0)
    adapter.min_interval_seconds = 0.0
    result = adapter.fetch_public(_USDT_BASE58)
    assert result["available"] is True
    assert result["count"] == 2
    native = result["transfers"][0]
    assert native["amount"] == pytest.approx(1.5)
    assert native["token"] == "TRX"
    assert native["from"] == _USDT_BASE58
    token = result["transfers"][1]
    assert token["amount"] == pytest.approx(5.2)
    assert token["token"] == "USDT"
    assert token["to"] == _USDT_BASE58


def test_ethereum_without_key_uses_public_ethplorer(monkeypatch):
    clear_cache()
    monkeypatch.setattr(chain_adapters, "resolve_chain_key", lambda provider: ("", "none"))
    ethplorer_calls = []

    def fake_ethplorer(url, params, headers):
        ethplorer_calls.append(params)
        if "getAddressTransactions" in url:
            return 200, [
                {
                    "timestamp": _unix(),
                    "from": "0xfrom",
                    "to": "0xto",
                    "hash": "0xeth1",
                    "value": 1.0,
                    "rawValue": "1000000000000000000",
                    "success": True,
                }
            ]
        return 200, {"operations": []}

    def fake_etherscan(url, params, headers):
        raise AssertionError("Etherscan must not be called without a key")

    _patch_shared_adapter(monkeypatch, "ethplorer", fake_ethplorer)
    _patch_shared_adapter(monkeypatch, "etherscan", fake_etherscan)
    result = fetch_address_transfers("0xabc123", chain="ethereum")
    assert result["available"] is True
    assert result["provider"] == "ethplorer"
    assert result["key_source"] == "public"
    assert result["transfers"][0]["amount"] == pytest.approx(1.0)
    assert all(params["apiKey"] == "freekey" for params in ethplorer_calls)


def test_key_overrides_public_source(monkeypatch):
    clear_cache()
    monkeypatch.setattr(
        chain_adapters,
        "resolve_chain_key",
        lambda provider: (KEY, "env") if provider == "etherscan" else ("", "none"),
    )

    def fake_etherscan(url, params, headers):
        return 200, {
            "status": "1",
            "result": [
                {
                    "hash": "0xkeyed",
                    "from": "0xfrom",
                    "to": "0xto",
                    "value": "1000000",
                    "tokenSymbol": "USDC",
                    "tokenDecimal": "6",
                    "timeStamp": str(_unix()),
                    "blockNumber": "1",
                }
            ],
        }

    def fake_ethplorer(url, params, headers):
        raise AssertionError("Public Ethplorer must not be called when a key exists")

    _patch_shared_adapter(monkeypatch, "etherscan", fake_etherscan)
    _patch_shared_adapter(monkeypatch, "ethplorer", fake_ethplorer)
    result = fetch_address_transfers("0xabc123", chain="ethereum")
    assert result["available"] is True
    assert result["provider"] == "etherscan"
    assert result["key_source"] == "env"
    assert result["transfers"][0]["tx_hash"] == "0xkeyed"


def test_bitquery_without_key_stays_no_key(monkeypatch):
    clear_cache()
    monkeypatch.setattr(chain_adapters, "resolve_chain_key", lambda provider: ("", "none"))
    result = fetch_address_transfers("0xabc123", chain="bitquery")
    assert result["available"] is False
    assert result["error"] == "no_key"
    assert result["key_source"] == "none"
    assert result["transfers"] == []


def test_unknown_chain_and_bad_address_fail_before_any_key_read():
    bad_chain = fetch_address_transfers("0xabc123", chain="dogecoin")
    assert bad_chain["available"] is False
    assert bad_chain["error"] == "unsupported_chain"
    bad_address = fetch_address_transfers("bad address", chain="ethereum")
    assert bad_address["error"] == "invalid_address"

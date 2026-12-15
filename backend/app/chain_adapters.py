"""Blockchain data adapters behind one interface, with BYOK and no surprises.

Every provider (Etherscan, Tronscan, Bitquery) returns the same shape:

    {provider, chain, address, available, cached, transfers[], count,
     error, detail, key_source}

Policy:

- **No key means off.** With no stored key and no environment key the adapter
  returns ``available: False, error: "no_key"`` and makes no network call.
- **BYOK.** Keys are read per call from the encrypted store or the environment;
  nothing is cached in a module global.
- **Rate limit.** Each adapter enforces a minimum interval between its own calls.
- **Cache.** A successful response is kept in memory for 5 minutes (max 256
  entries, keyed by provider + address + limit). Errors are never cached.
- **Timeout.** HTTP calls time out after 8 seconds and return a clear error.
- **No key leak.** Provider error text is scrubbed of the key before it is
  returned or logged.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

from .chain_credentials import resolve_chain_key

CACHE_TTL_SECONDS = 300
CACHE_MAX_ENTRIES = 256
HTTP_TIMEOUT_SECONDS = 8.0
MAX_TRANSFERS = 100

CHAIN_TO_PROVIDER = {
    "ethereum": "etherscan",
    "eth": "etherscan",
    "tron": "tronscan",
    "trx": "tronscan",
    "bitquery": "bitquery",
}

_CACHE: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()


class ProviderError(Exception):
    """A provider answered with an error; the message is safe to show."""


def _scrub(text: str, api_key: str) -> str:
    """Remove the API key from any provider message before it leaves here."""
    message = str(text or "")[:200]
    if api_key:
        message = message.replace(api_key, "***")
    return message


def _cache_get(key: tuple[str, str, int], now: float) -> dict[str, Any] | None:
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry is None:
            return None
        stored_at, value = entry
        if now - stored_at > CACHE_TTL_SECONDS:
            _CACHE.pop(key, None)
            return None
        return dict(value)


def _cache_put(key: tuple[str, str, int], value: dict[str, Any], now: float) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= CACHE_MAX_ENTRIES:
            oldest = min(_CACHE, key=lambda item: _CACHE[item][0])
            _CACHE.pop(oldest, None)
        _CACHE[key] = (now, dict(value))


def clear_cache() -> None:
    """Drop cached responses; used by tests and by a manual refresh."""
    with _CACHE_LOCK:
        _CACHE.clear()


def _default_get(url: str, params: dict[str, Any] | None, headers: dict[str, str] | None) -> tuple[int, Any]:
    response = httpx.get(url, params=params, headers=headers, timeout=HTTP_TIMEOUT_SECONDS)
    return response.status_code, response.json()


def _default_post(url: str, json_body: dict[str, Any] | None, headers: dict[str, str] | None) -> tuple[int, Any]:
    response = httpx.post(url, json=json_body, headers=headers, timeout=HTTP_TIMEOUT_SECONDS)
    return response.status_code, response.json()


def _iso_from_unix(value: Any) -> str | None:
    """Convert unix seconds or milliseconds to a UTC ISO timestamp."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    if number > 10_000_000_000:  # milliseconds
        number /= 1000.0
    return datetime.fromtimestamp(number, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _token_amount(raw: Any, decimals: Any) -> float | None:
    """Scale an integer token amount by its decimals; None when unreadable."""
    try:
        value = float(int(str(raw)))
        places = int(decimals) if decimals not in (None, "") else 0
        if places < 0 or places > 36 or value <= 0:
            return None
        return value / (10**places)
    except (TypeError, ValueError):
        return None


class ChainAdapter:
    """One provider. Subclasses implement ``_request`` and return raw transfers."""

    name = ""
    chain = ""
    min_interval_seconds = 1.0
    url = ""

    def __init__(
        self,
        *,
        get_fn: Callable[..., tuple[int, Any]] | None = None,
        post_fn: Callable[..., tuple[int, Any]] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._get = get_fn or _default_get
        self._post = post_fn or _default_post
        self._clock = clock
        self._sleep = sleeper
        self._next_allowed = 0.0
        self._throttle_lock = threading.Lock()

    def _throttle(self) -> None:
        """Wait until this adapter's own minimum interval has passed."""
        with self._throttle_lock:
            now = self._clock()
            wait = self._next_allowed - now
            if wait > 0:
                self._sleep(wait)
                now = self._next_allowed
            self._next_allowed = now + self.min_interval_seconds

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        raise NotImplementedError

    def fetch(self, address: str, api_key: str = "", limit: int = 25) -> dict[str, Any]:
        """Fetch normalized transfers for an address, or explain why not."""
        limit = max(1, min(int(limit), MAX_TRANSFERS))
        base: dict[str, Any] = {
            "provider": self.name,
            "chain": self.chain,
            "address": address,
            "available": False,
            "cached": False,
            "transfers": [],
            "count": 0,
            "error": "",
            "detail": "",
        }
        if not api_key:
            base["error"] = "no_key"
            base["detail"] = f"No {self.name} API key is configured; on-chain fetch is off for this provider."
            return base

        cache_key = (self.name, address, limit)
        cached = _cache_get(cache_key, self._clock())
        if cached is not None:
            cached["cached"] = True
            return cached

        self._throttle()
        try:
            transfers = self._request(address, api_key, limit)
        except httpx.TimeoutException:
            base["error"] = "timeout"
            base["detail"] = f"{self.name} did not answer within {int(HTTP_TIMEOUT_SECONDS)}s; try again later."
            return base
        except (httpx.HTTPError, OSError, TimeoutError) as exc:
            base["error"] = "network_error"
            base["detail"] = _scrub(f"{self.name} could not be reached: {type(exc).__name__}", api_key)
            return base
        except ProviderError as exc:
            base["error"] = "provider_error"
            base["detail"] = _scrub(str(exc), api_key)
            return base
        except (KeyError, TypeError, ValueError) as exc:
            base["error"] = "bad_response"
            base["detail"] = _scrub(f"{self.name} returned an unreadable response ({type(exc).__name__})", api_key)
            return base

        result = {
            **base,
            "available": True,
            "transfers": transfers,
            "count": len(transfers),
            "detail": f"{len(transfers)} transfer(s) returned by {self.name}",
        }
        _cache_put(cache_key, result, self._clock())
        return result


class EtherscanAdapter(ChainAdapter):
    """Ethereum token transfers from the Etherscan V2 API."""

    name = "etherscan"
    chain = "ethereum"
    min_interval_seconds = 0.3
    url = "https://api.etherscan.io/v2/api"

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        status, body = self._get(
            self.url,
            {
                "chainid": "1",
                "module": "account",
                "action": "tokentx",
                "address": address,
                "page": "1",
                "offset": str(limit),
                "sort": "desc",
                "apikey": api_key,
            },
            None,
        )
        if status != 200 or not isinstance(body, dict):
            raise ProviderError(f"Etherscan HTTP {status}")
        if str(body.get("status")) != "1":
            message = str(body.get("message") or body.get("result") or "error")[:160]
            if "no transactions found" in message.lower():
                return []
            raise ProviderError(f"Etherscan: {message}")
        rows = body.get("result")
        if not isinstance(rows, list):
            raise ProviderError("Etherscan returned no transfer list")
        transfers: list[dict[str, Any]] = []
        for row in rows:
            amount = _token_amount(row.get("value"), row.get("tokenDecimal"))
            timestamp = _iso_from_unix(row.get("timeStamp"))
            tx_hash = str(row.get("hash") or "")
            sender = str(row.get("from") or "")
            receiver = str(row.get("to") or "")
            if not (amount and timestamp and tx_hash and sender and receiver):
                continue
            transfers.append(
                {
                    "tx_hash": tx_hash,
                    "from": sender,
                    "to": receiver,
                    "amount": amount,
                    "token": str(row.get("tokenSymbol") or "UNKNOWN"),
                    "timestamp": timestamp,
                    "chain": self.chain,
                    "block": str(row.get("blockNumber") or ""),
                }
            )
        return transfers


class TronscanAdapter(ChainAdapter):
    """TRON transactions from the Tronscan public API."""

    name = "tronscan"
    chain = "tron"
    min_interval_seconds = 1.0
    url = "https://apilist.tronscanapi.com/api/transaction"

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        status, body = self._get(
            self.url,
            {"sort": "-timestamp", "count": str(limit), "start": "0", "address": address},
            {"TRON-PRO-API-KEY": api_key},
        )
        if status != 200 or not isinstance(body, dict):
            raise ProviderError(f"Tronscan HTTP {status}")
        rows = body.get("data")
        if rows is None:
            rows = body.get("transactions")
        if not isinstance(rows, list):
            raise ProviderError("Tronscan returned no transfer list")
        transfers: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            token_info = row.get("tokenInfo") if isinstance(row.get("tokenInfo"), dict) else {}
            token = str(token_info.get("tokenSymbol") or row.get("tokenSymbol") or "TRX")
            decimals = token_info.get("tokenDecimal", row.get("tokenDecimal", 6))
            amount = _token_amount(row.get("amount"), decimals)
            timestamp = _iso_from_unix(row.get("timestamp"))
            tx_hash = str(row.get("hash") or "")
            sender = str(row.get("from") or "")
            receiver = str(row.get("to") or "")
            if not (amount and timestamp and tx_hash and sender and receiver):
                continue
            transfers.append(
                {
                    "tx_hash": tx_hash,
                    "from": sender,
                    "to": receiver,
                    "amount": amount,
                    "token": token,
                    "timestamp": timestamp,
                    "chain": self.chain,
                    "block": str(row.get("block") or ""),
                }
            )
        return transfers


BITQUERY_QUERY = """
query AddressTransfers($address: String!, $limit: Int!) {
  EVM(network: eth) {
    Transfers(
      where: {any: [{Transfer: {From: {is: $address}}}, {Transfer: {To: {is: $address}}}]}
      limit: {count: $limit}
      orderBy: {descending: Block_Time}
    ) {
      Transaction { Hash }
      Block { Time }
      Transfer { From To Amount Currency { Symbol } }
    }
  }
}
"""


def _dict_amount(value: Any) -> Any:
    """Accept an amount as a scalar or as {Amount: ...}."""
    if isinstance(value, dict):
        return value.get("Amount", value.get("amount"))
    return value


class BitqueryAdapter(ChainAdapter):
    """Ethereum transfers from Bitquery's GraphQL endpoint (EAP)."""

    name = "bitquery"
    chain = "ethereum"
    min_interval_seconds = 1.0
    url = os.getenv("BITQUERY_URL", "https://streaming.bitquery.io/eap").strip() or "https://streaming.bitquery.io/eap"

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        status, body = self._post(
            self.url,
            {"query": BITQUERY_QUERY, "variables": {"address": address, "limit": limit}},
            {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        )
        if status != 200 or not isinstance(body, dict):
            raise ProviderError(f"Bitquery HTTP {status}")
        errors = body.get("errors")
        data = body.get("data")
        if errors and not data:
            first = errors[0] if isinstance(errors, list) and errors else {}
            raise ProviderError(f"Bitquery: {str(first.get('message') if isinstance(first, dict) else first)[:160]}")
        evm = data.get("EVM") if isinstance(data, dict) else None
        rows = evm.get("Transfers") if isinstance(evm, dict) else None
        if not isinstance(rows, list):
            raise ProviderError("Bitquery returned no transfer list")
        transfers: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            transfer = row.get("Transfer") if isinstance(row.get("Transfer"), dict) else {}
            tx = row.get("Transaction") if isinstance(row.get("Transaction"), dict) else {}
            block = row.get("Block") if isinstance(row.get("Block"), dict) else {}
            currency = transfer.get("Currency") if isinstance(transfer.get("Currency"), dict) else {}
            try:
                amount = float(str(_dict_amount(transfer.get("Amount"))))
            except (TypeError, ValueError):
                continue
            tx_hash = str(tx.get("Hash") or "")
            sender = str(transfer.get("From") or "")
            receiver = str(transfer.get("To") or "")
            timestamp = str(block.get("Time") or "")
            if not (amount > 0 and tx_hash and sender and receiver and timestamp):
                continue
            if "T" not in timestamp:
                timestamp = timestamp.replace(" ", "T")
            if not timestamp.endswith("Z") and "+" not in timestamp:
                timestamp = timestamp + "Z"
            transfers.append(
                {
                    "tx_hash": tx_hash,
                    "from": sender,
                    "to": receiver,
                    "amount": amount,
                    "token": str(currency.get("Symbol") or "UNKNOWN"),
                    "timestamp": timestamp,
                    "chain": self.chain,
                    "block": str(block.get("Height") or ""),
                }
            )
        return transfers


_ADAPTERS: dict[str, ChainAdapter] = {
    "etherscan": EtherscanAdapter(),
    "tronscan": TronscanAdapter(),
    "bitquery": BitqueryAdapter(),
}
_ADAPTERS_LOCK = threading.Lock()


def adapter_for(provider: str) -> ChainAdapter:
    """Return the shared adapter instance for a provider (its cache/rate state is shared)."""
    with _ADAPTERS_LOCK:
        if provider not in _ADAPTERS:
            raise KeyError(provider)
        return _ADAPTERS[provider]


def fetch_address_transfers(address: str, chain: str = "ethereum", limit: int = 25) -> dict[str, Any]:
    """Fetch transfers for an address across the selected provider.

    Unknown chains and malformed addresses return a clear error and make no call.
    A missing key returns ``available: False`` with a clear message.
    """
    provider = CHAIN_TO_PROVIDER.get(str(chain or "").strip().lower())
    if provider is None:
        return {
            "provider": "",
            "chain": str(chain),
            "address": str(address),
            "available": False,
            "cached": False,
            "transfers": [],
            "count": 0,
            "error": "unsupported_chain",
            "detail": "Supported chains are ethereum (etherscan), tron (tronscan) and bitquery.",
        }
    clean = str(address or "").strip()
    if not 6 <= len(clean) <= 200 or any(ch.isspace() for ch in clean):
        return {
            "provider": provider,
            "chain": str(chain),
            "address": clean,
            "available": False,
            "cached": False,
            "transfers": [],
            "count": 0,
            "error": "invalid_address",
            "detail": "Address must be 6 to 200 characters with no spaces.",
        }
    api_key, key_source = resolve_chain_key(provider)
    result = adapter_for(provider).fetch(clean, api_key=api_key, limit=limit)
    result["key_source"] = key_source
    return result

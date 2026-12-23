"""Blockchain data adapters behind one interface, with BYOK and public fallback.

Every provider (Etherscan, Ethplorer, TronGrid, Tronscan, Bitquery) returns the
same shape:

    {provider, chain, address, available, cached, transfers[], count,
     error, detail, key_source}

Policy:

- **Keyless public fallback.** Ethereum works with no key through Ethplorer
  (public key ``freekey``). TRON works with no key through TronGrid public,
  with one Tronscan public backup call on a 429 or 5xx. Bitquery needs a key.
  With no key and no public source the adapter returns ``available: False``
  and ``error: "no_key"`` and makes no network call.
- **BYOK.** A saved or environment key overrides the public source. Keys are
  read per call from the encrypted store or the environment; nothing is cached
  in a module global.
- **Rate limit.** Each adapter enforces a minimum interval between its own
  calls, and never retries in a loop. A 429 returns ``error: "rate_limited"``.
- **Cache.** A successful response is kept in memory for 5 minutes (max 256
  entries, keyed by provider + address + limit). Errors are never cached.
- **Timeout.** HTTP calls time out after 8 seconds and return a clear error.
- **No key leak.** Provider error text is scrubbed of the key before it is
  returned or logged.
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import quote

import httpx

from .chain_credentials import resolve_chain_key

CACHE_TTL_SECONDS = 300
CACHE_MAX_ENTRIES = 256
HTTP_TIMEOUT_SECONDS = 8.0
MAX_TRANSFERS = 100

ETHPLORER_PUBLIC_KEY = "freekey"

# TRON USDT (TRC-20) contract address, as hex and as base58.
TRON_USDT_CONTRACT_HEX = "41a614f803b6fd780986a42c78ec9c7f77e6ded13c"
TRON_USDT_CONTRACT_BASE58 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
TRON_TRC20_TOKENS: dict[str, tuple[str, int]] = {
    TRON_USDT_CONTRACT_HEX: ("USDT", 6),
    TRON_USDT_CONTRACT_HEX[2:]: ("USDT", 6),
    TRON_USDT_CONTRACT_BASE58: ("USDT", 6),
}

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


class RateLimitError(ProviderError):
    """The provider refused the call with HTTP 429."""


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


def _safe_json(response: httpx.Response) -> Any:
    """Parse a JSON body; an error page returns None instead of raising."""
    try:
        return response.json()
    except ValueError:
        return None


def _default_get(url: str, params: dict[str, Any] | None, headers: dict[str, str] | None) -> tuple[int, Any]:
    response = httpx.get(url, params=params, headers=headers, timeout=HTTP_TIMEOUT_SECONDS)
    return response.status_code, _safe_json(response)


def _default_post(url: str, json_body: dict[str, Any] | None, headers: dict[str, str] | None) -> tuple[int, Any]:
    response = httpx.post(url, json=json_body, headers=headers, timeout=HTTP_TIMEOUT_SECONDS)
    return response.status_code, _safe_json(response)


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


def _as_dict(value: Any) -> dict[str, Any]:
    """Return a nested JSON object, or an empty dict when the field is absent."""
    return value if isinstance(value, dict) else {}


_BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _tron_hex_to_base58(value: Any) -> str:
    """Convert a 21-byte TRON hex address (41...) to its base58 T... form."""
    text = str(value or "").strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    if len(text) != 42 or not text.startswith("41"):
        return ""
    try:
        raw = bytes.fromhex(text)
    except ValueError:
        return ""
    payload = raw + hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    number = int.from_bytes(payload, "big")
    chars: list[str] = []
    while number > 0:
        number, remainder = divmod(number, 58)
        chars.append(_BASE58_ALPHABET[remainder])
    for byte in payload:
        if byte != 0:
            break
        chars.append("1")
    return "".join(reversed(chars))


def _trc20_transfer(data: Any) -> tuple[str, int] | None:
    """Decode a TRC-20 transfer(address,uint256) call; return (hex to, amount)."""
    text = str(data or "").strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    if not text.startswith("a9059cbb") or len(text) < 8 + 128:
        return None
    to_hex = "41" + text[8:72][-40:]
    try:
        amount = int(text[72:136], 16)
    except ValueError:
        return None
    if amount <= 0:
        return None
    return to_hex, amount


def _trc20_token_info(contract: Any) -> tuple[str, int] | None:
    """Symbol and decimals for a known TRC-20 contract, else None."""
    text = str(contract or "").strip()
    if text.lower().startswith("0x"):
        text = text[2:]
    return TRON_TRC20_TOKENS.get(text) or TRON_TRC20_TOKENS.get(text.lower())


class ChainAdapter:
    """One provider. Subclasses implement ``_request`` and return raw transfers."""

    name = ""
    chain = ""
    min_interval_seconds = 1.0
    url = ""
    public = False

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

    def _request_public(self, address: str, limit: int) -> list[dict[str, Any]]:
        raise ProviderError(f"{self.name} has no keyless public source")

    def _base(self, address: str, limit: int) -> dict[str, Any]:
        clean_limit = max(1, min(int(limit), MAX_TRANSFERS))
        return {
            "provider": self.name,
            "chain": self.chain,
            "address": address,
            "available": False,
            "cached": False,
            "transfers": [],
            "count": 0,
            "error": "",
            "detail": "",
            "_limit": clean_limit,
        }

    def fetch(self, address: str, api_key: str = "", limit: int = 25) -> dict[str, Any]:
        """Fetch normalized transfers with a key, or explain why not."""
        if not api_key:
            base = self._base(address, limit)
            base.pop("_limit", None)
            base["error"] = "no_key"
            base["detail"] = f"No {self.name} API key is configured; on-chain fetch is off for this provider."
            return base
        return self._run(address, api_key, limit, public=False)

    def fetch_public(self, address: str, limit: int = 25) -> dict[str, Any]:
        """Fetch normalized transfers from a keyless public source."""
        if not self.public:
            base = self._base(address, limit)
            base.pop("_limit", None)
            base["error"] = "no_key"
            base["detail"] = f"No {self.name} API key is configured; on-chain fetch is off for this provider."
            return base
        return self._run(address, "", limit, public=True)

    def _run(self, address: str, api_key: str, limit: int, *, public: bool) -> dict[str, Any]:
        base = self._base(address, limit)
        clean_limit = int(base.pop("_limit"))

        cache_key = (self.name, address, clean_limit)
        cached = _cache_get(cache_key, self._clock())
        if cached is not None:
            cached["cached"] = True
            return cached

        self._throttle()
        try:
            if public:
                transfers = self._request_public(address, clean_limit)
            else:
                transfers = self._request(address, api_key, clean_limit)
        except httpx.TimeoutException:
            base["error"] = "timeout"
            base["detail"] = f"{self.name} did not answer within {int(HTTP_TIMEOUT_SECONDS)}s; try again later."
            return base
        except (httpx.HTTPError, OSError, TimeoutError) as exc:
            base["error"] = "network_error"
            base["detail"] = _scrub(f"{self.name} could not be reached: {type(exc).__name__}", api_key)
            return base
        except RateLimitError as exc:
            base["error"] = "rate_limited"
            base["detail"] = _scrub(str(exc), api_key)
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
        if status == 429:
            raise RateLimitError("Etherscan HTTP 429: rate limited; try again later")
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


class EthplorerAdapter(ChainAdapter):
    """Ethereum native and token transfers from the keyless Ethplorer API."""

    name = "ethplorer"
    chain = "ethereum"
    min_interval_seconds = 1.0
    url = "https://api.ethplorer.io"
    public = True
    public_key = ETHPLORER_PUBLIC_KEY

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        return self._fetch(address, limit, api_key or self.public_key)

    def _request_public(self, address: str, limit: int) -> list[dict[str, Any]]:
        return self._fetch(address, limit, self.public_key)

    def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        status, body = self._get(url, params, None)
        if status == 429:
            raise RateLimitError("Ethplorer HTTP 429: rate limited; try again later")
        if status != 200:
            raise ProviderError(f"Ethplorer HTTP {status}")
        if isinstance(body, dict) and body.get("error"):
            error = body.get("error")
            message = error.get("message") if isinstance(error, dict) else error
            raise ProviderError(f"Ethplorer: {str(message)[:160]}")
        return body

    def _fetch(self, address: str, limit: int, api_key: str) -> list[dict[str, Any]]:
        quoted = quote(address, safe="")
        native = self._get_json(
            f"{self.url}/getAddressTransactions/{quoted}",
            {"apiKey": api_key, "limit": str(limit)},
        )
        self._throttle()
        history = self._get_json(
            f"{self.url}/getAddressHistory/{quoted}",
            {"apiKey": api_key, "type": "transfer", "limit": str(limit)},
        )

        transfers: list[dict[str, Any]] = []
        native_rows = native if isinstance(native, list) else []
        for row in native_rows:
            if not isinstance(row, dict) or row.get("success") is False:
                continue
            amount = _token_amount(row.get("rawValue"), 18)
            if amount is None:
                try:
                    amount = float(str(row.get("value")))
                except (TypeError, ValueError):
                    amount = None
            timestamp = _iso_from_unix(row.get("timestamp"))
            tx_hash = str(row.get("hash") or "")
            sender = str(row.get("from") or "")
            receiver = str(row.get("to") or "")
            if not (amount and amount > 0 and timestamp and tx_hash and sender and receiver):
                continue
            transfers.append(
                {
                    "tx_hash": tx_hash,
                    "from": sender,
                    "to": receiver,
                    "amount": amount,
                    "token": "ETH",
                    "timestamp": timestamp,
                    "chain": self.chain,
                    "block": "",
                }
            )

        ops: Any = history.get("operations") if isinstance(history, dict) else history
        for op in ops if isinstance(ops, list) else []:
            if not isinstance(op, dict):
                continue
            token_info = _as_dict(op.get("tokenInfo"))
            decimals = token_info.get("decimals")
            if decimals is None:
                continue
            amount = _token_amount(op.get("value"), decimals)
            timestamp = _iso_from_unix(op.get("timestamp"))
            tx_hash = str(op.get("transactionHash") or op.get("hash") or "")
            sender = str(op.get("from") or "")
            receiver = str(op.get("to") or "")
            if not (amount and timestamp and tx_hash and sender and receiver):
                continue
            transfers.append(
                {
                    "tx_hash": tx_hash,
                    "from": sender,
                    "to": receiver,
                    "amount": amount,
                    "token": str(token_info.get("symbol") or token_info.get("name") or "UNKNOWN"),
                    "timestamp": timestamp,
                    "chain": self.chain,
                    "block": "",
                }
            )
        return transfers


class TrongridAdapter(ChainAdapter):
    """TRON native and TRC-20 transfers from TronGrid (keyed or public)."""

    name = "trongrid"
    chain = "tron"
    min_interval_seconds = 1.0
    url = "https://api.trongrid.io/v1/accounts"
    public = True

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        headers = {"TRON-PRO-API-KEY": api_key} if api_key else None
        return self._fetch(address, limit, headers)

    def _request_public(self, address: str, limit: int) -> list[dict[str, Any]]:
        return self._fetch(address, limit, None)

    def _fetch(self, address: str, limit: int, headers: dict[str, str] | None) -> list[dict[str, Any]]:
        status, body = self._get(
            f"{self.url}/{quote(address, safe='')}/transactions",
            {"limit": str(limit)},
            headers,
        )
        if status == 429:
            raise RateLimitError("TronGrid HTTP 429: rate limited; try again later")
        if status != 200 or not isinstance(body, dict):
            raise ProviderError(f"TronGrid HTTP {status}")
        rows = body.get("data")
        if rows is None:
            rows = []
        if not isinstance(rows, list):
            raise ProviderError("TronGrid returned no transfer list")
        transfers: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            tx_hash = str(row.get("txID") or "")
            raw_data = _as_dict(row.get("raw_data"))
            timestamp = _iso_from_unix(row.get("block_timestamp") or raw_data.get("timestamp"))
            contracts = raw_data.get("contract")
            if not isinstance(contracts, list) or not contracts:
                continue
            contract = _as_dict(contracts[0])
            parameter = _as_dict(contract.get("parameter"))
            value = _as_dict(parameter.get("value")) or _as_dict(contract.get("value"))
            kind = str(contract.get("type") or "")
            sender = _tron_hex_to_base58(value.get("owner_address"))
            receiver = ""
            token = "TRX"
            amount: float | None = None
            if kind == "TransferContract":
                receiver = _tron_hex_to_base58(value.get("to_address"))
                amount = _token_amount(value.get("amount"), 6)
            elif kind == "TriggerSmartContract":
                info = _trc20_token_info(value.get("contract_address"))
                decoded = _trc20_transfer(value.get("data"))
                if info and decoded:
                    receiver = _tron_hex_to_base58(decoded[0])
                    token, places = info
                    amount = _token_amount(str(decoded[1]), places)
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
                    "block": str(row.get("blockNumber") or ""),
                }
            )
        return transfers


class TronscanAdapter(ChainAdapter):
    """TRON transactions from the Tronscan API (keyed or public)."""

    name = "tronscan"
    chain = "tron"
    min_interval_seconds = 1.0
    url = "https://apilist.tronscanapi.com/api/transaction"
    public = True

    def _request(self, address: str, api_key: str, limit: int) -> list[dict[str, Any]]:
        headers = {"TRON-PRO-API-KEY": api_key} if api_key else None
        return self._fetch(address, limit, headers)

    def _request_public(self, address: str, limit: int) -> list[dict[str, Any]]:
        return self._fetch(address, limit, None)

    def _fetch(self, address: str, limit: int, headers: dict[str, str] | None) -> list[dict[str, Any]]:
        status, body = self._get(
            self.url,
            {"sort": "-timestamp", "count": str(limit), "start": "0", "address": address},
            headers,
        )
        if status == 429:
            raise RateLimitError("Tronscan HTTP 429: rate limited; try again later")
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
            token_info = _as_dict(row.get("tokenInfo"))
            token = str(token_info.get("tokenSymbol") or token_info.get("tokenAbbr") or row.get("tokenSymbol") or "TRX")
            decimals = token_info.get("tokenDecimal", token_info.get("tokenDecimals", row.get("tokenDecimal", 6)))
            amount = _token_amount(row.get("amount"), decimals)
            timestamp = _iso_from_unix(row.get("timestamp"))
            tx_hash = str(row.get("hash") or "")
            sender = str(row.get("from") or row.get("ownerAddress") or "")
            receiver = str(row.get("to") or row.get("toAddress") or "")
            if amount is None:
                contract = _as_dict(row.get("contractData"))
                info = _trc20_token_info(contract.get("contract_address"))
                decoded = _trc20_transfer(contract.get("data"))
                if info and decoded:
                    token, places = info
                    decoded_to = _tron_hex_to_base58(decoded[0])
                    if decoded_to:
                        receiver = decoded_to
                    amount = _token_amount(str(decoded[1]), places)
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
        if status == 429:
            raise RateLimitError("Bitquery HTTP 429: rate limited; try again later")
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
            transfer = _as_dict(row.get("Transfer"))
            tx = _as_dict(row.get("Transaction"))
            block = _as_dict(row.get("Block"))
            currency = _as_dict(transfer.get("Currency"))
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
    "ethplorer": EthplorerAdapter(),
    "trongrid": TrongridAdapter(),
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


def _public_fallback(provider: str, address: str, limit: int) -> dict[str, Any]:
    """Keyless lookup: Ethplorer for Ethereum, TronGrid then Tronscan for TRON."""
    if provider == "etherscan":
        return adapter_for("ethplorer").fetch_public(address, limit=limit)
    primary = adapter_for("trongrid").fetch_public(address, limit=limit)
    if primary.get("available"):
        return primary
    detail = str(primary.get("detail") or "")
    if primary.get("error") == "rate_limited" or "HTTP 5" in detail:
        return adapter_for("tronscan").fetch_public(address, limit=limit)
    return primary


def fetch_address_transfers(address: str, chain: str = "ethereum", limit: int = 25) -> dict[str, Any]:
    """Fetch transfers for an address across the selected provider.

    Unknown chains and malformed addresses return a clear error and make no call.
    Ethereum and TRON fall back to keyless public sources when no key is set;
    Bitquery stays key-only and returns ``available: False, error: "no_key"``.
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
    if api_key:
        result = adapter_for(provider).fetch(clean, api_key=api_key, limit=limit)
        result["key_source"] = key_source
        return result
    if provider == "bitquery":
        result = adapter_for("bitquery").fetch(clean, api_key="", limit=limit)
        result["key_source"] = key_source
        return result
    result = _public_fallback(provider, clean, limit)
    result["key_source"] = "public"
    return result

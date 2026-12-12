"""Format and checksum checks for the identifiers a case actually names.

A court exhibit may not carry a plausible-looking identifier that no rule
checked. Each function here answers "valid" or "invalid" with a reason, and
never guesses or fuzzy-matches. EVM uses the EIP-55 checksum, TRON and Bitcoin
use base58check, and Bitcoin bech32 uses its BIP-173 checksum. No dependency was
added: base58, bech32 and Keccak-256 are implemented on hashlib-level primitives.
"""

import hashlib
import re

# The 58 characters base58 omits 0, O, I and l, which look like other characters.
_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32_GENERATOR = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]

_EVM = re.compile(r"0x[0-9a-fA-F]{40}")
_UPI = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{1,255}@[A-Za-z]{2,64}")
_IFSC = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")

# Keccak-f[1600] round constants and rotation offsets for the 5x5 lane state.
_KECCAK_RC = [
    0x0000000000000001,
    0x0000000000008082,
    0x800000000000808A,
    0x8000000080008000,
    0x000000000000808B,
    0x0000000080000001,
    0x8000000080008081,
    0x8000000000008009,
    0x000000000000008A,
    0x0000000000000088,
    0x0000000080008009,
    0x000000008000000A,
    0x000000008000808B,
    0x800000000000008B,
    0x8000000000008089,
    0x8000000000008003,
    0x8000000000008002,
    0x8000000000000080,
    0x000000000000800A,
    0x800000008000000A,
    0x8000000080008081,
    0x8000000000008080,
    0x0000000080000001,
    0x8000000080008008,
]
_KECCAK_ROT = [
    [0, 36, 3, 41, 18],
    [1, 44, 10, 45, 2],
    [62, 6, 43, 15, 61],
    [28, 55, 25, 21, 56],
    [27, 20, 39, 8, 14],
]


def _rotl(value: int, shift: int) -> int:
    shift %= 64
    return ((value << shift) | (value >> (64 - shift))) & 0xFFFFFFFFFFFFFFFF


def _keccak_f(state: list[int]) -> None:
    """One Keccak-f permutation, in place on 25 lanes of 64 bits."""
    for rc in _KECCAK_RC:
        c = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotl(c[(x + 1) % 5], 1) for x in range(5)]
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] ^= d[x]
        b = [0] * 25
        for x in range(5):
            for y in range(5):
                b[y + 5 * ((2 * x + 3 * y) % 5)] = _rotl(state[x + 5 * y], _KECCAK_ROT[x][y])
        for x in range(5):
            for y in range(5):
                state[x + 5 * y] = b[x + 5 * y] ^ ((~b[(x + 1) % 5 + 5 * y]) & b[(x + 2) % 5 + 5 * y])
        state[0] ^= rc


def _keccak256(data: bytes) -> bytes:
    """Keccak-256 (the Ethereum hash), which hashlib does not provide.

    SHA3-256 in hashlib uses different padding and would give a wrong checksum.
    """
    rate = 136
    state = [0] * 25
    padded = bytearray(data)
    padded.append(0x01)
    while len(padded) % rate:
        padded.append(0)
    padded[-1] |= 0x80
    for offset in range(0, len(padded), rate):
        block = padded[offset : offset + rate]
        for lane in range(rate // 8):
            state[lane] ^= int.from_bytes(block[lane * 8 : lane * 8 + 8], "little")
        _keccak_f(state)
    return b"".join(state[lane].to_bytes(8, "little") for lane in range(4))


def _base58_decode(value: str) -> bytes:
    number = 0
    for char in value:
        index = _B58_ALPHABET.find(char)
        if index < 0:
            raise ValueError(f"character {char!r} is not in the base58 alphabet")
        number = number * 58 + index
    body = number.to_bytes((number.bit_length() + 7) // 8 or 0, "big")
    # Each leading '1' is one leading zero byte, which big integers drop.
    return b"\x00" * (len(value) - len(value.lstrip("1"))) + body


def _base58check_payload(value: str) -> bytes:
    """Decode base58check, or raise when the double-SHA256 checksum is wrong."""
    raw = _base58_decode(value)
    if len(raw) != 25:
        raise ValueError("a base58check address must decode to 25 bytes")
    payload, checksum = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != checksum:
        raise ValueError("base58check checksum does not match")
    return payload


def _bech32_polymod(values: list[int]) -> int:
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for index in range(5):
            if (top >> index) & 1:
                chk ^= _BECH32_GENERATOR[index]
    return chk


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return [ord(char) >> 5 for char in hrp] + [0] + [ord(char) & 31 for char in hrp]


def _result(kind: str, value: str, valid: bool, reason: str | None = None, checksum_verified: bool | None = None) -> dict:
    return {
        "kind": kind,
        "value": value,
        "valid": valid,
        "reason": reason,
        "checksum_verified": checksum_verified,
    }


def _evm(value: str) -> dict:
    """EVM address: 0x plus 40 hex, and the EIP-55 case checksum when mixed."""
    if not _EVM.fullmatch(value):
        return _result("evm", value, False, "EVM addresses are 0x followed by exactly 40 hex characters")
    body = value[2:]
    if body != body.lower() and body != body.upper():
        expected = _eip55(body)
        if value != expected:
            return _result("evm", value, False, "EIP-55 checksum does not match this address")
        return _result("evm", value, True, checksum_verified=True)
    # All-lower or all-upper carries no checksum, so none can be claimed.
    return _result("evm", value, True, checksum_verified=False)


def _eip55(body: str) -> str:
    """Rebuild the EIP-55 mixed case form from the Keccak-256 of the lower form."""
    digest = _keccak256(body.lower().encode("ascii")).hex()
    out = []
    for index, char in enumerate(body.lower()):
        if char in "abcdef" and int(digest[index], 16) >= 8:
            out.append(char.upper())
        else:
            out.append(char)
    return "0x" + "".join(out)


def _tron(value: str) -> dict:
    """TRON address: base58check of a 21-byte payload that starts with 0x41."""
    if not value.startswith("T"):
        return _result("tron", value, False, "TRON addresses start with T")
    try:
        payload = _base58check_payload(value)
    except ValueError as exc:
        return _result("tron", value, False, str(exc))
    if len(payload) != 21 or payload[0] != 0x41:
        return _result("tron", value, False, "TRON payload must be 21 bytes with version byte 0x41")
    return _result("tron", value, True, checksum_verified=True)


def _btc(value: str) -> dict:
    """Bitcoin address: base58check for 1.../3..., bech32 for bc1..."""
    lowered = value.lower()
    if lowered.startswith("bc1"):
        return _btc_bech32(value)
    if value[:1] not in {"1", "3"}:
        return _result("btc", value, False, "Bitcoin base58 addresses start with 1 or 3, bech32 with bc1")
    try:
        payload = _base58check_payload(value)
    except ValueError as exc:
        return _result("btc", value, False, str(exc))
    version = payload[0]
    if version == 0x00 and not value.startswith("1"):
        return _result("btc", value, False, "a version 0x00 payload must start with 1")
    if version == 0x05 and not value.startswith("3"):
        return _result("btc", value, False, "a version 0x05 payload must start with 3")
    if version not in (0x00, 0x05):
        return _result("btc", value, False, "Bitcoin base58 version must be 0x00 or 0x05")
    return _result("btc", value, True, checksum_verified=True)


def _btc_bech32(value: str) -> dict:
    """BIP-173/350 bech32 address: checksum, witness version and program length."""
    if value.lower() != value and value.upper() != value:
        return _result("btc", value, False, "a bech32 address must not mix upper and lower case")
    lowered = value.lower()
    hrp, _, encoded = lowered.partition("1")
    if hrp != "bc" or not encoded:
        return _result("btc", value, False, "bech32 Bitcoin addresses use the bc prefix")
    try:
        data = [_BECH32_CHARSET.index(char) for char in encoded]
    except ValueError:
        return _result("btc", value, False, "bech32 data contains a character outside its alphabet")
    if len(data) < 7:
        return _result("btc", value, False, "bech32 address is too short to hold a checksum")
    if _bech32_polymod(_bech32_hrp_expand(hrp) + data) not in (1, 0x2BC830A3):
        return _result("btc", value, False, "bech32 checksum does not match this address")
    witness_version = data[0]
    program = data[1:-6]
    if witness_version > 16:
        return _result("btc", value, False, "bech32 witness version must be 0 to 16")
    if not 2 <= len(program) <= 40:
        return _result("btc", value, False, "bech32 witness program must be 2 to 40 characters")
    if witness_version == 0 and len(program) not in (20, 32):
        return _result("btc", value, False, "a version 0 witness program must be 20 or 32 bytes")
    return _result("btc", value, True, checksum_verified=True)


def _upi(value: str) -> dict:
    """UPI id: a handle of 2+ characters, one @, and a 2+ letter suffix."""
    if not _UPI.fullmatch(value):
        return _result("upi", value, False, "a UPI id is handle@bank with 2-256 handle characters and a letter suffix")
    return _result("upi", value, True)


def _ifsc(value: str) -> dict:
    """IFSC: four letters, a 0, then six letters or digits."""
    if not _IFSC.fullmatch(value):
        return _result("ifsc", value, False, "an IFSC is 4 letters, a 0, then 6 letters or digits")
    return _result("ifsc", value, True)


_CHECKS = {"evm": _evm, "tron": _tron, "btc": _btc, "upi": _upi, "ifsc": _ifsc}


def validate(kind: str, value: str) -> dict:
    """Check one identifier of a named kind; unknown kinds are refused, not guessed."""
    check = _CHECKS.get(kind)
    if check is None:
        return _result(kind, value, False, f"no validation rule exists for {kind!r}")
    return check((value or "").strip())

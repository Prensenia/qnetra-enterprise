"""BYOK keys for blockchain data providers.

A chain key is stored encrypted with the same Fernet helper as a model provider
key. The environment can supply a key instead; the encrypted store wins only when
the environment is empty. With no key, Ethereum uses Ethplorer public and TRON
uses TronGrid public; Bitquery stays off.
"""

import os
from typing import Optional

from .credentials import decrypt_key

CHAIN_PROVIDERS = ("etherscan", "tronscan", "bitquery")
ENV_VARS = {
    "etherscan": "ETHERSCAN_API_KEY",
    "tronscan": "TRONGRID_API_KEY",
    "bitquery": "BITQUERY_API_KEY",
}


def env_key(provider: str) -> str:
    """The provider key from the environment, or an empty string."""
    name = ENV_VARS.get(provider)
    return os.getenv(name, "").strip() if name else ""


def resolve_chain_key(provider: str) -> tuple[str, str]:
    """Return (raw key, source) where source is ``env``, ``stored`` or ``none``."""
    if provider not in CHAIN_PROVIDERS:
        raise KeyError(provider)
    env_value = env_key(provider)
    if env_value:
        return env_value, "env"
    from .db import SessionLocal
    from .models import ChainKeyRow

    with SessionLocal() as session:
        row = session.query(ChainKeyRow).filter(ChainKeyRow.provider == provider).first()
        if row is None:
            return "", "none"
        return decrypt_key(str(row.encrypted_key)), "stored"


def stored_chain_key(provider: str) -> Optional[str]:
    """Return the stored key only (used by tests and admin views)."""
    from .db import SessionLocal
    from .models import ChainKeyRow

    with SessionLocal() as session:
        row = session.query(ChainKeyRow).filter(ChainKeyRow.provider == provider).first()
        return decrypt_key(str(row.encrypted_key)) if row is not None else None

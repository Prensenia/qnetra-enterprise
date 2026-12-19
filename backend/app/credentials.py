"""Provider model keys: encrypted at rest, masked in every response.

A key belongs to one account and one provider. The database holds the Fernet
blob, the last four characters and a fingerprint; the raw value exists only in
the request that saves it and in the process that calls the provider.
"""

import base64
import hashlib
import os
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from .config import LLM_KEY_OWNER

PROVIDERS = ("gemini", "groq", "openai")
MASK_PREFIX = "****"


def _fernet() -> Fernet:
    """Build the cipher from the configured secret.

    The env value is any long random string; a SHA-256 of it is the 32-byte
    Fernet key, so an operator does not have to generate base64 by hand.
    """
    secret = os.getenv("CREDENTIAL_ENCRYPTION_KEY", "").strip()
    if not secret:
        raise RuntimeError("CREDENTIAL_ENCRYPTION_KEY is not set: a provider key cannot be encrypted or read without it")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))


def encrypt_key(raw_key: str) -> str:
    """Encrypt a provider key for storage; the caller stores only this blob."""
    return _fernet().encrypt(raw_key.encode()).decode()


def decrypt_key(blob: str) -> str:
    """Decrypt at call time only. A rotated encryption key refuses, never guesses."""
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("the stored provider key cannot be decrypted with CREDENTIAL_ENCRYPTION_KEY; rotate the key") from exc


def mask_key(raw_key: str) -> str:
    """The only key material a response may carry: the last four characters."""
    return f"{MASK_PREFIX}{raw_key[-4:]}" if len(raw_key) >= 4 else MASK_PREFIX


def fingerprint(raw_key: str) -> str:
    """A stable identifier for audit rows that does not reveal the key."""
    return hashlib.sha256(raw_key.encode()).hexdigest()


def enabled_provider_key(owner_email: Optional[str] = None) -> Optional[tuple[str, str]]:
    """Return (provider, raw key) for one owner's enabled provider, read per call.

    P18-F01: BYOK rows are per owner, so the active key is filtered to that owner.
    The anonymous citizen helper passes no owner and uses the deployment's
    LLM_KEY_OWNER account (the seeded admin by default). Nothing is cached in a
    module global: disabling a provider takes effect on the next request.
    """
    from .db import SessionLocal
    from .models import ProviderCredentialRow

    owner = (owner_email or LLM_KEY_OWNER).strip().lower()
    with SessionLocal() as session:
        row = (
            session.query(ProviderCredentialRow)
            .filter(
                ProviderCredentialRow.enabled.is_(True),
                ProviderCredentialRow.owner_email == owner,
            )
            .order_by(ProviderCredentialRow.updated_at.desc())
            .first()
        )
        if row is None:
            return None
        return str(row.provider), decrypt_key(str(row.encrypted_key))

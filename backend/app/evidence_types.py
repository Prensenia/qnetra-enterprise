"""Identify an evidence object from its own bytes, not the caller's label.

The client's content_type and file extension are claims. The magic bytes are
what the server actually received, and each intake route names the types it
accepts.
"""

# Types the public citizen evidence route accepts.
CITIZEN_EVIDENCE_TYPES = frozenset({"pdf", "png", "jpeg", "gif", "xlsx", "text"})
# Types the machine statement-ingest route accepts.
INGEST_EVIDENCE_TYPES = frozenset({"xlsx", "text"})


def sniff_evidence_type(content: bytes, filename: str = "") -> str:
    """Return the type the bytes prove, or "text" / "unknown"."""
    if content.startswith(b"%PDF-"):
        return "pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if content.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if content.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if content.startswith(b"PK\x03\x04"):
        lower = (filename or "").lower()
        if lower.endswith(".xlsx"):
            return "xlsx"
        if lower.endswith(".docx"):
            return "docx"
        return "zip"
    if not content or b"\x00" in content:
        return "unknown"
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"
    return "text"


def type_allowed(content: bytes, filename: str, allowed: frozenset[str]) -> tuple[bool, str]:
    """Say whether this route accepts the object, and the type found."""
    found = sniff_evidence_type(content, filename)
    return found in allowed, found

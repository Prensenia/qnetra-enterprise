from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# Pydantic models below...
class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    email: str


class Node(BaseModel):
    id: str
    type: str
    label: str
    # Null until a method computes a score: a constant is not a finding.
    risk_score: Optional[int] = None
    risk_tier: str = "UNSCORED"
    # One amount with its own asset and decimals; no asset-specific field names.
    amount: Optional[float] = None
    asset: Optional[str] = None
    decimals: Optional[int] = None
    timestamp: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)
    # Provenance: the row this claim came from. Nullable until the import path
    # stores the source file, so older case documents still load.
    evidence_id: Optional[str] = None
    source_locator: Optional[str] = None
    confidence: Optional[float] = None
    # "confirmed" is only allowed when a stored exhibit backs it. Anything the
    # system inferred stays "alleged" and says so on the screen and in the PDF.
    verification_status: str = Field(default="alleged", description="confirmed only when a stored exhibit backs it")
    # The transaction reference that allowed "confirmed"; empty otherwise.
    evidence_reference: Optional[str] = None


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: str
    amount: float
    asset: str
    # Decimal places for the asset, so the stored number has one meaning.
    decimals: Optional[int] = None
    # Transfer status from the intake row: success, failed, pending, or None.
    status: Optional[str] = None
    timestamp: Optional[str] = None
    evidence_type: str = "alleged"
    # Same provenance rule as Node: no exhibit, no "confirmed".
    evidence_id: Optional[str] = None
    source_locator: Optional[str] = None
    confidence: Optional[float] = None
    verification_status: str = Field(default="alleged", description="confirmed only when a stored exhibit backs it")
    evidence_reference: Optional[str] = None


class GraphResponse(BaseModel):
    case_id: str
    nodes: List[Node]
    edges: List[Edge]


class RiskReason(BaseModel):
    rule: str
    description: str
    score: int


class AnalysisResult(BaseModel):
    case_id: str
    risk_score: int
    risk_tier: str
    risk_reasons: List[RiskReason]
    clusters: List[Dict[str, Any]] = Field(default_factory=list)
    scam_patterns: List[Dict[str, Any]] = Field(default_factory=list)


class AuditEntry(BaseModel):
    id: str
    case_id: str
    user_email: str
    role: str
    action: str
    details: str
    timestamp_utc: str
    payload_sha256: str
    prev_hash: str


class ApiKey(BaseModel):
    id: str
    name: str
    key: str
    created_at: str
    revoked: bool = False


class DashboardSummary(BaseModel):
    active_investigations: int
    # Asset -> {amount, decimals}, one unit per stored value.
    traced_totals: Dict[str, Any] = Field(default_factory=dict)
    flagged_mule_clusters: int
    median_triage_time_hours: float
    bridge_queue: List[Dict[str, Any]]


# SQLAlchemy ORM models. Columns use Mapped[...] so type checkers read the
# attribute type (str, bool) instead of the descriptor object.
class EvidenceFile(Base):
    __tablename__ = "evidence_files"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(String, index=True)
    filename: Mapped[str | None] = mapped_column(String)
    file_type: Mapped[str | None] = mapped_column(String)
    # Not nullable: an evidence row without the client digest cannot be checked
    # against the bytes on export.
    client_sha256: Mapped[str] = mapped_column(String, nullable=False)
    # Also not nullable: without the server digest there is nothing to compare
    # the stored bytes with, so the row could not be verified at all.
    server_sha256: Mapped[str] = mapped_column(String, nullable=False)
    # Content-addressed blob on disk: the bytes are kept so the digest can be
    # re-computed at export instead of trusted from the same row.
    storage_path: Mapped[str | None] = mapped_column(String)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    uploaded_by: Mapped[str | None] = mapped_column(String)
    # Legacy name kept for compatibility: this column has always stored the UTC
    # instant. New rows write both; uploaded_at_utc is the truthful field name.
    uploaded_at_ist: Mapped[str | None] = mapped_column(String)
    uploaded_at_utc: Mapped[str | None] = mapped_column(String)
    # Acquisition record: who handed the exhibit over, what it is, and how it
    # was captured. Nullable so rows stored before these fields still load.
    exhibit_number: Mapped[str | None] = mapped_column(String)
    source_custodian: Mapped[str | None] = mapped_column(String)
    acquisition_tool: Mapped[str | None] = mapped_column(String)
    acquisition_tool_version: Mapped[str | None] = mapped_column(String)
    captured_at: Mapped[str | None] = mapped_column(String)
    hash_before: Mapped[str | None] = mapped_column(String)


class EvidenceBlob(Base):
    """The bytes of one evidence row, kept in Postgres when EVIDENCE_STORAGE=db.

    A free hosting instance has no persistent disk. Storing the bytes beside the
    digest keeps the exhibit verifiable after a redeploy, with one blob per
    evidence row. The digest stays on evidence_files; the bytes are re-hashed on
    every download and export.
    """

    __tablename__ = "evidence_blobs"
    evidence_id: Mapped[str] = mapped_column(String, ForeignKey("evidence_files.id"), primary_key=True)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class GeneratedReport(Base):
    __tablename__ = "generated_reports"
    report_id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(String, index=True)
    # Not nullable: a report row without its PDF digest cannot be verified.
    pdf_sha256: Mapped[str] = mapped_column(String, nullable=False)
    generated_by: Mapped[str | None] = mapped_column(String)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    generated_at_ist: Mapped[str | None] = mapped_column(String)


# Tables that used to be created by CREATE TABLE strings in db.py. They are ORM
# models now so Alembic owns the schema and every read/write goes through one
# session factory against Postgres.
class UserRow(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String, primary_key=True)
    password: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    name: Mapped[str | None] = mapped_column(String)
    badge: Mapped[str | None] = mapped_column(String)
    agency: Mapped[str | None] = mapped_column(String)
    # Registration proves control of a mailbox to nobody, so a self-registered
    # account starts unverified and cannot read a complaint by email match.
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # True for mock/demo accounts so reports and queues can tell them apart.
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class CaseRow(Base):
    __tablename__ = "cases"
    case_id: Mapped[str] = mapped_column(String, primary_key=True)
    data: Mapped[str] = mapped_column(Text, nullable=False)
    # True for demo/test cases; the seeded cases stay false.
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class AuditLogRow(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str | None] = mapped_column(String, index=True)
    user_email: Mapped[str | None] = mapped_column(String)
    role: Mapped[str | None] = mapped_column(String)
    client_ip: Mapped[str | None] = mapped_column(String)
    action: Mapped[str | None] = mapped_column(String)
    details: Mapped[str | None] = mapped_column(Text)
    timestamp_utc: Mapped[str | None] = mapped_column(String, index=True)
    # Not nullable: an audit row without its digest cannot be verified.
    payload_sha256: Mapped[str] = mapped_column(String, nullable=False)
    prev_hash: Mapped[str | None] = mapped_column(String)
    # "hmac" for the keyed digest this writer produces, "sha256" for a row from
    # before the key existed. The verifier reads this instead of guessing.
    digest_scheme: Mapped[str] = mapped_column(String, nullable=False, default="hmac", server_default="hmac")


class ApiKeyRow(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str | None] = mapped_column(String)
    # The raw key is shown once at creation and never stored.
    key_sha256: Mapped[str | None] = mapped_column(String, unique=True, index=True)
    created_at: Mapped[str | None] = mapped_column(String)
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # The unit that issued the key. A machine key works inside one unit's cases.
    agency: Mapped[str | None] = mapped_column(String)


class ProviderCredentialRow(Base):
    """One outside model provider key per account.

    The raw key is encrypted before it reaches this row; only the mask and the
    fingerprint are ever read back to a client.
    """

    __tablename__ = "provider_credentials"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    provider: Mapped[str] = mapped_column(String, nullable=False, index=True)
    owner_email: Mapped[str] = mapped_column(String, nullable=False, index=True)
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    masked_hint: Mapped[str] = mapped_column(String, nullable=False)
    key_fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (UniqueConstraint("provider", "owner_email", name="uq_provider_owner"),)


class ChainKeyRow(Base):
    """One encrypted BYOK key per blockchain data provider.

    The raw key is encrypted before it reaches this row; only the mask and the
    fingerprint are ever read back to a client.
    """

    __tablename__ = "chain_provider_keys"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    provider: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    masked_hint: Mapped[str] = mapped_column(String, nullable=False)
    key_fingerprint: Mapped[str] = mapped_column(String, nullable=False)
    created_by: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, nullable=False)


class CaseNote(Base):
    __tablename__ = "notes"
    case_id: Mapped[str] = mapped_column(String, primary_key=True)
    notes: Mapped[str | None] = mapped_column(Text)


class RuntimeSettingRow(Base):
    """One operator switch that changes behaviour without a redeploy."""

    __tablename__ = "runtime_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String, nullable=False)
    updated_by: Mapped[str | None] = mapped_column(String)
    updated_at: Mapped[str | None] = mapped_column(String)


class CasePersonRow(Base):
    """One named person record in a case: suspect, mule, buyer or exchange.

    Holds the Indian FIR fields and links to existing graph wallets, accounts and
    transactions by node id and edge id. List fields are JSON text arrays.
    """

    __tablename__ = "case_persons"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(String, ForeignKey("cases.case_id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    aliases: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    phones: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    upi_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    bank_account: Mapped[str | None] = mapped_column(String)
    ifsc: Mapped[str | None] = mapped_column(String)
    pan: Mapped[str | None] = mapped_column(String)
    fir_reference: Mapped[str | None] = mapped_column(String)
    notes: Mapped[str | None] = mapped_column(Text)
    linked_node_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    linked_edge_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]", server_default="[]")
    created_by: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class CashoutHopRow(Base):
    """One fiat cash-out hop: account/UPI to P2P buyer or mule to exchange/wallet.

    Amount is one number with one currency unit. source_reference names the
    statement row, UTR or transaction id the hop came from. previous_hop_id
    links the money trail end to end.
    """

    __tablename__ = "cashout_hops"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str] = mapped_column(String, ForeignKey("cases.case_id"), index=True, nullable=False)
    from_party: Mapped[str] = mapped_column(String, nullable=False)
    to_party: Mapped[str] = mapped_column(String, nullable=False)
    from_node_id: Mapped[str | None] = mapped_column(String)
    to_node_id: Mapped[str | None] = mapped_column(String)
    from_person_id: Mapped[str | None] = mapped_column(String, ForeignKey("case_persons.id"))
    to_person_id: Mapped[str | None] = mapped_column(String, ForeignKey("case_persons.id"))
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String, nullable=False, default="INR", server_default="INR")
    occurred_at: Mapped[str | None] = mapped_column(String)
    source_reference: Mapped[str] = mapped_column(String, nullable=False)
    evidence_id: Mapped[str | None] = mapped_column(String, ForeignKey("evidence_files.id"))
    previous_hop_id: Mapped[str | None] = mapped_column(String)
    created_by: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, nullable=False)


class ChainAnchor(Base):
    """One anchor per audit row: its sequence, HMAC and the HMAC before it.

    The anchor table is the independent witness for the audit chain: rewriting a
    row in ``audit_logs`` without rewriting its anchor leaves a mismatch.
    """

    __tablename__ = "chain_anchors"
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    case_id: Mapped[str] = mapped_column(String, index=True, nullable=False)
    hmac: Mapped[str] = mapped_column(String, nullable=False)
    previous_hmac: Mapped[str] = mapped_column(String, nullable=False)
    timestamp_utc: Mapped[str] = mapped_column(String, nullable=False)
    audit_id: Mapped[str] = mapped_column(String, nullable=False, unique=True)

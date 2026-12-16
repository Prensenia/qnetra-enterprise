from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import declarative_base

Base = declarative_base()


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
    amount_inr: Optional[float] = None
    amount_usdt: Optional[float] = None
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
    total_traced_inr: float
    total_traced_usdt: float
    flagged_mule_clusters: int
    median_triage_time_hours: float
    bridge_queue: List[Dict[str, Any]]


# SQLAlchemy ORM models
class EvidenceFile(Base):
    __tablename__ = "evidence_files"
    id = Column(String, primary_key=True)
    case_id = Column(String, index=True)
    filename = Column(String)
    file_type = Column(String)
    # Not nullable: an evidence row without the client digest cannot be checked
    # against the bytes on export.
    client_sha256 = Column(String, nullable=False)
    # Also not nullable: without the server digest there is nothing to compare
    # the stored bytes with, so the row could not be verified at all.
    server_sha256 = Column(String, nullable=False)
    # Content-addressed blob on disk: the bytes are kept so the digest can be
    # re-computed at export instead of trusted from the same row.
    storage_path = Column(String)
    size_bytes = Column(Integer)
    uploaded_by = Column(String)
    uploaded_at_ist = Column(String)
    # Acquisition record: who handed the exhibit over, what it is, and how it
    # was captured. Nullable so rows stored before these fields still load.
    exhibit_number = Column(String)
    source_custodian = Column(String)
    acquisition_tool = Column(String)
    acquisition_tool_version = Column(String)
    captured_at = Column(String)
    hash_before = Column(String)


class GeneratedReport(Base):
    __tablename__ = "generated_reports"
    report_id = Column(String, primary_key=True)
    case_id = Column(String, index=True)
    # Not nullable: a report row without its PDF digest cannot be verified.
    pdf_sha256 = Column(String, nullable=False)
    generated_by = Column(String)
    is_demo = Column(Boolean, default=False)
    generated_at_ist = Column(String)


# Tables that used to be created by CREATE TABLE strings in db.py. They are ORM
# models now so Alembic owns the schema and every read/write goes through one
# session factory against Postgres.
class UserRow(Base):
    __tablename__ = "users"
    email = Column(String, primary_key=True)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)
    name = Column(String)
    badge = Column(String)
    agency = Column(String)
    # Registration proves control of a mailbox to nobody, so a self-registered
    # account starts unverified and cannot read a complaint by email match.
    email_verified = Column(Boolean, nullable=False, default=False)


class CaseRow(Base):
    __tablename__ = "cases"
    case_id = Column(String, primary_key=True)
    data = Column(Text, nullable=False)


class AuditLogRow(Base):
    __tablename__ = "audit_logs"
    id = Column(String, primary_key=True)
    case_id = Column(String, index=True)
    user_email = Column(String)
    role = Column(String)
    client_ip = Column(String)
    action = Column(String)
    details = Column(Text)
    timestamp_utc = Column(String, index=True)
    # Not nullable: an audit row without its digest cannot be verified.
    payload_sha256 = Column(String, nullable=False)
    prev_hash = Column(String)
    # "hmac" for the keyed digest this writer produces, "sha256" for a row from
    # before the key existed. The verifier reads this instead of guessing.
    digest_scheme = Column(String, nullable=False, default="hmac", server_default="hmac")


class ApiKeyRow(Base):
    __tablename__ = "api_keys"
    id = Column(String, primary_key=True)
    name = Column(String)
    # The raw key is shown once at creation and never stored.
    key_sha256 = Column(String, unique=True, index=True)
    created_at = Column(String)
    revoked = Column(Boolean, nullable=False, default=False)
    # The unit that issued the key. A machine key works inside one unit's cases.
    agency = Column(String)


class ProviderCredentialRow(Base):
    """One outside model provider key per account.

    The raw key is encrypted before it reaches this row; only the mask and the
    fingerprint are ever read back to a client.
    """

    __tablename__ = "provider_credentials"
    id = Column(String, primary_key=True)
    provider = Column(String, nullable=False, index=True)
    owner_email = Column(String, nullable=False, index=True)
    encrypted_key = Column(Text, nullable=False)
    masked_hint = Column(String, nullable=False)
    key_fingerprint = Column(String, nullable=False)
    created_by = Column(String, nullable=False)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)
    enabled = Column(Boolean, nullable=False, default=False)

    __table_args__ = (UniqueConstraint("provider", "owner_email", name="uq_provider_owner"),)


class ChainKeyRow(Base):
    """One encrypted BYOK key per blockchain data provider.

    The raw key is encrypted before it reaches this row; only the mask and the
    fingerprint are ever read back to a client.
    """

    __tablename__ = "chain_provider_keys"
    id = Column(String, primary_key=True)
    provider = Column(String, nullable=False, unique=True, index=True)
    encrypted_key = Column(Text, nullable=False)
    masked_hint = Column(String, nullable=False)
    key_fingerprint = Column(String, nullable=False)
    created_by = Column(String, nullable=False)
    created_at = Column(String, nullable=False)
    updated_at = Column(String, nullable=False)


class CaseNote(Base):
    __tablename__ = "notes"
    case_id = Column(String, primary_key=True)
    notes = Column(Text)


class ChainAnchor(Base):
    """One anchor per audit row: its sequence, HMAC and the HMAC before it.

    The anchor table is the independent witness for the audit chain: rewriting a
    row in ``audit_logs`` without rewriting its anchor leaves a mismatch.
    """

    __tablename__ = "chain_anchors"
    sequence = Column(Integer, primary_key=True, autoincrement=False)
    case_id = Column(String, index=True, nullable=False)
    hmac = Column(String, nullable=False)
    previous_hmac = Column(String, nullable=False)
    timestamp_utc = Column(String, nullable=False)
    audit_id = Column(String, nullable=False, unique=True)

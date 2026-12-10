from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, Integer, String, Text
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
    risk_score: int = 0
    risk_tier: str = "LOW"
    amount_inr: Optional[float] = None
    amount_usdt: Optional[float] = None
    timestamp: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class Edge(BaseModel):
    id: str
    source: str
    target: str
    type: str
    amount: float
    asset: str
    timestamp: Optional[str] = None
    evidence_type: str = "confirmed"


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
    client_sha256 = Column(String)
    server_sha256 = Column(String)
    # Content-addressed blob on disk: the bytes are kept so the digest can be
    # re-computed at export instead of trusted from the same row.
    storage_path = Column(String)
    size_bytes = Column(Integer)
    uploaded_by = Column(String)
    uploaded_at_ist = Column(String)


class GeneratedReport(Base):
    __tablename__ = "generated_reports"
    report_id = Column(String, primary_key=True)
    case_id = Column(String, index=True)
    pdf_sha256 = Column(String)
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
    payload_sha256 = Column(String)
    prev_hash = Column(String)


class ApiKeyRow(Base):
    __tablename__ = "api_keys"
    id = Column(String, primary_key=True)
    name = Column(String)
    # The raw key is shown once at creation and never stored.
    key_sha256 = Column(String, unique=True, index=True)
    created_at = Column(String)
    revoked = Column(Boolean, nullable=False, default=False)


class CaseNote(Base):
    __tablename__ = "notes"
    case_id = Column(String, primary_key=True)
    notes = Column(Text)

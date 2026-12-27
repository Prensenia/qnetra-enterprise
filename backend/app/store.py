import hashlib
import json
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Any
from sqlalchemy import func, select
from .db import SessionLocal, commit_case_event, get_case, init_db, seed_users, sweep_stale_parts
from .models import CaseRow, AuditLogRow, ApiKeyRow
from .vasp_intel import enrich_node

CASES: Dict[str, Dict[str, Any]] = {}
AUDIT_LOGS: List[Dict[str, Any]] = []
API_KEYS: List[Dict[str, Any]] = []

# One writer at a time for a case document. A route that changes a case holds
# this lock for the whole read-modify-write, so two ingests cannot drop each
# other's rows. fly.toml keeps one machine for the same reason.
CASE_LOCK = threading.RLock()


@contextmanager
def locked_case(case_id: str):
    """Yield a fresh copy of the case read from Postgres under the writer lock."""
    with CASE_LOCK:
        case = get_case(case_id)
        if case is None:
            raise KeyError(case_id)
        yield case


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _ts(minutes: int) -> str:
    base = datetime(2026, 3, 15, 10, 0, 0)
    return (base + timedelta(minutes=minutes)).isoformat() + "+05:30"


# Seed cases
nodes_089 = [
    {
        "id": "VICTIM_001",
        "type": "BankAccount",
        "label": "Victim Account",
        "risk_score": 10,
        "risk_tier": "LOW",
        "amount": 14200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(0),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_1",
        "type": "UPI",
        "label": "Mule UPI 1",
        "risk_score": 78,
        "risk_tier": "HIGH",
        "amount": 2300000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(5),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_2",
        "type": "UPI",
        "label": "Mule UPI 2",
        "risk_score": 72,
        "risk_tier": "HIGH",
        "amount": 2100000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(7),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_3",
        "type": "UPI",
        "label": "Mule UPI 3",
        "risk_score": 80,
        "risk_tier": "HIGH",
        "amount": 2500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(9),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_4",
        "type": "UPI",
        "label": "Mule UPI 4",
        "risk_score": 75,
        "risk_tier": "HIGH",
        "amount": 2400000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(11),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_5",
        "type": "UPI",
        "label": "Mule UPI 5",
        "risk_score": 70,
        "risk_tier": "HIGH",
        "amount": 2200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(13),
        "metadata": {},
    },
    {
        "id": "UPI_MULE_6",
        "type": "UPI",
        "label": "Mule UPI 6",
        "risk_score": 82,
        "risk_tier": "HIGH",
        "amount": 2700000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(15),
        "metadata": {},
    },
    {
        "id": "CONSOL_BANK",
        "type": "BankAccount",
        "label": "Consolidation Bank",
        "risk_score": 90,
        "risk_tier": "CRITICAL",
        "amount": 14200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "metadata": {},
    },
    {
        "id": "VASP_ONRAMP",
        "type": "VASPExchange",
        "label": "CoinDCX On-Ramp (Neblio)",
        "risk_score": 65,
        "risk_tier": "HIGH",
        "amount": 157000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(25),
        "metadata": {},
    },
    {
        "id": "WALLET_TRON_1",
        "type": "CryptoWallet",
        "label": "TRON Wallet 1",
        "risk_score": 88,
        "risk_tier": "CRITICAL",
        "amount": 80000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(30),
        "metadata": {},
    },
    {
        "id": "WALLET_TRON_2",
        "type": "CryptoWallet",
        "label": "TRON Wallet 2",
        "risk_score": 85,
        "risk_tier": "CRITICAL",
        "amount": 45000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(32),
        "metadata": {},
    },
    {
        "id": "WALLET_ETH_1",
        "type": "CryptoWallet",
        "label": "ETH Wallet 1",
        "risk_score": 80,
        "risk_tier": "HIGH",
        "amount": 32000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(35),
        "metadata": {},
    },
    {
        "id": "MIXER_1",
        "type": "Mixer",
        "label": "Mixer (Tornado-style)",
        "risk_score": 95,
        "risk_tier": "CRITICAL",
        "amount": 120000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(40),
        "metadata": {},
    },
    {
        "id": "OFFSHORE_1",
        "type": "SanctionedCluster",
        "label": "Binance Hot Wallet #14",
        "risk_score": 99,
        "risk_tier": "CRITICAL",
        "amount": 100000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(50),
        "metadata": {},
    },
]
edges_089 = [
    {
        "id": "e1",
        "source": "VICTIM_001",
        "target": "UPI_MULE_1",
        "type": "UPI",
        "amount": 2300000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(5),
        "evidence_type": "confirmed",
    },
    {
        "id": "e2",
        "source": "VICTIM_001",
        "target": "UPI_MULE_2",
        "type": "UPI",
        "amount": 2100000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(7),
        "evidence_type": "confirmed",
    },
    {
        "id": "e3",
        "source": "VICTIM_001",
        "target": "UPI_MULE_3",
        "type": "UPI",
        "amount": 2500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(9),
        "evidence_type": "confirmed",
    },
    {
        "id": "e4",
        "source": "VICTIM_001",
        "target": "UPI_MULE_4",
        "type": "UPI",
        "amount": 2400000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(11),
        "evidence_type": "confirmed",
    },
    {
        "id": "e5",
        "source": "VICTIM_001",
        "target": "UPI_MULE_5",
        "type": "UPI",
        "amount": 2200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(13),
        "evidence_type": "confirmed",
    },
    {
        "id": "e6",
        "source": "VICTIM_001",
        "target": "UPI_MULE_6",
        "type": "UPI",
        "amount": 2700000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(15),
        "evidence_type": "confirmed",
    },
    {
        "id": "e7",
        "source": "UPI_MULE_1",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2300000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e8",
        "source": "UPI_MULE_2",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2100000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e9",
        "source": "UPI_MULE_3",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e10",
        "source": "UPI_MULE_4",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2400000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e11",
        "source": "UPI_MULE_5",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e12",
        "source": "UPI_MULE_6",
        "target": "CONSOL_BANK",
        "type": "Bank",
        "amount": 2700000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(20),
        "evidence_type": "confirmed",
    },
    {
        "id": "e13",
        "source": "CONSOL_BANK",
        "target": "VASP_ONRAMP",
        "type": "Exchange",
        "amount": 14200000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(25),
        "evidence_type": "confirmed",
    },
    {
        "id": "e14",
        "source": "VASP_ONRAMP",
        "target": "WALLET_TRON_1",
        "type": "Crypto",
        "amount": 80000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(30),
        "evidence_type": "inferred",
    },
    {
        "id": "e15",
        "source": "VASP_ONRAMP",
        "target": "WALLET_TRON_2",
        "type": "Crypto",
        "amount": 45000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(32),
        "evidence_type": "inferred",
    },
    {
        "id": "e16",
        "source": "VASP_ONRAMP",
        "target": "WALLET_ETH_1",
        "type": "Crypto",
        "amount": 32000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(35),
        "evidence_type": "inferred",
    },
    {
        "id": "e17",
        "source": "WALLET_TRON_1",
        "target": "MIXER_1",
        "type": "Crypto",
        "amount": 80000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(40),
        "evidence_type": "inferred",
    },
    {
        "id": "e18",
        "source": "MIXER_1",
        "target": "OFFSHORE_1",
        "type": "Crypto",
        "amount": 100000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(50),
        "evidence_type": "inferred",
    },
]
for n in nodes_089:
    enrich_node(n)

nodes_094 = [
    {
        "id": "VICTIM_B",
        "type": "BankAccount",
        "label": "Victim B",
        "risk_score": 15,
        "risk_tier": "LOW",
        "amount": 8500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(0),
        "metadata": {},
    },
    {
        "id": "FIAT_BRIDGE",
        "type": "BankAccount",
        "label": "Fiat Bridge",
        "risk_score": 60,
        "risk_tier": "ELEVATED",
        "amount": 8500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(10),
        "metadata": {},
    },
    {
        "id": "VASP_B",
        "type": "VASPExchange",
        "label": "Mudrex",
        "risk_score": 70,
        "risk_tier": "HIGH",
        "amount": 94000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(15),
        "metadata": {},
    },
    {
        "id": "W1",
        "type": "CryptoWallet",
        "label": "Wallet 1",
        "risk_score": 75,
        "risk_tier": "HIGH",
        "amount": 94000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(20),
        "metadata": {},
    },
    {
        "id": "W2",
        "type": "CryptoWallet",
        "label": "Wallet 2",
        "risk_score": 78,
        "risk_tier": "HIGH",
        "amount": 47000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(22),
        "metadata": {},
    },
    {
        "id": "W3",
        "type": "CryptoWallet",
        "label": "Wallet 3",
        "risk_score": 80,
        "risk_tier": "HIGH",
        "amount": 23500,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(24),
        "metadata": {},
    },
    {
        "id": "W4",
        "type": "CryptoWallet",
        "label": "Wallet 4",
        "risk_score": 82,
        "risk_tier": "HIGH",
        "amount": 11750,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(26),
        "metadata": {},
    },
    {
        "id": "W5",
        "type": "CryptoWallet",
        "label": "Wallet 5",
        "risk_score": 85,
        "risk_tier": "CRITICAL",
        "amount": 5875,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(28),
        "metadata": {},
    },
    {
        "id": "RETURN_CLUSTER",
        "type": "SanctionedCluster",
        "label": "Return Cluster",
        "risk_score": 90,
        "risk_tier": "CRITICAL",
        "amount": 3000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(35),
        "metadata": {},
    },
]
edges_094 = [
    {
        "id": "b1",
        "source": "VICTIM_B",
        "target": "FIAT_BRIDGE",
        "type": "Bank",
        "amount": 8500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(10),
        "evidence_type": "confirmed",
    },
    {
        "id": "b2",
        "source": "FIAT_BRIDGE",
        "target": "VASP_B",
        "type": "Exchange",
        "amount": 8500000,
        "asset": "INR",
        "decimals": 2,
        "timestamp": _ts(15),
        "evidence_type": "confirmed",
    },
    {
        "id": "b3",
        "source": "VASP_B",
        "target": "W1",
        "type": "Crypto",
        "amount": 94000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(20),
        "evidence_type": "inferred",
    },
    {
        "id": "b4",
        "source": "W1",
        "target": "W2",
        "type": "Crypto",
        "amount": 47000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(22),
        "evidence_type": "inferred",
    },
    {
        "id": "b5",
        "source": "W2",
        "target": "W3",
        "type": "Crypto",
        "amount": 23500,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(24),
        "evidence_type": "inferred",
    },
    {
        "id": "b6",
        "source": "W3",
        "target": "W4",
        "type": "Crypto",
        "amount": 11750,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(26),
        "evidence_type": "inferred",
    },
    {
        "id": "b7",
        "source": "W4",
        "target": "W5",
        "type": "Crypto",
        "amount": 5875,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(28),
        "evidence_type": "inferred",
    },
    {
        "id": "b8",
        "source": "W5",
        "target": "RETURN_CLUSTER",
        "type": "Crypto",
        "amount": 3000,
        "asset": "USDT",
        "decimals": 6,
        "timestamp": _ts(35),
        "evidence_type": "inferred",
    },
]
for n in nodes_094:
    enrich_node(n)


def save_case(case):
    """Write one case document through the single audit-aware entry point."""
    with CASE_LOCK:
        commit_case_event(case=case)


def load_cases():
    with SessionLocal() as session:
        return [json.loads(data) for data in session.scalars(select(CaseRow.data))]


def bootstrap() -> None:
    """Migrate, seed the accounts and seed the demo cases. Called from the app
    lifespan: importing this module used to migrate and seed the database, so a
    linter or a test collector changed the schema by accident."""
    init_db()
    # A crash between the temp write and the rename leaves a .part file; clear
    # old ones before serving requests.
    sweep_stale_parts()
    # seed_users() still repairs existing seeded rows in production; it creates
    # demo accounts only when APP_ENV dev/test or SEED_DEMO_USERS allows it.
    seed_users()
    # seed if empty
    with SessionLocal() as _session:
        _case_count = _session.scalar(select(func.count()).select_from(CaseRow)) or 0

    if _case_count == 0:
        nodes_101 = [
            {
                "id": "HDFC_VICTIM_ARJUN",
                "type": "BankAccount",
                "label": "HDFC Victim (Arjun)",
                "risk_score": 10,
                "risk_tier": "LOW",
                "amount": 285000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(0),
                "metadata": {"bank": "HDFC Bank"},
            },
            {
                "id": "UPI_MULE_DESK99",
                "type": "UPI",
                "label": "desk.settlement99@okicici",
                "risk_score": 80,
                "risk_tier": "HIGH",
                "amount": 150000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(10),
                "metadata": {},
            },
            {
                "id": "UPI_MULE_PAYTM81",
                "type": "UPI",
                "label": "UPI_MULE_PAYTM81@paytm",
                "risk_score": 78,
                "risk_tier": "HIGH",
                "amount": 135000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(12),
                "metadata": {},
            },
            {
                "id": "COINDCX_NODAL_ESCROW",
                "type": "VASPExchange",
                "label": "CoinDCX Nodal Escrow",
                "risk_score": 70,
                "risk_tier": "HIGH",
                "amount": 3166,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(18),
                "metadata": {},
            },
            {
                "id": "TRON_WALLET_101",
                "type": "CryptoWallet",
                "label": "TRON Wallet",
                "risk_score": 85,
                "risk_tier": "CRITICAL",
                "amount": 3166,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(21),
                "metadata": {},
            },
        ]
        edges_101 = [
            {
                "id": "h1",
                "source": "HDFC_VICTIM_ARJUN",
                "target": "UPI_MULE_DESK99",
                "type": "UPI",
                "amount": 150000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(10),
                "evidence_type": "confirmed",
            },
            {
                "id": "h2",
                "source": "HDFC_VICTIM_ARJUN",
                "target": "UPI_MULE_PAYTM81",
                "type": "UPI",
                "amount": 135000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(12),
                "evidence_type": "confirmed",
            },
            {
                "id": "h3",
                "source": "UPI_MULE_DESK99",
                "target": "COINDCX_NODAL_ESCROW",
                "type": "Exchange",
                "amount": 150000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(18),
                "evidence_type": "confirmed",
            },
            {
                "id": "h4",
                "source": "UPI_MULE_PAYTM81",
                "target": "COINDCX_NODAL_ESCROW",
                "type": "Exchange",
                "amount": 135000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(18),
                "evidence_type": "confirmed",
            },
            {
                "id": "h5",
                "source": "COINDCX_NODAL_ESCROW",
                "target": "TRON_WALLET_101",
                "type": "Crypto",
                "amount": 3166,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(21),
                "evidence_type": "inferred",
            },
        ]
        for n in nodes_101:
            enrich_node(n)
        c101 = {
            "case_id": "CYB-2026-101",
            "title": "HDFC-to-CoinDCX Rs 2.85L Urgent Citizen Packet",
            "description": "Arjun Sharma citizen complaint",
            "complainant": {"name": "Arjun Sharma", "email": "victim.demo@citizen.in"},
            "scam_type": "Pig-Butchering",
            "amount_inr": 285000,
            "status": "NEW_CITIZEN_REPORT",
            "nodes": nodes_101,
            "edges": edges_101,
            "totals": {"INR": {"amount": 285000, "decimals": 2}, "USDT": {"amount": 3166, "decimals": 6}},
            "triage_summary": "Q-Sahayak triage: HDFC bank, amount 285000, UTRs 432918475612, 432918475988. Downstream platforms: HDFC Bank, ICICI/Paytm Mule Nodal Desk, CoinDCX FIU-IND Compliance Desk.",
        }

        c1 = {
            "case_id": "CYB-2026-089",
            "title": "UPI-to-USDT Mule Syndicate",
            "description": "Rs 1.42 Cr mule network",
            "nodes": nodes_089,
            "edges": edges_089,
            "totals": {"INR": {"amount": 14200000, "decimals": 2}, "USDT": {"amount": 157000, "decimals": 6}},
        }
        c2 = {
            "case_id": "CYB-2026-094",
            "title": "Cross-Border Peel Chain",
            "description": "Pig-butchering peel chain",
            "nodes": nodes_094,
            "edges": edges_094,
            "totals": {"INR": {"amount": 8500000, "decimals": 2}, "USDT": {"amount": 94000, "decimals": 6}},
        }
        save_case(c1)
        save_case(c2)
        save_case(c101)

    for c in load_cases():
        CASES[c["case_id"]] = c

    # The jury demo case is seeded outside the first-run block so databases created
    # before it existed still expose the trail the README, deck and officer demo
    # link to (/officer/investigate/CP-CYBER-2026-001).
    if "CP-CYBER-2026-001" not in CASES:
        nodes_cp001 = [
            {
                "id": "victim_sbi_9812",
                "type": "Victim",
                "label": "Victim (SBI UPI)",
                "risk_score": 5,
                "risk_tier": "LOW",
                "amount": 470000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(0),
                "metadata": {},
            },
            {
                "id": "SBI-9920182",
                "type": "Bank",
                "label": "SBI Bank (UTR 420192830192, Rs 4,70,000)",
                "risk_score": 40,
                "risk_tier": "ELEVATED",
                "amount": 470000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(2),
                "metadata": {},
            },
            {
                "id": "0xCEX_WazirX_Hot",
                "type": "Exchange",
                "label": "WazirX Deposit",
                "risk_score": 65,
                "risk_tier": "HIGH",
                "amount": 470000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(3),
                "metadata": {},
            },
            {
                "id": "0xA7F367e92d11b890",
                "type": "CryptoWallet",
                "label": "Primary Mule Wallet",
                "risk_score": 70,
                "risk_tier": "CRITICAL",
                "amount": 5200,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(4),
                "metadata": {},
            },
            {
                "id": "0xBridge_Polygon_ETH",
                "type": "Bridge",
                "label": "Polygon to ETH Bridge",
                "risk_score": 85,
                "risk_tier": "CRITICAL",
                "amount": 2000,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(5),
                "metadata": {},
            },
            {
                "id": "0xMixer_Tornado_Pool",
                "type": "Mixer",
                "label": "Mixer (Tornado-style)",
                "risk_score": 95,
                "risk_tier": "CRITICAL",
                "amount": 3200,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(6),
                "metadata": {},
            },
        ]
        edges_cp001 = [
            {
                "id": "cp1",
                "source": "victim_sbi_9812",
                "target": "SBI-9920182",
                "type": "UPI",
                "amount": 470000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(0),
                "evidence_type": "confirmed",
            },
            {
                "id": "cp2",
                "source": "SBI-9920182",
                "target": "0xCEX_WazirX_Hot",
                "type": "Exchange",
                "amount": 470000,
                "asset": "INR",
                "decimals": 2,
                "timestamp": _ts(3),
                "evidence_type": "confirmed",
            },
            {
                "id": "cp3",
                "source": "0xCEX_WazirX_Hot",
                "target": "0xA7F367e92d11b890",
                "type": "Crypto",
                "amount": 5200,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(4),
                "evidence_type": "inferred",
            },
            {
                "id": "cp4",
                "source": "0xA7F367e92d11b890",
                "target": "0xBridge_Polygon_ETH",
                "type": "Crypto",
                "amount": 2000,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(5),
                "evidence_type": "inferred",
            },
            {
                "id": "cp5",
                "source": "0xA7F367e92d11b890",
                "target": "0xMixer_Tornado_Pool",
                "type": "Crypto",
                "amount": 3200,
                "asset": "USDT",
                "decimals": 6,
                "timestamp": _ts(6),
                "evidence_type": "inferred",
            },
        ]
        for n in nodes_cp001:
            enrich_node(n)
        save_case(
            {
                "case_id": "CP-CYBER-2026-001",
                "title": "SBI UPI to WazirX USDT Peel Chain (Jury Demo Case)",
                "description": "Rs 4.70L victim transfer, UTR 420192830192, WazirX deposit to mule wallet 0xA7F367e92d11b890 and on to a Tornado-style mixer",
                "complainant": {"name": "Demo Victim", "email": "victim.demo@citizen.in"},
                "scam_type": "Pig-Butchering / Fake Crypto Investment",
                "amount_inr": 470000,
                "status": "ACTIVE",
                "nodes": nodes_cp001,
                "edges": edges_cp001,
                "totals": {"INR": {"amount": 470000, "decimals": 2}, "USDT": {"amount": 5200, "decimals": 6}},
                "triage_summary": "Q-Sahayak triage: SBI bank, amount 470000, UTR 420192830192. Downstream: WazirX deposit, mule wallet 0xA7F367e92d11b890, Polygon to ETH bridge, Tornado-style mixer.",
            }
        )

    # The chain is rebuilt in a defined order: UTC timestamp, then id. Ordering on a
    # single string column alone left same-second entries in an arbitrary order.
    with SessionLocal() as _session:
        for a in _session.scalars(select(AuditLogRow).order_by(AuditLogRow.timestamp_utc, AuditLogRow.id)):
            AUDIT_LOGS.append(
                {
                    "id": a.id,
                    "case_id": a.case_id,
                    "user_email": a.user_email,
                    "role": a.role,
                    "client_ip": a.client_ip or "",
                    "action": a.action,
                    "details": a.details,
                    "timestamp_utc": a.timestamp_utc,
                    "payload_sha256": a.payload_sha256,
                    "prev_hash": a.prev_hash,
                }
            )
        for k in _session.scalars(select(ApiKeyRow).order_by(ApiKeyRow.created_at)):
            API_KEYS.append(
                {
                    "id": k.id,
                    "name": k.name,
                    "key_prefix": (k.key_sha256 or "")[:12],
                    "created_at": k.created_at,
                    "revoked": bool(k.revoked),
                }
            )


def utc_now() -> str:
    """One timestamp format for every stored event."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def add_audit(case_id, user_email, role, action, details, client_ip: str = ""):
    """Append one audit-only event through the chained, transactional writer."""
    return commit_case_event(
        audit={
            "case_id": case_id,
            "user_email": user_email,
            "role": role,
            "action": action,
            "details": details,
            "client_ip": client_ip,
        }
    )


def add_api_key(name, agency: str = ""):
    """Issue a machine key for one unit, shown once and stored as a digest."""
    raw = "qnetra_" + uuid.uuid4().hex
    key = {
        "id": str(uuid.uuid4()),
        "name": name,
        "key": raw,
        "created_at": utc_now(),
        "revoked": False,
    }
    with SessionLocal() as session:
        session.add(
            ApiKeyRow(
                id=key["id"],
                name=name,
                key_sha256=sha256(raw),
                created_at=key["created_at"],
                revoked=False,
                agency=agency,
            )
        )
        session.commit()
    API_KEYS.append(
        {
            "id": key["id"],
            "name": name,
            "key_prefix": raw[:12],
            "created_at": key["created_at"],
            "revoked": False,
        }
    )
    # Returned once, never stored or listed again.
    return key

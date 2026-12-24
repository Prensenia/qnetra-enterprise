"""Problem-hunter round 3: cleared wallets in the Sec 63 annexure."""


def test_sec63_case_risk_prints_known_good_cleared_not_a_score():
    from app.routers.reporting import case_risk

    address = "0xKNOWNGOODR3"
    case = {
        "case_id": "CASE-CLEARED",
        "nodes": [
            {"id": "SUSPECT_WALLET", "type": "CryptoWallet", "label": address, "risk_score": 80, "risk_tier": "CRITICAL"},
        ],
        "edges": [],
        "known_good": [
            {
                "wallet_address": address,
                "reason": "Verified exchange hot wallet",
                "author": "admin@cybernautics.in",
                "recorded_at_utc": "2026-12-24T00:00:00Z",
            }
        ],
    }
    # The risk route reports CLEARED for this wallet; the certificate must agree.
    cleared = case_risk(case, address)
    assert cleared["Composite risk score"] == "CLEARED — KNOWN-GOOD EXCLUSION"
    assert "Verified exchange hot wallet" in cleared["Basis"]
    assert "admin@cybernautics.in" in cleared["Basis"]
    # A known-good entry recorded against the node id also clears the address lookup.
    assert (
        case_risk({**case, "known_good": [{**case["known_good"][0], "wallet_address": "SUSPECT_WALLET"}]}, address)["Composite risk score"]
        == "CLEARED — KNOWN-GOOD EXCLUSION"
    )

"""A node may not carry a device, ASN, holder or cluster value no source gave.

The old enrich_node wrote a masked name, an IMEI, an ASN and a cluster id onto
every bank account, and a balance and funding address onto every wallet.
"""

from app.vasp_intel import enrich_node

FABRICATED = ["masked_name", "device_imei", "ip_asn", "cluster_id", "ifsc", "branch"]
FABRICATED_WALLET = ["network", "token", "gas_funder", "sanctions", "mixer_exposure", "balance", "tx_count"]


def test_a_bank_account_gets_no_invented_identity():
    node = enrich_node({"id": "acc-1", "type": "BankAccount", "label": "acc-1", "metadata": {}})
    for field in FABRICATED:
        assert node["metadata"]["identity"][field] is None, field
        assert field in node["metadata"]["unknown_fields"], field


def test_a_wallet_gets_no_invented_chain_facts():
    node = enrich_node({"id": "wallet-1", "type": "CryptoWallet", "label": "wallet-1", "metadata": {}})
    for field in FABRICATED_WALLET:
        assert node["metadata"]["chain"][field] is None, field
        assert field in node["metadata"]["unknown_fields"], field


def test_an_unknown_exchange_claims_no_registration():
    node = enrich_node({"id": "vasp-1", "type": "VASPExchange", "label": "Some New Exchange", "metadata": {}})
    assert node["metadata"]["re_id"] is None
    assert node["metadata"]["fiu_registered"] is None
    assert node["metadata"]["lea_email"] is None

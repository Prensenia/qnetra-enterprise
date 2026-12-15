"""Dilution is validated, conserves the tainted amount and publishes its formula."""

import pytest

from app.graph_store import DILUTION_FORMULA, dilution


def test_one_hop_splits_taint_by_the_larger_balance():
    result = dilution(
        1.0,
        [{"wallet_address": "A", "pre_balance": 200000, "received_amount": 100000}],
    )
    step = result["steps"][0]
    assert step["new_ratio"] == pytest.approx(1 / 3)
    assert step["tainted_amount"] == pytest.approx(100000)
    assert step["free_amount"] == pytest.approx(200000)
    assert result["final_ratio"] == pytest.approx(1 / 3)
    assert result["formula"] == DILUTION_FORMULA
    assert "not a court finding" in result["assumption"]


def test_a_chain_of_hops_conserves_tainted_value_and_decays_the_share():
    result = dilution(
        0.6,
        [
            {"wallet_address": "A", "pre_balance": 400, "received_amount": 600},
            {"wallet_address": "B", "pre_balance": 500, "received_amount": 400},
        ],
    )
    first, second = result["steps"]
    assert first["tainted_amount"] == pytest.approx(360)
    assert first["new_ratio"] == pytest.approx(0.36)
    assert second["tainted_amount"] == pytest.approx(400 * 0.36)
    assert second["new_ratio"] == pytest.approx(0.16)
    assert second["free_amount"] == pytest.approx(900 - 144)


def test_an_empty_account_does_not_decay_the_ratio_for_free():
    result = dilution(0.5, [{"wallet_address": "A", "pre_balance": 0, "received_amount": 100}])
    assert result["final_ratio"] == pytest.approx(0.5)
    assert result["steps"][0]["tainted_amount"] == pytest.approx(50)


def test_zero_receipt_carries_no_new_taint():
    result = dilution(0.25, [{"wallet_address": "A", "pre_balance": 100, "received_amount": 0}])
    assert result["final_ratio"] == pytest.approx(0)
    assert result["steps"][0]["tainted_amount"] == pytest.approx(0)
    assert result["steps"][0]["free_amount"] == pytest.approx(100)


def test_impossible_inputs_are_rejected_not_clamped():
    with pytest.raises(ValueError):
        dilution(1.2, [{"wallet_address": "A", "pre_balance": 0, "received_amount": 10}])
    with pytest.raises(ValueError):
        dilution(0.5, [{"wallet_address": "A", "pre_balance": -1, "received_amount": 10}])
    with pytest.raises(ValueError):
        dilution(0.5, [{"wallet_address": "A", "pre_balance": 1, "received_amount": -10}])
    with pytest.raises(ValueError):
        dilution(float("nan"), [])

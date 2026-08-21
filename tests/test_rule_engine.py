from app.rule_engine import calculate_compensation
from app.models import FaultType, AreaType


def test_locked_contract_example():
    # This is the exact example from the master handoff doc's API contract.
    result = calculate_compensation(FaultType.individual, AreaType.corporation, 5)
    assert result["standardHours"] == 3
    assert result["delayHours"] == 2
    assert result["compensationAmount"] == 100
    assert result["blocks"] == 1
    assert result["needsManualReview"] is False


def test_no_delay_means_zero_compensation():
    result = calculate_compensation(FaultType.individual, AreaType.corporation, 2)
    assert result["compensationAmount"] == 0
    assert result["blocks"] == 0


def test_compensation_caps_at_max():
    result = calculate_compensation(FaultType.distribution_transformer, AreaType.rural, 500)
    assert result["compensationAmount"] == 2000


def test_not_sure_returns_range_and_flags_review():
    result = calculate_compensation(FaultType.not_sure, AreaType.corporation, 5)
    assert result["needsManualReview"] is True
    assert result["compensationAmount"] is None
    assert result["possibleRange"]["minCompensation"] >= 0
    assert result["possibleRange"]["maxCompensation"] >= result["possibleRange"]["minCompensation"]

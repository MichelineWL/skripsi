from app.core.gemini_errors import is_billing_depleted


def test_detects_prepaid_credit_message():
    exc = Exception("402 RESOURCE_EXHAUSTED. Your prepayment credits are depleted.")
    assert is_billing_depleted(exc)


def test_ignores_ordinary_quota_errors():
    assert not is_billing_depleted(Exception("429 RESOURCE_EXHAUSTED PerMinute"))

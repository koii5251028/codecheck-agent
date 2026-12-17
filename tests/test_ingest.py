from codecheck_agent.ingest import key, normalize_number


def test_normalize_keeps_letter_suffix():
    assert normalize_number("5", "4", "4B") == "5.4.4B"
    assert normalize_number("1 1", "o", "3") == "11.0.3"


def test_key_orders_letter_clauses():
    ids = ["5.4.5", "5.4.4B", "5.4.4", "5.4.4A"]
    assert sorted(ids, key=key) == ["5.4.4", "5.4.4A", "5.4.4B", "5.4.5"]
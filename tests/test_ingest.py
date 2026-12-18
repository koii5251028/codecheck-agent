from codecheck_agent.ingest import key, normalize_number


def test_normalize_keeps_letter_suffix():
    assert normalize_number("5", "4", "4B") == "5.4.4B"
    assert normalize_number("1 1", "o", "3") == "11.0.3"


def test_key_orders_letter_clauses():
    ids = ["5.4.5", "5.4.4B", "5.4.4", "5.4.4A"]
    assert sorted(ids, key=key) == ["5.4.4", "5.4.4A", "5.4.4B", "5.4.5"]

from codecheck_agent.ingest import normalize_appendix_number


def test_normalize_appendix_number():
    assert normalize_appendix_number("A", "O", "l") == "A.0.1"
    assert normalize_appendix_number("c", "O", "2") == "C.0.2"


def test_key_puts_appendix_after_body():
    ids = ["A.0.2", "用词说明", "12.5.5", "A.0.1", "B.0.1"]
    assert sorted(ids, key=key) == ["12.5.5", "A.0.1", "A.0.2", "B.0.1", "用词说明"]
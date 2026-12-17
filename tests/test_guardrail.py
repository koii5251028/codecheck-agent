"""引用护栏的单元测试：构造各种回答，检查 check_citations 的判断对不对。"""
from codecheck_agent.agent import check_citations

# 假装这次检索只查到了 5.5.18
STEPS = [{"tool": "search_clauses", "args": "{}", "result": '[{"clause_id": "5.5.18", "page": 80, "text": "..."}]'}]


def test_pass_when_cited_clause_was_retrieved():
    assert check_citations("疏散楼梯净宽不应小于1.10m【5.5.18】", STEPS) is None


def test_fail_when_cited_clause_was_not_retrieved():
    assert "5.5.99" in check_citations("……【5.5.99】", STEPS)


def test_fail_when_no_citation():
    assert check_citations("楼梯要 1.1 米宽。", STEPS) is not None


def test_pass_when_refusing():
    assert check_citations("规范中未找到依据。", []) is None

def test_fail_when_fake_clause_hidden_in_long_citation():
    # 编号后面带了说明文字，也必须被检查到
    assert "9.9.9" in check_citations("……【9.9.9 第2款】", STEPS)


def test_extract_multiple_ids_in_one_bracket():
    # 一个括号里有多个编号：5.5.18 查到过，5.5.21 没查到，应该被抓出来
    assert "5.5.21" in check_citations("……【5.5.18、表5.5.21-1】", STEPS)

def test_letter_suffix_clause_is_not_truncated():
    # 引用 5.4.4B 时，要被识别成 5.4.4B，而不是被截成 5.4.4
    assert "5.4.4B" in check_citations("……【5.4.4B】", STEPS)

def test_refusal_phrase_does_not_bypass_check():
    # 回答里写了「未找到依据」，但又引用了一条没检索到的条文，必须被抓出来
    assert "9.9.9" in check_citations("规范中未找到依据。但【9.9.9】规定……", STEPS)
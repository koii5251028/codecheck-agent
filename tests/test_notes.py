"""条文说明解析规则的测试。每个用例都来自真实 PDF 里遇到过的情况。"""
from codecheck_agent.ingest import Clause, group_ids, previous_ended


def note(cid: str, *lines: str) -> Clause:
    """造一条测试用的说明，章号和页码随便填。"""
    return Clause(cid, 0, 0, list(lines))


# ---------- group_ids：一段说明对应多条 ----------

def test_group_ids_single():
    assert group_ids(note("4.3.2", "本条为强制性条文。")) == ["4.3.2"]


def test_group_ids_comma():
    # 真实例子：「8.1.4、8.1.5 ……」
    assert group_ids(note("8.1.4", "、8.1.5 本条规定……")) == ["8.1.4", "8.1.5"]


def test_group_ids_range():
    # 范围写法要把中间的编号补全
    assert group_ids(note("5.5.13", "～5.5.15 本条规定……")) == ["5.5.13", "5.5.14", "5.5.15"]


# ---------- previous_ended：上一条说明是否已经结束 ----------

def test_ended_by_sentence():
    # 上一行以「。」结尾：例如 3.2.3 前面是 3.2.2 说明的最后一句
    assert previous_ended(note("3.2.2", "……应符合本规范的规定。"), "3.2.3")


def test_ended_by_section_heading():
    # 新一节的第一条：上一两行是节标题，例如 12.2.1 前面的「12.2 消防给水和灭火设施」
    assert previous_ended(note("12.1.4", "……确保安全", "12.2", "消防给水和灭火设施"), "12.2.1")


def test_reference_not_ended():
    # 引用被换行切到行首：上一行是半句话「……应按本规范第」
    assert not previous_ended(note("3.4.1", "与液化石油气储罐的防火间距应按本规范第"), "4.3.3")
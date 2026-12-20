"""表格解析的测试。每个用例都来自真实转写结果中遇到过的情况。"""
from codecheck_agent.tables import has_no_table, merge_tables, parse_page

TABLE_A = """表 5.3.1 防火分区
| 名称 | 面积 |
| --- | --- |
| 高层 | 1500 |"""

TABLE_A_CONT = """续表 5.3.1
| 名称 | 面积 |
| --- | --- |
| 单多层 | 2500 |"""


def test_no_table_with_period():
    # 真实例子：p92 回答的是「无表格。」
    assert has_no_table("无表格。")
    assert parse_page("无表格。") == []


def test_title_with_markdown_heading():
    # 真实例子：p50 开头是「### 表 3.5.4 ……」
    blocks = parse_page("### 表 3.5.4 粮食筒仓的防火间距\n| a |\n| --- |")
    assert blocks[0][1] == "3.5.4"
    assert blocks[0][2] == "粮食筒仓的防火间距"


def test_merge_continuation_drops_header():
    # 续表的表头要去掉，数据行接到原表后面
    t = merge_tables([(83, TABLE_A), (84, TABLE_A_CONT)])[0]
    assert t.pages == [83, 84]
    assert t.lines == ["| 名称 | 面积 |", "| --- | --- |", "| 高层 | 1500 |", "| 单多层 | 2500 |"]


def test_same_page_duplicate_ignored():
    # 真实例子：p102 把表 5.5.20-2 输出了两遍，第二遍要跳过
    t = merge_tables([(102, TABLE_A + "\n\n" + TABLE_A)])[0]
    assert t.pages == [102]
    assert t.lines.count("| 高层 | 1500 |") == 1
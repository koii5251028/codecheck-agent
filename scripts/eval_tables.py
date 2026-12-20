"""用人工核对过的金标准，测视觉模型转写表格的准确率（只比较纯数字的格子）。"""
import difflib
import json
import re

from codecheck_agent.ingest import BODY_END, BODY_START
from codecheck_agent.tables import merge_tables, transcribe_page

PDF = "data/raw/gb50016.pdf"
NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")   # 纯数字，例如 1500、0.65；「5层」「—」不算

with open("eval/table_gold.json", encoding="utf-8") as f:
    gold = json.load(f)
pages = [(p, transcribe_page(PDF, p)) for p in range(BODY_START, BODY_END + 1)]  # 全部走缓存
tables = {t.table_id: t for t in merge_tables(pages)}


def numbers(table) -> list[float]:
    """按从左到右、从上到下的顺序，取出表格里所有纯数字的格子。"""
    nums = []
    for line in table.lines:
        if not line.lstrip().startswith("|") or set(line.strip()) <= set("|-: "):
            continue  # 不是表格行，或者是「| --- |」分隔行
        for cell in line.strip().strip("|").split("|"):
            if NUM_RE.match(cell.strip()):
                nums.append(float(cell.strip()))
    return nums


total = correct = 0
for tid, expected in gold.items():
    got = numbers(tables[tid]) if tid in tables else []
    matcher = difflib.SequenceMatcher(a=expected, b=got, autojunk=False)
    hit = sum(block.size for block in matcher.get_matching_blocks())
    total += len(expected)
    correct += hit
    print(f"表 {tid}：{hit}/{len(expected)} 个数字正确")
    if hit < len(expected) or len(got) != len(expected):
        print(f"  金标准：{expected}")
        print(f"  转写：  {got}")

print(f"\n数字格子准确率：{correct}/{total} = {correct / total:.1%}")
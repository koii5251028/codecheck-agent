"""批量转写正文中的所有表格，合并跨页表格，打印检查报告。"""
import re
from codecheck_agent.db import get_conn
from concurrent.futures import ThreadPoolExecutor
from codecheck_agent.ingest import BODY_END, BODY_START
from codecheck_agent.tables import TITLE_RE, has_no_table, merge_tables, transcribe_page

PDF = "data/raw/gb50016.pdf"
pages = list(range(BODY_START, BODY_END + 1))


def work(pno: int) -> tuple[int, str]:
    return pno, transcribe_page(PDF, pno)


print(f"转写 {len(pages)} 页（已缓存的页面直接读取）……")
with ThreadPoolExecutor(6) as pool:
    results = list(pool.map(work, pages))   # map 会保持页码顺序

with_tables = [(p, t) for p, t in results if not has_no_table(t)]
print(f"有表格的页：{len(with_tables)} 页")

# 可疑页：开头既不是表号行，也不是「无表格」，可能夹带了正文或解释
odd = [(p, t.strip().splitlines()[0]) for p, t in with_tables
       if t.strip() and not TITLE_RE.match(t.strip().splitlines()[0])]
print(f"开头不是表号的页：{len(odd)} 页")
for p, first in odd:
    print(f"  p{p}: {first[:50]}")

tables = merge_tables(results)
print(f"\n合并后共 {len(tables)} 张表：")
for t in tables:
    unclear = t.markdown.count("[?]")
    flag = f"  ⚠️ {unclear} 处看不清" if unclear else ""
    print(f"  {t.table_id:<10} 第 {t.pages} 页  {len(t.lines):>3} 行  {t.title[:24]}{flag}")


# 完整性检查：正文里引用过的表号，应该都被转写出来了
REF_RE = re.compile(r"表\s*(\d+\s*\.\s*\d+\s*\.\s*\d+(?:\s*-\s*\d+)?)")
with get_conn() as conn:
    texts = [row[0] for row in conn.execute("SELECT text FROM clauses")]
referenced = {re.sub(r"\s+", "", m) for t in texts for m in REF_RE.findall(t)}
found = {t.table_id for t in tables}
print(f"\n正文引用了、但没转写出来的表：{sorted(referenced - found)}")
print(f"转写出来了、但正文没引用的表：{sorted(found - referenced)}")
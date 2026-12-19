import sys

import fitz

# 用法：uv run python scripts/inspect_notes.py 起始页 结束页
# 页码是 PDF 的页码（从 1 开始），不是书上印的页码
doc = fitz.open("data/raw/gb50016.pdf")
print("PDF 总页数:", doc.page_count)

start = int(sys.argv[1]) if len(sys.argv) > 1 else 189
end = int(sys.argv[2]) if len(sys.argv) > 2 else start + 2

for p in range(start, end + 1):
    print(f"\n========== PDF 第 {p} 页 ==========")
    print(doc[p - 1].get_text())   # 列表下标从 0 开始，所以第 p 页是 doc[p - 1]
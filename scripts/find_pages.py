"""找出几个关键词分别出现在哪些页，用来定位正文、条文说明和附录的起止位置。"""
import pymupdf

doc = pymupdf.open("data/raw/gb50016.pdf")
for kw in ["目次", "总则", "条文说明", "附录"]:
    hits = [i + 1 for i in range(doc.page_count) if kw in doc[i].get_text()]
    print(f"{kw}: {hits[:30]}")  # 每个词最多显示前 30 个页码
    
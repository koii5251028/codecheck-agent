"""用视觉模型把扫描版 PDF 里的表格转写成 Markdown。

流程：逐页渲染成图片 → 视觉模型转写（结果缓存到 data/tables/，重跑不重复花钱）
     → 按表号合并跨页表格（「续表 5.3.1」接到「表 5.3.1」后面，去掉重复的表头）。
"""
import base64
import re
from dataclasses import dataclass
from pathlib import Path
import pymupdf
from codecheck_agent.llm import LLM_MODEL, get_client
from concurrent.futures import ThreadPoolExecutor

CACHE_DIR = Path("data/tables")
NO_TABLE = "无表格"


def has_no_table(text: str) -> bool:
    """模型有时回答「无表格。」，带句号，所以只看开头。"""
    return text.strip().startswith(NO_TABLE)


PROMPT = f"""这是《建筑设计防火规范》的一页扫描件。请找出页面中的所有表格，逐个转写成 Markdown 表格：
- 每个表格的第一行单独写表号和表名，格式为「表 5.3.1 表名」；如果页面上写的是「续表 5.3.1」，就写「续表 5.3.1」
- 然后是 Markdown 表格。合并单元格：把内容重复填进被合并的每一个格子
- 表注（「注：」开头的内容）原样转写在表格下方
- 只转写看到的内容，不要补充或修改；看不清的格子写「[?]」
- 只输出表格本身，不要输出正文段落，也不要加任何解释
页面中没有表格时，只回答「{NO_TABLE}」。"""

# 表号行，例如「表 5.3.1 不同耐火等级……」「续表 5.3.1」「表 5.5.21-1 ……」
TITLE_RE = re.compile(
    r"^[\s#*>]*(续)?表\s*([0-9A-Z]+\s*\.\s*\d+\s*\.\s*\d+(?:\s*-\s*\d+)?)\s*(.*?)[\s*]*$"
)
SEPARATOR_RE = re.compile(r"^\s*\|\s*:?-{3,}")  # Markdown 表格的分隔行「| --- | --- |」


@dataclass
class Table:
    table_id: str      # 例如 5.3.1、5.5.21-1
    title: str
    pages: list[int]   # PDF 页码
    lines: list[str]   # Markdown 表格行 + 表注

    @property
    def clause_id(self) -> str:
        """表所属的条文：5.5.21-1 -> 5.5.21"""
        return self.table_id.split("-")[0]

    @property
    def markdown(self) -> str:
        return f"表 {self.table_id} {self.title}".rstrip() + "\n\n" + "\n".join(self.lines)


def transcribe_page(pdf_path: str, pno: int) -> str:
    """转写一页中的表格。结果缓存在 data/tables/page_{pno}.md，已有缓存就直接读取。"""
    cache = CACHE_DIR / f"page_{pno}.md"
    if cache.exists():
        return cache.read_text(encoding="utf-8")

    page = pymupdf.open(pdf_path)[pno - 1]
    b64 = base64.b64encode(page.get_pixmap(dpi=200).tobytes("png")).decode()
    resp = get_client().chat.completions.create(
        model=LLM_MODEL,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}", "detail": "high"}},
            ],
        }],
        extra_body={"thinking": {"type": "disabled"}},
    )
    text = resp.choices[0].message.content or ""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def parse_page(text: str) -> list[tuple[bool, str, str, list[str]]]:
    """把一页的转写结果拆成若干张表：(是否续表, 表号, 表名, 内容行)。"""
    if has_no_table(text):
        return []
    blocks = []
    for line in text.splitlines():
        m = TITLE_RE.match(line)
        if m:
            tid = re.sub(r"\s+", "", m.group(2))
            blocks.append((bool(m.group(1)), tid, m.group(3).strip(), []))
        elif blocks and line.strip():
            blocks[-1][3].append(line.rstrip())
    return blocks


def drop_header(lines: list[str]) -> list[str]:
    """去掉续表开头重复的表头（表头行 + 分隔行）。"""
    for i in range(len(lines) - 1):
        if SEPARATOR_RE.match(lines[i + 1]):
            return lines[:i] + lines[i + 2:]
    return lines


def merge_tables(pages: list[tuple[int, str]]) -> list[Table]:
    """按页码顺序合并：同一个表号在后面的页再次出现（续表）时，去掉表头后接到原表后面。"""
    tables: dict[str, Table] = {}
    for pno, text in pages:
        seen_here: set[str] = set()
        for _is_cont, tid, title, lines in parse_page(text):
            if tid in seen_here:   # 同一页里同一张表出现第二次：模型重复输出了，只保留第一次
                continue
            seen_here.add(tid)
            if tid in tables:
                t = tables[tid]
                t.pages.append(pno)
                t.lines.extend(drop_header(lines))
                if not t.title and title:   # 万一第一页没认出表名，用续表这一页的补上
                    t.title = title
            else:
                tables[tid] = Table(tid, title, [pno], lines)
    return list(tables.values())


def transcribe_all(pdf_path: str, pages: list[int], workers: int = 6) -> list[Table]:
    """并发转写多页，再合并跨页表格。已缓存的页直接读取。"""
    with ThreadPoolExecutor(workers) as pool:
        texts = list(pool.map(lambda p: transcribe_page(pdf_path, p), pages))
    return merge_tables(list(zip(pages, texts)))


TABLE_UPSERT_SQL = """
INSERT INTO clause_tables (table_id, clause_id, title, pages, markdown)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (table_id) DO UPDATE
SET clause_id = EXCLUDED.clause_id,
    title = EXCLUDED.title,
    pages = EXCLUDED.pages,
    markdown = EXCLUDED.markdown
"""


def save_tables(conn, tables: list[Table]) -> int:
    """把表格写进数据库，表号已存在就更新。返回写入的张数。"""
    with conn.cursor() as cur:
        cur.executemany(TABLE_UPSERT_SQL, [
            (t.table_id, t.clause_id, t.title, t.pages, t.markdown) for t in tables
        ])
    conn.commit()
    return len(tables)
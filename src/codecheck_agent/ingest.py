"""把规范 PDF 解析成一条条条文。

流程：逐页取文字 → 去掉页脚 → 找到条文编号所在的行 → 两个编号之间的行属于这一条
     → 新的章或节开始时，把混进上一条末尾的标题剪掉。
"""
import re
from dataclasses import dataclass, field

import pymupdf

BODY_START, BODY_END = 21, 182  # 正文所在的 PDF 页码范围（包含首尾两页）
PAGE_OFFSET = 20                # 印刷页码 = PDF 页码 - 20

FOOTER_RE = re.compile(r"^\s*•\s*\d+\s*•\s*$")
CLAUSE_RE = re.compile(r"^\s*(\d ?\d?)\s*\.\s*([0-9Oo]{1,2})\s*\.\s*(\d{1,2})(?=\s|$)(.*)$")
APPENDIX_RE = re.compile(r"^\s*附\s*录\s*[A-Z]")  # 附录标题，例如 "附录A"、"附 录 A"

@dataclass
class Clause:
    clause_id: str
    chapter: int
    page: int
    lines: list[str] = field(default_factory=list)  # 这一条的原始行，最后再拼起来

    @property
    def text(self) -> str:
        """用 c.text 取值时，自动把所有行拼成一整段。"""
        return "".join(self.lines)


def normalize_number(ch: str, sec: str, cl: str) -> str:
    ch = ch.replace(" ", "")
    sec = sec.replace("O", "0").replace("o", "0")
    return f"{int(ch)}.{int(sec)}.{int(cl)}"


def key(clause_id: str) -> tuple[int, ...]:
    return tuple(int(x) for x in clause_id.split("."))


def squash(line: str) -> str:
    """去掉空格、把 O/o 换成 0，方便判断一行是不是标题编号，例如 '2. 1' -> '2.1'。"""
    return line.replace(" ", "").replace("O", "0").replace("o", "0")


def strip_trailing_headings(prev: Clause, new_id: str) -> None:
    """新的一章或一节开始时，把混进上一条末尾的标题行剪掉。"""
    prev_ch, prev_sec, _ = key(prev.clause_id)
    ch, sec, _ = key(new_id)
    chapter_changed = ch != prev_ch

    start = max(0, len(prev.lines) - 6)  # 标题只会出现在最后几行
    for i in range(start, len(prev.lines)):
        s = squash(prev.lines[i])
        is_chapter = chapter_changed and re.match(rf"^{ch}(?![\d.])", s)  # 例如 "2" 或 "2术语、符号"
        is_section = re.match(rf"^{ch}\.{sec}(?![\d.])", s)               # 例如 "2.1" 或 "2.1术语"
        if is_chapter or is_section:
            del prev.lines[i:]  # 从这一行开始，后面的全部剪掉
            return


def parse_clauses(pdf_path: str) -> list[Clause]:
    doc = pymupdf.open(pdf_path)
    clauses: list[Clause] = []
    current: Clause | None = None

    for pno in range(BODY_START, BODY_END + 1):
        for line in doc[pno - 1].get_text().splitlines():
            if FOOTER_RE.match(line):
                continue

            # 第 12 章之后遇到附录标题，正文就结束了                                      ← 新加的
            if current is not None and current.chapter == 12 and APPENDIX_RE.match(line):  # ← 新加的
                return clauses                                                             # ← 新加的


            m = CLAUSE_RE.match(line)
            if m and not m.group(4).lstrip().startswith("条"):
                cid = normalize_number(m.group(1), m.group(2), m.group(3))
                if current is None or key(cid) > key(current.clause_id):
                    if current is not None and key(cid)[:2] != key(current.clause_id)[:2]:
                        strip_trailing_headings(current, cid)  # 章或节变了，先修剪上一条
                    rest = m.group(4).strip()
                    current = Clause(cid, key(cid)[0], pno - PAGE_OFFSET, [rest] if rest else [])
                    clauses.append(current)
                    continue

            if current is not None and line.strip():  # 跳过空行
                current.lines.append(line.strip())

    return clauses

UPSERT_SQL = """
INSERT INTO clauses (clause_id, chapter, page, text)
VALUES (%s, %s, %s, %s)
ON CONFLICT (clause_id) DO UPDATE
SET chapter = EXCLUDED.chapter, page = EXCLUDED.page, text = EXCLUDED.text
"""


def save_clauses(conn, clauses: list[Clause]) -> None:
    """把条文写进数据库。编号已经存在的就更新，不存在的就插入。"""
    with conn.cursor() as cur:
        cur.executemany(UPSERT_SQL, [(c.clause_id, c.chapter, c.page, c.text) for c in clauses])
    conn.commit()  # 提交：真正写进数据库
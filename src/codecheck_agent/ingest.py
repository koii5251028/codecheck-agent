"""把规范 PDF 解析成一条条条文。

流程：逐页取文字 → 去掉页脚 → 找到条文编号所在的行 → 两个编号之间的行属于这一条
     → 新的章或节开始时，把混进上一条末尾的标题剪掉 → 遇到附录就停止。
"""
import re
from dataclasses import dataclass, field
import pymupdf
from codecheck_agent.ocr_fix import clean_text

BODY_START, BODY_END = 21, 182  # 正文所在的 PDF 页码范围（包含首尾两页）
PAGE_OFFSET = 20                # 印刷页码 = PDF 页码 - 20

FOOTER_RE = re.compile(r"^\s*•\s*\d+\s*•\s*$")
# 条号后面允许跟一个大写字母，例如 2018 年修订新增的 5.4.4A、5.4.4B
CLAUSE_RE = re.compile(r"^\s*(\d ?\d?)\s*\.\s*([0-9Oo]{1,2})\s*\.\s*(\d{1,2}[A-Z]?)(?=\s|$)(.*)$")
APPENDIX_RE = re.compile(r"^\s*附\s*录\s*[A-Z]")  # 附录标题，例如 "附录A"
NUM_LETTER_RE = re.compile(r"(\d+)([A-Z]?)")    # 把 "4B" 拆成 "4" 和 "B"


@dataclass
class Clause:
    clause_id: str
    chapter: int
    page: int
    lines: list[str] = field(default_factory=list)  # 这一条的原始行，最后再拼起来

    @property
    def text(self) -> str:
        """把所有行拼成一整段，并清洗 OCR 错字。"""
        return clean_text("".join(self.lines))


def normalize_number(ch: str, sec: str, cl: str) -> str:
    """把 OCR 识别出的编号还原成标准写法，例如 ('5', 'O', '4B') -> '5.0.4B'。"""
    ch = ch.replace(" ", "")
    sec = sec.replace("O", "0").replace("o", "0")
    num, letter = NUM_LETTER_RE.match(cl).groups()
    return f"{int(ch)}.{int(sec)}.{int(num)}{letter}"


KEY_RE = re.compile(r"^([A-Z]|\d+)\.(\d+)\.(\d+)([A-Z]?)$")


def key(clause_id: str) -> tuple[int, int, int, int]:
    """把编号变成可以比较大小的元组。
    正文：5.4.4B -> (5, 4, 4, 2)；附录：A.0.1 -> (100, 0, 1, 0)，排在正文后面；
    没有编号的条目（如「用词说明」）-> (999, 0, 0, 0)，排在最后。"""
    m = KEY_RE.match(clause_id)
    if not m:
        return (999, 0, 0, 0)
    ch, sec, num, letter = m.groups()
    ch_n = 100 + ord(ch) - ord("A") if ch.isalpha() else int(ch)
    return (ch_n, int(sec), int(num), ord(letter) - ord("A") + 1 if letter else 0)

def squash(line: str) -> str:
    """去掉空格、把 O/o 换成 0，方便判断一行是不是标题编号。"""
    return line.replace(" ", "").replace("O", "0").replace("o", "0")


def strip_trailing_headings(prev: Clause, new_id: str) -> None:
    """新的一章或一节开始时，把混进上一条末尾的标题行剪掉。"""
    prev_ch, prev_sec = key(prev.clause_id)[:2]
    ch, sec = key(new_id)[:2]
    chapter_changed = ch != prev_ch

    start = max(0, len(prev.lines) - 6)
    for i in range(start, len(prev.lines)):
        s = squash(prev.lines[i])
        is_chapter = chapter_changed and re.match(rf"^{ch}(?![\d.])", s)
        is_section = re.match(rf"^{ch}\.{sec}(?![\d.])", s)
        if is_chapter or is_section:
            del prev.lines[i:]
            return


def parse_clauses(pdf_path: str) -> list[Clause]:
    doc = pymupdf.open(pdf_path)
    clauses: list[Clause] = []
    current: Clause | None = None

    for pno in range(BODY_START, BODY_END + 1):
        for line in doc[pno - 1].get_text().splitlines():
            if FOOTER_RE.match(line):
                continue

            if current is not None and current.chapter == 12 and APPENDIX_RE.match(line):
                return clauses

            m = CLAUSE_RE.match(line)
            if m and not m.group(4).lstrip().startswith("条"):
                cid = normalize_number(m.group(1), m.group(2), m.group(3))
                if current is None or key(cid) > key(current.clause_id):
                    if current is not None and key(cid)[:2] != key(current.clause_id)[:2]:
                        strip_trailing_headings(current, cid)
                    rest = m.group(4).strip()
                    current = Clause(cid, key(cid)[0], pno - PAGE_OFFSET, [rest] if rest else [])
                    clauses.append(current)
                    continue

            if current is not None and line.strip():
                current.lines.append(line.strip())

    return clauses

APPENDIX_PAGES = (167, 170)  # 附录 A、B、C 所在的 PDF 页码（包含首尾）
USAGE_NOTE_PAGE = 171        # 「本规范用词说明」所在的 PDF 页码
APPENDIX_HEAD_RE = re.compile(r"^\s*附\s*录\s*[A-C]")
# 附录编号：字母可能被识别成小写（c）、0 被识别成 O、1 被识别成小写字母 l，例如 "A.O.l"、"c. O. 2"
APPENDIX_CLAUSE_RE = re.compile(r"^\s*([A-Ca-c])\s*\.\s*([0-9Oo])\s*\.\s*([0-9lI]{1,2})(?=\s|$)(.*)$")


def normalize_appendix_number(letter: str, sec: str, num: str) -> str:
    """('c', 'O', 'l') -> 'C.0.1'"""
    sec = sec.replace("O", "0").replace("o", "0")
    num = num.replace("l", "1").replace("I", "1")
    return f"{letter.upper()}.{int(sec)}.{int(num)}"


def parse_appendix(pdf_path: str) -> list[Clause]:
    """解析附录 A～C，以及「本规范用词说明」。附录的章号统一记为 0。"""
    doc = pymupdf.open(pdf_path)
    clauses: list[Clause] = []
    current: Clause | None = None
    in_heading = False  # 读到「附录X」之后、下一个编号出现之前，都是附录的标题，跳过

    for pno in range(APPENDIX_PAGES[0], APPENDIX_PAGES[1] + 1):
        for line in doc[pno - 1].get_text().splitlines():
            if FOOTER_RE.match(line) or not line.strip():
                continue
            if APPENDIX_HEAD_RE.match(line):
                in_heading = True
                continue
            m = APPENDIX_CLAUSE_RE.match(line)
            if m:
                cid = normalize_appendix_number(m.group(1), m.group(2), m.group(3))
                rest = m.group(4).strip()
                current = Clause(cid, 0, pno - PAGE_OFFSET, [rest] if rest else [])
                clauses.append(current)
                in_heading = False
                continue
            if current is not None and not in_heading:
                current.lines.append(line.strip())

    # 「本规范用词说明」整页作为一条
    page = doc[USAGE_NOTE_PAGE - 1].get_text().splitlines()
    lines = [l.strip() for l in page if l.strip() and not FOOTER_RE.match(l) and "本规范用词说明" not in l]
    clauses.append(Clause("用词说明", 0, USAGE_NOTE_PAGE - PAGE_OFFSET, lines))
    return clauses


NOTES_START, NOTES_END = 189, 469               # 条文说明所在的 PDF 页码范围
NOTES_STOP_RE = re.compile(r"^\s*附\s*[录表]")   # 第 12 章之后的附录、附表：说明到此结束
# 合用一段说明的编号，例如「8.1.4、8.1.5」里的「、8.1.5」，「5.5.13～5.5.15」里的「～5.5.15」
GROUP_RE = re.compile(r"^\s*([、，,~～])\s*(\d+)\s*\.\s*([0-9Oo]{1,2})\s*\.\s*(\d{1,2}[A-Z]?)")


def previous_ended(current: Clause | None, cid: str) -> bool:
    """上一条说明是否已经结束：最后一行以「。」结尾，或者最后两行里有新条文所在节的标题。"""
    if current is None:
        return True
    if current.lines and current.lines[-1].endswith("。"):
        return True
    ch, sec = key(cid)[:2]
    return any(re.match(rf"^{ch}\.{sec}(?![\d.])", squash(l)) for l in current.lines[-2:])


def group_ids(note: Clause) -> list[str]:
    """一段说明对应多条时，返回全部编号。
    「8.1.4、8.1.5 ……」-> ['8.1.4', '8.1.5']；「5.5.13～5.5.15 ……」-> 13、14、15 三条。"""
    ids = [note.clause_id]
    text = note.text
    while m := GROUP_RE.match(text):
        sep = m.group(1)
        cid = normalize_number(m.group(2), m.group(3), m.group(4))
        if sep in "~～":                       # 范围：把中间的编号补全
            ch, sec, start, _ = key(ids[-1])
            end = key(cid)[2]
            ids.extend(f"{ch}.{sec}.{n}" for n in range(start + 1, end + 1))
        else:                                  # 顿号、逗号：直接加上
            ids.append(cid)
        text = text[m.end():]
    return ids

def parse_notes(pdf_path: str, skipped: list | None = None) -> list[Clause]:
    """解析条文说明，切成一条条，编号和正文一一对应。

    新条文开头的判断（编号要比上一条大，并且不是「x.x.x 条」这种引用）：
    - 编号单独占一行；或者
    - 编号后面跟着文字，但上一行以「。」结尾（上一条说明已经说完了）。
    这样能排除说明里被换行切到行首的引用，例如「按本规范第\\n4. 3. 3 的规定执行」。
    skipped：传入一个列表时，把没被当成新条文的可疑行记下来，方便人工检查。
    """
    doc = pymupdf.open(pdf_path)
    notes: list[Clause] = []
    current: Clause | None = None

    for pno in range(NOTES_START, NOTES_END + 1):
        for line in doc[pno - 1].get_text().splitlines():
            if FOOTER_RE.match(line):
                continue
            if current is not None and current.chapter == 12 and NOTES_STOP_RE.match(line):
                return notes

            m = CLAUSE_RE.match(line)
            if m:
                cid = normalize_number(m.group(1), m.group(2), m.group(3))
                rest = m.group(4).strip()
                bigger = current is None or key(cid) > key(current.clause_id)
                ended = previous_ended(current, cid)
                if bigger and not rest.startswith("条") and (not rest or ended):
                    if current is not None and key(cid)[:2] != key(current.clause_id)[:2]:
                        strip_trailing_headings(current, cid)
                    current = Clause(cid, key(cid)[0], pno - PAGE_OFFSET, [rest] if rest else [])
                    notes.append(current)
                    continue
                if bigger and rest and skipped is not None and not rest.startswith("条"):
                    skipped.append((pno, line.strip()))

            if current is not None and line.strip():
                current.lines.append(line.strip())

    return notes


def is_mandatory(note_text: str) -> bool:
    """条文说明开头写着「本条为强制性条文」的，就是强制性条文。"""
    return "强制性条文" in note_text[:30]


# 正文变了，旧向量就作废（设为 NULL），这样向量脚本会重新为它生成
UPSERT_SQL = """
INSERT INTO clauses (clause_id, chapter, page, text)
VALUES (%s, %s, %s, %s)
ON CONFLICT (clause_id) DO UPDATE
SET chapter = EXCLUDED.chapter,
    page = EXCLUDED.page,
    text = EXCLUDED.text,
    embedding = CASE WHEN clauses.text IS DISTINCT FROM EXCLUDED.text
                     THEN NULL ELSE clauses.embedding END
"""


def save_clauses(conn, clauses: list[Clause]) -> None:
    """把条文写进数据库。编号已经存在的就更新，不存在的就插入。"""
    with conn.cursor() as cur:
        cur.executemany(UPSERT_SQL, [(c.clause_id, c.chapter, c.page, c.text) for c in clauses])
    conn.commit()


NOTE_UPSERT_SQL = """
INSERT INTO clause_notes (clause_id, page, text, is_mandatory)
VALUES (%s, %s, %s, %s)
ON CONFLICT (clause_id) DO UPDATE
SET page = EXCLUDED.page,
    text = EXCLUDED.text,
    is_mandatory = EXCLUDED.is_mandatory
"""


def note_body(note: Clause) -> str:
    """去掉开头合用编号的部分，例如「、8.1.5 本条规定……」-> 「本条规定……」。"""
    text = note.text
    while m := GROUP_RE.match(text):
        text = text[m.end():]
    return text.strip()


def save_notes(conn, notes: list[Clause]) -> int:
    """把条文说明写进数据库。合用一段说明的几条，每条各存一份。返回写入的条数。"""
    rows = []
    for n in notes:
        ids = group_ids(n)
        body = note_body(n)
        if len(ids) > 1:
            body = f"（本段说明适用于第 {'、'.join(ids)} 条）{body}"
        for cid in ids:
            rows.append((cid, n.page, body, is_mandatory(body)))
    with conn.cursor() as cur:
        cur.executemany(NOTE_UPSERT_SQL, rows)
    conn.commit()
    return len(rows)
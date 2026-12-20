"""清洗 OCR 识别错误。

每条规则是 (说明, 正则, 替换成什么)，按顺序依次执行。顺序有讲究：
比如 "O. 90" 要先把字母 O 换成数字 0，变成 "0. 90"，再去掉小数点后多出的空格，变成 "0.90"。
"""
import re

RULES: list[tuple[str, re.Pattern, str]] = [
    # Z 后面（允许隔着空格）是「类」「级」或顿号，才认为它是「乙」，例如 "Z级"、"Z 类"、"甲、Z、丙"
    ("「乙」被识别成 Z", re.compile(r"Z\s*(?=[类级、])"), "乙"),
    ("数字 2 被识别成 Z，如 Z50℃", re.compile(r"Z(?=\d)"), "2"),
    ("数字 0 被识别成字母 O", re.compile(r"(?<![A-Za-z])[Oo](?=\s*\.\s*\d)"), "0"),
    ("摄氏度被识别成 0C", re.compile(r"(?<=\d)\s*0C(?![A-Za-z])"), "℃"),
    ("小数中的 0 被识别成 o，如 1. oh", re.compile(r"(?<=\d\.)\s*[oO](?=h)"), "0"),
    ("小数点后多出空格", re.compile(r"(?<=\d)\.\s+(?=\d)"), "."),
    ("平方米写成 m2", re.compile(r"(?<=\d)\s*m2(?!\d)"), "m²"),
    ("立方米写成 m3", re.compile(r"(?<=\d)\s*m3(?!\d)"), "m³"),
    ("平方米被识别成「旷」或「ni」", re.compile(r"(?<=\d)\s*(?:旷|ni)"), "m²"),
    ("右书名号被识别成 ))", re.compile(r"\)\)"), "》"),
    ("左书名号被识别成 <<", re.compile(r"<<"), "《"),
    ("「净宽」被识别成「争宽」", re.compile(r"[;；]?争(?=宽)"), "净"),
]

# 固定的错字对照表：错字 → 正确
WORD_FIXES = {
    "规市": "规范",
    "楼梯闰": "楼梯间",
    "扶于": "扶手",
    "{r页斜": "倾斜",
    "设叶": "设计",
    "不计人": "不计入",
    "计人建筑": "计入建筑",
    "晾望塔": "瞭望塔",
    "洛室": "浴室",
    "楼梯阁": "楼梯间",
    "坚向": "竖向",
    "混凝士": "混凝土",
    "Zm/s": "2m/s",
    "→": "一",
    "1. OOh": "1.00h",
    "送凤": "送风",
    "排凤": "排风",
    "被体储罐": "液体储罐",
    "秸秤": "秸秆",
}
# re.escape 会把特殊符号（比如 { ）转义，让它们按普通文字来匹配
RULES += [(f"错字：{wrong}→{right}", re.compile(re.escape(wrong)), right)
          for wrong, right in WORD_FIXES.items()]


def clean_text(text: str) -> str:
    for _, pattern, repl in RULES:
        text = pattern.sub(repl, text)
    return text
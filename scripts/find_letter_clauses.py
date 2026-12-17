"""找出正文里所有「编号后面跟着字母」的行，看看它们实际长什么样。"""
import re

import pymupdf

doc = pymupdf.open("data/raw/gb50016.pdf")
# 和切分时用的规则一样，只是在条号后面多允许一个大写字母（中间可以有空格）
pat = re.compile(r"^\s*\d ?\d?\s*\.\s*[0-9Oo]{1,2}\s*\.\s*\d{1,2}\s*[A-Z]")

for pno in range(21, 183):
    for line in doc[pno - 1].get_text().splitlines():
        if pat.match(line):
            print(pno, repr(line))  # repr 会把空格、特殊字符都原样显示出来
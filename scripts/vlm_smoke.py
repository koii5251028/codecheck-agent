"""冒烟测试：把 PDF 的一页渲染成图片，发给视觉模型，看它能不能把表格转写正确。

用法：uv run python scripts/vlm_smoke.py PDF页码
"""
import base64
import sys

import pymupdf

from codecheck_agent.llm import LLM_MODEL, get_client

PDF = "data/raw/gb50016.pdf"
PROMPT = """这是《建筑设计防火规范》的一页扫描件。请找出页面中的所有表格，逐个转写成 Markdown 表格：
- 表格前一行写表号和表名，例如「表 5.3.1 不同耐火等级建筑的允许建筑高度或层数、防火分区最大允许建筑面积」
- 合并单元格：把内容重复填进被合并的每一个格子
- 表注（「注：」开头的内容）原样转写在表格下方
- 只转写看到的内容，不要补充或修改；看不清的格子写「[?]」
页面中没有表格时，只回答「无表格」。"""

pno = int(sys.argv[1])
page = pymupdf.open(PDF)[pno - 1]
pix = page.get_pixmap(dpi=200)            # 200 DPI：数字够清楚，图片也不会太大
pix.save(f"data/tables/page_{pno}.png")   # 存一份，方便自己打开对照
b64 = base64.b64encode(pix.tobytes("png")).decode()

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
print(resp.choices[0].message.content)
print(f"\n输入 {resp.usage.prompt_tokens} tokens，输出 {resp.usage.completion_tokens} tokens")
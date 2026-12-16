"""先看看 PDF 长什么样：有多少页、能不能提取出文字、文字是什么格式。"""
import sys
import pymupdf  # PyMuPDF：读取 PDF 的库

doc = pymupdf.open("data/raw/gb50016.pdf")
print(f"总页数: {doc.page_count}")

# 运行时可以指定要看哪几页，不指定就看第 10、11 页
pages = [int(p) for p in sys.argv[1:]] or [10, 11]
for i in pages:
    text = doc[i - 1].get_text()  # 程序里页码从 0 开始数，所以要减 1
    print(f"\n===== 第 {i} 页（{len(text)} 个字符）=====")
    print(text[:1500])            # 每页只打印前 1500 个字，免得刷屏
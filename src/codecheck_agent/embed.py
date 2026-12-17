"""把文字转成向量。"""
import os

from fastembed import TextEmbedding

MODEL_NAME = "BAAI/bge-small-zh-v1.5"
# bge 模型的建议用法：检索时给「问题」加上这句前缀，效果更好；条文本身不用加
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
# 模型文件存在项目的 .cache 文件夹里，避免存在 /tmp 里、重启后被清空又要重新下载
CACHE_DIR = os.getenv("FASTEMBED_CACHE", ".cache/fastembed")

_model: TextEmbedding | None = None


def get_model() -> TextEmbedding:
    """第一次用到时才加载模型，之后反复使用同一个（加载一次要好几秒）。"""
    global _model
    if _model is None:
        _model = TextEmbedding(MODEL_NAME, cache_dir=CACHE_DIR)
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in get_model().embed(texts)]


def embed_query(query: str) -> list[float]:
    return embed_texts([QUERY_PREFIX + query])[0]
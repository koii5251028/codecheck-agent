"""大模型客户端。DeepSeek 兼容 OpenAI 的接口格式，所以直接用 openai 这个库。"""
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-flash")
LLM_THINKING = os.getenv("LLM_THINKING", "on") == "on"  # 思考模式开关，默认打开（实验结论，见 EXPERIMENTS.md）
_client: OpenAI | None = None


def get_client() -> OpenAI:
    """全局只创建一个客户端，反复使用。"""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=os.environ["DEEPSEEK_API_KEY"],
            base_url="https://api.deepseek.com",
            timeout=60,      # 超时：60 秒没有回应就放弃，不会一直傻等
            max_retries=2,   # 重试：网络出错、被限流（429）、服务器出错（5xx）时，自动重试最多 2 次
        )
    return _client
"""大模型客户端。DeepSeek 兼容 OpenAI 的接口格式，所以直接用 openai 这个库。"""
import os

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # 读取项目根目录下的 .env 文件，把里面的内容放进环境变量

LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-flash")


def get_client() -> OpenAI:
    # 用 os.environ[...] 而不是 os.getenv：没有配置 Key 时，程序会直接报错，不会悄悄出问题
    return OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"], base_url="https://api.deepseek.com")
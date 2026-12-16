"""第一次调用大模型。"""
from codecheck_agent.llm import LLM_MODEL, get_client

client = get_client()
resp = client.chat.completions.create(
    model=LLM_MODEL,
    messages=[
        {"role": "system", "content": "你是建筑防火规范助手，回答要简洁。"},  # 系统提示：给模型定角色和规矩
        {"role": "user", "content": "用一句话解释什么是防火分区。"},          # 用户的问题
    ],
)
print(resp.choices[0].message.content)  # 模型的回答
print("用量:", resp.usage)               # 这次用了多少 token
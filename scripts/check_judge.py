"""检查忠实度评委是否过于宽松：把一个正确的回答故意改错，看评委能不能发现。"""
import sys

sys.path.insert(0, "scripts")  # 让下面能导入同一目录下的 eval_e2e.py
from eval_e2e import FAITHFULNESS_PROMPT, ask_judge, collect_evidence

from codecheck_agent.agent import run_agent

question = "高层办公楼的地上标准层全部设置自动喷水灭火系统，每个防火分区最大允许建筑面积是多少？"
result = run_agent(question)
evidence = collect_evidence(result["steps"])
answer = result["answer"]
if "3000" not in answer:
    print("⚠️ 原回答里没有 3000，「数值改错」这一项测不出来，请换个问题")

cases = {
    "原回答（应该 2 分）": answer,
    "数值改错（应该 0 分）": answer.replace("3000", "4000"),
    "编造规定（应该 0 或 1 分）": answer + "\n此外，高层办公楼每层还必须设置不少于 3 部消防电梯【5.3.1】。",
}
for name, a in cases.items():
    r = ask_judge(FAITHFULNESS_PROMPT.format(question=question, evidence=evidence, answer=a))
    print(f"\n{name}：{r['score']} 分")
    for u in r.get("unsupported", []):
        print(f"  - {u}")
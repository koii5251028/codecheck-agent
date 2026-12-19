"""对外的 HTTP 接口。"""
from fastapi import FastAPI, HTTPException
from psycopg.rows import dict_row
from pydantic import BaseModel, Field
from codecheck_agent.agent import run_agent, stream_agent
from codecheck_agent.db import get_conn
from codecheck_agent.task_queue import create_task, ensure_group, get_task
from contextlib import asynccontextmanager
from codecheck_agent.embed import embed_query
from codecheck_agent.tools import get_clause, get_index
import json
from fastapi.responses import StreamingResponse
import shutil
import uuid
from pathlib import Path
from fastapi import UploadFile

@asynccontextmanager
async def lifespan(app: FastAPI):
    """服务的生命周期：yield 之前的代码在启动时运行，之后的代码在关闭时运行。"""
    get_index()          # 预热：提前建好 BM25 索引
    embed_query("预热")  # 预热：提前加载向量模型
    ensure_group()       # 确保 Redis 里的消费者组已经创建
    yield


app = FastAPI(title="CodeCheck Agent", lifespan=lifespan)


# ---------- 请求和响应的数据格式 ----------
class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500, description="关于建筑防火规范的问题")


class Step(BaseModel):
    tool: str  # 调用了哪个工具
    args: str  # 传了什么参数
    ms: int    # 花了多少毫秒


class AskResponse(BaseModel):
    answer: str
    guardrail: str | None
    steps: list[Step]
    trace_id: int
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int


# ---------- 接口 ----------
@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    """提问：Agent 自己检索、计算，返回带条文引用的答案。"""
    result = run_agent(req.question)
    return AskResponse(
        answer=result["answer"] or "",
        guardrail=result.get("guardrail"),
        steps=[Step(tool=s["tool"], args=s["args"], ms=s["ms"]) for s in result["steps"]],
        trace_id=result["trace_id"],
        latency_ms=result["latency_ms"],
        prompt_tokens=result["prompt_tokens"],
        completion_tokens=result["completion_tokens"],
    )


@app.post("/ask/stream")
def ask_stream(req: AskRequest):
    """流式提问：实时推送 Agent 的每一步进展；最终答案通过引用护栏后再推送。"""

    def event_source():
        for event in stream_agent(req.question):
            if event["type"] == "final":
                r = event["result"]
                event = {"type": "final", "answer": r["answer"], "guardrail": r["guardrail"],
                         "trace_id": r["trace_id"], "latency_ms": r["latency_ms"]}
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"  # SSE 格式：data: 内容 + 空行

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},  # 禁止缓存和代理缓冲，保证实时推送
    )


@app.get("/clauses/{clause_id}")
def read_clause(clause_id: str):
    """按编号查条文原文，比如 /clauses/5.5.18"""
    result = get_clause(clause_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.get("/traces/{trace_id}")
def read_trace(trace_id: int):
    """查看某次提问的完整调用记录：每一步调用了什么工具、返回了什么。"""
    with get_conn() as conn:
        row = conn.cursor(row_factory=dict_row).execute(
            "SELECT * FROM traces WHERE id = %s", (trace_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"未找到调用记录 {trace_id}")
    return row


UPLOAD_DIR = Path("data/uploads")


@app.post("/ingest", status_code=202)
def ingest(file: UploadFile):
    """上传规范 PDF，创建后台入库任务。立刻返回任务编号，不等入库完成。"""
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="只接受 PDF 文件")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"  # 用随机文件名，避免重名覆盖，也避免用户传入奇怪的路径
    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)  # 分块写入，不会把整个文件一次读进内存
    task_id = create_task("ingest", {"pdf_path": str(path)})
    return {"task_id": task_id, "status": "pending"}


@app.get("/tasks/{task_id}")
def read_task(task_id: int):
    """查询任务状态：pending（排队中）/ running（执行中）/ succeeded（成功）/ failed（失败）"""
    task = get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail=f"未找到任务 {task_id}")
    return task
# 基础镜像：精简版的 Debian 系统 + Python 3.12
FROM python:3.12-slim

# 从 uv 的官方镜像里，把 uv 程序拷贝过来（不用另外安装）
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# 容器里的工作目录，后面的命令都在 /app 下执行
WORKDIR /app

# 让 uv 安装时预编译字节码、用复制代替硬链接（容器里更稳）
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# ① 先只拷贝依赖清单，安装依赖
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# ② 再拷贝全部代码，安装项目本身
COPY . .
RUN uv sync --frozen --no-dev

# 让 .venv 里的命令（uvicorn、python）可以直接调用
ENV PATH="/app/.venv/bin:$PATH"

# 默认启动命令：API。Worker 会在 compose 里换成别的命令
CMD ["uvicorn", "codecheck_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]
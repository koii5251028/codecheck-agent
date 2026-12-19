CREATE EXTENSION IF NOT EXISTS vector;   -- 打开向量插件，后面存向量要用

CREATE TABLE IF NOT EXISTS clauses (
    clause_id  TEXT PRIMARY KEY,              -- 条文编号，如 '5.5.21'，作为主键
    chapter    INT  NOT NULL,                 -- 所在章；NOT NULL 表示不能为空
    page       INT  NOT NULL,                 -- 印刷页码
    text       TEXT NOT NULL,                 -- 条文正文
    embedding  vector(512),      
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()  -- 写入时间，不填就自动用当前时间
);

CREATE TABLE IF NOT EXISTS traces (
    id                BIGSERIAL PRIMARY KEY,   -- 自增编号：每插入一行，自动 +1
    question          TEXT NOT NULL,
    answer            TEXT,
    guardrail         TEXT,                    -- 护栏的结果：通过 / 拒答
    steps             JSONB NOT NULL,          -- 每一步的完整记录，用 JSON 存
    llm_calls         INT NOT NULL,            -- 调用了几次大模型
    prompt_tokens     INT NOT NULL,
    completion_tokens INT NOT NULL,
    cache_hit_tokens  INT NOT NULL,            -- 命中缓存的输入 token，这部分更便宜
    latency_ms        INT NOT NULL,            -- 总耗时（毫秒）
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tasks (
    id          BIGSERIAL PRIMARY KEY,
    kind        TEXT NOT NULL,                    -- 任务类型，目前只有 'ingest'
    payload     JSONB NOT NULL,                   -- 任务参数，例如 {"pdf_path": "..."}
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending / running / succeeded / failed
    attempts    INT  NOT NULL DEFAULT 0,          -- 已经尝试了几次
    result      JSONB,                            -- 成功时的结果，例如写入了多少条
    error       TEXT,                             -- 最近一次失败的原因
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 条文说明：解释正文「为什么这么规定」。一条正文最多对应一段说明
CREATE TABLE IF NOT EXISTS clause_notes (
    clause_id    TEXT PRIMARY KEY,                   -- 对应 clauses.clause_id
    page         INT NOT NULL,                       -- 印刷页码
    text         TEXT NOT NULL,
    is_mandatory BOOLEAN NOT NULL DEFAULT FALSE,     -- 是否为强制性条文
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
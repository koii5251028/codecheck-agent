CREATE EXTENSION IF NOT EXISTS vector;   -- 打开向量插件，后面存向量要用

CREATE TABLE IF NOT EXISTS clauses (
    clause_id  TEXT PRIMARY KEY,              -- 条文编号，如 '5.5.21'，作为主键
    chapter    INT  NOT NULL,                 -- 所在章；NOT NULL 表示不能为空
    page       INT  NOT NULL,                 -- 印刷页码
    text       TEXT NOT NULL,                 -- 条文正文
    embedding  vector(512),      
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()  -- 写入时间，不填就自动用当前时间
);
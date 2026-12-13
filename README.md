# AI 新闻后端（toutiao_backend + AI 能力层）

在原有头条 App 后端（17 个接口、async SQLAlchemy + MySQL + Redis）之上扩展的 AI 能力层。
三个模块共用一套 LLM 客户端、缓存与成本账本，**不破坏原有业务接口**。

![演示页：新闻速读](docs/screenshot.png)

## 环境要求

| 依赖 | 说明 |
| --- | --- |
| Python 3.11+ | 实测 3.14.6 |
| MySQL 8 | 库 `news_app`，403 条新闻已就绪 |
| Redis | 默认 `localhost:6379`，用于摘要缓存与成本统计 |
| DeepSeek API Key | 写在 `.env` |

> MySQL 8 默认用 `caching_sha2_password` 认证，`requirements.txt` 里已包含 `cryptography`，
> 缺它会报 `'cryptography' package is required for ... auth methods`。

## 快速开始

```bash
# 1. 依赖
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      # mac/linux: source .venv/bin/activate

# 2. 配置
copy .env.example .env        # 填入 DEEPSEEK_API_KEY、DB_URL、REDIS_*

# 3. 建向量索引（企业文档 + 数据库新闻）
.venv\Scripts\python scripts\index_docs.py docs
.venv\Scripts\python scripts\index_docs.py news

# 4. 启动（或直接双击 start.bat）
.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8090
```

- 演示页：<http://127.0.0.1:8090/demo/>（新闻速读 / 文档问答 / 工单审批三个 tab）
- 接口文档：<http://127.0.0.1:8090/docs>
- 健康检查：`GET /healthz` → `{ok, services:{mysql, redis, chroma}}`，任一依赖不通返回 503
- 一键验收：`.venv\Scripts\python scripts\e2e_check.py`（11 项，覆盖原有接口 + AI 三模块）

## 演示页（web/index.html）

单文件前端，与后端同源托管，无需 npm / 构建步骤。启动后打开 <http://127.0.0.1:8090/demo/>（`start.bat` 会自动打开）。

| Tab | 演示内容 |
| --- | --- |
| 新闻速读 | 分类 → 新闻列表 → 单篇「AI 速读」：一句话总结、要点、标签、耗时与成本；再点一次显示「缓存命中」 |
| 文档问答 | 选知识域（新闻 / 制度 / 全部）提问：带 `[n]` 引用的答案 + 引用卡片（新闻可点回原文），支持 SSE 流式逐字输出 |
| 工单 Agent | 粘贴工单 → 分类、优先级、草稿与检索依据 → 「通过 / 退回重写 / 驳回」，演示 LangGraph 的人工审核中断 |

界面顶部有依赖健康灯：MySQL / Redis / Chroma 任一不通会变红。

## 接口总览

| 模块 | 接口 | 说明 |
| --- | --- | --- |
| 原有业务 | `/api/news/*`、`/api/users/*`、`/api/favorite/*`、`/api/history/*` | 保持原样 |
| 新闻摘要 | `POST /api/ai/summary` | Redis 缓存 + JSON 校验 + 失败降级，单次成本入库 |
| 文档问答 | `POST /api/ai/qa`、`GET /api/ai/qa/stream` | 支持 `domain=news（默认）/docs/auto`；向量 + BM25 混合召回，答案带 `[n]` 引用，无关问题拒答，SSE 流式 |
| 工单 Agent | `POST /api/ai/ticket`、`POST /api/ai/ticket/decision`、`GET /api/ai/ticket/{id}` | LangGraph：分类→检索→起草→`interrupt` 等人工→定稿 |
| 知识库 | `POST /api/ai/index?source=docs 或 news` | 重建索引 |
| 成本 | `GET /api/ai/stats?day=YYYY-MM-DD` | 调用次数、token、金额、平均耗时 |

## 验收结果（本机实测）

`scripts/e2e_check.py` 11 项全绿：

| 项 | 结果 |
| --- | --- |
| 分类 / 列表 / 详情 | 8 分类、5 条列表 17ms、详情带 5 条相关新闻 |
| 摘要（真实 newsId=1） | 690ms，cost 0.00031 元 |
| 摘要缓存 | 二次请求 **13ms**，`cached=true` |
| 索引 403 条新闻 | 6743ms → 403 chunks（累计 406） |
| 问答（新年贺词） | 740ms，4 条引用，回答正确 |
| 工单（重复扣款） | 分类「退款/P0」→ 起草 → 批准定稿 14ms |
| 成本账本 | calls=31、成本 0.007348 元、平均 438ms |
| healthz | mysql 9ms / redis 2ms / chroma 406 chunks |

问答评测：制度问答（`scripts/eval_qa.py`，12 条）：Top-1 **100%**、拒答 **100%**、平均 499ms；新闻问答（`scripts/news_eval.py`，15 条）：Top-1 **93%**、Top-3 **100%**。

## 关键设计

- **降级**：模型超时/不可用时返回 200 + `degraded: true` + 兜底文案，不把 5xx 丢给前端。
- **成本账本**：每次调用按单价折算人民币累加到 `ai:cost:{date}`，可做预算告警。
- **引用与拒答**：检索命中才回答，答案带 `[n]`；资料不足回「资料中未提及」，抑制幻觉。
- **人工在环**：`interrupt()` 挂起草稿，`Command(resume=...)` 恢复；退回带意见重写，两轮内定稿。
- **中文检索**：标题写进正文参与向量与 BM25；向量 top-N ∪ 全库 BM25 top-N 两路合并（0.45 向量 + 0.55 BM25），改善前新闻 Top-1 仅 53%。
- **连接池**：`pool_pre_ping=True` + `pool_recycle=1800`，避免 MySQL 8h 超时后拿到死连接。

## 已知限制 / 下一步

1. 工单状态用 `InMemorySaver`，进程重启会丢；上生产换 `SqliteSaver` 或 PostgresSaver。
2. 语义检索仍受 MiniLM 限制，可换 `bge-small-zh-v1.5`（约 100MB）或接 embedding API；新闻正文目前只有摘要，入库全文后效果会更好。
3. `news.content` 字段较短（示例数据仅 146 字），摘要效果受原文长度限制。
4. 未做鉴权与限流；AI 接口目前对外开放，接入用户体系后应加额度控制。
5. 数据库连接串已改为只读 `DB_URL` 环境变量，代码内不再有默认密码；`.env` 已在 `.gitignore` 中。

## 常见问题

**① 启动后接口返回 503，日志里是 `Access denied for user`**
`.env` 里的 `DB_URL` 还是示例值。改成自己的 MySQL 账号密码后重启。

**② chroma 报 `PermissionError: [WinError 5]` 或 `unable to open database file`**
进程对 `%USERPROFILE%\.cache\chroma` 没有写权限（常见于受限环境、只读用户目录、把 HOME 指到别处）。
解决办法：启动前把 `USERPROFILE`、`TEMP`、`TMP` 指到可写目录，例如

```bat
set "USERPROFILE=D:\work\ai-home"
set "TEMP=%USERPROFILE%\tmp"
set "TMP=%TEMP%"
```

**③ 双击 `start.bat` 一闪而过**
在 cmd 里执行 `start.bat` 看报错；常见原因是 MySQL/Redis 没启动，或 `.env` 缺失。

## 目录

```
ai/            config / llm / cache / rag / ticket_agent
routers/ai.py  全部 AI 接口
schemas/ai.py  请求模型
docs/          示例企业文档（可替换为真实知识库）
web/           单文件演示页（新闻速读 / 文档问答 / 工单审批）
scripts/       check_key / db_check / index_docs / reindex / test_qa / test_ticket / eval_qa / news_eval / semantic_check / e2e_check
start.bat      一键启动（自动打开演示页）
```

## 开发说明

本仓库是独立副本，新增部分集中在 `ai/`、`routers/ai.py`、`schemas/ai.py`、`docs/`、`web/`、`scripts/`；
原业务接口（`/api/news/*`、`/api/users/*` 等）保持原样。




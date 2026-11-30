# Pulse · 项目开发文档

> 版本 v1.0 ｜ 2026-11-29 ｜ 配套《每日执行表_Pulse_2026.12-2027.05》
> 本文档是项目的唯一事实来源。与日程表冲突时，以本文档为准。

---

## 0. 怎么用这份文档

| 场景 | 读哪几章 |
|---|---|
| 第一次接手 / 给模型讲项目 | 1、2、3、4 |
| 写代码前 | 5、6、7、8、15 |
| 做 agent 部分 | 8、9、13 |
| 部署上线 | 11、12 |
| 验收 | 14 |
| 和模型结对开发 | 16 + 附录 A |

**给模型投喂的顺序**：先给 §1（概述）、§2（术语）、§3（范围）、§4（架构），再给当次任务对应的章节。**不要一次把全文丢进去**——长上下文会让模型忽略后面的约束。

---

## 1. 项目概述

### 1.1 一句话

**每周给项目和 agent 量一次脉搏，快停了才叫你。**

### 1.2 要解决的问题

一个人同时维护多个仓库时，最危险的状态不是"报错"，是"悄无声息地停摆"。没有报错、没有告警、没人问起，项目就这么烂在那里，直到某天想起来已经三个月没提交。

现有的项目管理工具都在解决"进度可视化"，没有人解决"**沉默失败**"。而 AI agent 出现之后，这个问题从代码仓库扩散到了所有长任务：agent 跑到一半卡住、等输入、超预算、静默失败，你人在干别的事，根本不知道。

### 1.3 目标用户

- 主用户：会同时维护 5 个以上仓库的独立开发者 / 学生（**首批用户就是作者本人**）
- 次用户：跑长任务的 agent 使用者
- **不服务**：团队协作、企业项目管理、需要实时监控的场景

### 1.4 产品形态

一个 Web 服务 + 一个 CLI + 一个物理终端（树莓派三色灯）。

- Web：看板（哪些项目快停了、为什么扣分、历史分数曲线）
- CLI：手动触发同步/评分/周报，以及给 agent 包装任意命令
- 物理终端：不用打开任何页面，抬头看灯就知道状态

### 1.5 成功长什么样

连续 8 周每周一早上，飞书收到一份周报，指出"这周有 2 个项目在恶化、1 个已经恢复"，并且**这份周报是准确的**（漏报率 < 15%）。同时云主机上的服务 8 周没有人工干预过。

---

## 2. 术语表（模型必须先读）

| 术语 | 定义 | 不要混淆 |
|---|---|---|
| **repo** | 被监控的一个 GitHub 仓库 | 不是本地目录 |
| **snapshot** | 某个仓库在某一周（ISO 周）的健康分快照，唯一 | 不是实时分数 |
| **week** | ISO 8601 周，格式 `2026-W49` | 不是"最近 7 天" |
| **rule** | 一条健康判定规则，有 code / weight / params | 不是 lint 规则 |
| **hit** | 某条规则被触发的记录，含 penalty 和一句理由 | — |
| **run** | 一次完整的周报生成过程（脚本版或 agent 版） | 不是一次 HTTP 请求 |
| **step** | agent 循环中的一步（一次 LLM 调用 + 可能的工具调用） | 不是 run |
| **event** | run 过程中产生的一条结构化记录 | 不是日志文本 |
| **report** | 一周的周报，含 markdown / html / 成本 / 版本号 | — |
| **notify** | 一次对外推送（飞书/邮件），带去重键 | 不是 event |
| **eval sample** | 一个评测样本 = 一周的真实数据 + 人工标注 | 不是单测 |
| **P0/P1/P2** | 优先级：P0 阻塞交付、P1 本期要做、P2 可延后 | — |

---

## 3. 范围

### 3.1 三个版本的能力边界

| 版本 | 时间 | 一句话 | 核心新增 |
|---|---|---|---|
| **v0.9** | 12 月底 | 能上线、能自动发周报 | GitHub 同步、规则评分、LLM 生成周报、通知、看板、定时 |
| **v1.0** | 1 月底 | 把手写 agent 换进去 | 事件流、状态机、agent loop、5 个工具、预算、容错、断点恢复 |
| **v1.5** | 2 月底 | 能证明它变好了 | eval 100 条、树莓派终端、RAG 工具、成本优化 |

### 3.2 明确不做（写下来是为了防止越界）

- ❌ 多用户注册 / 计费 / 租户隔离
- ❌ Web 端配置规则（改 `rules.yaml` 即可，不做配置界面）
- ❌ 移动端 / 小程序
- ❌ 实时（分钟级）监控——本产品是**周级**节奏
- ❌ 代码静态分析（TODO 计数、圈复杂度）——v1.5 之后再考虑
- ❌ K8s / 消息队列 / Redis——单机单进程，不需要
- ❌ 团队协作、评论、@提醒
- ❌ 自研模型 / 微调

### 3.3 依赖的外部服务

| 服务 | 用途 | 没有它会怎样 |
|---|---|---|
| GitHub REST API | 数据源 | 整个产品无数据 |
| 任一 LLM API（OpenAI 兼容） | 生成周报 | 降级为模板拼接 |
| 飞书 / 企微 webhook | 推送 | 降级为邮件或只看板 |

---

## 4. 系统架构

### 4.1 分层

```
┌──────────────────────────────────────────────────┐
│ 展示层   Jinja2 看板  ／ CLI  ／ 树莓派三色灯        │
├──────────────────────────────────────────────────┤
│ 应用层   FastAPI 路由 ／ 定时任务 ／ 分享页          │
├──────────────────────────────────────────────────┤
│ 领域层   规则引擎 ／ 评分 ／ 周报生成 ／ agent loop   │
├──────────────────────────────────────────────────┤
│ 数据层   GitHub 客户端 ／ 仓储层 ／ SQLite           │
└──────────────────────────────────────────────────┘
```

**硬约束**：领域层不许 import FastAPI，展示层不许写 SQL。这条边界一旦破，后面就没法换实现。

### 4.2 部署拓扑

| 机器 | 角色 | 跑什么 |
|---|---|---|
| 2C2G 云服务器 | 入口 | Caddy（自动 HTTPS）+ 独立探针脚本 |
| 8G 云主机 | 生产 | docker compose：app、cron 容器、SQLite 卷 |
| P104 机 | 影子 / CI | 同一份 compose（staging）、GitHub Actions runner、压测客户端 |
| 树莓派 3B | 终端 | 一个 200 行 Python 轮询脚本 + GPIO |
| 笔记本 / 3070 | 开发 / 素材 | 不部署任何常驻服务 |

### 4.3 关键数据流

```
GitHub API ──sync──> SQLite(repos/commits)
                        │
                        ├──rule engine──> snapshots(周分数)
                        │
                        └──report service──> reports ──> 看板 / 分享链接
                                  │
                                  └──> notify ──> 飞书
树莓派 ──轮询 /api/status──> 三色灯
2C2G 探针 ──curl /healthz──> 失败则独立发告警
```

---

## 5. 数据模型

### 5.1 技术选型

**SQLite + WAL 模式**。理由：单用户、数据量小（50 仓库 × 1 年 ≈ 10 万行）、备份 = 复制一个文件、零运维。

迁移路径：所有 SQL 写在 `db/schema.sql` + 仓储层，不散落在业务代码里；将来换 Postgres 只改仓储层。

### 5.2 表结构（v0.9）

```sql
-- 元信息：上次同步时间、schema 版本等
CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- 仓库
CREATE TABLE IF NOT EXISTS repos (
  id            INTEGER PRIMARY KEY,
  full_name     TEXT NOT NULL UNIQUE,        -- owner/name
  language      TEXT,
  archived      INTEGER NOT NULL DEFAULT 0,
  is_fork       INTEGER NOT NULL DEFAULT 0,
  stars         INTEGER NOT NULL DEFAULT 0,
  default_branch TEXT,
  etag          TEXT,                         -- 条件请求用
  created_at    TEXT,                         -- UTC ISO8601
  pushed_at     TEXT,
  last_synced_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_repos_fullname ON repos(full_name);

-- 提交（只存摘要，不存 diff）
CREATE TABLE IF NOT EXISTS commits (
  id           INTEGER PRIMARY KEY,
  repo_id      INTEGER NOT NULL REFERENCES repos(id),
  sha          TEXT NOT NULL,
  author       TEXT,
  message      TEXT,
  committed_at TEXT NOT NULL,                 -- UTC
  UNIQUE(repo_id, sha)
);
CREATE INDEX IF NOT EXISTS idx_commits_repo_time ON commits(repo_id, committed_at DESC);

-- 规则配置（也可从 rules.yaml 载入后落库，便于回测对比）
CREATE TABLE IF NOT EXISTS rules (
  code     TEXT PRIMARY KEY,                  -- R1..R5
  name     TEXT NOT NULL,
  enabled  INTEGER NOT NULL DEFAULT 1,
  weight   REAL NOT NULL,
  params   TEXT NOT NULL                      -- JSON
);

-- 周快照（核心表）
CREATE TABLE IF NOT EXISTS snapshots (
  id          INTEGER PRIMARY KEY,
  repo_id     INTEGER NOT NULL REFERENCES repos(id),
  week        TEXT NOT NULL,                  -- 2026-W49
  score       INTEGER NOT NULL,               -- 0..100
  level       TEXT NOT NULL,                  -- healthy/watch/danger
  hits        TEXT NOT NULL,                  -- JSON: [{rule,penalty,reason}]
  computed_at TEXT NOT NULL,
  UNIQUE(repo_id, week)
);
CREATE INDEX IF NOT EXISTS idx_snap_week ON snapshots(week, level);

-- 周报
CREATE TABLE IF NOT EXISTS reports (
  id          INTEGER PRIMARY KEY,
  week        TEXT NOT NULL,
  version     INTEGER NOT NULL DEFAULT 1,
  markdown    TEXT NOT NULL,
  html        TEXT,
  model       TEXT,
  tokens_in   INTEGER DEFAULT 0,
  tokens_out  INTEGER DEFAULT 0,
  cost_usd    REAL DEFAULT 0,
  generator   TEXT NOT NULL,                  -- script | agent
  created_at  TEXT NOT NULL,
  UNIQUE(week, version)
);

-- 运行记录（脚本版和 agent 版共用）
CREATE TABLE IF NOT EXISTS runs (
  id          INTEGER PRIMARY KEY,
  week        TEXT,
  trigger     TEXT NOT NULL,                  -- schedule|manual|cli
  status      TEXT NOT NULL,                  -- running|done|failed|aborted
  steps       INTEGER DEFAULT 0,
  cost_usd    REAL DEFAULT 0,
  tokens      INTEGER DEFAULT 0,
  error       TEXT,
  started_at  TEXT NOT NULL,
  finished_at TEXT
);

-- 通知去重
CREATE TABLE IF NOT EXISTS notifications (
  id         INTEGER PRIMARY KEY,
  channel    TEXT NOT NULL,                   -- feishu
  dedupe_key TEXT NOT NULL UNIQUE,            -- 见 §10.2
  payload    TEXT NOT NULL,
  sent_at    TEXT NOT NULL
);

-- 分享链接
CREATE TABLE IF NOT EXISTS share_tokens (
  token      TEXT PRIMARY KEY,
  report_id  INTEGER NOT NULL REFERENCES reports(id),
  expires_at TEXT NOT NULL,
  views      INTEGER NOT NULL DEFAULT 0
);
```

### 5.3 v1.0 新增表

```sql
-- 事件流（agent 每一步都写一条）
CREATE TABLE IF NOT EXISTS events (
  id       INTEGER PRIMARY KEY,
  run_id   INTEGER NOT NULL REFERENCES runs(id),
  seq      INTEGER NOT NULL,                  -- 从 1 递增
  type     TEXT NOT NULL,                     -- 见 §8.3
  payload  TEXT NOT NULL,                     -- JSON
  ts       TEXT NOT NULL,
  cost_usd REAL DEFAULT 0,
  UNIQUE(run_id, seq)                          -- 幂等键
);
CREATE INDEX IF NOT EXISTS idx_events_run ON events(run_id, seq);

-- 断点（每步后写一次）
CREATE TABLE IF NOT EXISTS checkpoints (
  id         INTEGER PRIMARY KEY,
  run_id     INTEGER NOT NULL REFERENCES runs(id),
  seq        INTEGER NOT NULL,
  state      TEXT NOT NULL,                   -- JSON: messages, done_tools, budget
  created_at TEXT NOT NULL,
  UNIQUE(run_id, seq)
);
```

### 5.4 三条数据规约

1. **所有时间存 UTC 的 ISO8601 字符串**，展示时转本地时区。跨时区是这类产品最常见的隐性 bug。
2. **JSON 字段必须在写入前用 Pydantic 校验**，不允许裸 dict 落库。
3. **软删除**：repo 下架用 `archived` 或 `is_active`，不物理删——删了历史分数和报告就没有对照。

---

## 6. 领域模型

### 6.1 健康分规则（R1–R5）

每条规则输出 `penalty ∈ [0,1]` 和一句**人类能读的理由**。理由比分数重要，因为看板要回答"为什么扣分"。

| 代号 | 名称 | 计算 | 权重 | 说明 |
|---|---|---|---|---|
| R1 | 久未提交 | `days = 今天 - last_commit_at`；`penalty = clamp((days-7)/30, 0, 1)` | 0.35 | 7 天内不扣，37 天扣满 |
| R2 | 节奏走弱 | 近 4 周周均提交 vs 前 8 周周均；`penalty = clamp(1 - 近/前, 0, 1)` | 0.20 | 前期为 0 时按 0 处理，避免除零 |
| R3 | issue 堆积 | `penalty = clamp(open_issues/20, 0, 1)`，90 天无响应额外 +0.2 | 0.20 | 上限 1.0 |
| R5 | 长期无 release | `penalty = clamp((days-60)/120, 0, 1)` | 0.15 | 60 天内不扣 |
| R4 | TODO 增长 | v1.5 后再实现 | 0.10 | 需要读代码，先留位 |

**总分**：`score = round(100 - 100 * Σ(weight_i × penalty_i))`，clamp 到 `[0,100]`。

**等级**：`score >= 80 → healthy`；`60 <= score < 80 → watch`；`< 60 → danger`。

**排序**：周报里先按 `level` 排（danger → watch → healthy），同 level 按 `score` 升序。

### 6.2 阈值不许拍脑袋

所有权重和参数都在 `rules/rules.yaml`，并且**必须用作者自己的 9 个仓库 + 41 个公开仓库做一次回测**，把"改前/改后"的判断差异记进 `docs/rule-backtest.md`。

没有回测的阈值 = 拍脑袋，面试一问就露。

### 6.3 周的定义

- 用 ISO 周：`2026-W49`
- 一周的数据窗口 = 周一 00:00 UTC 到周日 23:59 UTC
- 周报在**下周一 09:00** 生成并推送（监控的是"上周"）
- 补跑：`pulse run --week 2026-W48`

---

## 7. 接口契约

### 7.1 HTTP API

| 方法 | 路径 | 说明 | 返回 |
|---|---|---|---|
| GET | `/healthz` | 存活探针，不查库 | `{"ok":true,"version":"0.9.0"}` |
| GET | `/api/status` | 树莓派用，聚合状态 | `{"level":"watch","danger":1,"watch":2,"updated_at":"..."}` |
| GET | `/api/repos` | 列表，支持 `?level=&limit=` | `[{id,full_name,score,level,last_commit_at}]` |
| GET | `/api/repos/{id}` | 详情 | `{repo, hits[], history[]}` |
| GET | `/api/repos/{id}/history?weeks=12` | 分数曲线 | `[{week,score,level}]` |
| POST | `/api/runs` | 手动触发，body `{week?}` | `{run_id}` |
| GET | `/api/runs/{id}` | 运行详情（含事件） | `{run, events[]}` |
| GET | `/api/reports?limit=10` | 周报列表 | `[{id,week,version,cost_usd}]` |
| GET | `/api/reports/{id}` | 单份周报 | `{markdown, html}` |
| GET | `/share/{token}` | 只读分享页，无鉴权 | HTML |

**统一错误体**：
```json
{"code": "REPO_NOT_FOUND", "message": "仓库不存在", "detail": {"repo_id": 12}}
```

**鉴权**：单用户，写操作（POST /api/runs）用 `X-API-Key` 头校验；读接口和 `/share/*` 不鉴权。

### 7.2 CLI

```bash
pulse sync [--repo owner/name] [--days 30] [--full]
pulse score [--week 2026-W49]
pulse run [--week 2026-W49] [--dry-run] [--no-notify]
pulse report show --week 2026-W49
pulse notify test
pulse eval --suite v1 [--out reports/eval-YYYYMMDD.md]
pulse share --report 12 [--days 7]
pulse doctor                     # 自检：配置、DB、GitHub token、LLM key、webhook
pulse agent run -- <command>     # v1.0：包装任意命令，上报事件
```

**约定**：所有命令支持 `--json` 输出结构化结果，便于模型/脚本解析。退出码：0 成功、1 业务失败、2 配置错误。

### 7.3 GitHub 客户端契约

```python
class GitHubClient:
    def get(self, path: str, params: dict | None = None) -> tuple[dict, bool]:
        """返回 (data, from_cache)。304 时 from_cache=True。"""

    def paginate(self, path: str, params: dict | None = None, max_items: int = 1000) -> Iterator[dict]:
        """按 Link header 翻页，不许用 page 参数硬猜。"""
```

必须处理：
- `ETag` + `If-None-Match` → 304 返回缓存
- `X-RateLimit-Remaining` / `X-RateLimit-Reset` → 剩余 < 10 时主动等待
- 403/429 → 读 reset 时间做指数退避（1s/3s/9s，最多 3 次）
- 单仓库失败**不许中断全局**，记 `sync_log` 后继续

---

## 8. Agent 设计（v1.0 核心）

### 8.1 岗位说明书

> 你是一个项目巡检员。每周一早上，你会拿到一份仓库清单。你的工作是：判断哪些仓库正在恶化，并为每个恶化的仓库写三句话——这周做了什么、卡在哪、下周建议。最后汇总成一份不超过 800 字的周报。
>
> 你有 5 个工具。你最多走 12 步，最多花 $0.05。如果预算用尽，就把已经拿到的数据按模板交出来，不要编。
>
> 你不需要讨好用户，只需要准确。宁可少报一个，也不要为了"看起来有产出"编造风险。

### 8.2 工具定义（5 个）

工具描述必须写清"什么时候用"，不只是参数说明。**模型不会用工具，90% 是描述写得像函数签名。**

```python
TOOLS = [
  {
    "name": "list_repos",
    "description": "列出所有被监控的仓库及基本信息。第一步必须先调用它，否则你不知道有哪些仓库。",
    "parameters": {"limit": "int, 默认 50", "only_active": "bool, 默认 true，跳过 archived 和 fork"}
  },
  {
    "name": "get_activity",
    "description": "拿某个仓库在指定周内的活动摘要：提交列表、issue 开闭数、距今天数。判断一个仓库是否在恶化之前必须调用它。",
    "parameters": {"repo_id": "int", "week": "str, 如 2026-W49"}
  },
  {
    "name": "score_health",
    "description": "算某个仓库在指定周的健康分和命中规则。返回的 hits 里每条都有 reason，写周报时直接引用 reason，不要自己编原因。",
    "parameters": {"repo_id": "int", "week": "str"}
  },
  {
    "name": "get_previous_report",
    "description": "取上一周的周报。用来判断某个项目是'新增风险'还是'持续恶化'还是'已恢复'——这三种措辞完全不同，别混用。",
    "parameters": {"week": "str"}
  },
  {
    "name": "send_message",
    "description": "把最终周报推送到飞书。一天最多调用一次，且只能在周报写完之后调用。不要在中间步骤调用它。",
    "parameters": {"text": "str, markdown 格式", "channel": "str, 默认 feishu"}
  }
]
```

### 8.3 事件类型

| type | 何时写 | payload 关键字段 |
|---|---|---|
| `run_started` | run 开始 | week, trigger, model |
| `step_started` | 每步开始 | step_no, messages_len |
| `tool_called` | 调用工具前 | tool, args, tool_call_id |
| `tool_returned` | 工具返回 | tool, ok, duration_ms, result_len |
| `step_failed` | 单步失败 | step_no, error, will_retry |
| `budget_exceeded` | 超预算 | spent_usd, limit_usd |
| `run_finished` | 正常结束 | steps, cost_usd, report_id |
| `run_failed` | 整体失败 | steps, error |

**事件必须写成功再继续**。事件写失败的 run 视为不完整，宁可直接 abort。

### 8.4 状态机

```
idle ──> planning ──> acting ──> observing ──┐
  │          │           │            │      │
  │          │           │            └──────┘ (回 planning 或 acting)
  │          │           └──> failed
  │          └──> done
  └──> failed
```

转移表**用显式 dict 实现，非法转移直接抛异常**：

```python
TRANSITIONS = {
    "idle":      {"planning", "failed"},
    "planning":  {"acting", "done", "failed"},
    "acting":    {"observing", "failed"},
    "observing": {"planning", "acting", "done", "failed"},
    "failed":    set(),
    "done":      set(),
}
```

**为什么不用 if-else**：六状态两两组合有 36 种可能，非法转移是最难测的 bug。显式表让"哪些转移不合法"变成一个可断言的集合。

### 8.5 预算控制

- 每次 LLM 调用后累加 `cost = tokens_in*price_in + tokens_out*price_out`
- `cost > 0.05` → 停止循环，进入**降级路径**：用已收集数据按模板生成简版周报，标注"本周降级（预算用尽）"
- 单价表放 `config.py`，不同模型不同价，不许硬编码在业务逻辑里

### 8.6 容错与恢复

| 情况 | 处理 |
|---|---|
| 工具抛异常 | 包装成 `tool_error` 返回给模型，不打断 loop |
| 工具返回空 | 返回 `{"ok":true,"data":null,"note":"该周无数据"}`，让模型知道是"空"不是"错" |
| 单步失败 | 重试 2 次（1s / 3s），仍失败则跳过并记 `step_failed` |
| 连续 3 个工具失败 | run 标 `failed`，**不发半成品周报** |
| 模型返回非法 JSON | 重试 1 次，仍失败则取响应原文做兜底解析 |
| 进程崩溃 | 从最后一个 checkpoint 恢复，跳过 `done_tool_ids` 里已完成的工具调用 |

**断点格式**：
```json
{"seq": 5, "messages": [...], "done_tool_ids": ["call_a","call_b"],
 "spent_usd": 0.018, "state": "observing"}
```

### 8.7 上下文管理

- 只保留最近 6 步完整 messages，更早的压成一条 `system` 摘要（每条：`工具名 → 一行结论`）
- 工具返回截断：> 800 字符则保留头 400 + 尾 200 + `…(已截断 N 字符)`
- 每步前估算 token（中文字符数 × 0.7 + 英文字符数 × 0.3），超过窗口 70% 主动压缩

### 8.8 硬约束（违反即视为失败）

1. 不许 import 任何 agent 框架（LangChain / LlamaIndex / AutoGen）——**这次练习的全部意义在于手写**
2. 不许在 loop 里 `print` 调试（用 event），否则线上无法排查
3. 不许把 API key 写进 event payload 或日志
4. 每步必须有超时（LLM 60s，工具 20s）

---

## 9. 评测方案（v1.5 核心）

### 9.1 为什么不用人工造场景

人工编 30 条"假设这个仓库三个月没提交"的场景，又慢又假——真实数据的脏、乱、边界，编不出来。

### 9.2 历史回放

- 取过去 N 周的真实数据切片，每片 = 一个样本
- 数据快照存本地 SQLite（`eval/fixtures/week-2026-W41.db`），**不依赖线上数据变化**
- 人工逐周标注：`{week, should_notify: bool, must_include: [repo_id], reason}`
- **标注时不许看 agent 的输出**（避免污染）
- agent 在同样输入上跑一遍，比对判定

### 9.3 指标

| 指标 | 定义 | 权重 |
|---|---|---|
| 漏报率 | 该提醒却没提醒 / 该提醒总数 | **2** |
| 误报率 | 不该提醒却提醒 / 不该提醒总数 | 1 |
| 综合分 | `1 - (2×漏报 + 1×误报) / (2×P + 1×N)` | — |
| 平均成本 | 所有样本 `$ / run` | 参考 |
| 平均步数 | 所有样本 `steps / run` | 参考 |

**为什么漏报权重是 2**：这个产品存在的意义就是"别让我错过"。误报的代价是烦一次，漏报的代价是项目烂三个月。

### 9.4 回归流程

```bash
pulse eval --suite v1 --out reports/eval-20270115.md
```

输出必须是一张能贴进 README 的表：

| 版本 | 综合分 | 漏报率 | 误报率 | 平均成本 | 平均步数 |
|---|---|---|---|---|---|
| v1.0 基线 | 0.62 | 21% | 9% | $0.031 | 8.2 |
| 改工具描述后 | 0.71 | 14% | 8% | $0.029 | 7.6 |
| 改 prompt 后 | 0.78 | 9% | 7% | $0.033 | 7.1 |

**每次优化只许改一处**，改完重跑，分数没涨就回滚并记"无效优化"。这条纪律比分数本身重要。

---

## 10. 通知策略

### 10.1 三类通知

| 类型 | 时机 | 内容 |
|---|---|---|
| 周报 | 每周一 09:00 | 完整周报（前 3 个风险项目 + 链接） |
| 失败 | run failed | 失败步骤 + 原因 + 手动补跑命令 |
| 降级 | 超预算 | 本周降级原因 + 简版周报 |

### 10.2 去重键

```
dedupe_key = f"{channel}:{kind}:{scope}:{bucket}"
```

- 周报：`feishu:report:2026-W49` → 同一周只推一次（重跑覆盖不重推）
- 失败：`feishu:fail:2026-W49:sync` → 同一类失败一天一次
- 项目告警：`feishu:repo:{repo_id}:danger:2026-W49` → 同一仓库同一风险 7 天内一次

**不去重的后果**：用户第一周就会关掉通知，产品当场死亡。这是本产品最容易被低估的设计点。

### 10.3 免打扰

- 默认 22:00–08:00 不推送，进队列，08:05 补发
- 免打扰期间的"失败"通知仍然发（失败是紧急的），但合并成一条

---

## 11. 部署与运维

### 11.1 目录结构

```
pulse/
├── app/
│   ├── main.py                  # FastAPI 入口，只做路由装配
│   ├── config.py                # pydantic-settings，启动校验
│   ├── db/
│   │   ├── schema.sql
│   │   ├── init_db.py
│   │   └── repo.py              # 仓储层：唯一可写 SQL 的地方
│   ├── github/
│   │   ├── client.py
│   │   └── sync.py
│   ├── rules/
│   │   ├── engine.py
│   │   └── rules.yaml
│   ├── report/
│   │   ├── service.py           # generate() —— v0.9/v1.0 的切换点
│   │   └── template.py
│   ├── agent/
│   │   ├── loop.py              # 手写循环
│   │   ├── state_machine.py
│   │   ├── budget.py
│   │   ├── context.py
│   │   ├── checkpoint.py
│   │   └── tools/
│   │       ├── registry.py
│   │       ├── repos.py
│   │       ├── activity.py
│   │       ├── health.py
│   │       ├── history.py
│   │       └── notify.py
│   ├── notify/
│   │   ├── feishu.py
│   │   └── dedupe.py
│   ├── web/
│   │   ├── templates/
│   │   └── static/
│   └── jobs/
│       └── cli.py
├── tests/
├── docs/
│   ├── adr/                     # 决策记录
│   ├── rule-backtest.md
│   └── eval-design.md
├── docker/
│   ├── Dockerfile
│   └── compose.yml
└── scripts/
    ├── backup.sh
    └── probe.sh
```

### 11.2 关键接口缝

**`report/service.py` 里的 `generate()` 是 v0.9 → v1.0 的唯一切换点。**

```python
def generate(repo_ids: list[int], week: str) -> Report:
    """v0.9: 一次性 LLM 调用；v1.0: agent loop。签名永远不变。"""
```

v0.9 就把它写成一个函数 + 一个 `ScriptGenerator` 实现；v1.0 加 `AgentGenerator`，在 config 里切换。**调用方一行不动**——这样 1 月你不会觉得在重写 12 月的东西。

### 11.3 定时任务

**用 systemd timer 或 cron 调 CLI，不用进程内 APScheduler。**

理由：进程重启不丢任务、多 worker 不会重复执行、手动补跑和定时跑走同一条代码路径、日志天然落在 journald 里。

```ini
# /etc/systemd/system/pulse-weekly.service
[Unit]
Description=Pulse weekly run
[Service]
Type=oneshot
WorkingDirectory=/opt/pulse
ExecStart=/usr/bin/docker compose run --rm app pulse run
```

```ini
# /etc/systemd/system/pulse-weekly.timer
[Timer]
OnCalendar=Mon 09:00
Persistent=true
[Install]
WantedBy=timers.target
```

### 11.4 容器

- 多阶段 Dockerfile：builder 装依赖编译 wheel，runtime 只拷贝产物，镜像 < 300MB
- 数据卷必须挂：`./data:/app/data`（SQLite 文件）
- `healthcheck` 打 `/healthz`，`restart: unless-stopped`
- 不用 root 运行

### 11.5 入口层（2C2G）

```caddyfile
pulse.example.com {
    reverse_proxy 10.0.0.2:8000
    encode gzip
}
```

Caddy 自动申请并续期证书，比 Nginx + certbot 少一半配置和一半故障点。

**独立探针**（关键：它必须独立于主站）：
```bash
# scripts/probe.sh  — 每 5 分钟跑一次
curl -fsS --max-time 10 https://pulse.example.com/healthz || \
  curl -fsS -X POST "$FEISHU_WEBHOOK" -d '{"msg_type":"text","content":{"text":"🔴 pulse 主站无响应"}}'
```

### 11.6 备份

- 每日 03:00：`sqlite3 pulse.db ".backup '/backup/pulse-$(date +%F).db'"`
- 保留 7 天，超期删除
- **每月做一次恢复演练**：把备份拷到 P104 上起一遍，确认能读
- 没演练过的备份等于没有备份

---

## 12. 非功能要求

| 项 | 目标 | 怎么验证 |
|---|---|---|
| 冷启动 | < 3s | `time docker compose up -d` 后 curl 首次响应 |
| 单次 run | < 90s，成本 < $0.05 | `pulse run` 输出耗时和 cost |
| 50 仓库全量同步 | 首次 < 10min，增量 < 2min | sync 日志 |
| 内存占用 | < 300MB（app 容器） | `docker stats` |
| 可用性 | 月度 ≥ 99% | uptime 打点统计 |
| 备份 | RPO 24h，RTO 30min | 恢复演练记录 |
| 日志 | 结构化 JSON，保留 14 天 | 抽查一条能否还原一次 run |

---

## 13. 已知限制（写进 README，面试会被问）

1. 单用户单进程，不支持横向扩展
2. 只监控 GitHub，不支持 GitLab / Gitee
3. 健康分是启发式的，不是"项目好不好"的客观度量
4. v0.9 的周报由一次性调用生成，没有工具调用能力，遇到异常数据会编
5. 通知只支持飞书 webhook，没有重试队列（失败即丢）
6. SQLite 在并发写场景下会锁表，超过 5 个并发写请求需要换 Postgres

---

## 14. 验收标准

### v0.9（12 月底）

- [ ] 公网 URL 可访问，HTTPS 正常，重启机器自动恢复
- [ ] 拉取 ≥ 20 个真实仓库，含归档 / fork / 空仓 / 超大仓，无崩溃
- [ ] 规则引擎输出分数 + 每条的命中理由
- [ ] 看板能看列表和详情，详情页能看到"为什么扣分"
- [ ] 周报能生成、存档、回看历史版本
- [ ] 飞书推送成功，同一周重跑不重推
- [ ] systemd timer 每周一 09:00 自动执行
- [ ] 连续 7 天 uptime 不中断
- [ ] 有 2 分钟演示视频
- [ ] 有 README（定位 / 架构 / 快速开始 / 取舍 / 限制）

### v1.0（1 月底）

- [ ] 手写 loop 跑通完整周报，无任何 agent 框架
- [ ] 5 个工具全部可用，工具描述写清"何时使用"
- [ ] 预算上限可触发，降级路径有产出
- [ ] 单步失败可跳过，连续 3 个失败整 run 标 failed
- [ ] `kill -9` 后能 resume，不重复调用已完成工具
- [ ] 事件流完整，看板能看到每一步的工具、耗时、token、结果
- [ ] 脚本版 vs agent 版成本对比表（含质量人工评分）
- [ ] 连续跑 10 次，失败率 ≤ 10%

### v1.5（2 月底）

- [ ] ≥ 50 个异构仓库无崩溃
- [ ] eval 100 条，有综合分 / 漏报率 / 误报率 / 平均成本
- [ ] 至少 3 组"改一处 → 重跑 → 分数变化"的对比记录
- [ ] 漏报率相对 v1.0 基线下降 ≥ 30%
- [ ] 树莓派终端可用：三色灯 + 蜂鸣器 + 断线重连
- [ ] RAG 作为工具接入，20 题答对 ≥ 15
- [ ] 成本优化有前后对比（目标降 30%）
- [ ] 技术文章已发布
- [ ] demo 视频 3 分钟
- [ ] 连续 8 周不缺周

---

## 15. 代码规范

- Python 3.11+，`ruff` + `black` + `pre-commit`
- 全部类型标注，`mypy --strict` 至少对 `app/` 通过
- 业务逻辑不写 `print`，用 `logging` + 结构化 JSON
- 每个模块一个职责，函数不超过 40 行
- 单测覆盖：规则引擎、GitHub 客户端、状态机、预算、去重（这五处是 bug 高发区）
- 提交信息：`type(scope): subject`，如 `feat(rules): 加 R2 节奏走弱`
- **不许在测试里 mock 掉被测对象自己**

---

## 16. 和模型结对开发的约定

### 16.1 上下文投喂顺序

```
第 1 层（每次必带）：§1 概述 + §2 术语 + §3 范围
第 2 层（写代码必带）：§5 数据模型 + §7 接口契约
第 3 层（当次任务）：对应章节 + 当前文件内容
```

**不要**把全文 + 整个仓库一次丢进去。模型在长上下文里会丢掉后面的约束，而且改错文件。

### 16.2 任务卡模板

每次只给模型一个**可验收单元**（对应执行表里的 D/A/E 编号）：

```markdown
## 任务：D05 健康分规则引擎

### 背景
见开发文档 §6.1。当前只有 repos/commits 表，数据已能拉到。

### 本步要做的
1. 实现 rules/engine.py，输入 (repo_id, week)，输出 score/level/hits
2. 规则参数从 rules/rules.yaml 读，不许硬编码
3. 每条 hit 必须带一句人话理由

### 不要做的
- 不要动 schema
- 不要加新依赖（yaml 已在依赖里）
- 不要写 Web 页面

### 完成标准
- `pytest tests/test_rules.py` 全绿，至少 5 个用例覆盖 3 种异常数据（空仓/单提交/未来时间）
- `pulse score --week 2026-W49 --json` 能输出结果

### 输出要求
改动文件清单 + 3 条关键决策 + 未完成项
```

### 16.3 三条硬规矩

1. **一次只给一个验收单元。** 给"把整个后端写完"的模型，产出一定是一坨无法验证的东西。
2. **要求它先说方案再写码。** 尤其是改 schema、加依赖、改接口签名这三件事，必须先说。
3. **不许它自己宣布"完成"。** 完成的定义是"验收命令跑通了"，不是"我写完了"。

### 16.4 常见坏 prompt 与改法

| 坏 | 为什么坏 | 改 |
|---|---|---|
| "帮我做一个 GitHub 项目监控系统" | 无边界，模型会自由发挥 | 给任务卡，一次一个 D 编号 |
| "优化一下这段代码" | 没有目标函数 | "把 sync.py 的 N+1 查询改成批量 upsert，保持接口不变" |
| "这个 bug 怎么修" | 没给复现 | 给报错栈 + 最小复现命令 + 期望行为 |
| "按最佳实践重构" | 最佳实践是复数 | 指明：只改分层，不改行为，测试必须全绿 |

### 16.5 让它自查的三句话

```
1. 你这次的改动，有没有碰到 schema、依赖、公共接口签名？如果有，先说明。
2. 有没有你"假设能跑但没验证"的地方？列出来。
3. 如果这段代码上线一周后出问题，最可能是什么原因？
```

第三句特别好用——它能逼模型说出自己代码的薄弱点，比"还有问题吗"有效十倍。

---

## 附录 A · 粘贴即用的项目上下文卡

> 开新对话时先粘这段，再粘任务卡。

```
项目：Pulse（脉搏）—— 每周给项目和 agent 量一次脉搏，快停了才叫你。
形态：FastAPI + SQLite(WAL) + Jinja2 看板 + CLI，Docker Compose 部署在 8G 云主机，
      入口是 2C2G 上的 Caddy，树莓派 3B 做三色灯终端。
数据：从 GitHub REST API 增量同步 repos/commits，按 5 条规则算 0-100 健康分，
      生成周报推送到飞书。
当前阶段：v0.9（脚本版）/ v1.0（手写 agent loop）/ v1.5（eval + 终端）。
硬约束：
- 不引入 agent 框架（LangChain 等），loop 必须手写
- 不用 K8s / Redis / 消息队列
- 时间一律存 UTC，展示才转本地
- SQL 只在 db/repo.py 里写
- report/service.py 的 generate() 签名不许改（这是版本切换点）
- 每次只做一个可验收单元，不跨模块改
输出要求：改动文件清单 + 关键决策 + 未验证的假设 + 未完成项
```

---

## 附录 B · 决策记录（ADR 摘要）

| # | 决策 | 理由 | 代价 |
|---|---|---|---|
| 1 | SQLite 而非 Postgres | 单用户、备份=复制文件、零运维 | 并发写上限低，超 5 并发要换 |
| 2 | systemd timer 而非进程内调度 | 重启不丢、不重复执行、可手动补跑 | 依赖宿主机配置，容器化时要注意 |
| 3 | 手写 loop 而非框架 | 可观测、可控成本、面试差异化 | 前两周慢，要自己处理工具协议 |
| 4 | Caddy 而非 Nginx+certbot | 3 行配置，自动续期 | 生态资料比 Nginx 少 |
| 5 | 历史回放 eval 而非人工造场景 | 数据免费、可复现、可回归 | 标注 12 周要花 4 小时 |
| 6 | 不找外部用户 | 省 2–3 周社交成本 | 简历少一个信号，用规模和时长补 |
| 7 | 只做周级节奏 | 周报比实时告警更符合"项目烂尾"的时间尺度 | 不适合需要分钟级响应的场景 |

---

*文档随代码演进。改 schema、改接口签名、改验收标准，必须同时更新本文档，否则下次给模型的上下文就是错的。*

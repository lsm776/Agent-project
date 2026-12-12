# 电商数仓智能问数 Agent

用自然语言向电商数仓提问，系统自动完成元数据检索、SQL 生成、校验修正与执行，并通过 SSE 把每一步进度流式返回前端。

例如输入「统计华北地区的销售总额」，系统会定位相关表、字段、指标与真实取值（如地区枚举值「华北」），生成 SQL 后在数仓中执行并返回结果。

[演示截图待补]

## 架构链路

```text
用户问题
  → 精确缓存查询（命中直接返回 SQL+结果，标注 cache_hit: exact）
  → 关键词抽取 (extract_keywords)
  → 字段召回 (recall_column, Qdrant)  ┐
  → 指标召回 (recall_metric, Qdrant)  ┤ 三路并行
  → 取值召回 (recall_value, MySQL)    ┘
  → 召回信息合并 (merge_retrieved_info)
  → 表过滤 (filter_table) / 指标过滤 (filter_metric)
  → 上下文补全 (add_extra_context)
  → SQL 生成 (generate_sql)
  → SQL 校验 (validate_sql: AST 安全校验 + EXPLAIN)
      ├─ 通过 → 执行 (run_sql，执行前再过一遍 AST 校验)
      └─ 失败 → SQL 修正 (correct_sql) → 回到校验重新校验（最多修正 2 次）
```

整条链路用 LangGraph 编排，每个节点职责单一，状态通过 State 传递，仓储与客户端通过 Runtime Context 注入。

## 关键设计

- **三路召回**：字段、指标走 Qdrant 向量检索；字段真实取值走 MySQL LIKE 参数化查询，参与召回的枚举字段在 `conf/meta_config.yaml` 用 `value_recall: true` 标记（地区、品类、品牌等）。维度枚举值数据量小，不上 Elasticsearch；取值召回失败时降级为空，不中断主链路。
- **SQL 安全**：`app/agent/sql_guard.py` 用 sqlglot 做 AST 校验，只放行单条 SELECT，拒绝写操作、多语句与 `SELECT INTO`，无 LIMIT 自动补、超限封顶 1000。校验与执行前各过一遍。
- **修正闭环**：EXPLAIN 校验失败进入修正节点，修正后回到校验节点重新校验，最多 2 次，仍不通过直接结束，绝不执行未通过校验的 SQL。
- **精确缓存**：问题规范化后 hash 精确命中，LRU + TTL（默认 600 秒、最多 256 条），只缓存成功结果。不做语义缓存——问数问题文本高度相似但 SQL 差一个条件结果就完全不同，误命中代价太高。
- **评测集**：`eval/` 下 18 条 case 与评测脚本，执行成功率自动统计、结果正确率人工判定，口径见 `eval/README.md`。

## 技术栈

- Agent 编排：LangGraph / LangChain
- 后端：FastAPI + SSE 流式输出，SQLAlchemy（asyncmy 异步驱动）
- 向量检索：Qdrant（字段、指标两个 collection 分开召回）
- 数据库：MySQL（元数据库 meta + 数仓 dw）
- SQL 解析：sqlglot
- 前端：React + Vite + Tailwind CSS，聊天式问数界面
- 部署：Docker Compose（MySQL + Qdrant）

## 目录结构

```text
app/
  agent/          LangGraph 图编排、各节点、SQL 安全校验 (sql_guard)
  api/            FastAPI 路由、依赖组装、生命周期
  clients/        MySQL / Qdrant / Embedding 客户端管理
  conf/           配置加载（app_config / meta_config）
  entities/       领域实体
  models/         ORM 模型
  prompt/         Prompt 加载
  repositories/   MySQL / Qdrant 仓储层
  scripts/        元数据知识库构建脚本
  services/       查询服务（含精确缓存）、元数据知识服务
prompts/          各节点 Prompt 模板
eval/             评测集（cases.yaml / run_eval.py）
tests/            单元测试（sql_guard / 精确缓存）
frontend/         React 前端
docker/           Docker Compose 与 MySQL 初始化 SQL
conf/             配置示例（config_example.yaml）与元数据配置（meta_config.yaml）
main.py           FastAPI 入口
```

## 本地运行

1. 启动依赖服务（MySQL + Qdrant）：

```bash
cd docker && docker compose up -d
```

2. 配置：复制 `conf/config_example.yaml` 为 `conf/app_config.yaml`，填入自己的数据库账号、Embedding 与 LLM 的 api_key / base_url / model。缓存段可选，不写用默认值。

3. 安装后端依赖并构建元数据知识库：

```bash
pip install -r requirements.txt
python -m app.scripts.build_meta_knowledge -c conf/meta_config.yaml
```

4. 启动后端：

```bash
uvicorn main:app --reload
```

接口为 `POST /api/query`，以 SSE 流式返回各节点进度与最终结果（结果含生成的 SQL，缓存命中时带 `cache_hit: exact`）。

5. 启动前端：

```bash
cd frontend && pnpm install && pnpm dev
```

## 测试与评测

```bash
pytest tests/          # 单元测试，不连数据库
python eval/run_eval.py  # 需后端已启动，输出 eval/report.md
```

## 已知限制

- 精确缓存为进程内内存缓存，多实例部署时各进程独立
- 演示截图 [待补]

# 医审星云 · 医保基金监管智能体 (EvidenceLens)

医保用药合规 AI 稽核 + 基金监管全流程闭环。覆盖竞赛「基金监管」六大方向：
**医保费用 AI 辅助审核 · 违规线索自动挖掘 · 欺诈骗保智能筛查 · DRG/DIP 监管 ·
新型欺诈防范 · 基金动态监测与风险研判**，串成「事前线索挖掘 → 事中稽核拦截 →
事后风险研判」监管闭环。

> 架构文档：[需求文档](需求文档.md) · [架构设计](架构设计.md) ·
> [生产架构演进方案](生产架构演进方案.md)（P0–P17 已全部实现，见其 §四·五 实现状态对照）

---

## 设计原则：双模，零依赖也能跑

每个生产后端都是**可选开关**，默认是零依赖的 MVP 形态，生产形态一行环境变量切换：

| 能力 | 默认（MVP） | 生产 | 开关 |
|---|---|---|---|
| 存储 | JSON 文件 | PostgreSQL + pgvector | `STORE_BACKEND=postgres` |
| 事件总线 | 进程内 | Redis Streams | `EVENT_BUS_BACKEND=redis` |
| 批量 | asyncio | Celery worker | `BATCH_BACKEND=celery` |
| 语义飞轮 | 关 / 哈希嵌入 | pgvector + 真实嵌入 API | `RAG_ENABLED=true` `EMBEDDING_PROVIDER=api` |
| 对象存储 | 本地 FS | S3 / MinIO | `OBJECT_STORE_BACKEND=s3` |
| 认证 | 关（匿名 admin） | JWT + RBAC | `AUTH_ENABLED=true` |
| 大模型 | 规则引擎兜底 | DeepSeek/Claude | `AGENT_MODE=llm` + `LLM_API_KEY` |

---

## 快速开始

### 1) MVP 模式（零基础设施，任何环境）

```bash
cd mvp
pip install -r requirements.txt
AGENT_MODE=mock KNOWS_MODE=mock uvicorn app.main:app --port 8000   # 后端
cd ../frontend && npm install && npm run dev                        # 前端 :3000
```

### 2) 生产后端（PG + Redis，应用在宿主机）

```bash
docker compose up -d                       # 起 PG(5433) + Redis(6380)
cd mvp && STORE_BACKEND=postgres EVENT_BUS_BACKEND=redis RAG_ENABLED=true \
  uvicorn app.main:app --port 8000
```

### 3) 一键全栈（容器）

```bash
docker compose --profile app up -d --build                 # + api + worker + minio
docker compose --profile app --profile obs up -d --build   # 再加 Prometheus + Grafana
```
- 前端 http://localhost:3000 · API http://localhost:8000 · Grafana http://localhost:3001 (admin/admin)
- Prometheus http://localhost:9090 · MinIO 控制台 http://localhost:9001 (minioadmin/minioadmin)
- 生产 schema 用 Alembic：`AUTO_CREATE_TABLES=false` 后 `cd mvp && alembic upgrade head`

---

## 答辩演示脚本（约 6 分钟）

1. **单笔稽核**：贴自然语言处方 → 秒出违规清单 + KnowS 循证依据 + 右栏**相似历史判例（pgvector 飞轮）**。
2. **基金监管 › 全流程闭环**：「运行全流程」→ 事前/事中/事后三段亮起；逐 tab：线索挖掘、骗保筛查、
   **DRG/DIP 监管（DRG 看 CMI 权重、DIP 看分值结余，两表并列）**、基金风险预警、规则自进化(F12)。
3. **风险画像**：选机构 → **转诊/回流网络**多跳链路（PG 递归 CTE）。
4. **态势洞察**：区域热力图 + **实时预警流**（现场触发一笔稽核，看事件经 WebSocket 秒级弹出）。
5. **系统运维**：4 个 Agent 编排 + 报告归档对象存储 + Grafana/Prometheus。

演示账号（`AUTH_ENABLED=true` 时）：`admin/admin123` · `auditor/audit123` · `inspector/inspect123` · `analyst/analyst123`

---

## 关键端点

| 端点 | 说明 |
|---|---|
| `POST /api/v1/audit/from-text` `/from-structured` | 单笔稽核（分级路由→违规清单+证据链） |
| `POST /api/v1/batch/run-golden` `/upload` | 批量稽核（inprocess / Celery） |
| `POST /api/v1/regulation/{leads/mine,fraud/scan,drg/audit,dip/audit,risk/assess}` | F9–F13 监管检测 |
| `POST /api/v1/regulation/detect-all` | 统一检测器契约（注册表全跑） |
| `GET  /api/v1/regulation/graph/referral?org=&hops=` | 转诊/回流链（递归 CTE） |
| `GET  /api/v1/dashboard/similar/{case_id}` | 相似历史判例（pgvector 飞轮） |
| `GET  /api/v1/dashboard/feed` · `WS /api/v1/ws/alerts` | 态势事件流（轮询 / 实时推送） |
| `POST /api/v1/auth/login` · `GET /auth/me` `/agents` | 认证 / 多 Agent 注册表 |
| `POST /api/v1/reports/audit/{id}/archive` · `GET /files/{key}` | 报告归档对象存储 / 取回 |
| `GET  /metrics` · `/health` | Prometheus 指标 / 健康检查 |

---

## 测试

```bash
cd mvp && python -m unittest discover tests     # 后端全套（零基础设施）
cd frontend && npm run build                     # 前端 tsc + vite build
```

---

## Roadmap（尚未做的生产硬化）

功能与六大监管方向已完整。生产硬化进展：

- ✅ **多副本一致性**：限流计数 Redis 共享（`RATE_LIMIT_REDIS=true`）；WebSocket 每副本 Redis 广播
- ✅ **TLS**：K8s ingress 已配 cert-manager 自动签发（集群需装 cert-manager + ClusterIssuer）
- ✅ **真实语义嵌入**：`APIEmbedder`（OpenAI 兼容），`EMBEDDING_PROVIDER=api` + key 即用
- ✅ **CI**：后端 unittest + 前端 build（`.github/workflows/ci.yml`）
- ✅ **持久事件投递**：`DurableConsumer` 消费组(XREADGROUP)实现至少一次 + 崩溃重放 + 死信(DLQ)；广播总线仍管实时 feed
- ✅ **DIP 真实病种分值**：结算含 `dip_score`/`dip_payment_cny`，分值密度检测不再用 DRG 权重代理
- ✅ **可观测性**：OTel 追踪(FastAPI 自动埋点) + Sentry 错误上报 + Loki/Promtail 日志聚合（`requirements-obs.txt` opt-in，默认无依赖 no-op）
- ✅ **前端单测**：vitest（api 逻辑）入 CI；Playwright E2E 骨架 opt-in
- ✅ **外部密钥**：`k8s/secrets/` 提供 External Secrets(ESO) + Sealed Secrets 两套清单与命令；真跑需集群装对应 controller

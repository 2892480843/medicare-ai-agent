from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore",
    )

    knows_mode: str = "live"

    knows_api_base: str = "https://api.nullht.com/v1"
    knows_api_keys: str = ""
    knows_qps_per_key: int = 10
    knows_timeout_seconds: int = 30

    llm_provider: str = "anthropic"
    llm_model: str = "deepseek-chat"
    llm_api_key: str = ""
    # Base URL for the LLM endpoint. Set to DeepSeek's Anthropic-compatible
    # endpoint (https://api.deepseek.com/anthropic) to use DeepSeek; leave empty
    # to use the default Anthropic API (Claude).
    llm_base_url: str = "https://api.deepseek.com/anthropic"
    llm_max_tokens: int = 4096

    # —— OCR（图片识别 / 视觉）——
    # 「OCR 上传」走这里：单独指向一个支持图片输入的 DeepSeek 视觉/OCR 模型，
    # 与文本模型 llm_model 解耦（“调用不同的 DeepSeek”）。走 OpenAI 兼容接口。
    # 按你的实际接入改（OCR_MODEL / OCR_BASE_URL / OCR_API_KEY 环境变量）：
    #   · DeepSeek 官方视觉(V4 多模态) → base_url=https://api.deepseek.com/v1，model=deepseek-v4-flash 或 deepseek-v4-pro
    #   · DeepInfra 托管(专用 OCR)     → base_url=https://api.deepinfra.com/v1/openai，model=deepseek-ai/DeepSeek-OCR
    #   · 自托管 vLLM/Ollama(可离线)   → base_url=http://host:port/v1，model=deepseek-ocr
    # 确切可用模型名以 GET {base_url}/models 为准（不同账号/区域可能不同）。
    ocr_model: str = "deepseek-v4-flash"
    ocr_base_url: str = "https://api.deepseek.com/v1"
    ocr_api_key: str = ""  # 留空则回退到 llm_api_key

    # Audit engine selection: "llm" (default, needs LLM key) | "mock" (rule engine, no key)
    agent_mode: str = "llm"
    # When True, the LLM orchestrator falls back to the rule engine on LLMError
    # (e.g. missing/invalid key), so a single audit never aborts.
    llm_fallback_to_rules: bool = True
    # When True, the LLM orchestrator unions deterministic rule-engine findings
    # into its output (ensemble for recall). The rule engine is silent on
    # compliant cases, so this lifts recall without adding false positives.
    merge_rule_engine: bool = True
    # When True, RCT/clinical-trial evidence (KnowS search_trial) is pulled for
    # off_label_use / lack_of_evidence hypotheses. Evidence-source ablation toggle
    # for A/B testing trial evidence's effect on precision.
    enable_trial_evidence: bool = True

    redis_url: str = "redis://localhost:6380/0"
    cache_ttl_seconds: int = 86400

    # ── Storage backend (P0) ──────────────────────────────────
    # "json" (default, zero-infra MVP) | "postgres" (SQLAlchemy async, needs PG)
    store_backend: str = "json"
    audit_store_path: str = "audit_store.json"
    database_url: str = (
        "postgresql+asyncpg://eluser:elpass@localhost:5433/evidencelens"
    )
    db_echo: bool = False
    # dev convenience: create tables on startup. Set false in production and
    # manage schema with Alembic (`alembic upgrade head`) — P9.
    auto_create_tables: bool = True

    # ── Object storage (P9) — report PDFs / 病历 大文件 ──────────
    object_store_backend: str = "local"   # local | s3
    object_store_path: str = "object_store"
    s3_bucket: str = "evidence-lens"
    s3_endpoint: str = ""                  # 留空=AWS；MinIO 填 http://minio:9000
    s3_region: str = ""
    s3_access_key: str = ""                # MinIO 默认 minioadmin
    s3_secret_key: str = ""

    # ── Event bus (P0/P1) ─────────────────────────────────────
    # "memory" (default, in-process) | "redis" (Redis Streams, cross-process)
    event_bus_backend: str = "memory"

    # ── Batch execution (P1) ──────────────────────────────────
    # "inprocess" (default, asyncio task) | "celery" (Redis broker workers;
    # requires STORE_BACKEND=postgres + EVENT_BUS_BACKEND=redis for shared state)
    batch_backend: str = "inprocess"

    # ── Semantic flywheel (P3, needs STORE_BACKEND=postgres + pgvector) ──
    rag_enabled: bool = False          # 开启后新案例注入 Top-K 相似历史判例 few-shot
    embedding_provider: str = "hashing"  # hashing(默认,零依赖) | api(OpenAI 兼容 /embeddings, 真语义)
    embedding_dim: int = 256           # api 模式须匹配模型维度(如 text-embedding-3-small=1536)并重建索引
    rag_top_k: int = 3
    # 真实语义嵌入 (EMBEDDING_PROVIDER=api)：任意 OpenAI 兼容 /embeddings 服务
    embedding_api_base: str = "https://api.openai.com/v1"
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"

    # ── Decision routing (P0) ─────────────────────────────────
    # "ensemble" (default, proven recall: LLM ∪ rule-engine) |
    # "rule_first" (规则命中即短路返回, 未命中才上 Agent — 演进方案 §3.0)
    decision_mode: str = "ensemble"

    # ── Auth / RBAC (P6) ──────────────────────────────────────
    auth_enabled: bool = True          # 全量鉴权：所有端点需 Bearer token（测试经 conftest 自动关闭）
    jwt_secret: str = "dev-insecure-change-me"
    jwt_expire_minutes: int = 480

    # ── Resilience (P2) ───────────────────────────────────────
    breaker_fail_max: int = 5          # 连续失败 N 次后熔断
    breaker_reset_timeout: int = 30    # 熔断后半开探测间隔(秒)
    audit_timeout_seconds: int = 15    # 单笔稽核总超时预算 (PRD P95)
    rate_limit_per_minute: int = 120   # API 限流 (slowapi)
    rate_limit_enabled: bool = True    # 可关掉以便压测/调试
    rate_limit_redis: bool = False     # True=限流计数走 Redis(多副本共享)，False=进程内

    log_level: str = "INFO"

    # ── Observability extras (P25) — 全部默认关；需 pip install -r requirements-obs.txt ──
    otel_enabled: bool = False          # FastAPI 分布式追踪 (OpenTelemetry)
    otel_service_name: str = "evidence-lens-api"
    otel_exporter_otlp_endpoint: str = ""  # 空=控制台导出(dev)；填 http://otel-collector:4318/v1/traces
    sentry_dsn: str = ""                 # 填 DSN 即开启错误上报
    sentry_traces_sample_rate: float = 0.1
    sentry_environment: str = "production"

    @property
    def knows_key_list(self) -> list[str]:
        return [k.strip() for k in self.knows_api_keys.split(",") if k.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

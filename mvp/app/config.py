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

    # Audit engine selection: "llm" (default, needs LLM key) | "mock" (rule engine, no key)
    agent_mode: str = "llm"
    # When True, the LLM orchestrator falls back to the rule engine on LLMError
    # (e.g. missing/invalid key), so a single audit never aborts.
    llm_fallback_to_rules: bool = True
    # When True, the LLM orchestrator unions deterministic rule-engine findings
    # into its output (ensemble for recall). The rule engine is silent on
    # compliant cases, so this lifts recall without adding false positives.
    merge_rule_engine: bool = True

    redis_url: str = "redis://localhost:6379/0"
    cache_ttl_seconds: int = 86400

    audit_store_path: str = "audit_store.json"

    log_level: str = "INFO"

    @property
    def knows_key_list(self) -> list[str]:
        return [k.strip() for k in self.knows_api_keys.split(",") if k.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

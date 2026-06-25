"""Multi-Agent registry (架构 §2.1④ / P9).

The system already runs four functional agents; this formalizes them as named,
introspectable specs (capabilities unchanged) so the workbench / answer doc can
enumerate them and each can evolve independently. Exposed at GET /api/v1/agents.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class AgentSpec:
    name: str
    role: str          # 中文展示名
    input: str
    output: str
    entrypoint: str    # 能力所在的模块/调用点


AGENTS: list[AgentSpec] = [
    AgentSpec(
        "audit", "稽核 Agent", "单笔处方", "违规清单 + 证据链",
        "app.services.decision.router:DecisionRouter.audit",
    ),
    AgentSpec(
        "risk", "风险研判 Agent", "结算数据", "线索 / 风险标记",
        "app.services.regulation.contract:run_detectors",
    ),
    AgentSpec(
        "report", "报告 Agent", "稽核结果", "PDF / HTML 报告",
        "app.services.report.pdf_render:render_pdf_bytes",
    ),
    AgentSpec(
        "chat", "对话 Agent", "自然语言问题 + 数据上下文", "流式回答",
        "app.services.agent.copilot:build_data_context",
    ),
]


def list_agents() -> list[dict]:
    return [asdict(a) for a in AGENTS]


def get_agent(name: str) -> AgentSpec | None:
    return next((a for a in AGENTS if a.name == name), None)

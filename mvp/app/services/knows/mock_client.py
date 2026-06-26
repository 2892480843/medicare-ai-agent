"""Mock KnowS client returning canned evidence for the 5 demo cases.

Set KNOWS_MODE=mock to enable. Useful when you don't have live KnowS API keys
but still want to demo the full Agent pipeline (you still need an LLM key).
"""
from app.core.logger import logger
from app.models.evidence import Evidence, EvidenceSource


def _mk(source: EvidenceSource, title: str, snippet: str, url: str = "", score: float = 0.95) -> Evidence:
    return Evidence(
        source=source, title=title, snippet=snippet,
        url=url or None, relevance=score, raw={"mock": True},
    )


DRUG_LABEL_FIXTURES: list[tuple[str, Evidence]] = [
    ("二甲双胍", _mk(
        "drug_label",
        "二甲双胍片说明书（国药准字H20023370）",
        "【适应症】2型糖尿病，单用饮食控制不满意者。【用法用量】口服，开始一次0.25g，"
        "一日2-3次，餐时或餐后服用，最大日剂量2g。【禁忌】eGFR<30 mL/min/1.73㎡的肾功能严重不全。"
        "【注意事项】eGFR 30-45者需减量，并加强肾功能监测，警惕乳酸酸中毒。",
        "https://mock.nmpa.gov.cn/metformin",
    )),
    ("阿奇霉素", _mk(
        "drug_label",
        "阿奇霉素片说明书",
        "【适应症】由敏感菌所致的感染：化脓性链球菌引起的急性咽炎、急性扁桃体炎；"
        "敏感菌引起的鼻窦炎、急性中耳炎、急性支气管炎、慢性支气管炎急性发作。"
        "本品不适用于病毒感染。",
    )),
    ("辛伐他汀", _mk(
        "drug_label",
        "辛伐他汀片说明书",
        "【禁忌】禁与下列CYP3A4强抑制剂联用：伊曲康唑、酮康唑、HIV蛋白酶抑制剂、"
        "红霉素、克拉霉素、泰利霉素，合用可使本品血药浓度显著升高，"
        "增加肌病、横纹肌溶解风险。",
    )),
    ("红霉素", _mk(
        "drug_label",
        "红霉素肠溶片说明书",
        "【药物相互作用】红霉素为CYP3A4强抑制剂，与辛伐他汀、洛伐他汀联用可使他汀"
        "血药浓度升高数倍，增加肌病及横纹肌溶解风险，应避免联用。",
    )),
    ("培哚普利", _mk(
        "drug_label",
        "培哚普利片说明书",
        "【禁忌】1. 妊娠中晚期使用ACEI可致胎儿肾损伤、羊水过少、肺发育不良甚至胎儿死亡。"
        "计划妊娠或确认妊娠者应立即停用并换用其他降压药。2. 双侧肾动脉狭窄。",
    )),
    ("阿莫西林", _mk(
        "drug_label",
        "阿莫西林胶囊说明书",
        "【适应症】适用于敏感菌（不产β-内酰胺酶菌株）所致：1. 溶血性链球菌、肺炎链球菌、"
        "葡萄球菌或流感嗜血杆菌所致的耳、鼻、喉部感染；2. 急性扁桃体炎、咽炎、"
        "化脓性扁桃体炎等上呼吸道细菌感染。",
    )),
    ("缬沙坦", _mk(
        "drug_label",
        "缬沙坦胶囊说明书",
        "【适应症】原发性高血压。【用法用量】通常推荐剂量为80mg每日一次，"
        "如血压控制不佳可增至160mg每日一次，最大剂量160mg/日。",
    )),
]


GUIDE_FIXTURES: list[tuple[list[str], Evidence]] = [
    (["上呼吸道感染", "感冒", "病毒"], _mk(
        "guide",
        "急性上呼吸道感染抗菌药物合理使用专家共识（2022）",
        "急性上呼吸道感染70-80%为病毒感染，无指征不应使用抗菌药物。"
        "仅在明确合并细菌感染（如化脓性扁桃体炎、急性中耳炎等）时方可使用抗生素。",
    )),
    (["糖尿病", "E11"], _mk(
        "guide",
        "中国2型糖尿病防治指南（2020版）",
        "二甲双胍为2型糖尿病一线首选用药。eGFR 45-59 mL/min/1.73㎡需减量至最大1500mg/日，"
        "eGFR 30-45应进一步减量至最大1000mg/日，eGFR<30 mL/min禁用。",
    )),
    (["妊娠期高血压", "孕"], _mk(
        "guide",
        "妊娠期高血压疾病诊治指南（2020）",
        "妊娠期高血压患者禁用ACEI（普利类）和ARB（沙坦类），可致胎儿严重畸形和死亡。"
        "一线降压药物推荐：拉贝洛尔、硝苯地平、甲基多巴。",
    )),
    (["扁桃体炎"], _mk(
        "guide",
        "急性扁桃体炎诊断与治疗指南",
        "急性化脓性扁桃体炎多由化脓性链球菌引起，首选口服青霉素或阿莫西林，疗程10天。"
        "青霉素过敏者可选用大环内酯类。",
    )),
    (["高血压", "I10"], _mk(
        "guide",
        "中国高血压防治指南（2018年修订版）",
        "5类降压药物（ACEI、ARB、CCB、利尿剂、β受体阻滞剂）均可作为初始治疗选择。"
        "ARB（缬沙坦80-160mg qd等）适用于多数高血压患者，尤其合并糖尿病、心衰、肾病者。",
    )),
]


PAPER_FIXTURES: list[tuple[list[str], Evidence]] = [
    (["辛伐他汀", "红霉素", "simvastatin", "erythromycin"], _mk(
        "paper_en",
        "Pharmacokinetic interaction of simvastatin with erythromycin (Lancet, 2010)",
        "Co-administration of erythromycin with simvastatin increased AUC of simvastatin acid "
        "by 6.2-fold and Cmax by 3.4-fold, significantly raising risk of myopathy and rhabdomyolysis. "
        "Concomitant use is contraindicated.",
        score=0.92,
    )),
]


def _match(query: str, fixtures, kind: str) -> list[Evidence]:
    """Substring-based matching for mock fixtures."""
    out: list[Evidence] = []
    for keys_or_key, ev in fixtures:
        keys = keys_or_key if isinstance(keys_or_key, list) else [keys_or_key]
        if any(k in query for k in keys):
            out.append(ev)
    if out:
        logger.debug(f"[mock-knows] {kind} hit {len(out)} for query={query[:40]!r}")
    return out


class MockKnowsClient:
    """Drop-in replacement for KnowsClient with canned fixtures."""

    def __init__(self):
        logger.info("[MockKnowsClient] active — KnowS API calls return canned fixtures")

    async def aclose(self):
        return None

    async def search_drug_label(self, drug: str, query: str | None = None) -> list[Evidence]:
        return _match(drug, DRUG_LABEL_FIXTURES, "drug_label")

    async def search_guide(self, query: str, limit: int = 5) -> list[Evidence]:
        return _match(query, GUIDE_FIXTURES, "guide")

    async def search_paper_en(self, query: str, limit: int = 10) -> list[Evidence]:
        return _match(query, PAPER_FIXTURES, "paper_en")

    async def search_paper_cn(self, query: str, limit: int = 10) -> list[Evidence]:
        return _match(query, PAPER_FIXTURES, "paper_cn")

    async def search_trial(self, query: str, limit: int = 5) -> list[Evidence]:
        return []

    async def search_meeting(self, query: str, limit: int = 5) -> list[Evidence]:
        return []

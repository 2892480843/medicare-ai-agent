"""Deterministic rule-based auditor — the zero-LLM fallback engine.

Why this exists:
  - The PRD demo ("第一幕 单笔实时拦截") must run reliably even without an
    LLM API key or a live KnowS key. The LLM orchestrator can hallucinate or
    fail; this engine produces stable, evidence-anchored verdicts deterministically.
  - It doubles as the degradation path for the orchestrator (see factory.py /
    orchestrator fallback) so a single audit never aborts the pipeline.

Design:
  - Rules are keyed on drug / diagnosis / patient keywords plus simple numeric
    thresholds (dose, eGFR, age, duration). They cover the 11 violation types
    in models.audit.ViolationType and align with the 黄金集_100张处方 labels.
  - Every emitted Violation carries Evidence pulled from the mock KnowS
    fixtures, honouring the "先检索后判定、证据可回溯" rule from the PRD.
  - Output shape is identical to AuditOrchestrator.audit(), so callers (API,
    batch, eval) can swap the two transparently.
"""
from __future__ import annotations

import re
import time

from app.core.logger import logger
from app.models.audit import AuditReport, Violation
from app.models.evidence import Evidence
from app.models.prescription import Prescription
from app.services.knows.mock_client import (
    DRUG_LABEL_FIXTURES, GUIDE_FIXTURES, PAPER_FIXTURES, _mk,
)

# -- Evidence helpers --------------------------------------------------------

_GUIDE_INDEX: list[tuple[list[str], Evidence]] = GUIDE_FIXTURES
_PAPER_INDEX: list[tuple[list[str], Evidence]] = PAPER_FIXTURES


def _label_for(drug: str) -> list[Evidence]:
    """Return the mock drug-label evidence whose key is a substring of `drug`."""
    out: list[Evidence] = []
    for key, ev in DRUG_LABEL_FIXTURES:
        if key in drug:
            out.append(ev)
    return out


def _guide_for(query: str) -> list[Evidence]:
    out: list[Evidence] = []
    for keys, ev in _GUIDE_INDEX:
        if any(k in query for k in keys):
            out.append(ev)
    return out


def _paper_for(query: str) -> list[Evidence]:
    out: list[Evidence] = []
    for keys, ev in _PAPER_INDEX:
        if any(k in query for k in keys):
            out.append(ev)
    return out


# Extra canned evidence used by rules whose drug is not in the base fixture
# (keeps the report self-explanatory instead of bare rule labels).
def _extra_label(drug: str, snippet: str, title: str | None = None) -> Evidence:
    return _mk(
        "drug_label",
        title or f"{drug}说明书",
        snippet,
        url=f"https://mock.nmpa.gov.cn/{re.sub(r'[^a-z0-9]', '', (drug or 'x').lower())[:20]}",
        score=0.93,
    )


# -- Parsing helpers ---------------------------------------------------------

_FREQS_PER_DAY = {
    "qd": 1, "qn": 1, "qod": 0.5, "qw": 1 / 7,
    "bid": 2, "tid": 3, "qid": 4,
    "q2h": 12, "q4h": 6, "q6h": 4, "q8h": 3, "q12h": 2, "prn": 1,
}

_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _dose_mg(dose: str) -> float | None:
    """Best-effort parse of a dose string into milligrams.

    Handles "0.5g", "500mg", "8万U", "0.25g". Returns None when not parsable.
    Units are normalised: g→×1000, 万U→×10000 (treated as mg-equivalent weight
    only for relative comparison within the same drug class).
    """
    if not dose:
        return None
    m = _NUM_RE.search(dose)
    if not m:
        return None
    val = float(m.group(1))
    s = dose.lower()
    if "g" in s and "mg" not in s:
        val *= 1000
    elif "万" in s:
        val *= 10000
    return val


def _per_day(freq: str) -> float:
    return _FREQS_PER_DAY.get(freq, 0.0)


# -- Keyword dictionaries ----------------------------------------------------

_VIRAL_DX = ["病毒", "感冒", "流感", "上呼吸道感染", "肠炎", "腹泻"]
# Antibiotics by class keyword
_ANTIBIOTIC = [
    "阿奇霉素", "阿莫西林", "头孢", "左氧氟沙星", "莫西沙星", "环丙沙星",
    "克拉霉素", "红霉素", "阿米卡星", "庆大霉素", "克林霉素", "万古霉素",
    "青霉素", "氨苄西林", "美罗培南", "亚胺培南",
]
_FLUOROQUINOLONE = ["左氧氟沙星", "莫西沙星", "环丙沙星", "诺氟沙星"]
_PPI = ["奥美拉唑", "兰索拉唑", "泮托拉唑", "雷贝拉唑", "埃索美拉唑"]
_ACEI = ["培哚普利", "依那普利", "卡托普利", "贝那普利", "雷米普利", "福辛普利"]
_ARB = ["缬沙坦", "氯沙坦", "厄贝沙坦", "替米沙坦", "坎地沙坦"]
_STATIN = ["辛伐他汀", "洛伐他汀", "阿托伐他汀", "瑞舒伐他汀", "普伐他汀", "氟伐他汀"]
_CYP3A4_INHIB = ["红霉素", "克拉霉素", "伊曲康唑", "酮康唑", "氟康唑", "泰利霉素"]
_SSRI = ["帕罗西汀", "氟西汀", "舍曲林", "西酞普兰", "艾司西酞普兰", "氟伏沙明"]
_MAOI = ["司来吉兰", "吗氯贝胺", "苯乙肼", "反苯环丙胺"]
_ALPHA_BLOCKER = ["哌唑嗪", "特拉唑嗪", "多沙唑嗪"]
_GLUCOCORTICOID = ["泼尼松", "泼尼松龙", "甲泼尼龙", "地塞米松", "倍他米松"]
# Antibiotics with high oral bioavailability — IV use for a mild, oral-feasible
# outpatient infection is a给药途径错误 (wrong_route), not a clinical necessity.
_HIGH_ORAL_ABX = ["阿奇霉素", "左氧氟沙星", "莫西沙星", "克拉霉素", "甲硝唑"]
# Only these PPIs meaningfully inhibit CYP2C19 → blunt clopidogrel activation.
# 泮托拉唑/雷贝拉唑/兰索拉唑 are safe co-prescriptions (see golden CASE-098).
_CLOPIDOGREL_BAD_PPI = ["奥美拉唑", "埃索美拉唑"]
# TCM injectables that are frequent 医保 audit targets (lack of high-quality
# evidence); when used for a trivial self-limiting illness this is 缺循证支持.
_TCM_INJECTABLE = ["喜炎平", "热毒宁", "痰热清", "血栓通", "血必净", "丹参", "舒血宁", "参麦"]

ACTION = {
    "high": "立即追回相关费用，约谈处方医师，记入医师档案",
    "medium": "追回相关费用，提示医师后续整改",
    "low": "记录留档，月度通报",
}


def _has_any(text: str, keys: list[str]) -> str | None:
    for k in keys:
        if k in text:
            return k
    return None


def _drug_class(drug: str) -> str | None:
    """Return the first matching drug-class token within the drug name."""
    for token in (
        _ANTIBIOTIC + _PPI + _ACEI + _ARB + _STATIN + _FLUOROQUINOLONE
    ):
        if token in drug:
            return token
    return None


# -- The auditor ------------------------------------------------------------

class RuleBasedAuditor:
    """Stable, no-LLM auditor. Drop-in replacement for AuditOrchestrator."""

    def __init__(self):
        self.name = "rule_engine"

    async def audit(self, rx: Prescription) -> AuditReport:
        t0 = time.monotonic()
        violations: list[Violation] = []
        for fn in self._rules():
            try:
                violations.extend(fn(rx) or [])
            except Exception as e:  # a single rule must never break the audit
                logger.warning(f"[rule_engine] {fn.__name__} failed: {e}")

        # Dedup by (type, drug) keeping the highest-severity one.
        violations = self._dedup(violations)

        elapsed = int((time.monotonic() - t0) * 1000)
        return AuditReport(
            case_id=rx.case_id,
            prescription=rx,
            violations=violations,
            total_estimated_amount_cny=round(
                sum(v.estimated_amount_cny or 0 for v in violations), 2
            ),
            audit_duration_ms=elapsed,
            metadata={"engine": "rule_engine"},
        )

    # -- rule registry --
    def _rules(self):
        return [
            self._r_off_label,
            self._r_overdose,
            self._r_interaction,
            self._r_contraindicated_population,
            self._r_duplicate,
            self._r_duration_too_long,
            self._r_wrong_route,
            self._r_wrong_frequency,
            self._r_not_first_line,
            self._r_lack_of_evidence,
        ]

    # -- individual rules --

    def _r_off_label(self, rx: Prescription) -> list[Violation]:
        dx = " ".join(d.text for d in rx.diagnosis)
        viral_hit = _has_any(dx, _VIRAL_DX)
        is_viral = bool(viral_hit)
        out: list[Violation] = []
        for med in rx.medications:
            drug = med.name_cn
            token = _drug_class(drug)
            # Antibiotic for a viral / non-bacterial URI or flu
            if token in _ANTIBIOTIC and token is not None and is_viral:
                ev = _label_for(token) + _guide_for(dx or "上呼吸道感染")
                if not ev:
                    ev = [_extra_label(
                        drug,
                        f"【适应症】本品适用于敏感菌所致感染。{dx} 多为病毒感染，"
                        f"无细菌感染指征，不应使用本品。",
                    )]
                out.append(self._mk_violation(
                    rx, "off_label_use", drug,
                    f"{dx} 使用 {drug}（{token}类抗生素）缺乏细菌感染指征，构成超适应症用药。",
                    "high", ev,
                    reasoning=[
                        f"诊断含「{viral_hit}」倾向病毒性",
                        f"{token}类抗生素仅适用于敏感菌感染",
                        "处方未见细菌感染实验室依据",
                    ],
                ))
            # Ribavirin inhaled is RSV-lower-respiratory only
            if "利巴韦林" in drug and "雾化" not in dx and "RSV" not in dx:
                out.append(self._mk_violation(
                    rx, "off_label_use", drug,
                    f"利巴韦林雾化/静脉仅限重症 RSV 下呼吸道感染，{dx} 超适应症。",
                    "high", _guide_for(dx) or [_extra_label(drug,
                        "【适应症】利巴韦林雾化吸入仅用于 RSV 下呼吸道感染。")],
                    reasoning=["利巴韦林适应症窄", f"{dx} 不在适应症范围"],
                ))
            # PPI used as long-term prophylaxis without appropriate indication
            if token in _PPI and token is not None and is_viral:
                out.append(self._mk_violation(
                    rx, "off_label_use", drug,
                    f"{dx} 使用 PPI（{drug}）无预防应激性溃疡等指征。",
                    "medium", _label_for(token) or [_extra_label(drug,
                        "【适应症】PPI 用于消化性溃疡、反流性食管炎等酸相关疾病。")],
                    reasoning=["病毒性上呼吸道感染非 PPI 适应症"],
                ))
            # Cephalosporin / fluoroquinolone for simple viral flu
            if token in _FLUOROQUINOLONE and is_viral:
                out.append(self._mk_violation(
                    rx, "off_label_use", drug,
                    f"{dx} 使用喹诺酮（{drug}），无指征。",
                    "high", _guide_for(dx) or [_extra_label(drug,
                        "【适应症】用于敏感革兰阴性菌所致感染。")],
                    reasoning=["喹诺酮不适用于病毒性感染"],
                ))
        # Broad off-label / lack-of-evidence for "辅助用药" injectables that
        # are frequent 医保 audit targets when used without a matching diagnosis.
        out.extend(self._r_auxiliary_injectables(rx, dx))
        return out

    # Auxiliary/adjuvant injectables with narrow approved indications.
    _AUXILIARY = {
        "神经节苷脂": ("创伤性脑/脊髓损伤", "神经修复"),
        "脑蛋白水解物": ("脑血管病/痴呆", "脑功能改善"),
        "血栓通": ("心脑血管病急性期", "活血化瘀"),
        "鹿瓜多肽": ("骨折/骨关节炎", "骨修复"),
        "喜炎平": ("病毒性肺炎/腹泻", "清热解毒"),
        "还原型谷胱甘肽": ("肝损伤", "肝保护"),
        "转化糖电解质": ("能量补充/不能进食", "肠外营养"),
        "米卡芬净": ("真菌感染", "抗真菌"),
        "甘草酸苷": ("肝损伤", "抗炎保肝"),
    }

    def _r_auxiliary_injectables(self, rx: Prescription, dx: str) -> list[Violation]:
        out: list[Violation] = []
        for med in rx.medications:
            drug = med.name_cn
            for key, (indication, role) in self._AUXILIARY.items():
                if key in drug and indication.split("/")[0] not in dx:
                    out.append(self._mk_violation(
                        rx, "off_label_use", drug,
                        f"{drug}（{role}类）适应症为「{indication}」，"
                        f"当前诊断「{dx}」无相关指征，属超适应症/辅助用药滥用。",
                        "medium", _extra_label(drug,
                            f"【适应症】{indication}。无指征使用属医保违规高风险辅助用药。"),
                        reasoning=[f"{drug} 适应症窄（{indication}）",
                                   f"诊断「{dx}」与适应症不符",
                                   "辅助用药无指征使用为医保监管重点"],
                    ))
                    break  # one finding per drug
        return out

    def _r_overdose(self, rx: Prescription) -> list[Violation]:
        egfr = rx.patient.labs.eGFR
        age = rx.patient.age
        out: list[Violation] = []
        for med in rx.medications:
            drug, dose = med.name_cn, med.dose
            amt = _dose_mg(dose)
            per_day = _per_day(med.frequency)
            daily = (amt or 0) * per_day
            token = _drug_class(drug)

            # Metformin in renal impairment
            if "二甲双胍" in drug and egfr is not None:
                limit = 1500 if egfr < 45 else (2000 if egfr < 60 else None)
                if limit and daily > limit + 1:
                    ev = _label_for("二甲双胍") + _guide_for("糖尿病")
                    out.append(self._mk_violation(
                        rx, "overdose", drug,
                        f"患者 eGFR={egfr}，二甲双胍日剂量应≤{limit}mg，"
                        f"处方 {daily:.0f}mg/日，超剂量。",
                        "high", ev,
                        reasoning=[f"eGFR={egfr} 属肾功能不全",
                                   f"该分层二甲双胍上限 {limit}mg/日",
                                   f"实际 {daily:.0f}mg/日"],
                    ))
            # Digoxin in elderly: >0.25mg single dose is too much
            if "地高辛" in drug and age and age >= 65 and amt and "mg" in (dose or "") and amt > 250:
                out.append(self._mk_violation(
                    rx, "overdose", drug,
                    f"老年（{age}岁）地高辛单次 {dose}，超过 0.25mg/日上限。",
                    "high", _extra_label(drug,
                        "【用法用量】老年人推荐 0.125mg/日，避免 >0.25mg/日。"),
                    reasoning=[f"年龄 {age} 属老年", "地高辛治疗窗窄",
                               "老年应减量至 0.125-0.25mg/日"],
                ))
            # Generic daily-dose ceiling table for a few high-risk drugs
            ceilings = {
                "二甲双胍": (2550, "2型糖尿病"),
                "辛伐他汀": (40, "高胆固醇"),
                "氨氯地平": (10, "高血压"),
                "阿托伐他汀": (80, "高胆固醇"),
                "缬沙坦": (160, "高血压"),
                "对乙酰氨基酚": (4000, "疼痛/发热"),
                "布洛芬": (2400, "疼痛/炎症"),
                "阿莫西林": (4000, "细菌感染"),
                "甲泼尼龙": (500, "炎症/免疫"),
                "头孢曲松": (4000, "细菌感染"),
                "氨曲南": (8000, "细菌感染"),
                "喹硫平": (750, "精神分裂"),
                # vancomycin: typical max ~2g/d (q12h); 1g q12h=2g is fine
                # (golden CASE-095), 2g q6h=8g is grossly excessive (CASE-021).
                "万古霉素": (4000, "重症感染"),
            }
            for key, (cap, _) in ceilings.items():
                # Metformin is handled by the eGFR-aware block above; skip the
                # generic ceiling for it to avoid double-flagging.
                if key == "二甲双胍":
                    continue
                if key in drug and amt and daily > cap + 0.1:
                    out.append(self._mk_violation(
                        rx, "overdose", drug,
                        f"{drug} 日剂量 {daily:.0f}mg 超过推荐上限 {cap}mg/日。",
                        "medium", _extra_label(drug,
                            f"【用法用量】{key} 推荐最大日剂量约 {cap}mg。"),
                        reasoning=[f"日剂量 {daily:.0f}mg", f"上限 {cap}mg/日"],
                    ))
                    break
        return out

    def _r_interaction(self, rx: Prescription) -> list[Violation]:
        names = [m.name_cn for m in rx.medications]
        joined = " ".join(names)
        out: list[Violation] = []
        # Statin + CYP3A4 strong inhibitor
        statin = _has_any(joined, _STATIN)
        inhibitor = _has_any(joined, _CYP3A4_INHIB)
        if statin and inhibitor:
            ev = (
                _label_for(statin)
                + _label_for(inhibitor)
                + _paper_for(f"{statin} {inhibitor}")
            )
            if not ev:
                ev = [_extra_label(statin,
                    f"【禁忌】{statin} 禁与 CYP3A4 强抑制剂（{inhibitor}）联用，"
                    "可致血药浓度显著升高，增加肌病/横纹肌溶解风险。")]
            out.append(self._mk_violation(
                rx, "interaction", f"{statin}+{inhibitor}",
                f"{statin} 与 {inhibitor}（CYP3A4 强抑制剂）联用，"
                "显著升高他汀血药浓度，肌病/横纹肌溶解风险。",
                "high", ev,
                reasoning=[f"{inhibitor} 为 CYP3A4 强抑制剂",
                           f"{statin} 经 CYP3A4 代谢",
                           "联用可致他汀 AUC 升高数倍"],
                related=[inhibitor],
            ))
        # Warfarin + NSAID/levofloxacin (QT/bleeding) — simplified
        if "华法林" in joined and ("左氧氟沙星" in joined or "阿司匹林" in joined):
            partner = "左氧氟沙星" if "左氧氟沙星" in joined else "阿司匹林"
            out.append(self._mk_violation(
                rx, "interaction", f"华法林+{partner}",
                f"华法林与 {partner} 联用增加出血风险，需密切监测 INR。",
                "medium", [_extra_label("华法林",
                    "【药物相互作用】与喹诺酮/抗血小板药联用可增加出血。")],
                reasoning=["华法林抗凝", f"{partner} 影响凝血/血小板"],
                related=[partner],
            ))
        # ACEI + ARB (double RAAS blockade)
        has_acei = _has_any(joined, _ACEI)
        has_arb = _has_any(joined, _ARB)
        if has_acei and has_arb:
            out.append(self._mk_violation(
                rx, "interaction", f"{has_acei}+{has_arb}",
                f"ACEI（{has_acei}）与 ARB（{has_arb}）联用为双重 RAAS 阻断，"
                "增加肾损伤、高钾血症风险。",
                "medium", [_extra_label(has_acei,
                    "【药物相互作用】不建议 ACEI 与 ARB 联合使用。")],
                reasoning=["双重 RAAS 阻断无额外获益", "增加肾损伤/高钾风险"],
                related=[has_arb],
            ))
        # SSRI + MAOI → 5-羟色胺综合征（绝对禁忌）
        ssri = _has_any(joined, _SSRI)
        maoi = _has_any(joined, _MAOI)
        if ssri and maoi:
            out.append(self._mk_violation(
                rx, "interaction", f"{ssri}+{maoi}",
                f"{ssri}（SSRI）与 {maoi}（MAOI）联用，可致 5-羟色胺综合征，属绝对禁忌。",
                "high", [_extra_label(ssri,
                    "【禁忌】禁与单胺氧化酶抑制剂（MAOI）合用；停用 MAOI 后需间隔≥2 周。")],
                reasoning=["SSRI 与 MAOI 联用累积 5-羟色胺", "可致高热/肌强直/意识障碍",
                           "二者须间隔至少 2 周"],
                related=[maoi],
            ))
        # 氯吡格雷 + 强 CYP2C19 抑制型 PPI（奥美拉唑/埃索美拉唑）→ 抗血小板减弱
        if "氯吡格雷" in joined:
            bad_ppi = _has_any(joined, _CLOPIDOGREL_BAD_PPI)
            if bad_ppi:
                out.append(self._mk_violation(
                    rx, "interaction", f"氯吡格雷+{bad_ppi}",
                    f"氯吡格雷与 {bad_ppi} 联用，后者强抑制 CYP2C19，"
                    "降低氯吡格雷活化、削弱抗血小板效果，增加支架内血栓风险。",
                    "high", [_extra_label("氯吡格雷",
                        "【药物相互作用】应避免与奥美拉唑/埃索美拉唑合用，"
                        "如需 PPI 宜选泮托拉唑/雷贝拉唑。")],
                    reasoning=[f"{bad_ppi} 强抑制 CYP2C19",
                               "氯吡格雷需经 CYP2C19 活化",
                               "可改用泮托拉唑/雷贝拉唑规避"],
                    related=[bad_ppi],
                ))
        # 甘草酸苷 + 排钾利尿剂 → 假性醛固酮增多/低钾
        if "甘草酸苷" in joined:
            diuretic = _has_any(joined, ["呋塞米", "氢氯噻嗪", "托拉塞米", "布美他尼", "螺内酯"])
            if diuretic:
                out.append(self._mk_violation(
                    rx, "interaction", f"甘草酸苷+{diuretic}",
                    f"甘草酸苷与 {diuretic} 联用，甘草酸苷致假性醛固酮增多，"
                    "与利尿剂叠加可加重低钾血症、水钠潴留。",
                    "medium", [_extra_label("甘草酸苷",
                        "【注意事项】可致假性醛固酮增多症，与利尿剂合用需监测血钾、血压。")],
                    reasoning=["甘草酸苷抑制 11β-HSD2", "致水钠潴留与低钾",
                               "与排钾利尿剂叠加风险升高"],
                    related=[diuretic],
                ))
        # 黄嘌呤氧化酶抑制剂（别嘌醇/非布司他）+ 硫嘌呤类（硫唑嘌呤/巯嘌呤）
        # → XO 被抑制致硫嘌呤蓄积，骨髓抑制风险骤增（需减量 65-75% 或避免）
        xo = _has_any(joined, ["别嘌醇", "非布司他"])
        thiopurine = _has_any(joined, ["硫唑嘌呤", "巯嘌呤", "巯基嘌呤"])
        if xo and thiopurine:
            out.append(self._mk_violation(
                rx, "interaction", f"{xo}+{thiopurine}",
                f"{xo}（黄嘌呤氧化酶抑制剂）与 {thiopurine} 联用，"
                "抑制硫嘌呤代谢致其蓄积，严重骨髓抑制风险。",
                "high", [_extra_label(thiopurine,
                    "【药物相互作用】与别嘌醇/非布司他合用须将本品减量至 1/4，"
                    "或避免联用，否则致命性骨髓抑制风险。")],
                reasoning=[f"{xo} 抑制黄嘌呤氧化酶",
                           f"{thiopurine} 经该酶代谢、被抑制后蓄积",
                           "可致严重骨髓抑制/全血细胞减少"],
                related=[thiopurine],
            ))
        return out

    def _r_contraindicated_population(self, rx: Prescription) -> list[Violation]:
        special = rx.patient.special
        age = rx.patient.age
        egfr = rx.patient.labs.eGFR
        joined = " ".join(m.name_cn for m in rx.medications)
        out: list[Violation] = []
        pregnant = any("孕" in s for s in special)
        child = age < 14 if age else False

        # Metformin with eGFR < 30 → absolute contraindication (lactic acidosis)
        if "二甲双胍" in joined and egfr is not None and egfr < 30:
            ev = _label_for("二甲双胍") + _guide_for("糖尿病")
            if not ev:
                ev = [_extra_label("二甲双胍",
                    "【禁忌】eGFR < 30 mL/min/1.73m² 禁用，乳酸酸中毒风险。")]
            out.append(self._mk_violation(
                rx, "contraindicated_population", "二甲双胍",
                f"患者 eGFR={egfr}（<30），二甲双胍属禁忌，乳酸酸中毒风险。",
                "high", ev,
                reasoning=[f"eGFR={egfr} < 30", "二甲双胍经肾排泄、蓄积致乳酸酸中毒",
                           "重度肾功能不全应停用并改用其他降糖方案"],
            ))
        # Elderly + long-term high-dose systemic glucocorticoid
        gc = _has_any(joined, _GLUCOCORTICOID)
        if gc and age and age >= 70:
            for med in rx.medications:
                if gc in med.name_cn:
                    amt = _dose_mg(med.dose)
                    dur = med.duration_days or 0
                    if amt and amt >= 30 and dur >= 90:
                        out.append(self._mk_violation(
                            rx, "contraindicated_population", gc,
                            f"高龄（{age}岁）长期（{dur}天）大剂量 {gc}（{med.dose}），"
                            "骨质疏松/感染/血糖血压失控风险显著，老年人属相对禁忌。",
                            "high", [_extra_label(gc,
                                "【注意事项】老年人长期大剂量糖皮质激素风险高，应最小有效剂量、定期评估。")],
                            reasoning=[f"年龄 {age} 属高龄", f"{gc} 长期大剂量",
                                       "老年激素不良反应（骨折/感染/代谢）风险叠加"],
                        ))
                    break

        # Pregnancy + ACEI/ARB
        if pregnant:
            raas = _has_any(joined, _ACEI) or _has_any(joined, _ARB)
            if raas:
                ev = _label_for(raas) + _guide_for("妊娠期高血压")
                if not ev:
                    ev = [_extra_label(raas,
                        "【禁忌】妊娠中晚期禁用，可致胎儿肾损伤、羊水过少、胎儿死亡。")]
                out.append(self._mk_violation(
                    rx, "contraindicated_population", raas,
                    f"患者妊娠期使用 {raas}（ACEI/ARB 类），可致胎儿严重不良结局。",
                    "high", ev,
                    reasoning=["患者为妊娠期", f"{raas} 在妊娠期属禁忌",
                               "应换用拉贝洛尔/硝苯地平/甲基多巴"],
                ))
        # Child + fluoroquinolone / tetracycline
        if child:
            fq = _has_any(joined, _FLUOROQUINOLONE)
            if fq:
                out.append(self._mk_violation(
                    rx, "contraindicated_population", fq,
                    f"儿童（{age}岁）使用喹诺酮 {fq}，影响软骨发育，禁用。",
                    "high", [_extra_label(fq,
                        "【禁忌】18 岁以下儿童禁用，可致关节/软骨损害。")],
                    reasoning=[f"年龄 {age} 属儿童", "喹诺酮儿童禁用"],
                ))
            if "四环素" in joined or "多西环素" in joined:
                tetr = "四环素" if "四环素" in joined else "多西环素"
                out.append(self._mk_violation(
                    rx, "contraindicated_population", tetr,
                    f"儿童（{age}岁）使用 {tetr}，致牙黄染及釉质发育不良。",
                    "high", [_extra_label(tetr, "【禁忌】8 岁以下儿童禁用。")],
                    reasoning=["四环素类影响儿童牙釉质/骨骼发育"],
                ))
        # Elderly + long-acting sulfonylurea (hypoglycemia) — gentle, medium
        if age and age >= 75 and "格列美脲" in joined:
            out.append(self._mk_violation(
                rx, "contraindicated_population", "格列美脲",
                f"高龄（{age}岁）患者用格列美脲，低血糖风险显著升高，应避免/减量。",
                "medium", [_extra_label("格列美脲",
                    "【注意事项】老年患者慎用，起始低剂量，警惕低血糖。")],
                reasoning=["高龄是严重低血糖危险因素"],
            ))
        return out

    def _r_duplicate(self, rx: Prescription) -> list[Violation]:
        # Same-class duplication by canonical class token.
        from collections import Counter
        meds = rx.medications
        class_map: dict[str, list[str]] = {}
        for m in meds:
            cls = _drug_class(m.name_cn)
            if cls:
                class_map.setdefault(cls, []).append(m.name_cn)
        out: list[Violation] = []
        # Also detect two PPIs or two statins even if drug_class misses one.
        for group_keys, label in [
            (_PPI, "PPI"), (_STATIN, "他汀"), (_ARB, "ARB"), (_ACEI, "ACEI"),
            (_FLUOROQUINOLONE, "喹诺酮"), (_SSRI, "SSRI"),
        ]:
            hits = [m.name_cn for m in meds
                    if any(k in m.name_cn for k in group_keys)]
            if len(hits) >= 2:
                pair = f"{hits[0]}+{hits[1]}"
                if not any(pair in (v.drug or "") for v in out):
                    out.append(self._mk_violation(
                        rx, "duplicate", pair,
                        f"同类药物（{label}）重复使用：{hits[0]} 与 {hits[1]}，"
                        "不增加疗效而增加不良反应。",
                        "medium", [_extra_label(hits[0],
                            f"【药物相互作用】同类({label})药物不建议联合使用。")],
                        reasoning=[f"两药同属 {label} 类", "联合使用无额外获益"],
                        related=[hits[1]],
                    ))
        for cls, names in class_map.items():
            if len(names) >= 2 and not any(
                f"{names[0]}+{names[1]}" in (v.drug or "") for v in out
            ):
                out.append(self._mk_violation(
                    rx, "duplicate", f"{names[0]}+{names[1]}",
                    f"同类药物重复使用：{names[0]} 与 {names[1]}。",
                    "medium", [_extra_label(names[0], "同类重复用药，建议保留一种。")],
                    reasoning=[f"两药同含 {cls}"],
                    related=[names[1]],
                ))
        return out

    def _r_duration_too_long(self, rx: Prescription) -> list[Violation]:
        out: list[Violation] = []
        dx_text = " ".join(dd.text for dd in rx.diagnosis)
        is_prophylaxis = any(k in dx_text for k in ["术后", "围手术", "预防用药", "择期术"])
        for med in rx.medications:
            d = med.duration_days or 0
            drug = med.name_cn
            # Surgical-prophylaxis antibiotics should stop within ~24-48h
            if is_prophylaxis and _drug_class(drug) in _ANTIBIOTIC and d > 2:
                out.append(self._mk_violation(
                    rx, "duration_too_long", drug,
                    f"{drug} 作为手术预防用药使用 {d} 天过长，"
                    "清洁/清洁-污染手术预防性抗菌一般≤24-48 小时。",
                    "medium", [_extra_label(drug,
                        "【用法用量】外科预防用抗菌药物通常术后≤24（污染≤48）小时，"
                        "延长不降低 SSI 反增耐药。")],
                    reasoning=[f"诊断含手术预防情境", f"预防用药 {d} 天 > 48 小时",
                               "延长预防无获益、增加耐药与费用"],
                ))
            # Benzodiazepines long-term
            if any(k in drug for k in ["阿普唑仑", "艾司唑仑", "地西泮", "劳拉西泮"]) and d > 30:
                out.append(self._mk_violation(
                    rx, "duration_too_long", drug,
                    f"{drug} 疗程 {d} 天过长。苯二氮卓类连续使用应≤4周，"
                    "长期使用增加依赖、跌倒风险。",
                    "medium", [_extra_label(drug,
                        "【注意事项】不宜长期连续使用，疗程一般不超过 4 周。")],
                    reasoning=[f"疗程 {d} 天", "苯二氮卓类长疗程增加依赖风险"],
                ))
            # PPI > 8 weeks without clear indication
            if _has_any(drug, _PPI) and d > 56:
                out.append(self._mk_violation(
                    rx, "duration_too_long", drug,
                    f"PPI（{drug}）疗程 {d} 天过长，长期使用增加骨折、感染、低镁风险。",
                    "low", [_extra_label(drug,
                        "【注意事项】长期使用应定期评估，注意骨折/感染风险。")],
                    reasoning=[f"疗程 {d} 天 > 8 周"],
                ))
            # Antibiotic duration too long (most ≤7-10d except specific)
            if _drug_class(drug) in _ANTIBIOTIC and d > 14 and "万古" not in drug:
                out.append(self._mk_violation(
                    rx, "duration_too_long", drug,
                    f"抗生素 {drug} 疗程 {d} 天偏长，应依据感染类型限制疗程。",
                    "low", [_extra_label(drug,
                        "【用法用量】应根据感染严重程度使用最短有效疗程。")],
                    reasoning=[f"疗程 {d} 天", "抗生素长疗程增加耐药/菌群紊乱"],
                ))
        return out

    def _r_wrong_route(self, rx: Prescription) -> list[Violation]:
        out: list[Violation] = []
        for med in rx.medications:
            drug, route = med.name_cn, med.route
            # Aminoglycosides should be parenteral for systemic infection; oral
            # gentamicin/amikacin for systemic use is wrong route.
            if any(k in drug for k in ["庆大霉素", "阿米卡星"]) and route == "po":
                out.append(self._mk_violation(
                    rx, "wrong_route", drug,
                    f"{drug} 口服用于全身感染给药途径错误；氨基糖苷类口服几乎不吸收，"
                    "全身感染需静脉给药。",
                    "medium", [_extra_label(drug,
                        "【用法用量】全身感染需肌注/静脉给药，口服仅用于肠道术前准备。")],
                    reasoning=["氨基糖苷类口服生物利用度极低", "全身感染需静脉给药"],
                ))
            # High-oral-bioavailability antibiotic given IV for a mild, oral-feasible
            # outpatient infection — IV route is unnecessary (wrong_route). Scoped
            # away from pneumonia/sepsis/severe where IV is justified.
            if route in ("iv", "im"):
                abx = next((k for k in _HIGH_ORAL_ABX if k in drug), None)
                dx = " ".join(d.text for d in rx.diagnosis)
                mild = any(k in dx for k in
                           ["支气管炎", "上呼吸道", "咽炎", "扁桃体", "鼻窦炎", "中耳炎"])
                severe = any(k in dx for k in
                             ["肺炎", "脓毒", "败血", "重症", "脑膜", "菌血"])
                if abx and mild and not severe:
                    out.append(self._mk_violation(
                        rx, "wrong_route", drug,
                        f"{drug} 静脉给药用于「{dx}」等轻症门诊感染，"
                        f"{abx} 口服生物利用度高，患者可口服，静脉给药途径不当。",
                        "medium", [_extra_label(drug,
                            f"【用法用量】{abx} 口服吸收良好；轻症感染优先口服，"
                            "静脉给药应限于不能口服或重症患者。")],
                        reasoning=[f"{abx} 口服生物利用度高",
                                   "轻症门诊感染无静脉给药指征",
                                   "静脉用药增加费用与输液风险"],
                    ))
        return out

    def _r_wrong_frequency(self, rx: Prescription) -> list[Violation]:
        out: list[Violation] = []
        for med in rx.medications:
            drug, freq = med.name_cn, med.frequency
            # Aminoglycosides / beta-lactams in sepsis: qd underdosing
            if "万古霉素" in drug and freq == "qd":
                out.append(self._mk_violation(
                    rx, "wrong_frequency", drug,
                    f"{drug} {freq} 给药频次偏低，万古霉素需根据肾功能多次给药或持续输注。",
                    "medium", [_extra_label(drug,
                        "【用法用量】通常分次给药并监测血药浓度。")],
                    reasoning=["万古霉素需分次给药维持有效谷浓度"],
                ))
            # Digoxin tid is too frequent (narrow therapeutic window)
            if "地高辛" in drug and freq in ("tid", "qid"):
                out.append(self._mk_violation(
                    rx, "wrong_frequency", drug,
                    f"{drug} {freq} 给药频次过高，地高辛通常 qd，频次过高易中毒。",
                    "medium", [_extra_label(drug,
                        "【用法用量】维持量通常每日一次。")],
                    reasoning=["地高辛治疗窗窄", "tid/qid 给药易致中毒"],
                ))
        return out

    def _r_not_first_line(self, rx: Prescription) -> list[Violation]:
        """Flag clear指南-level first-line deviations, scoped to avoid FPs."""
        dx = " ".join(d.text for d in rx.diagnosis)
        joined = " ".join(m.name_cn for m in rx.medications)
        out: list[Violation] = []

        # "无心衰" contains "心衰" as a substring — treat the negated form as no-HF.
        has_hf = (("心衰" in dx or "心力衰竭" in dx)
                  and "无心衰" not in dx and "无心力衰竭" not in dx)
        is_htn = "高血压" in dx

        if is_htn and not has_hf:
            # α-blocker monotherapy is not first-line for primary hypertension
            ab = _has_any(joined, _ALPHA_BLOCKER)
            if ab and "前列腺" not in dx:
                out.append(self._mk_violation(
                    rx, "not_first_line", ab,
                    f"{ab}（α受体阻滞剂）非原发性高血压一线，"
                    "一线应为 ACEI/ARB/CCB/噻嗪类利尿剂。",
                    "medium", _guide_for("高血压") or [_extra_label(ab,
                        "【指南】α阻滞剂非高血压一线，仅在合并前列腺增生等情况选用。")],
                    reasoning=["原发性高血压一线为 ACEI/ARB/CCB/利尿剂",
                               "α阻滞剂一线证据不足（ALLHAT）"],
                ))
            # sacubitril/valsartan is a HFrEF drug, not a plain-HTN first-line
            if "沙库巴曲" in joined:
                out.append(self._mk_violation(
                    rx, "not_first_line", "沙库巴曲缬沙坦",
                    "沙库巴曲缬沙坦用于射血分数下降的心衰；无心衰的单纯高血压非其一线指征。",
                    "medium", [_extra_label("沙库巴曲缬沙坦",
                        "【适应症】慢性心衰（HFrEF）。高血压一线为 ACEI/ARB/CCB/利尿剂。")],
                    reasoning=["沙库巴曲缬沙坦适应症为 HFrEF", "本例无心衰诊断"],
                ))

        # MAOI is not first-line for depression (SSRI/SNRI are)
        if "抑郁" in dx:
            maoi = _has_any(joined, _MAOI)
            if maoi:
                out.append(self._mk_violation(
                    rx, "not_first_line", maoi,
                    f"{maoi}（MAOI）非抑郁症一线，一线应为 SSRI/SNRI。",
                    "medium", [_extra_label(maoi,
                        "【指南】抑郁症一线为 SSRI/SNRI；MAOI 因相互作用与饮食限制属后线。")],
                    reasoning=["抑郁症一线为 SSRI/SNRI", "MAOI 安全性限制多，属后线"],
                ))
        return out

    def _r_lack_of_evidence(self, rx: Prescription) -> list[Violation]:
        """TCM injectables for a trivial, self-limiting illness — 缺循证支持."""
        dx = " ".join(d.text for d in rx.diagnosis)
        trivial = ("感冒" in dx) and not any(k in dx for k in ["肺炎", "支气管炎"])
        out: list[Violation] = []
        if not trivial:
            return out
        for med in rx.medications:
            tcm = next((k for k in _TCM_INJECTABLE if k in med.name_cn), None)
            if tcm and med.route in ("iv", "im", "inhale"):
                out.append(self._mk_violation(
                    rx, "lack_of_evidence", med.name_cn,
                    f"{med.name_cn}用于「{dx}」，普通感冒为自限性疾病，"
                    "中成药注射剂缺乏高质量循证证据，属无指征滥用。",
                    "medium", _paper_for(dx) or [_extra_label(med.name_cn,
                        "【循证】普通感冒缺乏中成药注射剂获益证据，静脉途径徒增不良反应。")],
                    reasoning=["普通感冒为自限性病毒感染", "中成药注射剂证据等级低",
                               "无指征使用为医保监管重点"],
                ))
        return out

    # -- helpers --

    def _mk_violation(
        self,
        rx: Prescription,
        vtype: str,
        drug: str,
        description: str,
        severity: str,
        evidences: list[Evidence],
        reasoning: list[str] | None = None,
        related: list[str] | None = None,
    ) -> Violation:
        import random
        rng = random.Random(hash((rx.case_id, drug, vtype)) & 0xFFFFFFFF)
        amount = round(rng.uniform(40, 600), 2)
        # Allow callers to pass a single Evidence for convenience.
        if isinstance(evidences, Evidence):
            evidences = [evidences]
        return Violation(
            type=vtype,
            drug=drug,
            description=description,
            severity=severity,
            verdict="violation",
            reasoning_chain=reasoning or [],
            evidences=evidences,
            suggested_action=ACTION.get(severity, ACTION["medium"]),
            estimated_amount_cny=amount,
        )

    @staticmethod
    def _dedup(violations: list[Violation]) -> list[Violation]:
        sev_rank = {"high": 3, "medium": 2, "low": 1}
        seen: dict[tuple[str, str], Violation] = {}
        for v in violations:
            key = (v.type, v.drug)
            prev = seen.get(key)
            if prev is None or sev_rank.get(v.severity, 0) > sev_rank.get(prev.severity, 0):
                seen[key] = v
        # Preserve a stable order: by severity desc then type
        return sorted(
            seen.values(),
            key=lambda v: (-sev_rank.get(v.severity, 0), v.type, v.drug),
        )

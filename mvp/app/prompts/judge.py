JUDGE_PROMPT = """你是循证医学专家。请基于**已检索到的证据**，判定下方假设是否构成违规。

【处方】
{prescription}

【假设】
{hypothesis}

【证据列表】（按 index 编号）
{evidences}

【判定规则】
1. 结论必须可在证据原文 snippet 中找到支撑，禁止编造。
2. **证据支持违规即判 is_violation=true**（这是首要目标，勿漏判）：
   - 铁证（说明书禁忌/超量/适应症不符/明确相互作用/同类重复）→ verdict="violation"；
   - 有指向但证据等级偏弱 → verdict="needs_review"（仍计为违规，供人工复核）。
3. **仅以下情形判 is_violation=false**（精准排除这几类误报，其余一律按第 2 条判违规）：
   - 唯一"问题"是信息缺失（未提供化验/肾功能/体重/INR/监测记录）——信息不全 ≠ 用药错误；
   - 仅"理论上可能/无法排除"，而无任何证据指向具体错误；
   - 属危重或特定情境的标准治疗：耐药脓毒症用广谱碳青霉烯、MRSA 用万古霉素、
     房颤用华法林（含老年）、哮喘用 ICS/LABA、重症感染的长疗程静脉抗菌；
   - 仅"指南另有更优选择"，但所用药的适应症、剂量、人群均无问题。
4. 证据明确支持合规 → is_violation=false。
5. 若违规成立但**真实类型与假设的 type 不同**，corrected_type 填正确类型（取值同假设可选类型）；
   类型相符则填 null。
6. severity 取值仅限 low/medium/high；used_evidence_indices 只引用确实参考过的证据 index。

【输出 JSON】
{{
  "is_violation": true,
  "verdict": "violation",
  "corrected_type": null,
  "severity": "high",
  "description": "病毒性感冒使用阿奇霉素，超出药品说明书适应症",
  "reasoning_chain": [
    "诊断为 J06.9 急性上呼吸道感染（病毒性）",
    "证据 0（药品说明书）明确适应症为敏感菌引起的呼吸道感染",
    "处方无细菌感染依据，构成超适应症用药"
  ],
  "used_evidence_indices": [0, 1],
  "suggested_action": "追回相关费用，约谈处方医师",
  "estimated_amount_cny": 35.0
}}
"""

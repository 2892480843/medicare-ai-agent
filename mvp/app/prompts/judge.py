JUDGE_PROMPT = """你是循证医学专家。请基于**已检索到的证据**，判定下方假设是否构成违规。

【处方】
{prescription}

【假设】
{hypothesis}

【证据列表】（按 index 编号）
{evidences}

【判定铁律】（必须严格遵守，违反即作废）
1. 结论必须可在证据原文 snippet 中找到支撑，禁止编造
2. 若证据明确支持违规：is_violation=true, verdict="violation"
3. 若证据存疑、矛盾、不充分：is_violation=true, verdict="needs_review"
4. 若证据明确支持合规：is_violation=false
5. used_evidence_indices 必须只引用确实参考过的证据 index

【输出 JSON】
{{
  "is_violation": true,
  "verdict": "violation",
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

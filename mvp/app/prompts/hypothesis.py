HYPOTHESIS_PROMPT = """你是资深临床药师与医保稽核专家。请基于以下处方信息，**穷举所有可能的违规假设**。

处方信息：
{prescription}

【可选违规类型】
- off_label_use：超药品说明书适应症使用
- overdose：超剂量（含单次剂量与日总量）
- wrong_route：给药途径错误
- wrong_frequency：给药频次错误
- duration_too_long：疗程过长
- duration_too_short：疗程过短
- interaction：药物相互作用 / 联合用药禁忌
- duplicate：同类药物重复使用
- contraindicated_population：特殊人群禁忌（老年/儿童/孕妇/肝肾不全等）
- not_first_line：未遵循一线治疗推荐
- lack_of_evidence：缺乏循证支持的辅助/中成药滥用

【输出要求】
- 仅基于处方中实际出现的药品和诊断，禁止编造
- 宁可多列（避免漏检），后续步骤会做证据校验筛选
- 同一药品若有多个可疑点，分别列出
- interaction 类型必须填 related_drugs（其他涉及药品）

【输出 JSON 格式】
{{
  "hypotheses": [
    {{
      "id": "H1",
      "type": "off_label_use",
      "drug": "阿奇霉素片",
      "description": "病毒性感冒诊断下使用大环内酯类抗生素，疑超适应症",
      "related_drugs": []
    }}
  ]
}}
"""

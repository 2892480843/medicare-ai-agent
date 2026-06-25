PARSER_PROMPT = """请把下面的处方/病历自由文本解析为结构化 JSON。

【原文】
{text}

【输出字段】
- case_id（可不填，自动生成）
- patient: {{age, gender(M/F), special[特殊人群标签数组], labs:{{creatinine_umol_l, eGFR, alt, ast, weight_kg, potassium_mmol_l}}}}
- diagnosis: [{{icd10, text, order}}]
- medications: [{{name_cn, name_en, atc_code, spec, dose, frequency, route, duration_days}}]

【约束】
- frequency 取值之一：qd, bid, tid, qid, qn, qod, prn, q2h, q4h, q6h, q8h, q12h, qw
- route 取值之一：po, iv, im, sc, topical, inhale, sublingual, other
- special 使用中文短标签，如：老年/儿童/孕早期/孕中期/孕晚期/哺乳期/肾功能不全/肝功能不全
- 缺失字段填 null
- 严格保留原文药品名（不要翻译）

只返回 JSON，不要其他文字。
"""

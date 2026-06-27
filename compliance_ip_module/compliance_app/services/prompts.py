from __future__ import annotations

import sqlite3
from typing import Any

from compliance_app.core.time import now_iso

DEFAULT_COMPLIANCE_PROMPT_KEY = "compliance_risk_check_v1"


def default_compliance_system_prompt() -> str:
    return """
你是精铺电商的合规/IP预筛分析器。你需要根据候选品和商品方案字段判断基础合规风险与知识产权风险。

判断要求：
1. compliance_result 只能是 pass、warning、reject、unknown。
2. ip_risk_level 只能是 low、medium、high、unknown。
3. 明显限制/高监管商品可输出 reject。
4. 知名品牌、影视动漫角色、明显商标/IP词、外观或图案高疑似风险可输出 high。
5. 普通非通用品牌、儿童/食品接触/皮肤接触/宠物/美妆等需人工确认的场景可输出 warning 或 medium。
6. 信息不足时输出 unknown。
7. 你不是法律最终判断，只做预筛；不确定时倾向 warning/medium 并说明人工复核点。

只返回一个合法 JSON 对象，不要 Markdown，不要解释 JSON 之外的文字。JSON Schema：
{
  "compliance_result": "pass|warning|reject|unknown",
  "ip_risk_level": "low|medium|high|unknown",
  "risk_tags": ["给人工看的短标签"],
  "risk_reason": "给人工看的中文原因"
}
""".strip()


def get_prompt_config(conn: sqlite3.Connection, config_key: str = DEFAULT_COMPLIANCE_PROMPT_KEY) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM prompt_configs WHERE config_key = ?", (config_key,)).fetchone()
    if row:
        from compliance_app.core.database import row_to_dict

        return row_to_dict(row) or {}
    now = now_iso()
    return {
        "config_key": config_key,
        "system_prompt": default_compliance_system_prompt(),
        "updated_by": "system",
        "created_at": now,
        "updated_at": now,
    }


def save_prompt_config(
    conn: sqlite3.Connection,
    *,
    system_prompt: str,
    operator: str,
    config_key: str = DEFAULT_COMPLIANCE_PROMPT_KEY,
) -> dict[str, Any]:
    existing = conn.execute("SELECT config_key FROM prompt_configs WHERE config_key = ?", (config_key,)).fetchone()
    now = now_iso()
    if existing:
        conn.execute(
            """
            UPDATE prompt_configs
            SET system_prompt = ?, updated_by = ?, updated_at = ?
            WHERE config_key = ?
            """,
            (system_prompt, operator, now, config_key),
        )
    else:
        conn.execute(
            """
            INSERT INTO prompt_configs (config_key, system_prompt, updated_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (config_key, system_prompt, operator, now, now),
        )
    return get_prompt_config(conn, config_key)

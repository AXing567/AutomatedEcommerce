from __future__ import annotations

import sqlite3
from typing import Any

from ai_plan_app.core.time import now_iso
from ai_plan_app.services.adapter import PROMPT_VERSION, default_system_prompt
from ai_plan_app.services.audit import create_audit_log


def ensure_default_prompt_config(conn: sqlite3.Connection) -> None:
    exists = conn.execute(
        "SELECT 1 FROM prompt_configs WHERE prompt_version = ?",
        (PROMPT_VERSION,),
    ).fetchone()
    if exists:
        return
    now = now_iso()
    conn.execute(
        """
        INSERT INTO prompt_configs (prompt_version, system_prompt, created_at, updated_at)
        VALUES (?, ?, ?, ?)
        """,
        (PROMPT_VERSION, default_system_prompt(), now, now),
    )


def get_prompt_config(conn: sqlite3.Connection, prompt_version: str = PROMPT_VERSION) -> dict[str, Any]:
    ensure_default_prompt_config(conn)
    row = conn.execute(
        "SELECT * FROM prompt_configs WHERE prompt_version = ?",
        (prompt_version,),
    ).fetchone()
    if row is None and prompt_version != PROMPT_VERSION:
        return get_prompt_config(conn, PROMPT_VERSION)
    if row is None:
        raise RuntimeError("default prompt config was not created")
    return dict(row)


def list_prompt_configs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    ensure_default_prompt_config(conn)
    rows = conn.execute("SELECT * FROM prompt_configs ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def save_prompt_config(
    conn: sqlite3.Connection,
    *,
    prompt_version: str,
    system_prompt: str,
    operator: str,
    reason: str,
) -> dict[str, Any]:
    prompt_version = prompt_version.strip()
    system_prompt = repair_prompt_mojibake(system_prompt).strip()
    if not prompt_version:
        raise ValueError("prompt_version is required")
    if not system_prompt:
        raise ValueError("system_prompt is required")

    old = conn.execute(
        "SELECT * FROM prompt_configs WHERE prompt_version = ?",
        (prompt_version,),
    ).fetchone()
    now = now_iso()
    if old:
        conn.execute(
            "UPDATE prompt_configs SET system_prompt = ?, updated_at = ? WHERE prompt_version = ?",
            (system_prompt, now, prompt_version),
        )
        action_type = "update_prompt_config"
        old_value = old["system_prompt"]
    else:
        conn.execute(
            """
            INSERT INTO prompt_configs (prompt_version, system_prompt, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (prompt_version, system_prompt, now, now),
        )
        action_type = "create_prompt_config"
        old_value = None

    create_audit_log(
        conn,
        operator_name=operator,
        action_type=action_type,
        related_object_type="PromptConfig",
        related_object_id=prompt_version,
        field_name="system_prompt",
        old_value=old_value,
        new_value=system_prompt,
        action_reason=reason,
    )
    return get_prompt_config(conn, prompt_version)


def repair_prompt_mojibake(text: str) -> str:
    repaired = text
    for _ in range(3):
        if not _looks_mojibake(repaired):
            break
        try:
            candidate = repaired.encode("latin1").decode("utf-8")
        except UnicodeError:
            break
        if _readability_score(candidate) <= _readability_score(repaired):
            break
        repaired = candidate
    return repaired


def _looks_mojibake(text: str) -> bool:
    return any(marker in text for marker in ("Ã", "Â", "å", "ç", "é", "ä", "½"))


def _readability_score(text: str) -> int:
    cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
    markers = sum(1 for char in text if char in {"Ã", "Â", "å", "ç", "é", "ä", "½"})
    return cjk * 10 - markers

"""Read-only WorkBuddy desktop adapter. Never writes the scheduler database."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from initialize import ROOT, RUNTIME_WORKSPACE, one_line

NAME = "PRL · daily-dream"
PROMPT = ("读取当前项目 CODEBUDDY.md 和 .codebuddy/skills/daily-dream/SKILL.md，"
          "执行 $daily-dream。按 scripts/prl.py status 取最早待闭合日，完成工作固化、"
          "对账、次日任务板和记忆代谢，报告日期、板路径与提交结果。无到期日只检查。")


def proposal(state):
    hour = state["boundary_hour"]
    return dict(name=NAME, project=str(ROOT), execution="local", timezone=state["timezone"],
                time=f"{hour:02d}:30", rrule=f"FREQ=DAILY;BYHOUR={hour};BYMINUTE=30",
                prompt=PROMPT)


def project_path(value):
    return bool(isinstance(value, str) and Path(value).is_absolute() and Path(value).resolve() == ROOT)


def task_matches(row, expected):
    parts = row["rrule"].removeprefix("RRULE:").split(";")
    rule = dict(p.split("=", 1) for p in parts)
    if len(rule) != len(parts):
        return False
    allowed = {"FREQ", "INTERVAL", "BYHOUR", "BYMINUTE", "BYSECOND"}
    return (row["name"] == NAME and row["prompt"].strip() == PROMPT
            and row["schedule_type"] == "recurring" and rule.keys() <= allowed
            and rule.get("FREQ") == "DAILY" and rule.get("INTERVAL", "1") == "1"
            and int(rule.get("BYHOUR", -1)) == int(expected["time"][:2])
            and rule.get("BYMINUTE") == "30" and rule.get("BYSECOND", "0") == "0"
            and not row["valid_until"] and not row["valid_from"])


def verify_run(db, task, state, day):
    """Join a scheduled result to a newly written local commit for the same day."""
    rows = db.execute(
        "SELECT metadata_json,runs_json,result_success FROM automation_runs "
        "WHERE automation_id=? ORDER BY created_at DESC LIMIT 1", (task["id"],)
    ).fetchall()
    if not rows:
        return "PENDING"
    row = rows[0]
    if row["result_success"] != 1:
        return "FAILED_OR_RUNNING"
    meta = json.loads(row["metadata_json"] or "{}")
    if (meta.get("runKind") != "scheduled" or meta.get("userId", task["owner_user_id"]) != task["owner_user_id"]
            or meta.get("resultState") != "delivered"):
        return "PENDING"
    owner = db.execute(
        "SELECT cwd FROM sessions WHERE id=? AND user_id=? AND transport='local' "
        "AND is_background_automation=1 AND deleted_at IS NULL",
        (meta.get("conversationId"), task["owner_user_id"])
    ).fetchone()
    if not owner or not project_path(owner["cwd"]):
        return "PENDING"
    memory = RUNTIME_WORKSPACE / "MEMORY"
    target = (day - timedelta(days=1)).isoformat()
    receipt = memory / "dream_receipts" / (target + ".json")
    if not receipt.is_file() or (memory / "last_dream.md").read_text().strip() != target:
        return "MISSING_COMMIT"
    data = json.loads(receipt.read_text(encoding="utf-8"))
    if (data.get("logical_date") != target or data.get("status") != "COMMITTED"
            or data.get("plan_date") != day.isoformat() or data.get("board") != "READY"
            or data.get("automation_id") != task["id"]):
        return "MISSING_COMMIT"
    from render_board import board_ready
    if not board_ready(day, current=True):
        return "MISSING_BOARD"
    for run in json.loads(row["runs_json"] or "[]"):
        if (project_path(run.get("cwd")) and run.get("success") is True
                and run.get("conversationId") and run["conversationId"] == meta.get("conversationId")
                and run["startedAt"] <= receipt.stat().st_mtime * 1000 <= run["finishedAt"]
                and (datetime.fromtimestamp(run["startedAt"]/1000, ZoneInfo(state["timezone"]))
                     - timedelta(hours=state["boundary_hour"])).date() == day):
            return "VERIFIED"
    return "PENDING"


def inspect_schedule(state, day, task_id=None):
    path = Path.home() / ".workbuddy" / "workbuddy.db"
    if not path.is_file():
        raise ValueError("未找到本机 WorkBuddy 任务索引，请在客户端核对，保留待验证状态")
    expected = proposal(state)
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        matches = []
        for row in db.execute("SELECT * FROM automations WHERE deleted_at IS NULL"):
            roots = json.loads(row["cwds"] or "[]")
            if not any(project_path(p) for p in roots):
                continue
            if (row["name"] == NAME or "daily-dream" in row["prompt"]
                    or "daily-dream" in row["name"] or "每日做梦" in row["name"]
                    or row["id"] in (state.get("automation_id"), task_id)):
                matches.append(row)
        if len(matches) != 1:
            raise ValueError(f"找到 {len(matches)} 条本项目每日任务，请核对现有任务，避免重复创建")
        task = matches[0]
        if task_id is not None and task["id"] != one_line(task_id, "automation_id"):
            raise ValueError("回读任务 ID 与所选任务不符")
        if task["status"] != "ACTIVE":
            raise ValueError("任务未启用，当前状态 " + task["status"])
        if (task["owner_status"] != "confirmed" or not task["owner_user_id"]
                or task["workspace_scope"] != "workspace" or len(json.loads(task["cwds"])) != 1
                or not task_matches(task, expected)):
            raise ValueError("请核对登录账号、本地目录、名称、时间、周期与提示词")
        zone = ZoneInfo(state["timezone"])
        now = datetime.now(zone)
        # WorkBuddy's local recurring clock follows the operating system.
        for offset in (0, 90, 180, 270):
            check = now + timedelta(days=offset)
            if check.utcoffset() != check.astimezone().utcoffset():
                raise ValueError("系统时区与访谈时区不一致，先核对本机时钟和夏令时")
        if not task["next_run_at"]:
            raise ValueError("没有下一次执行时间，请在客户端核实计划是否生效")
        next_run = datetime.fromtimestamp(task["next_run_at"]/1000, zone)
        if (next_run.strftime("%H:%M") != expected["time"] or next_run <= now
                or next_run > now + timedelta(days=1, minutes=1)):
            raise ValueError("下次执行时间不符或已过期，请在客户端复查")
        return dict(automation_id=task["id"], schedule_status="ACTIVE_VERIFIED",
                    run_status=verify_run(db, task, state, day))
    finally:
        db.close()

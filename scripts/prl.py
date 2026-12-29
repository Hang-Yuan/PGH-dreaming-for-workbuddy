#!/usr/bin/env python3
"""Local PRL for WorkBuddy. All dates come from this instance's clock."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone, time
from zoneinfo import ZoneInfo
from pathlib import Path

from initialize import (ROOT, RUNTIME_WORKSPACE as WS, STATE_PATH, ALLOWED_EXISTING,
                        atomic_json, atomic_text, logical_day, now_iso, one_line, read_state, sha256)
from schedule import inspect_schedule, proposal
from render_board import render, write_views, board_ready, BOARD

STORE = STATE_PATH.parent / "loop.json"
MEM = WS / "MEMORY"
USER = WS / "USER" / "USER.md"
ONE = timedelta(days=1)
STATES = ("未开始", "进行中", "有风险", "卡住", "完成", "搁置")
RANK = ("外部时点", "阻塞他人", "交付验收", "目标到期", "自驱推进")
FIELDS = ("trigger", "principle", "prediction", "exception", "evidence")
BEGIN, END = "<!-- PRL cognition -->", "<!-- /PRL cognition -->"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def workspace_state():
    s = read_state()
    if not s or s.get("status") not in ALLOWED_EXISTING:
        raise ValueError("请先完成基础访谈")
    if s.get("runtime_workspace") != "runtime/workspace":
        raise ValueError("运行目录不匹配")
    rule = (MEM / "00.memory_agent.md").read_text(encoding="utf-8")
    if f"物理小时 < {s['boundary_hour']:02d}:00" not in rule:
        raise ValueError("记忆规则与逻辑日界线不一致")
    return s


def load_loop():
    return read(STORE) if STORE.is_file() else None


@contextmanager
def writing():
    # Only one local writer. File locks are released even when the process exits.
    with (STATE_PATH.parent / "write.lock").open("a+b") as lock:
        if __import__("os").name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def iso(value):
    result = date.fromisoformat(value).isoformat()
    if value != result:
        raise ValueError("日期请用 YYYY-MM-DD")
    return result


def task(raw, number, day):
    owner = one_line(raw.get("owner", "本人"), "owner", 30)
    priority = raw.get("priority", "交付验收")
    ring = raw.get("ring", "L1")
    if priority not in RANK or ring not in ("L1", "L2", "L3", "L4"):
        raise ValueError("优先级或目标环无效")
    start = iso(raw.get("date", day))
    due = iso(raw["due"]) if raw.get("due") else None
    if start < day or (due and due < start):
        raise ValueError("计划日期已过或晚于截止日期")
    return dict(id=str(number), name=one_line(raw["name"], "name", 12),
                action=one_line(raw["action"], "action", 100),
                expected=one_line(raw["expected"], "expected", 100),
                weekly=one_line(raw.get("weekly", raw["expected"]), "weekly"),
                owner=owner, ring=ring, priority=priority, due=due, date=start,
                status="未开始", reason="", origin=day)


def cognitive(state, data):
    if data.get("confirmed") is not True:
        raise ValueError("需要本人确认后再写入认知模式")
    items = data["patterns"]
    if not isinstance(items, list) or len(items) > 8:
        raise ValueError("请给出至多八条已确认模式")
    if not items and data.get("defer") is not True:
        raise ValueError("尚未确认模式，可明确暂缓")
    rows = ["## 认知模式与协作约定"]
    for idx, item in enumerate(items, 1):
        if item.get("confirmed") is not True:
            raise ValueError("存在未确认的认知模式")
        rows.append(f"\n### {idx} · {one_line(item['trigger'], 'trigger')}")
        for k, label in zip(FIELDS[1:], ("判断依据", "我应如何协作", "例外与反例", "用户确认依据")):
            value = one_line(item[k], k)
            rows.append(f"- {label}｜{value}")
    body = USER.read_text(encoding="utf-8")
    if BEGIN in body or END in body:
        if body.count(BEGIN) != 1 or body.count(END) != 1 or body.index(BEGIN) > body.index(END):
            raise ValueError("认知模式区标记冲突，请保留原文后核对")
        if not items:
            raise ValueError("暂缓不会清除既有模式")
        if data.get("replace") is not True:
            raise ValueError("修改前先逐条展示完整替换范围并确认 replace")
    if items:
        block = BEGIN + "\n" + "\n".join(rows) + "\n" + END
        if BEGIN in body:
            updated = body.split(BEGIN)[0] + block + body.split(END)[1]
        else:
            updated = body.rstrip() + "\n\n" + block + "\n"
        if updated.count(BEGIN) != 1 or updated.count(END) != 1:
            raise ValueError("无效模式标记")
        atomic_text(USER, updated)
    state.update(story_interview_status="COMPLETED" if items else "DEFERRED", updated_at=now_iso())
    atomic_json(STATE_PATH, state)


def seed(raw, day):
    if raw.get("confirmed") is not True or not isinstance(raw["tasks"], list):
        raise ValueError("请先确认目标与首日动作")
    if not raw["tasks"] and raw.get("empty_confirmed") is not True:
        raise ValueError("空计划需明确确认")
    return dict(start=day, goal=one_line(raw["goal"], "goal"), month=one_line(raw["month"], "month"),
                tasks=[task(r, i, day) for i, r in enumerate(raw["tasks"], 1)],
                history=[], reviews={}, proposals=[], revision=1)


def change(loop, raw, day):
    """Apply one confirmed batch or one evidence-backed night review in memory."""
    confirmed = raw.get("confirmed") is True
    if type(raw.get("revision")) is not int or raw["revision"] != loop["revision"]:
        raise ValueError("任务板版本已变化，请重新读取后合并")
    if not confirmed and raw.get("source") != "review":
        raise ValueError("操作需要用户审定或对账证据")
    if not raw.get("changes") or not isinstance(raw["changes"], list):
        raise ValueError("没有可应用的操作")
    for item in raw["changes"]:
        op = item["op"]
        evidence = one_line(item["evidence"], "evidence", 200)
        if op in ("goals", "add", "adopt", "reject", "resume") and not confirmed:
            raise ValueError("目标、用户承诺与规则修改需审定")
        if op == "add":
            new = task(item, len(loop["tasks"]) + 1, day)
            loop["tasks"].append(new)
            key = new["id"]
        elif op == "goals":
            for k in ("month", "goal"):
                if k in item:
                    loop[k] = one_line(item[k], k)
            key = "goals"
        elif op == "propose":
            key = f"R-{len(loop['proposals'])+1}"
            due = iso(item["due"])
            if due <= day:
                raise ValueError("预测检验日期必须晚于提议日")
            loop["proposals"].append(dict(id=key, rule=one_line(item["rule"], "rule"),
                prediction=one_line(item["prediction"], "prediction"), due=due,
                source=evidence, status="待裁决"))
        elif op in ("adopt", "reject", "evaluate"):
            key = item["id"]
            rule = next((r for r in loop["proposals"] if r["id"] == key), None)
            if not rule or rule["status"] != ("已采纳" if op == "evaluate" else "待裁决"):
                raise ValueError("提议不存在或已处理")
            if op == "evaluate":
                if not any(t["id"] == rule["task"] and t["status"] == "完成" for t in loop["tasks"]):
                    raise ValueError("提议尚未执行完成")
                if day < rule["due"] or item["outcome"] not in ("命中", "未中"):
                    raise ValueError("尚未到检验日或结论不明")
                rule.update(status=item["outcome"], result=evidence)
            else:
                rule.update(status="已采纳" if op == "adopt" else "已拒绝", decision=evidence)
                if op == "adopt":
                    action = task(item["task"], len(loop["tasks"])+1, day)
                    action["rule"] = key
                    loop["tasks"].append(action)
                    rule["task"] = action["id"]
        else:
            key = str(item["id"])
            t = next((t for t in loop["tasks"] if t["id"] == key), None)
            if not t or op not in ("update", "resume"):
                raise ValueError("任务或操作不存在")
            if (t["status"] in ("搁置", "完成")) != (op == "resume"):
                raise ValueError("已关闭条目只接受用户明确恢复")
            status = item["status"]
            if status not in STATES or (status == "搁置" and not confirmed):
                raise ValueError("状态无效或缺少搁置授权")
            if "date" in item or op == "resume":
                assigned = iso(item.get("date", day))
                if not confirmed or assigned < day:
                    raise ValueError("重排日期需要确认且不能过期")
                t.update(date=assigned)
            for k in ("action", "expected", "weekly", "due"):
                if k in item:
                    if not confirmed:
                        raise ValueError("修改计划需确认")
                    t[k] = iso(item[k]) if k == "due" else one_line(item[k], k, 100)
            t.update(status=status, reason=evidence)
        loop["history"].append(dict(at=now_iso(), day=day, key=key, op=op,
                                    source="用户" if confirmed else "对账", evidence=evidence,
                                    status=item.get("status", ""), revision=loop["revision"]+1))
    loop["revision"] += 1


def next_target(loop):
    start = date.fromisoformat(loop["start"])
    value = (MEM / "last_dream.md").read_text(encoding="utf-8").strip()
    if value in ("", "YYYY-MM-DD") or value == loop.get("legacy_probe"):
        return start
    last = date.fromisoformat(iso(value))
    receipt = read(MEM / "dream_receipts" / (value + ".json"))
    if receipt.get("status") != "COMMITTED" or receipt.get("logical_date") != value:
        raise ValueError("上次日结与提交记录不符，先核对再继续")
    return max(last + ONE, start)


def status(state, today, loop):
    target = next_target(loop) if loop else None
    due = target if target and target < today else None
    info = dict(today=today.isoformat(), target=str(due) if due else None,
                plan_date=str(due+ONE) if due else None,
                sunday=bool(due and due.weekday() == 6),
                month_end=bool(due and due.weekday() == 6 and
                               (due-6*ONE).month != (due+ONE).month),
                cognition=state.get("story_interview_status"), plan=bool(loop),
                revision=loop["revision"] if loop else None, board_ready=board_ready(today, current=True),
                schedule_status="UNVERIFIED", run_status="PENDING")
    try:
        check = inspect_schedule(state, today, state.get("automation_id"))
        info.update(check)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, OSError, sqlite3.Error) as exc:
        info["reason"] = str(exc)
    if loop and info["board_ready"]:
        info["board_ready"] = read(BOARD/"today.json").get("revision") == loop["revision"]
    return info


def begin(state, loop, d, today, resume):
    if d >= today or d != next_target(loop):
        raise ValueError("目标不是最早待闭合日")
    lease = STATE_PATH.parent / "night.json"
    if lease.is_file():
        old = read(lease)
        if old["logical_date"] == str(d) and old.get("status") == "RUNNING":
            if datetime.now(timezone.utc) - datetime.fromisoformat(old["started"]) < timedelta(hours=2) and not resume:
                raise ValueError("该日任务已启动，先核对是否仍在运行")
    info = dict(logical_date=str(d), started=now_iso(), status="RUNNING")
    atomic_json(lease, info)
    return info


def review(loop, d, today):
    day = d.isoformat()
    if day in loop["reviews"]:
        return loop["reviews"][day]
    if d >= today or d != next_target(loop):
        raise ValueError("只允许处理最早待闭合日")
    previous = BOARD / (day + ".json")
    if not board_ready(d):
        raise ValueError("缺少当日计划快照，按原始安排恢复后再对账")
    actions = read(previous)["planned"]
    settled = []
    for act in actions:
        events = [e for e in loop["history"] if e["key"] == act["id"] and e["day"] == day and e["status"]]
        last = events[-1] if events else None
        settled.append(dict(id=act["id"], name=act["name"], expected=act["expected"],
                            actual=last["evidence"] if last else "无证据",
                            status=last["status"] if last else "待核",
                            disposition="已闭合" if last and last["status"] == "完成"
                            else "按审定调整" if last else "待核，不自动顺延"))
    result = dict(logical_date=day, plan_date=str(d+ONE), results=settled,
                  week_end=d.weekday() == 6,
                  month_end=d.weekday() == 6 and (d-6*ONE).month != (d+ONE).month)
    loop["reviews"][day] = result
    loop["revision"] += 1
    return result


def commit(state, loop, d, today):
    day = d.isoformat()
    file = MEM / "dream_receipts" / (day + ".json")
    probe = MEM / "last_dream.md"
    if file.exists():
        old = read(file)
        if old.get("status") != "COMMITTED" or old.get("logical_date") != day:
            raise ValueError("既有提交异常，保留待核")
        if next_target(loop) == d and d < today:
            atomic_text(probe, day + "\n")
        return old
    if d >= today or d != next_target(loop) or day not in loop["reviews"]:
        raise ValueError("目标日未闭合或缺少日对账")
    bundle = ROOT / "runtime" / "dream-bundles" / day
    manifest = read(bundle / "manifest.json")
    lease = STATE_PATH.parent / "night.json"
    run = read(lease)
    if run["logical_date"] != day or run["status"] != "RUNNING":
        raise ValueError("未启动当日事务")
    start = datetime.combine(d, time(state["boundary_hour"]), tzinfo=ZoneInfo(state["timezone"]))
    if (manifest["window_start"] != start.isoformat()
            or manifest["window_end_exclusive"] != (start+ONE).isoformat()
            or manifest["message_count"] != len((bundle / "messages.jsonl").read_text(encoding="utf-8").splitlines())
            or not (bundle / "transcript.md").is_file()):
        raise ValueError("会话包时间或数量不符")
    a = read(MEM / "phase_a_receipt.json")
    b = read(MEM / "phase_b_receipts" / (day + ".json"))
    if not all(x.get("logical_date") == day for x in (manifest, a, b)):
        raise ValueError("日结日期不一致")
    if (manifest["timezone"] != state["timezone"] or manifest["boundary_hour"] != state["boundary_hour"]
            or manifest.get("scope") != state.get("l0_scope", "project")
            or any(s["invalid_rows"] for s in manifest["sessions"])
            or any(manifest["policy"].get(k) is not False for k in
                   ("background_automation_included", "unclassified_sessions_included",
                    "reasoning_included", "tool_payloads_included"))):
        raise ValueError("转写范围或完整性异常")
    if (a.get("status") != "COMPLETED" or b.get("status") != "COMPLETED"
            or a.get("messages") != manifest["message_count"] or b.get("audit") != "PASS"
            or not b.get("log_anchor") or day not in b["log_anchor"]
            or b["log_anchor"] not in (MEM / "MEMORY_LOG.md").read_text(encoding="utf-8")):
        raise ValueError("请核对工作固化、代谢、审计与日志")
    r = loop["reviews"][day]
    for flag, field in (("week_end", "weekly"), ("month_end", "monthly")):
        if r[flag] and b.get(field) != "COMPLETED":
            raise ValueError("待完成 " + field)
    plan = d+ONE
    if not board_ready(plan):
        raise ValueError("缺少次日任务板")
    data = dict(logical_date=day, plan_date=str(plan), status="COMMITTED", board="READY",
                automation_id=state.get("automation_id"), committed_at=now_iso(),
                manifest=sha256(bundle / "manifest.json"), messages=manifest["message_count"],
                board_sha256=sha256(BOARD / (str(plan)+".json")))
    atomic_json(file, data)
    atomic_text(probe, day + "\n")
    atomic_json(lease, dict(run, status="COMMITTED"))
    return data


def execute(args):
    state = workspace_state()
    today = logical_day(state)
    day = str(today)
    loop = load_loop()
    cmd = args.command
    if cmd == "status":
        return status(state, today, loop)
    if cmd == "schedule":
        return proposal(state)
    if cmd in ("start", "profile", "change"):
        raw = read(args.file)
        if not isinstance(raw, dict):
            raise ValueError("需要 JSON 对象")
    if cmd == "profile":
        cognitive(state, raw)
        return dict(cognition=state["story_interview_status"])
    if cmd == "start":
        if loop:
            raise ValueError("已存在计划，请使用 change")
        loop = seed(raw, day)
        if state.get("schema") != "prl.workbuddy.state.v2":
            # Keep evidence of legacy gaps separate from this new planning epoch.
            loop["legacy_probe"] = (MEM / "last_dream.md").read_text(encoding="utf-8").strip()
    if not loop:
        raise ValueError("请先完成目标访谈")
    if cmd == "change":
        if raw.get("date") and raw["date"] != (args.date or day):
            raise ValueError("反馈日期不匹配，请重新核对")
        if args.date:
            d = date.fromisoformat(iso(args.date))
            if d != next_target(loop) or d >= today or str(d) in loop["reviews"]:
                raise ValueError("只可给待对账的闭合日补证据")
            if any(c["op"] != "update" or set(c) - {"id","op","status","evidence"}
                   for c in raw["changes"]):
                raise ValueError("历史补证仅接受结果")
            day = str(d)
        change(loop, raw, day)
    if cmd == "begin":
        return begin(state, loop, date.fromisoformat(iso(args.date)), today, args.resume)
    if cmd in ("review", "commit"):
        d = date.fromisoformat(iso(args.date))
        if cmd == "commit":
            return commit(state, loop, d, today)
        if d != next_target(loop):
            raise ValueError("该日不在当前待处理窗口")
        review(loop, d, today)
        day = str(d+ONE)
    if cmd != "board":
        atomic_json(STORE, loop)
    write_views(loop)
    if cmd == "change" and args.date:
        day = str(today)
    board = render(loop, day, RANK, current=(day == str(today)))
    if day != str(today):
        render(loop, str(today), RANK)
    return dict(date=day, revision=loop["revision"], actions=len(board["actions"]),
                board=str((BOARD / (day + ".html")).relative_to(ROOT)))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="command", required=True)
    for c in ("status", "schedule", "board", "profile", "start", "change", "begin", "review", "commit"):
        sub = subs.add_parser(c)
        if c == "begin":
            sub.add_argument("--resume", action="store_true")
        if c in ("profile", "start", "change"):
            sub.add_argument("file", type=Path)
        if c in ("change", "begin", "review", "commit"):
            sub.add_argument("--date", required=c != "change")
    args = cli.parse_args()
    if args.command in ("status", "schedule"):
        if read_state() is None and args.command == "status":
            return {"status": "UNINITIALIZED"}
        return execute(args)
    workspace_state()
    with writing():
        return execute(args)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as exc:
        raise SystemExit(f"PRL 未完成，请核对输入或运行状态。{exc}")

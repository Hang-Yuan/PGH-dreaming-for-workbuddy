"""Project-local, regenerable PRL views. No network, CDN or browser storage."""
from __future__ import annotations

import html
import json
from datetime import date, timedelta
from pathlib import Path

from initialize import RUNTIME_WORKSPACE, atomic_json, atomic_text, sha256

BOARD = RUNTIME_WORKSPACE / "00 Focus Zone" / "PRL"
TEMPLATE = Path(__file__).with_name("board.html")
SECTIONS = ("今天你的优先级", "今天交给你的", "本周还差什么", "要你定的", "异常")
LIMITS = (5, 5, 8, 3, 2)


def week(d):
    year, number, _ = d.isocalendar()
    return f"{year}-W{number:02}"


def md(value):
    return html.escape(str(value), quote=False).replace("|", "&#124;")


def table(titles, rows):
    return ["| " + " | ".join(map(md, row)) + " |" for row in
            [titles, ["---"]*len(titles), *rows]]


def board_ready(day, current=False):
    name = str(day)
    receipt = BOARD / (name + ".ready.json")
    if not receipt.exists():
        return False
    try:
        check = json.loads(receipt.read_text(encoding="utf-8"))
        return (check["date"] == name and all(
            check[ext] == sha256(BOARD / (name+"."+ext)) and
            (not current or check[ext] == sha256(BOARD / ("today."+ext))) for ext in ("md","html","json")))
    except (ValueError, KeyError, OSError):
        return False


def write_views(loop):
    def write(name, lines):
        atomic_text(BOARD / (name + ".md"), "\n".join(lines) + "\n")
    tasks = loop["tasks"]
    write("goals", ["# 目标树", "", "## 长期目标", md(loop["goal"]),
                    "", "## 本月节点", md(loop["month"]), "", "## 周目标", ""] +
          table(["编号","短名","目标","负责人","上级","截止","环","状态","原因","还要做什么"],
                [[t["id"],t["name"],t["weekly"],t["owner"],t.get("rule",""),t["due"] or "待定",
                  t["ring"],t["status"],t["reason"],t["action"]] for t in tasks]))
    write("active", ["# 活跃任务",""] +
          table(["任务","到期","责任","来源","状态"],
                [[t["action"], t["due"] or "待定", t["owner"], "#"+t["id"], t["status"]]
                 for t in tasks if t["status"] not in ("完成","搁置")]))
    write("recursion", ["# 规则提议与到期检验",""] +
          table(["编号","偏差来源","修改","预测","到期","状态","裁决","结果"],
                [[r["id"],r["source"],r["rule"],r["prediction"],r["due"],r["status"],
                  r.get("decision",""),r.get("result","")] for r in loop["proposals"]]))
    write("approvals", ["# 审定与对账",""] +
          table(["时间","日期","键","来源","操作","依据"],
                [[e["at"],e["day"],e["key"],e["source"],e["op"],e["evidence"]]
                 for e in loop["history"]]))
    for day, r in loop["reviews"].items():
        review_file = BOARD / "reviews" / (day + ".md")
        if not review_file.is_file():
            lines = [f"# {day} 对账", ""] + table(["任务","预期","实际结果","状态","偏差和处置"],
                [[a["name"],a["expected"],a["actual"],a["status"],a["disposition"]]
                 for a in r["results"]])
            if not r["results"]:
                lines.append("\n当日无已排动作。")
            write("reviews/" + day, lines)
        if r["week_end"]:
            d = date.fromisoformat(day)
            for kind, key in [("week", week(d)), ("month", (d-timedelta(days=6)).strftime("%Y-%m"))]:
                if kind == "month" and not r["month_end"]:
                    continue
                name = "reviews/" + key
                if (BOARD / (name+".md")).exists():
                    continue
                lines = [f"# {key} 复盘底稿", "", "月目标 · " + md(loop["month"]), ""]
                for stamp, record in sorted(loop["reviews"].items()):
                    point = date.fromisoformat(stamp)
                    monday = point - timedelta(days=point.weekday())
                    if (week(point) if kind == "week" else monday.strftime("%Y-%m")) == key:
                        lines.append(f"- [{stamp}]({stamp}.md) · " + "、".join(
                            md(a["name"])+"（"+a["status"]+"）" for a in record["results"]))
                lines += ["", "## 偏差、处置和下一周期目标", "", "待复盘与审定。"]
                write(name, lines)


def assemble(loop, day, rank):
    d = date.fromisoformat(day)
    tasks = loop["tasks"]
    live = [t for t in tasks if t["status"] not in ("完成", "搁置")]
    current = sorted([t for t in live if t["date"] == day],
                     key=lambda t: (rank.index(t["priority"]), t["due"] or "9999-12-31"))
    chosen = current[:12]
    drive = next((t for t in current if t["priority"] == rank[-1] and t["owner"] == "本人"), None)
    if drive and drive not in chosen:
        chosen[-1] = drive
    own = [t for t in chosen if t["owner"] == "本人"]
    if drive and drive not in own[:5]:
        own.remove(drive)
        own.insert(4, drive)
    def label(t):
        return "#" + t["id"] + " " + t["name"] + " · " + t["action"]
    wait = [label(t) + " · 顺延待核" for t in live if t["date"] < day]
    candidates = []
    for t in sorted(live, key=lambda t: (rank.index(t["priority"]), t["due"] or "9999-12-31")):
        if t["date"] >= day or t["owner"] != "本人":
            continue
        if t["status"] in ("卡住", "有风险"):
            suggestion = "核对阻塞因素，确认恢复所需条件"
        else:
            suggestion = "核对上一次的结果，再决定是否继续" + t["action"]
        candidates.append(dict(id=t["id"], action=suggestion, expected=t["expected"],
                               source=t["date"], goal=t["weekly"]))
    if not chosen and not candidates and not any(t["date"] > day for t in live):
        candidates.append(dict(id="", source=day, goal=loop["month"],
                               action="复核本月目标并选择下一项可交付成果",
                               expected="确认一个有执行人、日期和验收标准的动作"))
    if candidates and not wait:
        wait.append(candidates[0]["action"])
    for r in loop["proposals"]:
        if r["status"] == "待裁决" or (r["status"] == "已采纳" and r["due"] <= day):
            wait.append(f'{r["id"]} · {r["rule"]} · ' +
                        ("待裁决" if r["status"] == "待裁决" else "到期检验 " + r["prediction"]))
    issues = [label(t) + " · " + (t["reason"] or "已过截止日") for t in live
              if t["status"] in ("有风险","卡住") or (t["due"] and t["due"] < day)]
    if len(current) > 12:
        issues.insert(0, f"今日超出容量 {len(current)-12} 项，请重新排期")
    remaining = [t for t in live if t["date"] <= str(d+timedelta(days=6-d.weekday()))]
    groups = [[label(t) for t in own],
              [label(t)+" · "+t["owner"] for t in chosen if t["owner"] != "本人"],
              ["#"+t["id"]+" "+t["weekly"] for t in remaining], wait, issues]
    return dict(date=day, week=week(d), goal=loop["goal"], month=loop["month"],
                revision=loop["revision"], actions=chosen, pending=wait, issues=issues, candidates=candidates[:3],
                week_tasks=[t for t in tasks if week(date.fromisoformat(t["date"])) == week(d)],
                briefing={key: g[:limit] for key,g,limit in zip(SECTIONS,groups,LIMITS)})


def render(loop, day, rank, current=True):
    data = assemble(loop, day, rank)
    previous = BOARD / (day + ".json")
    original = json.loads(previous.read_text(encoding="utf-8"))["planned"] if previous.exists() else []
    prior_ids = {t["id"] for t in original}
    data["planned"] = original + [t for t in data["actions"] if t["id"] not in prior_ids]
    dow = "一二三四五六日"[date.fromisoformat(day).weekday()]
    lines = [f"# {day} 周{dow} · 每日任务板", "", md(loop["goal"]), "", "本月 · "+md(loop["month"]), ""]
    for group, items in data["briefing"].items():
        lines.extend(["## " + group, ""] + (["- "+md(s) for s in items] or ["暂无"]) + [""])
    if data["candidates"]:
        lines.extend(["## 待确认的下一步", ""])
        for t in data["candidates"]:
            lines.append("- " + md(t["goal"]) + " · " + md(t["action"]) + " · 验收 " + md(t["expected"]))
        lines.append("")
    lines.append(f"**{day} 周{dow} · 环内计划（PRL 起草）**")
    if not data["actions"]:
        lines.append("\n今天暂无已确认动作。请核对待定项或添加计划。")
    for i, t in enumerate(data["actions"], 1):
        lines += ["", f"*条目 {i} — [{t['ring']}] {md(t['name'])} · 执行：{md(t['owner'])}*",
                  f"- 本轮目标：{md(t['weekly'])}，上级：#{t['id']}", "- 动作："+md(t["action"]),
                  "- 预期："+md(t["expected"])+" · "+(t["due"] or day),
                  "- 实际结果："+md(t["reason"] or "待填"), "- 偏差和处置：待对账"]
    markdown = "\n".join(lines) + "\n"
    safe_data = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    page = TEMPLATE.read_text(encoding="utf-8").replace("__PRL_DATA__", safe_data)
    for name in ([day, "today"] if current else [day]):
        atomic_json(BOARD / (name+".json"), data)
        atomic_text(BOARD / (name+".md"), markdown)
        atomic_text(BOARD / (name+".html"), page)
    hashes = {ext: sha256(BOARD/(day+"."+ext)) for ext in ("md","html","json")}
    atomic_json(BOARD/(day+".ready.json"), dict(date=day, **hashes))
    return data

---
title: PRL 访谈与操作字段
updated: 2026-12-29
---

# 给 WorkBuddy 的输入说明

用户可直接说话。以下是助手落盘的 JSON 数据格式。`.pgh/` 和 `runtime/` 仅供本机使用。文件采用 UTF-8，文本字段为单行。所有示例都是虚构数据，实际日期取 `python3 scripts/prl.py status`。禁止将示例当作用户回答。

## 基础访谈

`.pgh/init-input.json` 的完整示例

```json
{
  "confirmed": true, "user_display_name": "小林", "language": "中文",
  "primary_use": "准备一门摄影课", "current_mainline": "完成第一期课程",
  "current_constraints": "周三才能借到设备",
  "assistant_name": "小助", "assistant_role": "课程助理", "relationship": "讨论伙伴",
  "style_preference": "先说今天该做什么", "sensitive_data_boundary": "不记学员姓名",
  "sleep_time": "23:30", "wake_time": "07:30", "timezone": "Asia/Shanghai",
  "boundary_hour": 4, "night_runtime_availability": "夜间在线"
}
```

## 认知模式

`.pgh/profile.json` 中每条都需确认。再次保存时用 `"replace":true` 和完整保留列表，仅替换程序标记的认知模式区。用户明确暂缓用 `{"confirmed":true,"patterns":[],"defer":true}`，不删除既有模式。

```json
{"confirmed":true,"patterns":[{"confirmed":true,"trigger":"课程内容取舍",
"principle":"先判断初学者能否做出作品","prediction":"先给一个可以试做的例子",
"exception":"评估设备安全时先列风险","evidence":"本人确认试讲中先做样片更有效"}]}
```

## 首次计划

`.pgh/start.json` 中省略 date 就是今天。若只确认空计划，用 `"tasks": [], "empty_confirmed": true`。每个任务的短名不超过 12 字，动作和验收各不超过 100 字。按真实日期填写 date 和 due，格式 YYYY-MM-DD。每个日期至多选 12 项，超量提示重排。本人用“本人”，协作填实际执行者。环为 L1 个人、L2 AI、L3 团队、L4 客户。priority 依次为外部时点、阻塞他人、交付验收、目标到期、自驱推进。

```json
{"confirmed":true,"goal":"完成摄影课","month":"完成试讲","tasks":[
  {"name":"样片","weekly":"完成第一讲","action":"试拍一组逆光人像",
   "expected":"交给助教三张可讲解的对照片","owner":"本人","ring":"L1","priority":"自驱推进"}
]}
```

## 变更和审定

`.pgh/change.json` 使用 status 返回的整数 revision。每项附简短、去敏的 evidence。按用户指令写 confirmed，夜间仅有事实证据时改用 `"source":"review"` 并省略 confirmed。历史补证另加命令行 `--date D`，只接受最早待对账日的 update 结果。一次批次任一项不合法，整批不写。

```json
{"confirmed":true,"revision":1,"changes":[
  {"op":"update","id":"1","status":"完成","evidence":"助教已确认三张样片"}
]}
```

- update 可设未开始、进行中、有风险、卡住、完成、搁置。已关闭用 resume 明确恢复。重新排期加入 date，修改动作或验收用 action、expected。完成、搁置退出今日清单，历史留在周表。另一天有不同交付物时用 add，字段与首日任务相同。
- goals 更新 goal 或 month。propose 含 rule、prediction、due。adopt 含 id（如 R-1）和 task（完整执行动作），reject 含 id，evaluate 含 id 和 outcome（命中或未中）。每项都要 evidence。目标调整和采纳需本人确认。
- `.pgh/loop.json` 为本实例活动计划、审定和日对账的唯一写入源。运行区 `00 Focus Zone/PRL/` 中的 goals、active、approvals、recursion、日期板和 today 是生成视图。周工作台继续承载实际工作流水，保留该目录入口。每日 Markdown 方便阅读，HTML 可记录反馈，JSON 供程序使用。周、月复盘底稿在 reviews 下，可填结论。

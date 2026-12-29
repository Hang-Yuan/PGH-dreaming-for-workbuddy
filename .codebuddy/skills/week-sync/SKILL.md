---
name: week-sync
description: 运行 [AI 名字] 的轻量启动同步。每次新会话或上下文压缩后自动使用：汇总本周状态与上次工作断点，校验最近做梦探针，通过每日做梦补跑最多三个缺失的有效工作日，并提醒尚未完成的周日工作复盘。
---

# 周同步（`week-sync`）

恢复工作方位，并核验离线记忆闭环是否顺利跨过昨夜。

## 边界

- 默认只读；仅在梦断档触发 N 级 `daily-dream` 补跑时产生写入。
- 健康启动时不读取情景记忆池或语义记忆池。
- 不编辑 `_current.md`、长期记忆或项目文件。
- 不直接检查 `MEMORY_LOG`；只有探针与日志一致性存在争议时才派 `storage-agent` 读取。

## 加载链

**上游**：`CODEBUDDY.md §B · 启动序列` 第 5 步。

**输入**：`.pgh/state.json`、`_current.md`、`<WORKSPACE_ROOT>/MEMORY/00.memory_agent.md`、`<WORKSPACE_ROOT>/MEMORY/last_dream.md`。

**同级技能**：`daily-dream` 负责缺日恢复；`daily-dream` 的周段分支负责周日工作复盘。

## 启动流程

### 第 1 步 · 先看今天

执行 `python3 scripts/prl.py status`。未初始化按 initialize-pgh 走。若已建计划且 board_ready 为 false，运行 `python3 scripts/prl.py board` 重建当日视图。读 today.md、goals.md、最近一次真实推进，核对日期，先告诉用户第一步与验收方式。普通问答直接处理，不反复拉回访谈。缺档案、未核排程、自然首跑待验各自报告，不影响手动使用。

### 第 2 步 · 查缺日和排程

以 status 的 target 为最早待闭合日。初次启用前的时间不追补。没有目标日则不做梦。只读索引不可用时报告具体原因。profile、任务板和定时任务分开检查。排程回读以 status 当次结果为准，旧的 ACTIVE_VERIFIED 只表示上次保存时已核。暂停、额度或权限问题按 docs/schedule_interview.md 处理，不重复建任务。自然首跑要求计划触发、账号、目录、成功终态、同日提交与日期探针、次日板一致。

### 第 3 步 · 恢复

首次真人会话先查本日任务是否已到点或正在执行，未到点或仍运行时等待原生排程。用户选择手动模式时不自主启动。已启用且到时缺勤后由 daily-dream 顺序处理缺日，每轮最多处理最近三个待办名额，逐次重读 target，从最早缺日开始，不跳日。未获后台执行能力时如实说明。超过三天的剩余日期保留，下次继续。失败报告停止点，不动完成标记。历史 PGH 数据与新计划起算日分开核对。

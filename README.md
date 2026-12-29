---
title: PRL for WorkBuddy
version: 1.4.0-workbuddy.1
updated: 2026-12-29
---

# PRL for WorkBuddy · 预测递归环

把一次对话里的取舍、目标和行动，接到第二天的工作里。首次使用就会拿到一张本地任务板。之后可以用日常对话更新进展，让 WorkBuddy 在每天约定的时间核对结果，生成下一天的计划。

## 下载后第一步

1. 点 GitHub 右上方 **Code → Download ZIP**，完整解压到长期保留的位置。也可以克隆仓库。使用可运行 Python 3.9+ 的 WorkBuddy 桌面端，建议 Python 3.12。Windows 缺时区库时运行 `python -m pip install tzdata`。如本机命令是 python 或 py -3，手动命令相应替换。
2. 在 WorkBuddy 以**本地项目**打开能直接看到 CODEBUDDY.md 的文件夹。检查隐藏目录 .codebuddy 也存在。查看项目规则与脚本后再信任目录，按需审核 hooks。受限模式可能不加载项目技能。无需单独复制技能或配置服务器。
3. 在该项目的对话里发送这一句。

> 请先读项目根目录的 CODEBUDDY.md，开始初始化 PRL。带我完成认知访谈，做出第一张任务板，再陪我设置每天的定时任务。

旧口令“开始初始化 PGH”仍可用。可以随时说“先到这里”，回来时说“继续初始化”。如果项目技能没有自动加载，直接让助手读取 `.codebuddy/skills/initialize-pgh/SKILL.md` 并照做。

## 第一天会得到什么

- **协作方式**。聊一次真实取舍，再给一个反例。助手复述它理解的判断依据、适用场景和准备采取的行动。逐条确认后才保存。可以先跳过，随时说“补做认知访谈”。
- **今天的任务板**。把长期方向落到月目标、周产出和当天动作。可打开 `runtime/workspace/00 Focus Zone/PRL/today.html`，或直接在对话中看 today.md。板上有今日、我的、协作和本周四个视图。填写结果后点击“生成反馈”，复制回原项目确认，再打开更新后的板。
- **每天的定时任务**。助手会根据作息生成设置。确认后在 WorkBuddy 的 **定时任务 → 新建 → 本地** 选当前项目和每天运行时间，已有任务优先原位更新。[设置步骤与首跑检查](docs/schedule_interview.md) 写明了每项该填什么。电脑无法常开时可先手动使用。

第二天可说“看今天的板，先说最重要的一件事”。完成和搁置的任务退出今日清单，缺证据的旧任务进入待核。遇到反复偏差，可以提议一条新做法，约定检验日期，再看实际结果。

## 工作方式

采用 PRL v1.4.0 的单机 WorkBuddy 适配。工作区保存项目事实和进展。记忆系统从本项目的人类会话中整理经历，用户本人决定身份层变化。工作环按日对账，周日复盘，按周一归属判断月界。一个本地任务串联这些步骤，输出任务板与五段晨报。双端协同、外部消息推送和云部署不在本适配范围。原仓库地址及已有本地目录沿用，老用户请先备份原项目，保留 .pgh 与 runtime，在原目录更新后说“继续初始化 PRL”。旧档案不会自动重建。

- [首次访谈与输入字段](docs/onboarding.md) · [定时任务向导](docs/schedule_interview.md) · [适配和恢复](docs/核心分流.md)
- [项目入口](CODEBUDDY.md) · [版本记录](CHANGELOG.md) · [MIT 许可](LICENSE)

## 隐私与核验

私有输入、会话提取包和产物在 .pgh、runtime 下，勿上传或将整个使用过的目录发给他人。会话仍由你所选的 WorkBuddy 服务处理。此项目不会替你改动全局记忆和账号设置。只有受信项目才允许加载项目配置。

```bash
python3 scripts/prl.py status
python3 scripts/check.py
```

终端用户可用 `python3 scripts/initialize.py --interactive` 建立基础资料，再回 WorkBuddy 说“继续初始化”。维护者从不含运行资料和账号远端配置的干净 Git 副本发布，指定仓库外 PGH_RELEASE_MARKS_FILE 并运行 `python3 scripts/check.py --release`。

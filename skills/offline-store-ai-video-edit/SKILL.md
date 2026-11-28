---
name: offline-store-ai-video-edit
description: Portable AI video editing workflow for offline stores and short-form video creators — facts-first semantic editing, native captions, editable ChatCut Desktop project delivery, and pluggable store profiles.
---

# Offline Store AI Video Edit Workflow (`offline-store-ai-video-edit`)

本技能是工作区视频剪辑规范的**唯一维护源**（默认位于 `skills/offline-store-ai-video-edit/`，支持安装到 Antigravity、Claude Code、Codex、Cursor 等任意支持 `SKILL.md` 的 Agent）。首次接手实质剪辑任务时，依次通读本文件及以下两份参考：

1. [editing-rules.md](references/editing-rules.md) — 剪辑优先级、信息密度、问答保护、防 ASR 误识、基础字幕/音频、人脸打码分流与可选行业 Profile 风格开关。
2. [workflow-and-delivery.md](references/workflow-and-delivery.md) — 2 层标准任务目录、先事实后方案闸门、ChatCut CLI 落剪校验、交付前核对清单、剪映边界与 7 天清理。

*(可选的线下门店风格与合规配置模板见仓库 `profiles/offline-store-template/`，默认不强制开启，按需挂载。)*

---

## 1. 核心原则与工具入口

- **原生多模态直审**：音频听审（`.mp3`/`.wav`）与审片帧检查（`.jpeg`）直接使用当前 Agent 的原生多模态读取能力，不绕道外部第三方听审 API。
- **工具箱唯一入口**：操作本地 ChatCut Desktop 工程一律优先调用 `scripts/edit_kit/` 里的标准 CLI（`cc_backup.py`、`cc_cut.py`、`cc_captions.py`、`cc_validate.py`、`cc_preview.py`），**禁止在任务目录下反复重写一次性读写/落剪/字幕/预览脚本**。
- **默认执行器**：`chatcut_desktop` MCP（所有路径通过 `.env` 或跨平台默认值自动解析，不写死本机绝对路径）。
- **底座极简 + 风格可插拔**：默认交付**基础精剪 + 关联音画 + 清晰单轨原生字幕**；若本次任务加载了某个门店配置包（`profiles/<profile_name>/profile.json`），则按该配置包开启对应可选风格（如 `1.2x` 节奏、双人分轨字幕、独立轻音效、纯透明视觉包装、行业违禁词表与人员白名单）。

---

## 2. 不可妥协的红线

1. **资产与基线保护**：实质编辑前必留基线备份与 SHA256；局部精修保护同一工程，新方案/重剪另建 `vN` 时间线并冻结旧版；写入前复核哈希防覆盖用户手改；不移动或改名被既有工程引用的原片路径。
2. **事实与问答边界**：允许探索不同叙事钩子与结构，但事实、人物、金额与原话不可臆造或跨人串混；问答保护区与影响本次修改的疑点须在落剪前核实裁定；大幅核心删改交用户拍板。
3. **交付边界**：B-roll 默认由用户手动添加；**不默认导出最终成片、不自动发布**；技术检查通过 ≠ 用户验收，各项验证状态如实分开记录。
4. **目录隔离**：只在当前任务目录工作，严禁越权扫描、修改或删除用户的归档/回收目录。

---

## 3. 工程命名与标准工作阶段

- **工程与时间线命名**：`MMDD-任务标识`（`MMDD` 取首次实质剪辑日期），版本仅追加 ` v1`/` v2`，不附加冗余修饰词；磁盘目录用 `_` 替换非法路径字符。
- **标准工作阶段**：
  `ANALYSIS → CUT_PLAN → AROLL_EDIT → AROLL_VALIDATE → SUBTITLE/OPTIONAL_PACKAGING → FINAL_VALIDATE → USER_REVIEW`
  先定事实与 A-roll 结构稳定，再铺字幕与可选包装/音效，避免整片返工。

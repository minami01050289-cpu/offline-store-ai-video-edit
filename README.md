# Offline Store AI Video Edit (`offline-store-ai-video-edit`)

> **A practical, low-friction AI video editing workflow for offline stores & personal IP creators.**
> Turn hours of raw footage into editable ChatCut Desktop projects with native captions, audio polish, and pluggable store style profiles — powered by a single multimodal AI Agent and zero-dependency Python CLIs.

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Core Toolkit: Stdlib Only](https://img.shields.io/badge/edit__kit-stdlib%20only-brightgreen.svg)](#)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

---

## 简介

这是一款针对**线下实体门店与个人 IP** 的开源 AI 自动剪辑工作流——你可以直接让你的 AI Agent 接手门店日常跟拍、第一视角服务记录或个人口播素材，自动完成从**语义剪辑、原生字幕到动态包装**的全流程可编辑工程交付。

> **强烈建议使用具备原生多模态能力的模型/Agent 执行此工作流**（能够直接看审片接触表图片、直接听混音 MP3 查切口与错别字，效果与纯文本模型完全不在一个量级）。

经过多条真实门店工程反复试错打磨，从**语音转写、语义主线筛选、防误删问答保护、无损时间线落剪，到动态效果、透明文字包装与节拍音效**，这套工作流已经跑通了一条完整且流畅的链路。现在你可以把长达**几十分钟甚至几个小时**的原始素材直接丢给你的 Agent，让它先帮你理清事实、出方案，拍板后自动产出**可直接在 ChatCut Desktop / 剪映里继续微调的可编辑工程**。

---

## 整体流程

```mermaid
flowchart LR
    A["几十分钟~数小时原始素材<br/>(单机位 / 多机位)"] --> B["scripts/transcribe_local.py<br/>本地 Whisper 批量转写<br/>(支持低电平增益补转)"]
    B --> C["多模态 Agent 语义梳理<br/>人物核对 + EVENTS.json<br/>产出 2~3 套剪辑主线方案"]
    C -->|"你拍板选定方案"| D["cc_backup.py + cc_cut.py<br/>写前基线备份 + 声明式落剪<br/>(关联音画 / 支持变速与微秒入点)"]
    D --> E["cc_captions.py + 可选风格包<br/>单轨/双人分轨原生字幕<br/>+ 可选轻音效与透明文字包装"]
    E --> F["cc_validate.py + cc_preview.py<br/>多轨体检 + 接触表与混音 MP3<br/>原生多模态直审"]
    F --> G["ChatCut Desktop / 剪映<br/>你只需最后审看、按需补码与配 BGM"]
```

---

## 为什么这套工作流更稳、门槛更低？

1. **先看事实再动刀，不盲剪跑偏**：接手几十分钟长素材时，默认先全量转写 + 抽帧梳理真实事件脉络，给你 2–3 套有差异的剪辑主线方案，拍板后再落剪。
2. **开箱极简底座 + 门店 Profile 插件化**：
   - **普通创作者**：装上 Skill 直接用默认底座（基础高密精剪 + 清晰单轨原生字幕 + 音画防错位），0 配置负担；
   - **线下门店 / FDE 驻场交付**：把 `profiles/offline-store-template/` 复制一份改成新门店配置，即可按需开启 **`1.2x` 快节奏 + `1.0x` 原速收尾、门店白字 vs 客户暖黄双人分轨字幕、独立轻音效轨、纯透明细线视觉包装、行业合规违禁词表与员工人脸白名单**，轻松复制到不同实体门店。
3. **单 Agent 跑通全链路，工具箱零第三方依赖**：`scripts/edit_kit/` 仅依赖 Python 3.10+ 标准库、本地 ChatCut Desktop MCP 与 `ffmpeg`，自动适配 Windows / macOS / Linux。
4. **防翻车安全机制**：编辑前强制整包快照并校验每条时间线 SHA256；拒绝覆盖非空时间线，强制按 `v1 / v2 / v3` 迭代，保护你在剪辑软件里的每一次手动精修；绝不擅自导出或发布。
5. **诚实的技术边界（不硬扛伪自动化）**：多人同框 + 手持大摇镜 + 化妆镜反射的现场素材，默认跳过不稳定的抽帧插值打码，直接交付干净无码工程，交由你在剪映/ChatCut 里用原生跟踪或手动打码，省去反复返工。

---

## 5 分钟快速上手

### 第 1 步：准备环境
- **Python 3.10+**
- **ChatCut Desktop**（需启用本地 MCP）
- **ffmpeg**（用于生成听审 MP3 及低电平音频增益，加入 `PATH` 或写入 `.env`）
- *（可选）* **faster-whisper**：如需本地离线批量转写长素材，执行 `pip install faster-whisper`

### 第 2 步：配置路径（可跳过，默认自动探测）
```bash
cp .env.example .env
```
Windows / macOS / Linux 的默认 ChatCut 与 `ffmpeg` 路径会自动探测；只有自定义安装路径时才需要改 `.env`。

### 第 3 步：一键安装 Skill 到你的 Agent
```bash
# 安装到 Antigravity
python scripts/install_skill.py --antigravity

# 或安装到 Claude Code / Codex / Cursor
python scripts/install_skill.py --claude
python scripts/install_skill.py --codex
python scripts/install_skill.py --cursor

# 或安装到你的剪辑工作区目录
python scripts/install_skill.py --workspace /path/to/your-video-workspace
```
需要时可顺手将 `AGENTS.example.md` 复制到你的工作区根目录并改名为 `AGENTS.md`。

### 第 4 步：开始把素材交给 Agent
对你的多模态 Agent 说类似这样的话即可启动完整流程：
> “请按 `offline-store-ai-video-edit` 规范接手素材目录 `/path/to/raw_clips`：先做全量转写和事实语义梳理，给我 2–3 套剪辑主线方案，等我拍板后再落剪到 ChatCut。”

若要启用某家线下门店的专属风格与合规词表，只需补充一句：
> “本次加载配置包 `profiles/client-store-a/`。”

---

## 常用 CLI 速查（Agent 自动调用，也可手动执行）

```bash
# 1) 本地批量转写整个素材文件夹（低电平副机位可加 --boost-db 18）
python scripts/transcribe_local.py /path/to/raw_clips --output-dir ./analysis/20261128_demo/preview

# 2) 写前创建基线备份与 SHA256 清单
python scripts/edit_kit/cc_backup.py create --project-id <PROJECT_UUID> --out-dir ./analysis/20261128_demo/backup

# 3) 按 plan.json 声明式落剪（自动关联音画、支持变速与 2 帧音频平滑）
python scripts/edit_kit/cc_cut.py \
  --project-id <PROJECT_UUID> \
  --plan ./analysis/20261128_demo/preview/plan_v1.json \
  --timeline-name "1128-demo v1" --smooth-frames 2 --activate

# 4) 导入单轨基础字幕（或用 import-dual 导入门店/客户双人分轨字幕）
python scripts/edit_kit/cc_captions.py import \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --srt ./analysis/20261128_demo/preview/v1_captions.srt \
  --preset plain-readable

# 5) 多音轨结构体检 + STATE.json 账实核对 + 渲染接触表与混音 MP3
python scripts/edit_kit/cc_validate.py check \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --state-json ./analysis/20261128_demo/STATE.json
python scripts/edit_kit/cc_preview.py \
  --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
  --out-dir ./analysis/20261128_demo/preview --views both --prefix v1_qa
```

更多参数详见 [scripts/edit_kit/README.md](scripts/edit_kit/README.md)。

---

## 仓库目录结构

```text
offline-store-ai-video-edit/
├── README.md                                  # 项目说明与快速上手
├── LICENSE                                    # MIT 开源协议
├── .env.example                               # 跨平台环境变量模板
├── AGENTS.example.md                          # 工作区 Agent 入口规则模板
├── skills/offline-store-ai-video-edit/        # 核心工作流 Skill（3 层精简结构）
│   ├── SKILL.md
│   └── references/
│       ├── editing-rules.md                   # 剪辑原则、信息密度、问答保护、字幕/音频与打码分流
│       └── workflow-and-delivery.md           # 任务目录、先事实后方案闸门、校验清单与剪映边界
├── profiles/offline-store-template/           # 可选线下门店风格包模板（FDE 快速复制复用）
│   ├── README.md
│   ├── profile.json                           # 1.2x 节奏 / 双人字幕 / 轻音效 / 透明包装开关
│   ├── forbidden-words.txt                    # 可自定义行业违禁词与规范用字
│   ├── speaker-roster.json                    # 出镜员工/主理人白名单模板
│   └── caption-style.json                     # 双人分轨字幕样式模板
├── scripts/
│   ├── install_skill.py                       # 一键安装 Skill 到各 Agent 宿主
│   ├── transcribe_local.py                    # 跨平台本地 faster-whisper 批量转写（含增益补转）
│   └── edit_kit/                              # ChatCut Desktop 标准 CLI（零第三方依赖）
│       ├── mcp_client.py                      # 跨平台 MCP stdio 客户端与路径探测
│       ├── cc_backup.py                       # 基线备份与 SHA256 防篡改校验
│       ├── cc_cut.py                          # 声明式 A-roll 落剪
│       ├── cc_captions.py                     # 单轨 / 双人分轨原生字幕导入与违禁词拦截
│       ├── cc_validate.py                     # 多音轨结构校验、STATE.json 对账与 WAV RMS 探测
│       ├── cc_preview.py                      # 接触表 .jpeg 与混音 .mp3 渲染
│       └── README.md
├── examples/                                  # 脱敏示例数据（plan / srt / STATE / EVENTS）
└── tests/
    └── check_opensource_clean.py              # 隐私脱敏扫描、语法校验与 CLI 冒烟测试
```

---

## 开源自检与安全保障

项目内置发布前自检脚本，提交或二次分发前可一键检查是否有本机路径/隐私词泄露、JSON 格式错误或 CLI 依赖异常：

```bash
python tests/check_opensource_clean.py
```

---

## License

[MIT](LICENSE)

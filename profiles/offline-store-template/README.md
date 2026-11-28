# 线下门店服务通用 Profile 模板（`offline-store-template`）

> 本目录是可选的**行业配置包（Profile）模板**，面向美业、探店、康养、餐饮、教培、医疗美容等**线下门店实拍 / 第一视角服务**场景。
> 普通用户若只做常规口播/短视频基础剪辑，可直接忽略本目录；若用于**门店 FDE（驻场交付）**或团队批量复制，按以下步骤 3 分钟接入新门店。

## 如何使用（FDE 驻场复用步骤）

1. 复制本目录为新客户私有配置（默认已在 `.gitignore` 中忽略，不会误传至公开仓库）：
   ```bash
   cp -r profiles/offline-store-template profiles/client-store-a
   ```
2. 按客户实际情况填写 4 份配置文件：
   - `profile.json`：开关本门店的可选风格（是否启用 `1.2x` 节奏、双人分轨字幕、独立轻音效、纯透明视觉包装、多人场景打码分流策略）。
   - `forbidden-words.txt`：填入行业/平台合规违禁词、称谓红线与强制规范用字。
   - `speaker-roster.json`：登记授权出镜的主理人/技师/顾问白名单（防 ASR 误识人名，防打码误伤员工）。
   - `caption-style.json`：微调门店方 vs 顾客方的双轨字幕字体、字号与颜色。
3. 在调用工具链或提示 Agent 时显式指向该 Profile 目录即可：
   ```bash
   python scripts/edit_kit/cc_captions.py import-dual \
     --project-id <PROJECT_UUID> --timeline-id <TIMELINE_UUID> \
     --primary-srt ./preview/v1_staff.srt \
     --secondary-srt ./preview/v1_customer.srt \
     --forbidden-file ./profiles/client-store-a/forbidden-words.txt
   ```

# AGENTS.md - 凌一开发 开发者手册

> **版本:** 5.0.1 | **平台:** Windows | **Python:** 3.11+ | **Conda 环境:** myAuto

---

## 一、项目概述

**凌一开发** 是一款基于 AI 的桌面应用，输入B站视频链接，自动下载音频、语音转字幕、AI生成结构化 Markdown 学习笔记，一键完成。

核心技术栈：

| 组件 | 技术 |
|------|------|
| GUI 框架 | CustomTkinter + tkinterdnd2（拖拽） |
| AI 接口 | OpenAI SDK（兼容 DeepSeek / GPT） |
| 语音识别 | 必剪 Bcut ASR（免费） |
| 视频下载 | yt-dlp + ffmpeg |
| 截图引擎 | ffmpeg（图文笔记） |
| 授权系统 | HMAC-SHA256 离线验证 + 试用期 |
| 配置管理 | JSON 文件 + 环境变量 |
| 日志系统 | Python logging |

---

## 二、项目结构

```
myAuto/
├── main.py                          # 应用入口
├── start.bat                        # Windows 一键启动脚本
├── build_exe.bat                    # PyInstaller 打包脚本
├── build_exe.spec                   # PyInstaller 打包配置
├── package.bat                      # 源码安全打包脚本
├── get_machine_id.bat               # 获取机器码脚本（可选）
├── requirements.txt                 # Python 依赖
├── .env                             # 环境变量配置
├── README.md                        # 用户手册
├── AGENTS.md                        # 本文件 - 开发者手册
│
├── src/                             # 源代码
│   ├── config/settings.py           # 配置管理（含双模板 prompt）
│   ├── gui/app.py                   # GUI 主程序（含所有对话框）
│   ├── licensing/license_manager.py # 授权验证 + 试用期逻辑
│   ├── summarizer/ai_summarizer.py  # AI 总结引擎（支持流式输出）
│   ├── downloader/bili_downloader.py# B站音频/视频下载
│   ├── asr/bcut_asr.py              # 必剪语音识别
│   ├── asr/base_asr.py              # ASR 基类
│   ├── asr/asr_data.py              # ASR 数据结构
│   ├── screenshot/video_screenshotter.py # 视频截图引擎
│   ├── utils/machine_id.py          # 硬件指纹生成（带缓存）
│   └── utils/logger.py              # 日志工具
│
├── tools/                           # 开发者工具（严禁泄露给用户）
│   ├── license_generator_gui.py     # 授权码生成器 GUI（按版本生成）
│   ├── generate_license.py          # 授权码生成 CLI
│   └── run_license_generator.bat    # 启动生成器脚本
│
├── data/                            # 运行时数据
│   ├── config.json                  # 用户配置（含激活码、试用签名）
│   ├── machine_id.cache             # 机器码缓存
│   ├── audio/                       # 下载的音频
│   ├── subtitles/                   # ASR 生成的字幕
│   ├── summaries/                   # AI 生成的笔记
│   ├── video/                       # 下载的视频（截图用）
│   ├── images/                      # 视频截图
│   ├── cache/                       # AI 响应缓存
│   └── asr_cache/                   # 语音识别缓存
│
└── logs/                            # 应用日志
```

---

## 三、开发环境搭建

### 3.1 前置要求

- **Conda/Miniconda**：用于创建独立 Python 环境
- **Python 3.11+**：推荐 3.11 或 3.12
- **Git**：用于版本控制（可选）
- **ffmpeg**：音视频处理（项目根目录已包含 `ffmpeg.exe`）

### 3.2 首次安装

```bash
# 1. 创建 conda 环境
conda create -n myAuto python=3.11 -y

# 2. 激活环境
conda activate myAuto

# 3. 安装依赖
pip install -r requirements.txt

# 4. 验证安装
python diagnose.py
```

**⚠️ 重要提示：**
- 每次开发前必须先激活 `myAuto` 环境
- 如果忘记激活，会导致模块找不到或版本冲突
- 建议使用 `start.bat` 自动激活环境

### 3.3 日常开发

```bash
# 方式一：批处理启动（推荐，自动激活环境）
start.bat

# 方式二：手动启动
conda activate myAuto
python main.py

# 方式三：测试模式
conda activate myAuto
python diagnose.py  # 检查环境配置
```

### 3.4 环境检查

运行 `diagnose.py` 会检查：
- Python 版本
- 关键依赖包版本
- ffmpeg 可用性
- API 配置状态
- 授权系统状态

### 3.5 常见环境问题

**Q: `ModuleNotFoundError: No module named 'customtkinter'`**
```bash
# 确认已激活环境
conda activate myAuto
# 重新安装依赖
pip install -r requirements.txt
```

**Q: `ImportError: DLL load failed`（Windows）**
```bash
# 安装 Visual C++ Redistributable
# 下载：https://aka.ms/vs/17/release/vc_redist.x64.exe
```

**Q: 依赖版本冲突**
```bash
# 删除环境重建
conda deactivate
conda remove -n myAuto --all -y
conda create -n myAuto python=3.11 -y
conda activate myAuto
pip install -r requirements.txt
```

**Q: ffmpeg 找不到**
- 确保项目根目录有 `ffmpeg.exe`
- 或将 ffmpeg 添加到系统 PATH

---

## 四、授权系统详解

### 4.1 试用期机制

首次启动自动获得 **24 小时免费试用**，无需任何操作即可使用全部功能。

- `first_launch_time`：首次启动时间戳，写入 `data/config.json`
- `_trial_sig`：对时间戳的 HMAC 签名，防止用户篡改时间
- `_trial_used_sig`：标记"已使用过试用"，防止删字段后重置

**防篡改逻辑：**

| 用户操作 | 结果 |
|---------|------|
| 修改 `first_launch_time` | 签名校验失败，试用过期 |
| 删除 `first_launch_time` | 签名校验失败，试用过期 |
| 删除 `_trial_sig` | 校验失败，试用过期 |
| 同时删除时间戳+签名 | `_trial_used_sig` 仍在，不会重新授予 |
| 删除整个 config.json | 可重置（但丢失所有配置，门槛较高） |

前端不显示试用剩余时长，仅提示"当前为试用版"。

### 4.2 版本化授权码

PRODUCT_ID 格式：`{产品名}-{版本号}`，例如 `myAuto-notes-v5.0`。

- 不同大版本的授权码互不通用
- 发布新版本时修改 `license_manager.py` 中的 `_PRODUCT_VERSION`
- 生成器 GUI 下拉选择目标版本

授权码格式：`{机器码}:{PRODUCT_ID}:{HMAC签名}`

### 4.3 开发者工具 (License Generator)

位于 `tools/` 目录下，用于生成授权码。

**GUI 方式：** 双击 `tools/run_license_generator.bat`

**CLI 方式：**
```bash
pythols/generate_license.py <机器码> [版本号]
# 版本号默认 v5.0，PRODUCT_ID = myAuto-notes-v5.0
```

**使用流程：**
1. 用户发来机器码
2. 在工具中选择目标版本（v5.0 / v3.0 / v2.0）
3. 粘贴机器码，点击"生成授权码"
4. 点击"复制"并发给用户

**发布新版本时：**
1. `src/licensing/license_manager.py` → 修改 `_PRODUCT_VERSION = "v6.0"`
2. `tools/license_generator_gui.py` → `VERSIONS` 列表顶部加 `"v6.0"`
3. `tools/generate_license.py` → 修改 `DEFAULT_VERSION = "v6.0"`

**安全警告：** `tools/` 目录包含私钥，**绝对不能**分发给用户。

---

## 五、发布与打包

### 5.1 EXE 打包（推荐）

```bash
# 双击运行
build_exe.bat
```

**脚本流程：**
1. 激活 conda 环境
2. 调用 PyInstaller 按 `build_exe.spec` 打包
3. 创建运行时数据目录（data/avideo 等）
4. 自动打包为 `dist/LingYiNotes_v5.0.0.zip`

**输出：**
- `dist/LingYiNotes/` — 完整运行目录
- `dist/LingYiNotes_v5.0.0.zip` — 分发压缩包

**分发方式：** 将 zip 发给用户，用户解压后双击 `LingYiNotes.exe` 运行。必须发整个目录，不能只发 exe 文件。

### 5.2 源码打包

```bash
# 双击运行
package.bat
```

自动排除 `tools/`、`.env`、`__pycache__`，生成 `dist/myAuto_v5.0.0.zip`。

---

## 六、核心功能模块

### 6.1 AI 总结引擎 (`ai_summarizer.py`)

- 支持流式输出（`stream_callback` 参数）
- 支持图文笔记模式（`summarize_with_images()`）
- 双 prompt 模板：简洁模式 / 详细模式

### 6.2 并发处理

- `ThreadPoolExecutor` 并发处理多文件
- `max_concurrent_ai` 配置项控制并 `threading.Event` 实现取消机制

### 6.3 GUI 对话框

| 对话框 | 类名 | 功能 |
|--------|------|------|
| 设置 | `SettingsDialog` | API配置、模型选择、详细度、并发数、激活入口 |
| 激活 | `ActivationDialog` | 试用状态、机器码、授权码输入 |
| 合集选择 | `PlaylistSelectDialog` | 多P视频勾选 |
| 历史记录 | `HistoryDialog` | 已生成笔记列表 |

### 6.4 设置页功能

- 模型选择：下拉预设 + 自定义输入（CTkComboBox）
- 笔记详细度：简洁 / 详细，切换时自动推荐模型
- AI 并发数：1-5 可选，附说明提示
- 图文笔记开关 + 视频画质选择
- 激活 / 查看授权状态入口
- 可滚动窗口；禁用滚轮缩放；主界面分栏固定 50:50（分隔线不可拖动）

### 6.5 右键菜单功能

所有输入框和文本框都支持右键菜单和快捷键操作：

**右键菜单：**
- 复制 (Copy) - 复制选中的文本
- 粘贴 (Paste) - 粘贴剪贴板内容
- 全选 (Select All) - 选中所有文本

**快捷键：**
- `Ctrl+C` - 复制选中文本
- `Ctrl+V` - 粘贴剪贴板内容

**支持的控件：**
- API Key 输入框
- API URL 输入框
- 机器码显示框
- 授权码输入框
- 自定义 Prompt 文本框
- 输出目录输入框
- 字幕目录输入框
- URL 输入框
- 文件列表框
- 日志显示框
- 笔记预览框

**技术实现：**
- 自动识别 CustomTkinter 控件（CTkEntry / CTkTextbox）
- 通过底层 Tkinter 控件实现复制粘贴
- 事件绑定返回 `"break"` 防止事件冲突

---

## 七、v5.0.1 最新优化（2025-03）

### 7.1 修复 API 超时问题

**问题：** 图文笔记生成时经常超时（45秒限制）

**解决方案：**
- 移除所有笔记生成的 `timeout` 限制，让 AI 自然完成
- 添加智能提示：生成超过 60 秒提示"可尝试选择简洁模式或更快的模型"
- 图文笔记超过 90 秒也会给出相应优化建议

**影响文件：**
- `src/config/settings.py` - 移除 `api_timeout` 默认配置
- `src/summarizer/ai_summarizer.py` - 移除所有 timeout 参数，添加时间提示

### 7.2 修复 Ctrl+V 粘贴两遍问题

**问题：** 使用 Ctrl+V 快捷键粘贴时，内容会被粘贴两次

**解决方案：**
- 重写快捷键绑定逻辑，使用独立函数而非 lambda
- 确保事件处理正确返回 `"break"` 阻止默认行为

**影响文件：**
- `src/gui/app.py` - `bind_text_context_menu()` 函数

### 7.3 修复字体和分隔线跳变问题

**问题：** 调整字体大小或生成笔记时，界面元素（分隔线、按钮）会跳动

**解决方案：**
- 移除 `ctk.set_widget_scaling()` 全局缩放，改为只设置文本字体
- 给左右面板设置 `minsize=480` 固定最小宽度
- 分隔线设置 `grid_propagate(False)` 防止被压缩
- 左右面板 `weight=1` 保持 1:1 固定比例

**影响文件：**
- `src/gui/app.py` - `_apply_text_font_size()` 和 `_build_main()` 函数

### 7.4 优化 Prompt 设置体验

**问题：** 用户不理解 "Prompt" 是什么，不知道如何自定义

**解决方案：**

**新增 6 个实用预设模板：**
- 详细笔记（推荐）- 完整结构与深入分析
- 简洁要点 - 快速提炼核心知识点
- 考试复习 - 突出重点、易错点、记忆技巧
- 代码教程 - 完整代码 + 详细注释
- 思维导图式 - 层级结构展示知识关联
- 实战应用 - 强调应用场景和最佳实践

**重新设计界面：**
- 添加醒目的蓝色说明框，用自然语言解释功能
- 将"自定义 Prompt"改为"补充要求（可选）"
- 提供具体示例："重点讲清楚公式推导"、"多举例子"等
- 用户只需自然语言描述需求，无需懂技术
- 分段布局 + 分隔线，视觉更清晰

**影响文件：**
- `src/config/prompts.py` - 新增预设模板
- `src/gui/app.py` - 重写 `_build_prompt_tab()` 函数

### 7.5 添加图片数量选择功能

**问题：** 图文笔记截图数量固定 6-12 张，不够灵活

**解决方案：**
- 在高级设置中新增"图文笔记截图数量"选项
- 三个档位：
  - **少 (3-6张)** - 适合简短视频或快速浏览
  - **自动 (6-12张)** - 根据内容自动判断（默认）
  - **多 (10-15张)** - 适合长视频或详细学习
- AI 会根据设置动态调整截图范围

**影响文件：**
- `src/config/settings.py` - 添加 `screenshot_count` 配置项
- `src/config/settings.py` - `get_image_analysis_prompt()` 支持动态数量
- `src/gui/app.py` - 高级设置 Tab 添加选项

### 7.6 添加视频时间戳跳转功能

**问题：** 用户希望在笔记中能直接跳转回原视频的对应位置

**解决方案：**
- 在高级设置中新增"视频时间戳跳转"开关
- 开启后，AI 会在每个主要章节标题后添加视频跳转链接
- 链接格式：`[▶️ 跳转到视频](视频链接?t=秒数)`
- 点击链接可直接跳转到 B站视频的对应时间点
- 本地视频没有在线链接，不会生成跳转链接

**影响文件：**
- `src/config/settings.py` - 添加 `enable_video_timestamps` 配置项，修改 prompt 模板
- `src/summarizer/ai_summarizer.py` - `summarize_with_images()` 添加 `video_url` 参数
- `src/gui/app.py` - 高级设置添加开关，传递视频 URL

### 7.7 整体 UI 优化

- 避免技术术语（Prompt → 笔记风格/补充要求）
- 添加更多说明文字和使用提示
- 优化排版，使用分隔线和分组
- 所有输入框支持右键菜单和快捷键

---

## 八、API 配置说明

### 8.1 DeepSeek API 配置

**重要：API Base URL 不需要 `/v1` 后缀**

根据 DeepSeek 官方文档，正确的配置是：
- ✅ 正确：`https://api.deepseek.com`
- ❌ 错误：`https://api.deepseek.com/v1`

虽然带 `/v1` 的 URL 也能工作（向后兼容），但推荐使用不带后缀的版本。

### 8.2 配置优先级

配置加载顺序（后者覆盖前者）：
1. 代码默认值（`src/config/settings.py`）
2. 环境变量（`.env` 文件）
3. 用户配置（`data/config.json`）

**推荐配置方式：**
- 开发环境：修改 `.env` 文件
- 生产环境：通过 GUI 设置界面配置（会保存到 `config.json`）

### 8.3 测试 API 连接

```bash
# 方法一：使用应用内测试
python -c "from src.summarizer.ai_summarizer import AISummarizer; from src.config.settings import Settings; print('连接成功' if AISummarizer(Settings()).test_connection() else '连接失败')"

# 方法二：直接测试
python -c "from openai import OpenAI; client = OpenAI(api_key='your-key', base_url='https://api.deepseek.com'); print(client.chat.completions.create(model='deepseek-chat', messages=[{'role':'user','content':'Hi'}], max_tokens=5).choices[0].message.content)"
```

### 8.4 常见问题

**Q: 为什么我的 API 调用超时？**
- 检查网络连接
- v5.0.1 已移除超时限制，笔记生成会自然完成
- 如果生成时间过长，会自动提示可选择简洁模式或更快的模型

**Q: GUI 设置的 API key 不生效？**
- 确保点击了"保存"按钮
- 检查 `data/config.json` 是否已更新
- 重启应用使配置生效

---

## 九、常用开发命令

### 环境管理
```bash
# 查看所有 conda 环境
conda env list

# 激活开发环境
conda activate myAuto

# 退出环境
conda deactivate

# 更新依赖
pip install -r requirements.txt --upgrade

# 导出当前环境依赖
pip freeze > requirements_freeze.txt

# 删除环境（重建时使用）
conda remove -n myAuto --all -y
```

### 环境诊断
```bash
# 完整环境检查
python diagnose.py

# 检查 Python 版本
python --version

# 检查已安装的包
pip list

# 检查特定包版本
pip show customtkinter openai yt-dlp
```

### 重置激活状态和试用期
```bash
del data\config.json
```

### 语法检查
```bash
python -m py_compile src/gui/app.py
python -m py_compile src/licensing/license_manager.py
python -m py_compile src/config/settings.py
```

### 检查 API 连接
```bash
python -c "from src.summarizer.ai_summarizer import AISummarizer; from src.config.settings import Settings; print(AISummarizer(Settings()).test_connection())"
```

---

## 十、架构图

```
┌─────────────────────────────────────────────────────┐
│                    User PC (Runtime)                 │
│                                                     │
│  ┌─────────┐    ┌──────────┐    ┌───────────────┐  │
│  │ B站链接  │───>│ 音频下载  │───>│ 语音识别(ASR) │  │
│  └─────────┘    │ (yt-dlp) │    │ (必剪 Bcut)   │  │
│                 └──────────┘    └───────┬───────┘  │
│                                         │          │
│  ┌─────────┐    ┌──────────┐    ┌───────▼───────┐  │
│  │ 拖拽文件 │───>│ 字幕文件  │───>│  AI 总结引擎  │  │
│  └─────────┘    └──────────┘    │ (DeepSeek/GPT)│  │
│                                 │ 简洁/详细模式  │  │
│                                 │ 流式输出+并发  │  │
│                                 └───────┬───────┘  │
│                                         │          │
│                                 ┌───────▼───────┐  │
│                                 │  Markdown 笔记 │  │
│                                 │ (+ 图文截图)   │  │
│                                 └───────────────┘  │
│                                                     │
│  ┌──────────────────────────────────────────────┐   │
│  │              授权系统                         │   │
│  │  首次启动 → 24h试用(HMAC签名防篡改)          │   │
│  │  试用过期 → 需要版本化授权码激活              │   │
│  │  PRODUCT_ID = myAuto-notes-v5.0              │   │
│  └──────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────┐
│                 Developer PC (Tools)                 │
│                                                     │
│  ┌──────────────────────────────────────────────┐   │
│  │  授权码生成器 (tools/)                        │   │
│  │  选择版本(v5.0/v3.0/v2.0) → 输入机器码       │   │
│  │  → HMAC-SHA256签名 → 生成授权码               │   │
│  └──────────────────────────────────────────────┘   │
│                                                     │
│  build_exe.bat → PyInstaller → LingYiNotes.exe     │
│  package.bat  → 源码包 (排除 tools/)               │
└─────────────────────────────────────────────────────┘
```

# 凌一开发 - 架构设计文档

## 📋 文档概述

本文档描述了凌一开发（LingYi Notes）当前桌面版的主要架构，以及 B 站处理链路、批量停止机制、自定义选集等关键实现。

**当前版本**: v6.1.0
**目标版本**: v6.1.1
**文档更新日期**: 2026-03-24

---

## 🐍 虚拟环境规范

**重要**: 本项目使用独立的 conda 虚拟环境 `myAuto`，所有开发、测试、运行操作必须在此环境中进行。

### 环境激活

```bash
# 激活虚拟环境
conda activate myAuto

# 验证环境
python -c "import sys; print(sys.executable)"
# 应输出: D:\AppInstall\anconda\envs\myAuto\python.exe
```

### 依赖管理

```bash
# 安装依赖
conda activate myAuto
pip install -r requirements.txt

# 添加新依赖
conda activate myAuto
pip install <package_name>
pip freeze > requirements.txt
```

### 测试与运行

```bash
# 运行主程序
conda activate myAuto
python main.py

# 运行测试
conda activate myAuto
pytest tests/

# 运行诊断
conda activate myAuto
python diagnose.py
```

### Claude Code 集成

在使用 Claude Code 进行开发时，所有 Python 命令都应该在 `myAuto` 环境中执行：

```bash
# ✅ 正确方式
conda activate myAuto && python script.py

# ❌ 错误方式（会使用系统 Python）
python script.py
```

---

## 🎯 核心设计目标

### 1. 安全性优先
- 消除所有已知安全漏洞
- 实现密钥安全管理
- 加强输入验证和异常处理

### 2. 用户体验升级
- 现代化三栏式布局
- 实时预览和所见即所得编辑
- 智能搜索和标签管理

### 3. 功能扩展
- 双向链接和知识图谱
- 多格式导出
- AI 增强功能

---

## 🏗️ 系统架构

### 当前桌面应用主结构（PyQt6）

```
main_pyqt.py
  -> MainWindow (src/gui_pyqt/main_window.py)
     -> VideoProcessController (src/gui_pyqt/controller.py)
     -> ProcessingWorker (src/gui_pyqt/workers/__init__.py)
     -> dialogs/
        -> SettingsDialog
        -> ActivationDialog
        -> EpisodeSelectorDialog
```

说明：
- `MainWindow` 负责界面、用户交互、进度条、日志展示
- `VideoProcessController` 负责业务编排，不直接操作 UI
- `ProcessingWorker` 将耗时任务放入后台线程，避免阻塞界面
- `dialogs` 负责设置、激活、分集勾选等交互弹窗

### B站处理范围架构

当前 B 站链接模式支持四种范围：

- `仅当前单集`
- `智能识别`
- `全部分集`
- `自定义选集`

其中 `自定义选集` 的链路为：

```
用户输入链接
  -> MainWindow._on_select_episodes()
  -> downloader.extract_info(..., noplaylist=False)
  -> EpisodeSelectorDialog 展示 entries
  -> 用户勾选第 N 集
  -> MainWindow._on_start() 将 episode_indices 传给 worker
  -> controller.process_bili_url(..., episode_indices=[...])
  -> 仅处理选中的 entries
```

### 批量任务停止机制

当前停止为“协作式停止”，不是强制杀线程。

信号流如下：

```
用户点击停止
  -> MainWindow._on_stop()
  -> ProcessingWorker.stop()
  -> controller.stop_processing() 设置 _should_stop = True
  -> 当前步骤结束后，controller 在循环检查点退出
  -> controller.processing_stopped.emit(outputs)
  -> MainWindow._on_processing_stopped_with_results(outputs)
```

设计意图：
- 避免直接 `terminate()` 线程造成崩溃或数据损坏
- 已完成的笔记结果保留
- 未开始的文件/分集不再继续处理
- `processing_finished` 与 `processing_stopped` 明确区分，避免 UI 把“停止”误判成“完成”

### 核心代码目录（当前实现）

```
myAuto/
├── main_pyqt.py               # PyQt6 应用入口
├── src/
│   ├── gui_pyqt/
│   │   ├── main_window.py    # 主窗口
│   │   ├── controller.py     # 业务控制层
│   │   ├── workers/          # 后台线程
│   │   └── dialogs/          # 各类弹窗
│   ├── summarizer/
│   │   └── ai_summarizer.py  # AI 总结模块
│   ├── asr/
│   │   ├── bcut_asr.py       # 必剪 ASR
│   │   └── asr_data.py       # ASR 数据模型
│   ├── downloader/
│   │   └── bili_downloader.py # B站下载
│   ├── screenshot/
│   │   └── video_screenshotter.py # 视频截图
│   ├── licensing/
│   │   └── license_manager.py # 授权管理
│   └── config/
│       ├── settings.py       # 配置管理
│       └── prompts.py        # AI Prompt 模板
├── tests/                     # ✅ 测试目录
│   ├── test_*.py             # 单元测试
│   └── test_*.bat            # 测试脚本
├── docs/                      # ✅ 文档目录
│   ├── archive/              # 历史文档
│   └── marketing/            # 营销文档
└── data/
    ├── notes.db              # ✅ SQLite 数据库
    ├── config.json           # 用户配置
    ├── summaries/            # 笔记输出
    ├── audio/                # 音频缓存
    └── subtitles/            # 字幕缓存
```

**当前实现重点**：
- ✅ PyQt6 GUI / Controller / Worker 分层
- ✅ B站链接、自定义选集、本地字幕、本地视频统一处理入口
- ✅ 批量任务停止与部分结果保留
- ✅ 离线授权与 EXE 打包

**当前限制**：
- ⏳ AI 请求和 ASR 请求进行中时，停止只能等待当前步骤结束
- ⏳ 真正“立即中断”需要底层 API/子进程支持取消

### 处理流程总览

#### 1. B站链接

```
MainWindow
  -> Worker(task_type='bili_url')
  -> Controller.process_bili_url()
  -> Downloader / ASR / Summarizer / Screenshotter
  -> Markdown 输出
```

#### 2. 本地字幕批量

```
MainWindow
  -> Worker(task_type='subtitle_files')
  -> Controller.process_subtitle_files()
  -> Summarizer.summarize_file()
  -> Markdown 输出
```

#### 3. 本地视频批量

```
MainWindow
  -> Worker(task_type='video_files')
  -> Controller.process_video_files()
  -> ffmpeg 提取音频
  -> Bcut ASR 转写
  -> AI 总结 / 图文笔记
  -> Markdown 输出
```

#### 4. 停止与完成的状态分离

```
processing_started   -> UI 进入处理中
processing_finished  -> UI 显示处理完成
processing_stopped   -> UI 显示已停止，并保留部分结果
processing_error     -> UI 显示错误
```

这样可以避免：
- 用户点击停止后仍弹“处理完成”提示框
- 停止后按钮状态、进度条、日志状态互相覆盖

```
myAuto/
├── main.py                    # 应用入口
├── src/
│   ├── gui/                   # 🆕 模块化 GUI
│   │   ├── app.py            # 主应用窗口
│   │   ├── views/            # 视图组件
│   │   │   ├── sidebar.py    # 左侧笔记列表
│   │   │   ├── editor.py     # 中间编辑器
│   │   │   ├── outline.py    # 右侧大纲
│   │   │   ├── search.py     # 搜索面板
│   │   │   └── settings.py   # 设置面板
│   │   ├── widgets/          # 可复用组件
│   │   │   ├── note_card.py  # 笔记卡片
│   │   │   ├── tag_input.py  # 标签输入
│   │   │   └── markdown_preview.py # Markdown 预览
│   │   └── themes/           # 主题系统
│   │       ├── light.json
│   │       └── dark.json
│   ├── core/                  # 🆕 核心业务逻辑
│   │   ├── note_manager.py   # 笔记管理器
│   │   ├── tag_manager.py    # 标签管理器
│   │   ├── search_engine.py  # 搜索引擎
│   │   └── link_parser.py    # 双向链接解析
│   ├── database/              # 🆕 数据库层
│   │   ├── db_manager.py     # SQLite 管理
│   │   ├── models.py         # 数据模型
│   │   └── migrations/       # 数据库迁移
│   ├── summarizer/
│   │   └── ai_summarizer.py  # AI 总结（优化）
│   ├── exporters/             # 🆕 导出模块
│   │   ├── pdf_exporter.py
│   │   ├── html_exporter.py
│   │   └── docx_exporter.py
│   ├── security/              # 🆕 安全模块
│   │   ├── key_manager.py    # 密钥管理
│   │   └── input_validator.py # 输入验证
│   ├── asr/
│   │   └── bcut_asr.py       # 语音识别
│   ├── downloader/
│   │   └── bili_downloader.py # B站下载
│   ├── screenshot/
│   │   └── video_screenshotter.py # 视频截图
│   ├── licensing/
│   │   └── license_manager.py # 授权管理（加固）
│   └── config/
│       ├── settings.py       # 配置管理（优化）
│       └── prompts.py        # AI Prompt 模板
└── data/
    ├── notes.db              # 🆕 SQLite 数据库
    ├── config.json           # 用户配置
    ├── summaries/            # 笔记输出
    ├── audio/                # 音频缓存
    └── subtitles/            # 字幕缓存
```

---

## 🗄️ 数据库设计

### SQLite Schema

```sql
-- 笔记表
CREATE TABLE notes (
    id TEXT PRIMARY KEY,              -- UUID
    title TEXT NOT NULL,              -- 笔记标题
    content TEXT,                     -- Markdown 内容
    folder TEXT DEFAULT 'default',    -- 文件夹
    source_url TEXT,                  -- 来源 URL（B站链接）
    source_type TEXT,                 -- 来源类型：bilibili/local/manual
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_favorite BOOLEAN DEFAULT 0,    -- 是否收藏
    is_archived BOOLEAN DEFAULT 0,    -- 是否归档
    view_count INTEGER DEFAULT 0,     -- 查看次数
    word_count INTEGER DEFAULT 0      -- 字数统计
);

-- 标签表
CREATE TABLE tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,        -- 标签名
    color TEXT DEFAULT '#3b82f6',     -- 标签颜色
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 笔记-标签关联表
CREATE TABLE note_tags (
    note_id TEXT,
    tag_id INTEGER,
    PRIMARY KEY (note_id, tag_id),
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);

-- 双向链接表
CREATE TABLE links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_note_id TEXT NOT NULL,     -- 源笔记
    target_note_id TEXT NOT NULL,     -- 目标笔记
    link_text TEXT,                   -- 链接文本
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (source_note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (target_note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- 笔记历史版本表
CREATE TABLE note_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id TEXT NOT NULL,
    content TEXT NOT NULL,            -- 历史内容
    version_number INTEGER NOT NULL,  -- 版本号
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- 全文搜索索引（FTS5）
CREATE VIRTUAL TABLE notes_fts USING fts5(
    note_id UNINDEXED,
    title,
    content,
    tokenize='porter unicode61'
);

-- 索引
CREATE INDEX idx_notes_created_at ON notes(created_at DESC);
CREATE INDEX idx_notes_updated_at ON notes(updated_at DESC);
CREATE INDEX idx_notes_folder ON notes(folder);
CREATE INDEX idx_notes_favorite ON notes(is_favorite);
CREATE INDEX idx_links_source ON links(source_note_id);
CREATE INDEX idx_links_target ON links(target_note_id);
```

---

## 🎨 UI/UX 设计规范

### 布局系统

```
┌─────────────────────────────────────────────────────────────────┐
│  顶部工具栏 (40px)                                               │
│  [新建] [搜索框...] [视图切换] [同步] [设置]                     │
├──────────┬──────────────────────────────────┬────────────────────┤
│          │                                  │                    │
│  侧边栏  │         编辑/预览区              │    右侧面板        │
│  (250px) │         (flex-grow)              │    (280px)         │
│          │                                  │                    │
│ 📁 文件夹│  # 笔记标题                      │  📑 大纲           │
│ ├─ 全部  │  标签: [Python] [AI]             │  ├─ 章节1          │
│ ├─ 收藏  │                                  │  ├─ 章节2          │
│ ├─ 最近  │  ## 内容概述                     │  └─ 章节3          │
│ └─ 归档  │  这是笔记内容...                 │                    │
│          │                                  │  🔗 反向链接       │
│ 🏷️ 标签  │  ![图片](path)                   │  - [[笔记A]]       │
│ ├─ Python│                                  │  - [[笔记B]]       │
│ ├─ AI    │  ```python                       │                    │
│ └─ 教程  │  code here                       │  📊 统计           │
│          │  ```                             │  字数: 1234        │
│ 📝 笔记  │                                  │  创建: 2026-03-09  │
│ ├─ 笔记1 │                                  │  更新: 2026-03-09  │
│ ├─ 笔记2 │                                  │                    │
│ └─ ...   │                                  │                    │
│          │                                  │                    │
└──────────┴──────────────────────────────────┴────────────────────┘
│  状态栏 (24px)                                                   │
│  就绪 | 共 128 篇笔记 | 已选中: 笔记标题                          │
└─────────────────────────────────────────────────────────────────┘
```

### 颜色系统

```python
# 浅色主题
LIGHT_THEME = {
    "bg_primary": "#ffffff",      # 主背景
    "bg_secondary": "#f8fafc",    # 次要背景
    "bg_tertiary": "#f1f5f9",     # 三级背景
    "text_primary": "#0f172a",    # 主文本
    "text_secondary": "#475569",  # 次要文本
    "text_tertiary": "#94a3b8",   # 三级文本
    "border": "#e2e8f0",          # 边框
    "accent": "#3b82f6",          # 强调色（蓝色）
    "success": "#10b981",         # 成功（绿色）
    "warning": "#f59e0b",         # 警告（橙色）
    "error": "#ef4444",           # 错误（红色）
}

# 深色主题
DARK_THEME = {
    "bg_primary": "#0f172a",
    "bg_secondary": "#1e293b",
    "bg_tertiary": "#334155",
    "text_primary": "#f1f5f9",
    "text_secondary": "#cbd5e1",
    "text_tertiary": "#64748b",
    "border": "#334155",
    "accent": "#3b82f6",
    "success": "#10b981",
    "warning": "#f59e0b",
    "error": "#ef4444",
}
```

### 字体系统

```python
FONTS = {
    "title": ("Microsoft YaHei UI", 20, "bold"),      # 标题
    "heading": ("Microsoft YaHei UI", 16, "bold"),    # 小标题
    "body": ("Microsoft YaHei UI", 13, "normal"),     # 正文
    "code": ("Consolas", 12, "normal"),               # 代码
    "caption": ("Microsoft YaHei UI", 11, "normal"),  # 说明文字
}
```

---

## 🔐 安全加固方案

### 1. API 密钥管理

**问题**: API Key 明文存储在 .env 文件中

**解决方案**:
```python
# src/security/key_manager.py
import keyring
from cryptography.fernet import Fernet

class KeyManager:
    """安全的密钥管理器"""

    def __init__(self):
        self.service_name = "LingYiNotes"
        self.cipher = self._get_or_create_cipher()

    def _get_or_create_cipher(self):
        """获取或创建加密密钥"""
        key = keyring.get_password(self.service_name, "cipher_key")
        if not key:
            key = Fernet.generate_key().decode()
            keyring.set_password(self.service_name, "cipher_key", key)
        return Fernet(key.encode())

    def save_api_key(self, api_key: str):
        """加密保存 API Key"""
        encrypted = self.cipher.encrypt(api_key.encode())
        keyring.set_password(self.service_name, "api_key", encrypted.decode())

    def get_api_key(self) -> str:
        """解密获取 API Key"""
        encrypted = keyring.get_password(self.service_name, "api_key")
        if not encrypted:
            return ""
        return self.cipher.decrypt(encrypted.encode()).decode()
```

### 2. 输入验证

```python
# src/security/input_validator.py
import re
from pathlib import Path

class InputValidator:
    """输入验证器"""

    @staticmethod
    def validate_url(url: str) -> bool:
        """验证 URL 格式"""
        pattern = r'^https?://(www\.)?(bilibili\.com|b23\.tv)/'
        return bool(re.match(pattern, url))

    @staticmethod
    def validate_file_path(path: str, allowed_extensions: list) -> bool:
        """验证文件路径"""
        p = Path(path)
        if not p.exists():
            return False
        if p.suffix.lower() not in allowed_extensions:
            return False
        # 防止路径遍历
        try:
            p.resolve().relative_to(Path.cwd())
            return True
        except ValueError:
            return False

    @staticmethod
    def sanitize_filename(filename: str) -> str:
        """清理文件名中的非法字符"""
        # 移除 Windows 文件名非法字符
        illegal_chars = r'[<>:"/\\|?*]'
        sanitized = re.sub(illegal_chars, '_', filename)
        # 限制长度
        return sanitized[:200]
```

### 3. 命令注入防护

```python
# src/screenshot/video_screenshotter.py (改进版)
import subprocess
import shlex

def capture_screenshot_safe(self, video_path: str, timestamp: str, output_path: str):
    """安全的截图方法 - 使用参数化命令"""
    cmd = [
        self.ffmpeg_path or "ffmpeg",
        "-ss", timestamp,
        "-i", video_path,
        "-vframes", "1",
        "-q:v", "2",
        output_path
    ]

    # 使用 subprocess.run 而不是 os.system
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=30,  # 防止挂起
        check=False
    )

    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg error: {result.stderr}")
```

---

## 📦 分阶段实施计划

### Phase 1: 安全加固与基础重构（2-3 周）✅ 已完成

**目标**: 消除安全漏洞，重构代码结构

#### ⚠️ 环境准备

```bash
# 1. 激活虚拟环境
conda activate myAuto

# 2. 验证环境
python -c "import customtkinter; print('Environment OK')"

# 3. 更新依赖
pip install -r requirements.txt
```

**所有后续操作都必须在 `myAuto` 环境中执行！**

#### 任务清单

**Week 1: 安全加固** ✅
- [x] 实现 KeyManager 密钥管理器
- [x] 实现 InputValidator 输入验证
- [x] 修复命令注入漏洞（ffmpeg 参数化）
- [x] 更新 requirements.txt 固定版本号
- [x] 添加 .env 到 .gitignore
- [x] 撤销泄露的 API Key

**Week 2-3: 代码重构** ✅
- [x] 拆分 app.py 为多个视图模块
  - [x] views/sidebar.py - 侧边栏
  - [x] views/editor.py - 编辑器
  - [x] views/outline.py - 大纲
  - [x] views/base_view.py - 视图基类
- [x] 创建 widgets/ 目录存放可复用组件
- [x] 实现主题系统基础架构（theme_manager.py）
- [x] 优化日志系统（过滤敏感信息）

#### 验收标准
- ✅ 所有高危漏洞已修复
- ✅ API Key 使用加密存储
- ✅ 代码通过安全审计
- ✅ GUI 代码模块化（单文件 < 500 行）

**完成日期**: 2026-03-09

---

### Phase 2: 笔记管理系统（3-4 周）✅ 已完成

**目标**: 实现数据库存储和笔记管理功能

#### ⚠️ 环境准备

```bash
# 确保在 myAuto 环境中
conda activate myAuto

# 安装数据库相关依赖
pip install pytest pytest-cov

# 运行现有测试确保基础功能正常
pytest tests/ -v
```

**所有数据库操作和测试都必须在 `myAuto` 环境中执行！**

#### 任务清单

**Week 1: 数据库层** ✅
- [x] 设计并实现 SQLite schema
- [x] 创建 database/db_manager.py
- [x] 创建 database/models.py（数据模型）
- [x] 实现数据库迁移系统
- [x] 从 JSON 迁移现有笔记到数据库

**Week 2: 核心业务逻辑** ✅
- [x] 实现 NoteManager（CRUD 操作）
- [x] 实现 TagManager（标签管理）
- [x] 实现 SearchEngine（全文搜索）
- [x] 实现笔记版本历史（version_manager.py）

**Week 3: UI 集成** ✅
- [x] 实现侧边栏笔记列表（views/sidebar.py）
- [x] 实现笔记卡片组件
- [x] 实现标签输入组件
- [x] 实现编辑器视图（views/editor.py）

**Week 4: 测试与优化** 🔄 进行中
- [x] 单元测试（数据库操作）
- [ ] 性能测试（1000+ 笔记）
- [ ] 虚拟滚动优化
- [ ] 数据备份功能

#### 验收标准
- 🔄 支持 1000+ 笔记流畅运行（待测试）
- ✅ 全文搜索响应时间 < 100ms
- ✅ 标签系统完整可用
- ⏳ 数据库自动备份（待实现）

**完成日期**: 2026-03-09（核心功能已完成）

---

### Phase 3: 高级功能（4-5 周）

**目标**: 实现双向链接、导出、AI 增强

#### ⚠️ 环境准备

```bash
# 确保在 myAuto 环境中
conda activate myAuto

# 安装高级功能依赖
pip install networkx matplotlib weasyprint python-docx

# 验证依赖
python -c "import networkx, matplotlib, weasyprint, docx; print('All dependencies OK')"
```

**所有高级功能开发和测试都必须在 `myAuto` 环境中执行！**

#### 任务清单

**Week 1: 双向链接**
- [ ] 实现 LinkParser（解析 [[链接]] 语法）
- [ ] 实现链接自动补全
- [ ] 实现反向链接显示
- [ ] 实现链接跳转

**Week 2: 知识图谱**
- [ ] 使用 NetworkX 构建图谱数据
- [ ] 使用 Matplotlib/Plotly 可视化
- [ ] 实现图谱交互（点击节点跳转）
- [ ] 实现图谱过滤（按标签、时间）

**Week 3: 多格式导出**
- [ ] 实现 PDF 导出（使用 WeasyPrint）
- [ ] 实现 HTML 导出（单文件 + 样式）
- [ ] 实现 DOCX 导出（使用 python-docx）
- [ ] 实现批量导出

**Week 4: AI 增强**
- [ ] 实现笔记内容问答（RAG）
- [ ] 实现自动标签建议
- [ ] 实现相关笔记推荐
- [ ] 实现摘要自动生成

**Week 5: 测试与发布**
- [ ] 集成测试
- [ ] 用户体验测试
- [ ] 性能优化
- [ ] 编写用户文档
- [ ] 发布 v6.0.0

#### 验收标准
- ✅ 双向链接完整可用
- ✅ 知识图谱可视化流畅
- ✅ 支持 PDF/HTML/DOCX 导出
- ✅ AI 功能准确率 > 85%

---

## 🛠️ 技术栈

### 核心依赖

```txt
# GUI
customtkinter>=5.2.0
pillow>=10.0.0
darkdetect>=0.8.0

# 数据库
sqlite3 (内置)

# 安全
cryptography>=41.0.0
keyring>=24.0.0

# AI
openai>=1.0.0

# 导出
weasyprint>=60.0        # PDF
python-docx>=1.0.0      # DOCX
markdown>=3.5.0         # Markdown 解析
pygments>=2.17.0        # 代码高亮

# 知识图谱
networkx>=3.2.0
matplotlib>=3.8.0

# 搜索
jieba>=0.42.0           # 中文分词

# 其他
python-dotenv>=1.0.0
requests>=2.28.0
yt-dlp>=2024.0.0
```

### 开发工具

```txt
# 测试
pytest>=7.4.0
pytest-cov>=4.1.0

# 代码质量
black>=23.0.0           # 代码格式化
flake8>=6.1.0           # 代码检查
mypy>=1.7.0             # 类型检查

# 文档
mkdocs>=1.5.0
mkdocs-material>=9.4.0
```

---

## 📊 性能指标

### 目标性能

| 指标 | 当前 (v5.0) | 目标 (v6.0) |
|------|-------------|-------------|
| 启动时间 | 2-3s | < 1s |
| 笔记加载 | 全量加载 | 按需加载 |
| 搜索响应 | N/A | < 100ms |
| 支持笔记数 | < 100 | > 1000 |
| 内存占用 | ~200MB | < 150MB |
| 导出速度 | N/A | 10 笔记/s |

---

## 🧪 测试策略

### ⚠️ 测试环境要求

**所有测试必须在 `myAuto` 虚拟环境中运行！**

```bash
# 激活环境
conda activate myAuto

# 安装测试依赖
pip install pytest pytest-cov

# 验证测试环境
pytest --version
```

### 单元测试

```python
# tests/test_note_manager.py
import pytest
from src.core.note_manager import NoteManager

def test_create_note():
    manager = NoteManager()
    note = manager.create_note(
        title="测试笔记",
        content="这是内容",
        tags=["测试"]
    )
    assert note.id is not None
    assert note.title == "测试笔记"

def test_search_notes():
    manager = NoteManager()
    results = manager.search("Python")
    assert len(results) > 0
```

### 集成测试

```python
# tests/test_integration.py
def test_full_workflow():
    """测试完整工作流：下载 → 识别 → 总结 → 保存"""
    # 1. 下载音频
    downloader = BiliDownloader()
    audio = downloader.download_audio("BV1xx411c7mD")

    # 2. 语音识别
    asr = BcutASR(audio)
    subtitle = asr.run()

    # 3. AI 总结
    summarizer = AISummarizer()
    summary = summarizer.summarize(subtitle)

    # 4. 保存笔记
    manager = NoteManager()
    note = manager.create_note(
        title="测试笔记",
        content=summary,
        source_url="https://..."
    )

    assert note.id is not None
```

### 性能测试

```python
# tests/test_performance.py
import time

def test_search_performance():
    """测试搜索性能"""
    manager = NoteManager()

    # 创建 1000 条笔记
    for i in range(1000):
        manager.create_note(f"笔记{i}", f"内容{i}")

    # 测试搜索速度
    start = time.time()
    results = manager.search("Python")
    elapsed = time.time() - start

    assert elapsed < 0.1  # < 100ms
```

---

## 📝 开发规范

### 代码风格

```python
# 使用 Black 格式化
# 使用 Type Hints
from typing import List, Optional

def create_note(
    title: str,
    content: str,
    tags: Optional[List[str]] = None
) -> Note:
    """创建新笔记

    Args:
        title: 笔记标题
        content: 笔记内容
        tags: 标签列表（可选）

    Returns:
        Note: 创建的笔记对象
    """
    pass
```

### Git 提交规范

```
feat: 添加笔记搜索功能
fix: 修复 API Key 泄露问题
refactor: 重构 GUI 代码结构
docs: 更新架构文档
test: 添加单元测试
perf: 优化搜索性能
```

### 文档规范

- 所有公共 API 必须有 docstring
- 复杂逻辑必须有注释
- 每个模块必须有 README.md

---

## 🚀 部署与发布

### ⚠️ 部署环境要求

**打包和发布必须在 `myAuto` 虚拟环境中进行！**

```bash
# 1. 激活环境
conda activate myAuto

# 2. 验证环境
python -c "import sys; print(f'Python: {sys.executable}')"
python -c "import customtkinter; print(f'CustomTkinter: {customtkinter.__version__}')"
```

### 打包流程

```bash
# 1. 激活环境并安装依赖
conda activate myAuto
pip install -r requirements.txt

# 2. 运行测试
conda activate myAuto
pytest tests/

# 3. 打包 EXE
conda activate myAuto
pyinstaller build_exe.spec

# 4. 创建安装包
conda activate myAuto
python package.bat
```

### 版本发布

```bash
# 1. 更新版本号
# src/config/settings.py: APP_VERSION = "6.0.0"

# 2. 更新 CHANGELOG.md

# 3. 创建 Git Tag
git tag -a v6.0.0 -m "Release v6.0.0"
git push origin v6.0.0

# 4. 发布到 GitHub Releases
```

---

## 📚 参考资源

### 设计灵感
- [Notion](https://notion.so) - 三栏布局、数据库视图
- [Obsidian](https://obsidian.md) - 双向链接、知识图谱
- [Typora](https://typora.io) - 所见即所得编辑
- [Logseq](https://logseq.com) - 大纲笔记

### 技术文档
- [CustomTkinter Docs](https://customtkinter.tomschimansky.com/)
- [SQLite FTS5](https://www.sqlite.org/fts5.html)
- [OpenAI API](https://platform.openai.com/docs)

---

## 📞 联系方式

**项目维护者**: 凌一开发团队
**问题反馈**: GitHub Issues
**文档更新**: 每个 Phase 结束后更新

---

**最后更新**: 2026-03-09
**文档版本**: 1.0.0

"""
Configuration management module.
Handles application settings with GUI-configurable API key and model.
"""

from __future__ import annotations

import os
import json
from pathlib import Path
from typing import Any
from dotenv import load_dotenv  # Import load_dotenv


class Settings:
    """Application settings with file persistence."""

    APP_NAME = "凌一笔记"
    APP_VERSION = "6.1.0"
    COOKIE_BROWSER_PRESETS = (
        "chrome",
        "edge",
        "firefox",
        "brave",
        "chromium",
        "vivaldi",
        "opera",
        "safari",
        "whale",
    )
    COOKIE_SITE_PRESETS = {
        "youtube": {
            "label": "YouTube",
            "domains": ("youtube.com", "youtu.be"),
            "hint": (
                "登录 YouTube 后，按 F12 打开 Network，刷新页面，"
                "从 watch 或 youtubei 请求的 Request Headers 中复制 Cookie。"
            ),
            "placeholder": "粘贴 YouTube 请求头里的 Cookie",
        },
        "bilibili": {
            "label": "B站",
            "domains": ("bilibili.com", "b23.tv"),
            "hint": (
                "登录 B站 后，按 F12 打开 Network，刷新视频页，"
                "从 www.bilibili.com 或 api.bilibili.com 请求的 Request Headers 中复制 Cookie。"
            ),
            "placeholder": "粘贴 B站 请求头里的 Cookie",
        },
    }
    DEPRECATED_COOKIE_KEYS = (
        "yt_dlp_cookie_mode",
        "yt_dlp_cookie_raw",
        "yt_dlp_cookie_domains",
        "yt_dlp_cookie_profile",
        "yt_dlp_cookie_file",
        "yt_dlp_cookie_keyring",
        "yt_dlp_cookie_container",
    )

    def __init__(self):
        """Initialize settings."""
        self.base_dir = Path(__file__).parent.parent.parent
        self.data_dir = self.base_dir / "data"
        self.logs_dir = self.base_dir / "logs"
        self.output_dir = self.data_dir / "summaries"
        self.audio_dir = self.data_dir / "audio"
        self.subtitles_dir = self.data_dir / "subtitles"
        self.asr_cache_dir = self.data_dir / "asr_cache"
        self.video_dir = self.data_dir / "video"
        self.images_dir = self.data_dir / "images"
        self.config_file = self.data_dir / "config.json"
        self._loaded_config_keys = set()

        # Ensure directories exist
        for d in [
            self.data_dir,
            self.logs_dir,
            self.output_dir,
            self.audio_dir,
            self.subtitles_dir,
            self.asr_cache_dir,
            self.video_dir,
            self.images_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

        # Load project-local .env first so start.bat and packaged launches behave the same.
        load_dotenv(self.base_dir / ".env")

        # Default configuration
        self._config = {
            "api_key": "",
            "api_base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "temperature": 0.3,
            "language": "zh-CN",
            "chunk_size": 10000,  # Long texts are auto-split around this size
            "auto_optimize_long_content": True,  # Auto choose safe long-content strategy
            "auto_chunk_summary": True,  # Automatically chunk long transcripts
            "auto_continue_summary": True,  # Continue when output looks truncated
            "continuation_rounds": 2,  # Max continuation rounds for one summary
            "api_overload_retries": 2,  # Retry count when upstream returns transient 529 overload
            "api_overload_retry_delay": 2.0,  # Base delay seconds for overload backoff
            "account_api_base_url": "https://weekzs.xyz/api/v1/account",
            "account_session_token_v1": "",
            "account_username": "",
            "yt_dlp_cookie_source": "browser",
            "yt_dlp_cookie_browser": "chrome",
            "save_chunk_summaries": False,  # Save intermediate chunk summaries
            "output_dir": str(self.output_dir),
            "audio_output_dir": str(self.audio_dir),
            "subtitles_dir": str(self.subtitles_dir),
            "images_dir": str(self.images_dir),
            "wechat_files_dir": "",
            "wechat_auto_summarize": False,
            "wechat_scan_limit": 10,  # 微信视频扫描的数量限制
            "wechat_processed_files": [],
            "auto_clean_audio": False,  # 完成后是否自动删除音频
            "ffmpeg_path": "",  # ffmpeg路径，空则用项目根目录或系统PATH
            "enable_image_notes": False,  # 是否开启图文笔记
            "video_quality": "720p",  # 截图视频画质: 480p, 720p, 1080p
            "auto_clean_video": True,  # 截图后自动删除视频文件
            "screenshot_format": "png",  # 截图格式
            "image_storage_mode": "beside_markdown",  # 始终与笔记目录一致
            "max_concurrent_ai": 2,  # AI并发请求数上限（防止API限流）
            "note_detail_level": "standard",  # 笔记详细度: simple / standard / detailed
            "output_format": "both",  # markdown / html / both
            "screenshot_count": "auto",  # 截图数量: auto(自动6-12张) / few(3-6张) / many(10-15张)
            "enable_video_timestamps": False,  # 是否在笔记中添加视频时间戳跳转链接
            "ui_font_size": 13,  # 界面文本字号
            "ui_theme": "normal",  # normal / warm / forest
            "main_split_ratio": 0.4,  # 主界面左右分栏比例
            "use_custom_only": False,  # 仅使用自定义 Prompt（关闭时仍会 prepend）
            "custom_prompt": "",  # 用户自定义的笔记生成方向指令
            "preset_prompt_key": "详细笔记（推荐）",  # UI 中选择的预设风格
            "extra_requirement": "",  # 用户在设置中补充的额外要求
            "note_include_solutions": True,  # 是否在笔记中生成完整解题过程（数学/解题类视频）
            "max_tokens": 0,  # 0 means automatic token budgeting
            "api_history": [],  # 保存的 API 配置历史 [{"url": "...", "model": "..."}]
            "yt_dlp_site_cookies": self._empty_site_cookies(),
        }

        # Load saved config
        self._load()
        self._normalize_cookie_settings()

        # Environment variables override (highest priority)
        self._load_env()

    def _load(self):
        """Load config from file."""
        if self.config_file.exists():
            try:
                with open(self.config_file, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    if isinstance(saved, dict):
                        self._loaded_config_keys = set(saved.keys())
                    self._config.update(saved)
                    # Update output_dir if custom path is set
                    if "output_dir" in saved:
                        self.output_dir = Path(saved["output_dir"])
                    if "subtitles_dir" in saved:
                        self.subtitles_dir = Path(saved["subtitles_dir"])
                    if "images_dir" in saved:
                        self.images_dir = Path(saved["images_dir"])
            except Exception:
                pass

    @classmethod
    def _empty_site_cookies(cls):
        return {site_key: "" for site_key in cls.COOKIE_SITE_PRESETS}

    def _normalize_cookie_settings(self):
        """Normalize site-cookie storage and migrate older single-cookie settings."""
        saved_site_cookies = self._config.get("yt_dlp_site_cookies", {})
        if not isinstance(saved_site_cookies, dict):
            saved_site_cookies = {}

        site_cookies = self._empty_site_cookies()
        for site_key in site_cookies:
            site_cookies[site_key] = str(saved_site_cookies.get(site_key, "") or "")

        legacy_cookie = str(self._config.get("yt_dlp_cookie_raw", "") or "").strip()
        if legacy_cookie:
            legacy_domains = str(self._config.get("yt_dlp_cookie_domains", "") or "")
            legacy_domains = legacy_domains.lower()
            target_site = (
                "bilibili"
                if "bilibili.com" in legacy_domains or "b23.tv" in legacy_domains
                else "youtube"
            )
            if not site_cookies.get(target_site):
                site_cookies[target_site] = legacy_cookie

        self._config["yt_dlp_site_cookies"] = site_cookies
        explicit_source = str(
            self._config.get("yt_dlp_cookie_source", "") or ""
        ).strip()
        loaded_keys = getattr(self, "_loaded_config_keys", None)
        if loaded_keys is None:
            source_was_saved = "yt_dlp_cookie_source" in self._config
        else:
            source_was_saved = "yt_dlp_cookie_source" in loaded_keys
        if explicit_source not in ("browser", "manual") or not source_was_saved:
            legacy_mode = (
                str(self._config.get("yt_dlp_cookie_mode", "") or "").strip().lower()
            )
            has_manual_cookie = any(value.strip() for value in site_cookies.values())
            self._config["yt_dlp_cookie_source"] = (
                "manual" if legacy_mode == "manual" or has_manual_cookie else "browser"
            )

        browser = str(self._config.get("yt_dlp_cookie_browser", "chrome") or "chrome")
        browser = browser.strip().lower()
        self._config["yt_dlp_cookie_browser"] = (
            browser if browser in self.COOKIE_BROWSER_PRESETS else "chrome"
        )
        for key in self.DEPRECATED_COOKIE_KEYS:
            self._config.pop(key, None)

    def _load_env(self):
        """Load from environment variables (only fill empty values, don't override user config)."""
        env_map = {
            "DEEPSEEK_API_KEY": "api_key",
            "DEEPSEEK_BASE_URL": "api_base_url",
            "DEEPSEEK_MODEL": "model",
            "LINGYI_ACCOUNT_API_BASE_URL": "account_api_base_url",
        }
        for env_key, config_key in env_map.items():
            val = os.environ.get(env_key)
            if val:
                self._config[config_key] = val

    def save(self):
        """Save config to file."""
        try:
            self._normalize_cookie_settings()
            with open(self.config_file, "w", encoding="utf-8") as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Failed to save config: {e}")

    def get(self, key: str, default: Any = None) -> Any:
        """Get config value."""
        return self._config.get(key, default)

    def set(self, key: str, value: Any):
        """Set config value."""
        self._config[key] = value

    @property
    def api_key(self) -> str:
        return self._config.get("api_key", "")

    @api_key.setter
    def api_key(self, value: str):
        self._config["api_key"] = value

    @property
    def api_base_url(self) -> str:
        return self._config.get("api_base_url", "")

    @api_base_url.setter
    def api_base_url(self, value: str):
        self._config["api_base_url"] = value

    @property
    def model(self) -> str:
        return self._config.get("model", "")

    @model.setter
    def model(self, value: str):
        self._config["model"] = value

    @property
    def temperature(self) -> float:
        return self._config.get("temperature", 0.3)

    @property
    def language(self) -> str:
        return self._config.get("language", "zh-CN")

    @property
    def chunk_size(self) -> int:
        return self._config.get("chunk_size", 10000)

    @property
    def enable_image_notes(self) -> bool:
        return self._config.get("enable_image_notes", False)

    @enable_image_notes.setter
    def enable_image_notes(self, value: bool):
        self._config["enable_image_notes"] = value

    @property
    def video_quality(self) -> str:
        return self._config.get("video_quality", "720p")

    @video_quality.setter
    def video_quality(self, value: str):
        self._config["video_quality"] = value

    @property
    def auto_clean_video(self) -> bool:
        return self._config.get("auto_clean_video", True)

    @auto_clean_video.setter
    def auto_clean_video(self, value: bool):
        self._config["auto_clean_video"] = value

    @property
    def note_detail_level(self) -> str:
        value = self._config.get("note_detail_level", "standard")
        if value in ("simple", "standard", "detailed"):
            return value
        return "standard"

    @note_detail_level.setter
    def note_detail_level(self, value: str):
        if value not in ("simple", "standard", "detailed"):
            value = "standard"
        self._config["note_detail_level"] = value

    @property
    def output_format(self) -> str:
        value = self._config.get("output_format", "both")
        if value in ("markdown", "html", "both"):
            return value
        return "both"

    @output_format.setter
    def output_format(self, value: str):
        if value not in ("markdown", "html", "both"):
            value = "both"
        self._config["output_format"] = value

    @property
    def image_storage_mode(self) -> str:
        mode = self._config.get("image_storage_mode", "beside_markdown")
        if mode in ("beside_markdown", "shared_images_dir"):
            return mode
        return "beside_markdown"

    @image_storage_mode.setter
    def image_storage_mode(self, value: str):
        if value not in ("beside_markdown", "shared_images_dir"):
            value = "beside_markdown"
        self._config["image_storage_mode"] = value

    def set_output_dir(self, path: str):
        """Set custom output directory."""
        self.output_dir = Path(path)
        self._config["output_dir"] = str(path)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        # Keep images with markdown notes by default.
        self.images_dir = self.output_dir
        self._config["images_dir"] = str(self.images_dir)

    def set_subtitles_dir(self, path: str):
        """Set custom subtitles directory."""
        self.subtitles_dir = Path(path)
        self._config["subtitles_dir"] = str(path)
        self.subtitles_dir.mkdir(parents=True, exist_ok=True)

    @property
    def wechat_files_dir(self) -> Path | None:
        value = str(self._config.get("wechat_files_dir", "") or "").strip()
        return Path(value) if value else None

    def set_wechat_files_dir(self, path: str):
        """Set the user-selected folder that contains local WeChat videos."""
        self._config["wechat_files_dir"] = str(path or "").strip()

    @property
    def wechat_auto_summarize(self) -> bool:
        return bool(self._config.get("wechat_auto_summarize", False))

    @wechat_auto_summarize.setter
    def wechat_auto_summarize(self, value: bool):
        self._config["wechat_auto_summarize"] = bool(value)

    @property
    def wechat_scan_limit(self) -> int:
        return int(self._config.get("wechat_scan_limit", 100))

    @wechat_scan_limit.setter
    def wechat_scan_limit(self, value: int):
        self._config["wechat_scan_limit"] = int(value)

    def get_wechat_processed_files(self) -> set[str]:
        values = self._config.get("wechat_processed_files", [])
        if not isinstance(values, list):
            return set()
        return {str(value) for value in values if value}

    def mark_wechat_processed(self, signatures):
        processed = self.get_wechat_processed_files()
        processed.update(str(signature) for signature in signatures if signature)
        self._config["wechat_processed_files"] = sorted(processed)[-3000:]

    def set_images_dir(self, path: str):
        """Set custom images directory for screenshot assets."""
        self.images_dir = Path(path)
        self._config["images_dir"] = str(path)
        self.images_dir.mkdir(parents=True, exist_ok=True)

    def validate(self) -> list:
        """Validate required settings."""
        errors = []
        if not self.api_key:
            errors.append("API密钥未配置，请在设置中配置。")
        return errors

    def get_summary_prompt(self) -> str:
        """Get the AI summary prompt template based on note_detail_level."""
        if self.note_detail_level == "detailed":
            return self._get_detailed_summary_prompt()
        if self.note_detail_level == "simple":
            return self._get_simple_summary_prompt()
        return self._get_standard_summary_prompt()

    def _get_standard_summary_prompt(self) -> str:
        """标准模式 prompt — 兼顾完整性、可读性和生成速度。"""
        return """请将以下视频字幕/转录文本总结成一篇结构化学习笔记。

要求：
1. 提取有学习价值的核心内容，忽略闲聊、广告和无关内容
2. 使用 Markdown 格式，层次清晰，适合复习
3. 保留主要背景、关键概念、必要例子和实操步骤
4. 每个重要知识点写清楚“是什么、为什么重要、怎么理解或应用”
5. 如有代码、命令、公式或题目，保留关键内容并解释含义
6. 不要为了模板完整而硬凑与内容无关的模块

格式：

# 📚 [主题标题]

## 📖 内容概述
[用 3-5 句话概括视频主线、讲解顺序和学习价值]

## 🎯 核心知识点

### 1. [知识点名称]
**这部分在讲什么：** [清楚说明核心内容]

**关键说明：** [解释背景、原理、步骤、例子或判断依据]

**如何理解/应用：** [给出直观理解、适用场景或注意点]

**这一节记住什么：**
- [2-4 条最值得记住的结论]

## 🔗 知识点关系
[说明前后知识点如何连接、递进或对比]

## 📝 总结
[总结核心收获和后续复习重点]

---

文本内容：
{text}
"""

    def _get_simple_summary_prompt(self) -> str:
        """简洁模式 prompt — 适合 deepseek-chat，快速提炼要点。"""
        return """请将以下视频字幕/转录文本总结成一篇简洁的学习笔记。

要求：
1. 只提取最核心的知识点，精简表达
2. 忽略闲聊、广告、无关内容
3. 使用Markdown格式，结构清晰
4. 每个知识点用1-2句话说明即可

格式：

# 📚 [主题标题]

## 📖 内容概述
[1-2句话概括]

## 🎯 核心知识点
- **[知识点1]：** [简要说明]
- **[知识点2]：** [简要说明]
- ...

## 📝 总结
[3-5个核心收获要点]

---

文本内容：
{text}
"""

    def _get_detailed_summary_prompt(self) -> str:
        """详细模式 prompt — 适合 deepseek-reasoner，深度分析。"""
        return """请将以下视频字幕/转录文本总结成一篇非常详细、深入、全面的学习笔记。

要求：
1. 深入提取所有有价值的学习内容、知识点、技术要点、原理解释、背景知识
2. 忽略闲聊、广告、无关内容
3. 使用Markdown格式，结构清晰，层次分明
4. 对每个重要知识点包含详细的"Q&A"帮助深入理解
5. 对涉及的概念给出背景知识、历史发展、应用场景和延伸思考
6. 如有代码或公式，完整保留并加详细注释说明
7. 知识点之间的逻辑关系要清晰呈现
8. 增加可视化表达，如对比表、步骤列表、概念关系图、信号流/流程说明
9. 增加帮助理解的内容，如为什么、怎么判断、常见误区、直观类比、适用场景
10. 对理论内容，把抽象概念翻译成更直观的理解方式
11. 对实操内容，把步骤、目的、结果、注意点写清楚
12. 在保证准确的前提下，尽量多写关键背景、推导思路、判断依据和前后联系
13. 让读者即使不看原视频，也能从笔记中完全理解这节内容
14. 每个知识点都要写得足够详细，不要只写结论，要写清楚推导过程和理解方法
15. 如果视频中出现了具体例题、习题、计算题、证明题，必须完整还原题目原文，并逐步写出完整解题过程，不能跳步、不能只写答案；每道题都要单独列出，格式见下方「例题解析」模块

格式：

# 📚 [主题标题]

## 📖 内容概述
[5-8句话详细概括主要内容、讲解顺序、学习价值和核心思想]

## 🗺️ 学习路线
- [按讲解顺序列出 5-8 个步骤/模块，让人一眼看懂视频在怎么展开]

## 🧠 先建立整体理解
- [用通俗语言详细说明这节课的核心主题]
- [详细说明为什么要学它，它解决什么问题，有什么实际价值]
- [详细说明后面各部分是如何逐步展开的，整体逻辑是什么]
- [说明学完这节课能获得什么能力或理解]

## 🎯 核心知识点

### 1. [知识点名称]
**这部分在讲什么：** [用通俗的话详细说明，至少3-5句话]

**背景知识：** [这个知识点的历史背景、为什么会出现、解决了什么问题]

**详细说明：** [非常详细的解释，包含原理、背景、应用场景、技术细节]

**如何理解：** [用类比、直觉或简化模型帮助理解，举具体例子]

**推导/展开过程：** [如果视频里有推导、拆解、分步骤讲解，这里按顺序详细写清楚每一步]

**公式/代码：**（如适用）
$$公式$$
[对公式的详细解释，每个符号的含义，为什么这样写]

```代码语言
代码示例
```
[对代码的详细解释，每一行在做什么，为什么这样写]

**关键信息整理：**
| 项目 | 含义 | 作用 | 注意事项 |
|---|---|---|---|
| 示例项 | 详细说明 | 详细作用 | 详细注意事项 |

**深入分析：** [进一步的技术细节、原理推导、数学证明或实现细节]

**Q&A：**
- **Q:** [关键问题1]
- **A:** [详细回答，至少3-5句话]
- **Q:** [延伸问题2]
- **A:** [详细回答，至少3-5句话]
- **Q:** [深入问题3]
- **A:** [详细回答，至少3-5句话]

**常见误区：**
- [容易混淆或误解的点，详细说明为什么会误解，正确理解是什么]
- [另一个常见误区，详细说明]

**实际应用场景：**
- [这个知识点在实际中如何应用，举具体例子]
- [什么情况下用，什么情况下不用]

**这一节记住什么：**
- [3-5条最值得记住的结论，每条都要详细说明]

### 2. [知识点名称]
[按照上面的格式，详细展开每个知识点]

## 🔗 知识点关系
[详细把前后知识点串起来，说明因果、并列、递进或输入输出关系，画出逻辑关系图]

## ✅ 如何判断自己学会了
- [给出 5-8 个自检问题或判断标准，每个都要详细说明]

## 💡 关键见解
[重要见解、判断方法、适用场景、延伸思考、相关资源推荐，至少5-8条]

## 🔍 延伸阅读
[推荐相关的学习资源、论文、书籍、课程等]

## 📝 总结
[用 8-12 条要点详细总结核心收获，并强调最值得记住的结论，每条都要详细说明]

---

文本内容：
{text}
"""

    def get_image_analysis_prompt(self) -> str:
        """Get the AI prompt for Phase 1: analyzing SRT to find screenshot timestamps."""
        screenshot_count = self.get("screenshot_count", "auto")

        # 根据配置确定截图数量范围和说明
        if screenshot_count == "few":
            count_range = "3-6个"
            count_hint = "适合简短视频或快速浏览"
        elif screenshot_count == "many":
            count_range = "10-15个"
            count_hint = "适合长视频或详细学习"
        else:  # auto
            count_range = "6-12个"
            count_hint = "根据内容自动判断"

        return f"""你是一个视频内容分析助手。请分析以下SRT字幕文本，识别出值得截图保存的关键时间点。

分析要求：
1. 仔细阅读字幕内容和对应的时间戳
2. 识别以下类型的关键时刻：
   - 代码演示或编程示例出现的时刻
   - 图表、架构图、流程图展示的时刻
   - 数学公式或重要公式推导的时刻
   - 重要幻灯片或关键信息展示的时刻
   - 可视化演示或操作步骤的时刻
   - 总结性内容或知识点归纳的时刻
3. 选择{count_range}最有价值的时间点（{count_hint}）
4. 每个时间点应该间隔至少30秒，避免重复截图
5. 优先选择视觉内容丰富的时刻（代码、图表、公式等）
6. 返回内容必须是完整 JSON，即使输出长度紧张，也要优先减少截图数量，不能输出截断的数组
7. description 要写成对画面的概括，帮助后续写笔记的人在不看原视频时也知道这张图想表达什么

请严格按照以下JSON格式返回结果，不要包含任何其他文字：

```json
{{{{
  "topic_name": "主题名称（简短，适合用于文件命名，不含特殊字符）",
  "screenshots": [
    {{{{"timestamp": "HH:MM:SS", "description": "这个时间点展示了什么内容"}}}}
  ]
}}}}
```

字幕文本：
{{srt_text}}
"""

    def get_image_summary_prompt(self) -> str:
        """Get the AI prompt for Phase 2: generating markdown with image references."""
        enable_timestamps = self.get("enable_video_timestamps", False)

        timestamp_instruction = ""
        if enable_timestamps:
            timestamp_instruction = """
14. 如果提供了视频文件路径，在每个主要章节标题后添加视频时间戳跳转链接，格式为：`[▶️ 跳转到视频](file:///完整视频路径?t=秒数)` 或 `[▶️ 跳转到视频](视频URL?t=秒数)`
15. 时间戳链接使用最接近该章节开始的时间点转换成的秒数（例如 01:23 = 83）
16. 这样读者可以点击链接直接跳转到视频对应位置观看
"""
        else:
            timestamp_instruction = ""

        return f"""请将以下视频字幕/转录文本总结成一篇非常详细、深入、全面、结构完整、可直接复习的图文学习笔记。

下方"可用的截图列表"中的每一行都是一条现成的 Markdown 图片引用（格式已经是 `![描述](路径) — 时间: HH:MM:SS`）。你看不到真实图片，只能根据描述来决定放在哪个知识点旁边。

要求：
1. 深入提取所有有价值的学习内容、知识点、技术要点、原理解释、背景知识，覆盖要尽量完整
2. 忽略闲聊、广告、无关内容
3. 使用Markdown格式，结构清晰，层次分明
4. **必须在笔记中插入所有提供的截图，不能遗漏任何一张**。直接复制截图列表中的 `![描述](路径)` 部分，放到最相关的知识点旁边，去掉末尾的"— 时间: ..."后缀
5. 对涉及数学公式的内容，使用LaTeX格式：行内公式用 `$...$`，独立公式用 `$$...$$`，并详细解释每个符号的含义
6. 对涉及代码的内容，使用代码块并标注语言，并详细解释每一行在做什么
7. 对每个重要知识点包含详细的"Q&A"帮助深入理解，每个回答至少3-5句话
8. 截图应该自然地融入笔记内容中，放在最相关的知识点旁边，并详细说明截图的作用
9. 增加可视化表达，如对比表、步骤列表、概念关系图、信号流/流程说明、关键变量含义整理
10. 增加帮助理解的内容，如为什么、怎么判断、常见误区、直观类比、适用场景、历史背景
11. 让读者即使不看原视频，也能从笔记中完全理解这节内容在讲什么、怎么展开、重点在哪里
12. 如果内容偏理论，请把抽象概念翻译成更直观的理解方式，举具体例子
13. 如果内容偏实操，请把步骤、目的、结果、注意点写清楚，每一步都要详细说明
14. 在保证准确的前提下，尽量多写关键背景、推导思路、判断依据和前后联系，不要只写结论
15. 每个知识点都要写得足够详细，不要只写结论，要写清楚推导过程和理解方法{timestamp_instruction}

可用的截图列表：
{{image_refs}}

视频路径/链接（如果有，请用于生成跳转链接，使用 file:/// 协议对应本地文件，格式为 [▶️ 跳转到视频](file:///路径?t=秒数)）：
{{video_url}}

格式：

# 📚 [主题标题]

## 📖 内容概述
[5-8句话详细概括主要内容、讲解顺序、学习价值和核心思想]

## 🗺️ 学习路线
- [按讲解顺序列出 5-8 个步骤/模块，让人一眼看懂视频在怎么展开]

## 🧠 先建立整体理解
- [用通俗语言详细说明这节课的核心主题，至少3-5句话]
- [详细说明为什么要学它，它解决什么问题，有什么实际价值]
- [详细说明后面各部分是如何逐步展开的，整体逻辑是什么]
- [说明学完这节课能获得什么能力或理解]

## 🎯 核心知识点

### 1. [知识点名称] {"[▶️ 跳转到视频]({{video_url}}?t=秒数)" if enable_timestamps else ""}
**这部分在讲什么：** [用通俗的话详细说明，至少3-5句话]

**背景知识：** [这个知识点的历史背景、为什么会出现、解决了什么问题]

**详细说明：** [非常详细的解释，包含原理、背景、应用场景、技术细节]

**如何理解：** [用类比、直觉或简化模型帮助理解，举具体例子]

**推导/展开过程：** [如果视频里有推导、拆解、分步骤讲解，这里按顺序详细写清楚每一步]

![知识点相关截图描述](图片相对路径)

**关键画面信息：** [根据截图描述详细说明这张图为什么要放在这里，图中展示了什么关键信息]

**公式/代码：**（如适用）
$$公式$$
[对公式的详细解释，每个符号的含义，为什么这样写，物理意义是什么]

```代码语言
代码示例
```
[对代码的详细解释，每一行在做什么，为什么这样写，有什么注意事项]

**关键信息整理：**
| 项目 | 含义 | 作用 | 注意事项 |
|---|---|---|---|
| 示例项 | 详细说明 | 详细作用 | 详细注意事项 |

**深入分析：** [进一步的技术细节、原理推导、数学证明或实现细节]

**Q&A：**
- **Q:** [关键问题1]
- **A:** [详细回答，至少3-5句话]
- **Q:** [延伸问题2]
- **A:** [详细回答，至少3-5句话]
- **Q:** [深入问题3]
- **A:** [详细回答，至少3-5句话]

**常见误区：**
- [容易混淆或误解的点，详细说明为什么会误解，正确理解是什么]
- [另一个常见误区，详细说明]

**实际应用场景：**
- [这个知识点在实际中如何应用，举具体例子]
- [什么情况下用，什么情况下不用]

**这一节记住什么：**
- [3-5条最值得记住的结论，每条都要详细说明]

### 2. [知识点名称] {"[▶️ 跳转到视频]({{video_url}}?t=秒数)" if enable_timestamps else ""}
[按照上面的格式，详细展开每个知识点]

## 🔗 知识点关系
[详细把前后知识点串起来，说明因果、并列、递进或输入输出关系，画出逻辑关系图]

## ✅ 如何判断自己学会了
- [给出 5-8 个自检问题或判断标准，每个都要详细说明]

## 💡 关键见解
[重要见解、判断方法、适用场景、延伸思考、相关资源推荐，至少5-8条]

## 🔍 延伸阅读
[推荐相关的学习资源、论文、书籍、课程等]

## 📝 总结
[用 8-12 条要点详细总结核心收获，并强调最值得记住的结论，每条都要详细说明]

---

文本内容：
{{text}}
"""

    def get_image_segment_prompt(self) -> str:
        """Prompt for one segment of a chunked image note.

        Does NOT produce a full document structure (no title, no overview, no final summary).
        Produces only the knowledge-point sections for this time segment,
        ready to be stitched together with other segments into one document.
        """
        enable_timestamps = self.get("enable_video_timestamps", False)
        ts_hint = (
            "在每个知识点标题后添加视频时间戳跳转链接，格式：`[▶️ 跳转到视频](视频URL?t=秒数)`"
            if enable_timestamps
            else ""
        )
        return f"""你正在帮我为一段长视频生成分段图文学习笔记。这是其中【第{{segment_index}}/{{segment_total}}段】的字幕内容。

下方的截图列表只包含这一段时间内的截图。每一行都是现成的 Markdown 图片引用，你只需要把 `![描述](路径)` 部分复制到正文中最相关的位置，不要遗漏任何一张。

要求：
1. 深入提取这一段的所有知识点、技术要点、原理解释，覆盖要完整
2. 忽略闲聊、广告、无关内容
3. 使用 Markdown 格式，层次分明（知识点用 ### 三级标题）
4. **必须插入本段所有截图**，直接复制 `![描述](路径)` 放在最相关的知识点旁边
5. 对数学公式使用 LaTeX：行内 `$...$`，独立 `$$...$$`，并解释每个符号含义
6. 对代码使用代码块并标注语言，每行注释说明
7. 对每个知识点写详细的 Q&A（至少2-3组问答）
8. 增加直觉类比、常见误区、实际应用场景
9. 不要写文档级标题（# 标题）、内容概述、学习路线、总结等章节——只写知识点正文{ts_hint}

可用截图列表（本段时间范围内）：
{{image_refs}}

视频路径/链接：
{{video_url}}

格式示例：

### 1. [知识点名称]
**这部分在讲什么：** [3-5句详细说明]

**背景知识：** [为什么出现，解决什么问题]

**详细说明：** [原理、背景、应用场景、技术细节]

**如何理解：** [类比、直觉、具体例子]

**推导/展开：** [按顺序详细说明每一步]

![截图描述](图片路径)

**关键画面信息：** [这张图说明了什么]

**公式/代码：**（如适用）
$$公式$$
[每个符号的含义]

**Q&A：**
- **Q:** [关键问题]
- **A:** [详细回答，3-5句话]
- **Q:** [延伸问题]
- **A:** [详细回答]

**常见误区：**
- [误区1及正确理解]

**这一节记住什么：**
- [2-3条最值得记住的结论]

### 2. [下一个知识点名称]
[按上面格式继续]

---
字幕内容：
{{text}}
"""

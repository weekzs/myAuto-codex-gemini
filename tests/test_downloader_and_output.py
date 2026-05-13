import os
import shutil
import unittest
import uuid
from pathlib import Path

import src.downloader.bili_downloader as downloader_module
from src.config.settings import Settings
from src.downloader.bili_downloader import BiliDownloader
from src.summarizer.ai_summarizer import AISummarizer
from src.summarizer.html_exporter import render_note_html, write_note_outputs
from src.summarizer.markdown_sanitizer import repair_markdown
from src.summarizer.note_document import build_note_document, render_document_markdown


class DictSettings:
    def __init__(self, values):
        self.values = values

    def get(self, key, default=None):
        return self.values.get(key, default)


class DownloaderAndOutputTests(unittest.TestCase):
    def setUp(self):
        self.test_root = Path(__file__).resolve().parent / "_tmp"
        self.test_root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.test_root / f"case_{uuid.uuid4().hex}"
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bilibili_url_normalization_removes_tracking(self):
        raw = (
            "https://www.bilibili.com/video/BV16tDXBrEmN/"
            "?spm_id_from=333.337.search-card.all.click"
            "&vd_source=2d7e87e134d64e53500a626391df1533"
        )
        normalized = BiliDownloader.normalize_bilibili_url(raw)
        self.assertEqual(
            normalized,
            "https://www.bilibili.com/video/BV16tDXBrEmN/",
        )

    def test_bilibili_url_normalization_keeps_page_when_requested(self):
        raw = "https://www.bilibili.com/video/BVxxxx?p=2&vd_source=abc"
        self.assertEqual(
            BiliDownloader.normalize_bilibili_url(raw, keep_page=True),
            "https://www.bilibili.com/video/BVxxxx/?p=2",
        )
        self.assertEqual(
            BiliDownloader.normalize_bilibili_url(raw, keep_page=False),
            "https://www.bilibili.com/video/BVxxxx/",
        )

    def test_downloader_options_include_browser_headers(self):
        downloader = BiliDownloader(output_dir=str(self.temp_dir / "audio"))
        opts = downloader._build_ydl_opts(noplaylist=True)
        headers = opts["http_headers"]
        self.assertIn("Mozilla/5.0", headers["User-Agent"])
        self.assertEqual(headers["Referer"], "https://www.bilibili.com")
        self.assertEqual(headers["Origin"], "https://www.bilibili.com")
        self.assertTrue(opts["noplaylist"])

    def test_browser_cookie_source_uses_selected_browser_for_supported_domains(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "browser",
                "yt_dlp_cookie_browser": "edge",
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )
        downloader._prepare_browser_cookie_copy = lambda browser: None

        opts = downloader._build_ydl_opts(
            source_url="https://www.youtube.com/watch?v=1"
        )

        self.assertEqual(opts["cookiesfrombrowser"], ("edge",))
        self.assertNotIn("cookiefile", opts)
        self.assertNotIn("Cookie", opts["http_headers"])

    def test_browser_cookie_copy_file_is_used_when_available(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "browser",
                "yt_dlp_cookie_browser": "chrome",
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )
        cookiefile = self.temp_dir / "browser.cookies.txt"
        cookiefile.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
        downloader._prepare_browser_cookie_copy = lambda browser: cookiefile

        opts = downloader._build_ydl_opts(
            source_url="https://www.youtube.com/watch?v=1"
        )

        self.assertEqual(opts["cookiefile"], str(cookiefile))
        self.assertNotIn("cookiesfrombrowser", opts)
        self.assertNotIn("Cookie", opts["http_headers"])

    def test_browser_cookie_source_requires_supported_source_url(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "browser",
                "yt_dlp_cookie_browser": "chrome",
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        no_url_opts = downloader._build_ydl_opts()
        other_domain_opts = downloader._build_ydl_opts(
            source_url="https://example.com/watch"
        )

        self.assertNotIn("cookiesfrombrowser", no_url_opts)
        self.assertNotIn("cookiesfrombrowser", other_domain_opts)
        self.assertNotIn("Cookie", no_url_opts["http_headers"])
        self.assertNotIn("Cookie", other_domain_opts["http_headers"])

    def test_manual_cookie_takes_priority_over_browser_source(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "browser",
                "yt_dlp_cookie_browser": "chrome",
                "yt_dlp_site_cookies": {
                    "youtube": "SID=manual",
                    "bilibili": "",
                },
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        opts = downloader._build_ydl_opts(
            source_url="https://www.youtube.com/watch?v=1"
        )

        self.assertIn("cookiefile", opts)
        self.assertIn("SID\tmanual", Path(opts["cookiefile"]).read_text(encoding="utf-8"))
        self.assertNotIn("Cookie", opts["http_headers"])
        self.assertNotIn("cookiesfrombrowser", opts)

    def test_downloader_options_include_youtube_cookie_for_youtube_domain(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "manual",
                "yt_dlp_site_cookies": {
                    "youtube": "Cookie: SID=abc; HSID=def",
                    "bilibili": "SESSDATA=bili",
                },
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        opts = downloader._build_ydl_opts(
            source_url="https://www.youtube.com/watch?v=1"
        )

        self.assertIn("cookiefile", opts)
        cookiefile_text = Path(opts["cookiefile"]).read_text(encoding="utf-8")
        self.assertIn(".youtube.com", cookiefile_text)
        self.assertIn("SID\tabc", cookiefile_text)
        self.assertIn("HSID\tdef", cookiefile_text)
        self.assertNotIn("Cookie", opts["http_headers"])
        self.assertNotIn("cookiesfrombrowser", opts)

    def test_downloader_options_include_bilibili_cookie_for_bilibili_domain(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "manual",
                "yt_dlp_site_cookies": {
                    "youtube": "SID=yt",
                    "bilibili": "Cookie: SESSDATA=bili; bili_jct=csrf",
                },
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        opts = downloader._build_ydl_opts(
            source_url="https://www.bilibili.com/video/BV1111111111/"
        )

        self.assertIn("cookiefile", opts)
        cookiefile_text = Path(opts["cookiefile"]).read_text(encoding="utf-8")
        self.assertIn(".bilibili.com", cookiefile_text)
        self.assertIn("SESSDATA\tbili", cookiefile_text)
        self.assertIn("bili_jct\tcsrf", cookiefile_text)
        self.assertNotIn("Cookie", opts["http_headers"])

    def test_site_cookies_do_not_cross_domains(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "manual",
                "yt_dlp_site_cookies": {
                    "youtube": "SID=yt",
                    "bilibili": "SESSDATA=bili",
                },
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        youtube_opts = downloader._build_ydl_opts(
            source_url="https://www.youtube.com/watch?v=1"
        )
        bili_opts = downloader._build_ydl_opts(
            source_url="https://www.bilibili.com/video/BV1111111111/"
        )
        other_opts = downloader._build_ydl_opts(source_url="https://example.com/watch")

        self.assertIn("SID\tyt", Path(youtube_opts["cookiefile"]).read_text(encoding="utf-8"))
        self.assertIn("SESSDATA\tbili", Path(bili_opts["cookiefile"]).read_text(encoding="utf-8"))
        self.assertNotIn("Cookie", youtube_opts["http_headers"])
        self.assertNotIn("Cookie", bili_opts["http_headers"])
        self.assertNotIn("cookiefile", other_opts)
        self.assertNotIn("Cookie", other_opts["http_headers"])

    def test_site_cookie_requires_source_url(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "manual",
                "yt_dlp_site_cookies": {
                    "youtube": "SID=yt",
                    "bilibili": "SESSDATA=bili",
                },
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        opts = downloader._build_ydl_opts()

        self.assertNotIn("cookiefile", opts)
        self.assertNotIn("Cookie", opts["http_headers"])

    def test_bilibili_view_api_uses_bilibili_cookie(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "manual",
                "yt_dlp_site_cookies": {"bilibili": "SESSDATA=bili"},
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"code": 0, "data": {"title": "ok"}}

        class FakeRequests:
            calls = []

            @classmethod
            def get(cls, url, headers, timeout):
                cls.calls.append({"url": url, "headers": headers, "timeout": timeout})
                return FakeResponse()

        old_requests = downloader_module.requests
        downloader_module.requests = FakeRequests
        try:
            data = downloader._fetch_bilibili_view_data("BV1111111111")
        finally:
            downloader_module.requests = old_requests

        self.assertEqual(data["title"], "ok")
        self.assertEqual(FakeRequests.calls[0]["headers"]["Cookie"], "SESSDATA=bili")

    def test_bilibili_view_api_can_use_browser_cookie_source(self):
        settings = DictSettings(
            {
                "yt_dlp_cookie_source": "browser",
                "yt_dlp_cookie_browser": "chrome",
            }
        )
        downloader = BiliDownloader(
            output_dir=str(self.temp_dir / "audio"), settings=settings
        )

        class FakeJar:
            def get_cookie_header(self, url):
                return "SESSDATA=from-browser" if "bilibili.com" in url else ""

        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"code": 0, "data": {"title": "ok"}}

        class FakeRequests:
            calls = []

            @classmethod
            def get(cls, url, headers, timeout):
                cls.calls.append({"url": url, "headers": headers, "timeout": timeout})
                return FakeResponse()

        old_requests = downloader_module.requests
        old_extract = downloader_module.extract_cookies_from_browser
        downloader_module.requests = FakeRequests
        downloader_module.extract_cookies_from_browser = (
            lambda browser, logger=None: FakeJar()
        )
        try:
            data = downloader._fetch_bilibili_view_data("BV1111111111")
        finally:
            downloader_module.requests = old_requests
            downloader_module.extract_cookies_from_browser = old_extract

        self.assertEqual(data["title"], "ok")
        self.assertEqual(
            FakeRequests.calls[0]["headers"]["Cookie"], "SESSDATA=from-browser"
        )

    def test_download_error_strips_ansi_and_points_to_auth_settings(self):
        downloader = BiliDownloader(output_dir=str(self.temp_dir / "audio"))
        raw_error = RuntimeError(
            "\x1b[0;31mERROR:\x1b[0m [youtube] abc: Sign in to confirm "
            "you're not a bot. Use --cookies-from-browser or --cookies"
        )

        friendly = downloader._friendly_download_error(raw_error)
        message = str(friendly)

        self.assertNotIn("\x1b", message)
        self.assertIn("设置 → 下载认证", message)
        self.assertIn("手动粘贴 Cookie", message)
        self.assertIn("Request Headers Cookie", message)

    def test_settings_migrates_legacy_cookie_to_youtube(self):
        settings = Settings.__new__(Settings)
        settings._config = {
            "yt_dlp_cookie_mode": "manual",
            "yt_dlp_cookie_browser": "chrome",
            "yt_dlp_cookie_profile": "Default",
            "yt_dlp_cookie_file": "cookies.txt",
            "yt_dlp_cookie_keyring": "kwallet",
            "yt_dlp_cookie_container": "personal",
            "yt_dlp_cookie_raw": "SID=legacy",
            "yt_dlp_cookie_domains": "youtube.com,youtu.be",
        }

        settings._normalize_cookie_settings()

        self.assertEqual(settings.get("yt_dlp_site_cookies")["youtube"], "SID=legacy")
        self.assertEqual(settings.get("yt_dlp_site_cookies")["bilibili"], "")
        self.assertEqual(settings.get("yt_dlp_cookie_source"), "manual")
        self.assertEqual(settings.get("yt_dlp_cookie_browser"), "chrome")
        for key in Settings.DEPRECATED_COOKIE_KEYS:
            self.assertNotIn(key, settings._config)

    def test_settings_migrates_legacy_bilibili_cookie(self):
        settings = Settings.__new__(Settings)
        settings._config = {
            "yt_dlp_cookie_mode": "manual",
            "yt_dlp_cookie_raw": "SESSDATA=legacy",
            "yt_dlp_cookie_domains": "bilibili.com,b23.tv",
        }

        settings._normalize_cookie_settings()

        self.assertEqual(
            settings.get("yt_dlp_site_cookies")["bilibili"], "SESSDATA=legacy"
        )
        self.assertEqual(settings.get("yt_dlp_site_cookies")["youtube"], "")
        self.assertEqual(settings.get("yt_dlp_cookie_source"), "manual")

    def test_settings_defaults_to_manual_cookie_source(self):
        settings = Settings.__new__(Settings)
        settings._config = {}

        settings._normalize_cookie_settings()

        self.assertEqual(settings.get("yt_dlp_cookie_source"), "manual")
        self.assertEqual(settings.get("yt_dlp_cookie_browser"), "chrome")
        self.assertEqual(settings.get("yt_dlp_site_cookies")["youtube"], "")
        self.assertEqual(settings.get("yt_dlp_site_cookies")["bilibili"], "")

    def test_settings_prunes_removed_feature_keys(self):
        settings = Settings.__new__(Settings)
        removed_prefix = "we" + "chat_"
        settings._config = {
            "api_key": "ok",
            f"{removed_prefix}files_dir": "old",
            f"{removed_prefix}auto_summarize": True,
            f"{removed_prefix}scan_limit": 50,
            f"{removed_prefix}processed_files": ["a"],
        }

        settings._prune_removed_settings()

        self.assertEqual(settings.get("api_key"), "ok")
        self.assertNotIn(f"{removed_prefix}files_dir", settings._config)
        self.assertNotIn(f"{removed_prefix}auto_summarize", settings._config)
        self.assertNotIn(f"{removed_prefix}scan_limit", settings._config)
        self.assertNotIn(f"{removed_prefix}processed_files", settings._config)

    def test_env_only_fills_missing_api_values(self):
        settings = Settings.__new__(Settings)
        settings._config = {
            "api_key": "saved-key",
            "api_base_url": "",
            "model": "saved-model",
        }

        old_key = os.environ.get("DEEPSEEK_API_KEY")
        old_url = os.environ.get("DEEPSEEK_BASE_URL")
        old_model = os.environ.get("DEEPSEEK_MODEL")
        os.environ["DEEPSEEK_API_KEY"] = "env-key"
        os.environ["DEEPSEEK_BASE_URL"] = "https://env.example/v1"
        os.environ["DEEPSEEK_MODEL"] = "env-model"
        try:
            settings._load_env()
        finally:
            for name, old_value in (
                ("DEEPSEEK_API_KEY", old_key),
                ("DEEPSEEK_BASE_URL", old_url),
                ("DEEPSEEK_MODEL", old_model),
            ):
                if old_value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = old_value

        self.assertEqual(settings.get("api_key"), "saved-key")
        self.assertEqual(settings.get("api_base_url"), "https://env.example/v1")
        self.assertEqual(settings.get("model"), "saved-model")

    def test_settings_normalizes_unknown_browser_cookie_source(self):
        settings = Settings.__new__(Settings)
        settings._config = {
            "yt_dlp_cookie_source": "browser",
            "yt_dlp_cookie_browser": "unknown",
        }

        settings._normalize_cookie_settings()

        self.assertEqual(settings.get("yt_dlp_cookie_source"), "browser")
        self.assertEqual(settings.get("yt_dlp_cookie_browser"), "chrome")

    def test_parse_ugc_season_playlist_from_bilibili_view_data(self):
        view_data = {
            "title": "当前视频",
            "ugc_season": {
                "title": "认真一拳",
                "sections": [
                    {
                        "title": "正片",
                        "episodes": [
                            {
                                "title": "第一集",
                                "bvid": "BV1111111111",
                                "arc": {"duration": 205},
                            },
                            {
                                "title": "第二集",
                                "bvid": "BV2222222222",
                                "arc": {"duration": 457},
                            },
                        ],
                    }
                ],
            },
        }
        parsed = BiliDownloader._parse_ugc_season_result(view_data)
        self.assertTrue(parsed["is_playlist"])
        self.assertEqual(parsed["playlist_title"], "认真一拳")
        self.assertEqual(parsed["total"], 2)
        self.assertEqual(parsed["entries"][0]["index"], 1)
        self.assertEqual(
            parsed["entries"][0]["url"], "https://www.bilibili.com/video/BV1111111111/"
        )
        self.assertEqual(parsed["entries"][1]["duration"], 457)

    def test_maybe_expand_ugc_season_respects_single_episode_mode(self):
        downloader = BiliDownloader(output_dir=str(self.temp_dir / "audio"))
        playlist = {
            "is_playlist": True,
            "playlist_title": "合集",
            "entries": [
                {
                    "index": 1,
                    "title": "第一集",
                    "url": "https://www.bilibili.com/video/BV1111111111/",
                },
                {
                    "index": 2,
                    "title": "第二集",
                    "url": "https://www.bilibili.com/video/BV2222222222/",
                },
            ],
            "total": 2,
        }
        downloader._extract_ugc_season_playlist = lambda url, info=None: playlist
        single_info = {
            "id": "BV0000000000",
            "title": "当前视频",
            "webpage_url": "https://www.bilibili.com/video/BV0000000000/",
        }

        expanded = downloader._maybe_expand_ugc_season_info(
            single_info["webpage_url"], single_info, noplaylist=None
        )
        self.assertEqual(len(expanded["entries"]), 2)

        kept_single = downloader._maybe_expand_ugc_season_info(
            single_info["webpage_url"], single_info, noplaylist=True
        )
        self.assertNotIn("entries", kept_single)

        kept_playlist_item = downloader._maybe_expand_ugc_season_info(
            single_info["webpage_url"],
            single_info,
            noplaylist=None,
            playlist_items="1",
        )
        self.assertNotIn("entries", kept_playlist_item)

    def test_write_note_outputs_respects_selected_format(self):
        markdown_path = self.temp_dir / "note.md"
        text = "# 标题\n\n## 小节\n\n```python\nprint('hi')\n```"

        saved = write_note_outputs(text, markdown_path, "markdown", title="标题")
        self.assertEqual([p.suffix for p in saved["output_paths"]], [".md"])
        self.assertTrue(markdown_path.exists())
        self.assertFalse(markdown_path.with_suffix(".html").exists())

        markdown_path.unlink()
        saved = write_note_outputs(text, markdown_path, "html", title="标题")
        self.assertEqual([p.suffix for p in saved["output_paths"]], [".html"])
        self.assertFalse(markdown_path.exists())
        self.assertTrue(markdown_path.with_suffix(".html").exists())

        markdown_path.with_suffix(".html").unlink()
        saved = write_note_outputs(text, markdown_path, "both", title="标题")
        self.assertEqual([p.suffix for p in saved["output_paths"]], [".md", ".html"])
        self.assertTrue(markdown_path.exists())
        self.assertTrue(markdown_path.with_suffix(".html").exists())

    def test_render_note_html_has_interactions_and_content(self):
        rendered = render_note_html(
            "# 标题\n\n## 小节\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n![图](images/a.png)",
            title="测试标题",
        )
        self.assertIn("<title>标题</title>", rendered)
        self.assertIn("知识概览", rendered)
        self.assertIn("note-section", rendered)
        self.assertIn("knowledge-map", rendered)
        self.assertIn("read-progress-fill", rendered)
        self.assertIn("image-lightbox", rendered)
        self.assertIn("ordered-steps", rendered)
        self.assertIn("theme-toggle", rendered)
        self.assertIn("copy-code", rendered)
        self.assertIn("<table>", rendered)
        self.assertIn('src="images/a.png"', rendered)

    def test_markdown_repair_closes_bookmarklet_code_before_following_text(self):
        text = (
            "关键设置： ```javascript\n"
            "// 示例结构（具体代码需根据当时环境获取）\n"
            "javascript:(function(){\n"
            "    // 此处粘贴触发付款界面的脚本代码\n"
            "    // 注意：不同时期脚本可能失效，需保持更新\n"
            "})();\n\n"
            "结果检查： * 点击书签后，应直接弹出 PayPal 付款界面或试用确认弹窗。\n"
        )
        repaired = repair_markdown(text)
        self.assertIn("})();\n\n```\n\n**结果检查：**", repaired)

        rendered = render_note_html(text, title="bookmarklet")
        self.assertLess(rendered.index("</pre>"), rendered.index("结果检查"))
        self.assertIn("field-callout", rendered)

    def test_markdown_repair_splits_inline_steps_and_bullets(self):
        text = (
            "目标： 确保支付通道畅通并获取正确的试用入口。 "
            "操作步骤： 1. 地区切换： 设置为欧洲地区。 "
            "2. 邮箱选择： * ❌ 个人邮箱： 可能仅弹出个人版。 "
            "* ✅ 域名邮箱： 更容易触发商业版试用流程。"
        )
        repaired = repair_markdown(text)
        self.assertIn("**目标：** 确保支付通道畅通", repaired)
        self.assertIn("**操作步骤：**\n\n1. **地区切换：**", repaired)
        self.assertIn("\n2. **邮箱选择：**", repaired)
        self.assertIn("\n* ❌ **个人邮箱：**", repaired)
        self.assertIn("\n* ✅ **域名邮箱：**", repaired)

    def test_markdown_repair_removes_empty_and_placeholder_headings(self):
        text = (
            "# [主题标题]\n\n"
            "###\n\n"
            "### 1. [知识点名称]\n\n"
            "[说明前后知识点如何连接]\n\n"
            "## 总结\n\n"
            "真正的总结内容。"
        )
        repaired = repair_markdown(text)
        self.assertIn("# 学习笔记", repaired)
        self.assertIn("### 知识点 1", repaired)
        self.assertIn("## 总结", repaired)
        self.assertNotIn("###\n", repaired)
        self.assertNotIn("[知识点名称]", repaired)
        self.assertNotIn("[说明前后知识点如何连接]", repaired)

    def test_markdown_repair_fixes_spaced_bold_markers(self):
        text = (
            "核心收获：\n\n"
            "** 前端能力： ** 两者均适合生成原型。\n"
            "** 文本能力：** DeepSeek V4 写小说更佳。\n"
            "**代码能力： ** 简单项目可一次跑通。"
        )
        repaired = repair_markdown(text)
        self.assertIn("**前端能力：** 两者均适合生成原型。", repaired)
        self.assertIn("**文本能力：** DeepSeek V4 写小说更佳。", repaired)
        self.assertIn("**代码能力：** 简单项目可一次跑通。", repaired)

    def test_note_document_renders_canonical_markdown_from_messy_input(self):
        text = (
            "# [主题标题]\n\n"
            "📝 总结\n"
            "核心收获：\n"
            "** 前端能力： ** 两者均适合生成原型。\n"
            "操作步骤： 1. 打开页面： 查看入口。 2. 点击按钮： 完成测试。\n"
            "关键设置： ```javascript\n"
            "javascript:(function(){\n"
            "})();\n"
            "结果检查： * 成功弹出窗口。\n"
            "| A | B |\n|---|---|\n| 1 | 2 |\n"
            "![图](images/a.png)"
        )
        document = build_note_document(text, title="测试")
        rendered = render_document_markdown(document)
        self.assertIn("# 学习笔记", rendered)
        self.assertIn("## 总结", rendered)
        self.assertIn("## 核心收获", rendered)
        self.assertIn("**前端能力：** 两者均适合生成原型。", rendered)
        self.assertIn("1. **打开页面：** 查看入口。", rendered)
        self.assertIn("```javascript", rendered)
        self.assertIn("![图](images/a.png)", rendered)
        self.assertNotIn("[主题标题]", rendered)
        self.assertNotIn("** 前端能力： **", rendered)

    def test_html_renderer_does_not_depend_on_raw_markdown_layout(self):
        text = (
            "# [主题标题]\n\n"
            "📝 总结\n"
            "核心收获：\n"
            "** 前端能力： ** 两者均适合生成原型。\n"
            "** 文本能力： ** DeepSeek V4 写小说更佳。\n"
            "操作步骤： 1. 打开页面： 查看入口。 2. 点击按钮： 完成测试。\n"
            "![图](images/a.png)"
        )
        rendered = render_note_html(text, title="测试")
        self.assertIn("<strong>前端能力：</strong>", rendered)
        self.assertIn('<ol class="ordered-steps">', rendered)
        self.assertIn('src="images/a.png"', rendered)
        self.assertIn("知识路径", rendered)
        self.assertNotIn("** 前端能力： **", rendered)
        self.assertNotIn("[主题标题]", rendered)

    def test_note_document_accepts_content_specific_plain_headings(self):
        text = (
            "# DeepSeek V4 Pro 与 GPT-5.5 实测\n\n"
            "评测对象与核心结论\n"
            "这次主要比较两个模型在前端、写作、代码上的差异。\n\n"
            "选型建议\n"
            "- 如果预算敏感，优先考虑 Flash 版。\n"
            "- 如果需要复杂前端稳定性，闭源模型更稳。\n"
        )
        document = build_note_document(text, title="评测")
        rendered = render_document_markdown(document)
        self.assertIn("## 评测对象与核心结论", rendered)
        self.assertIn("## 选型建议", rendered)

    def test_output_repairs_malformed_tables_and_unsafe_images(self):
        text = (
            "# 标题\n\n"
            "## 表格\n\n"
            "| 项目 | 说明 |\n"
            "| A | 包含 | 竖线 |\n\n"
            "![坏图](javascript:alert(1))\n"
            "![好图](images/中文 图.png)\n"
        )
        repaired = repair_markdown(text)
        self.assertIn("| --- | --- | --- |", repaired)

        document = build_note_document(repaired, title="测试")
        markdown = render_document_markdown(document)
        rendered = render_note_html(repaired, title="测试")

        self.assertIn("<table>", rendered)
        self.assertIn("images/中文 图.png", rendered)
        self.assertNotIn("javascript:alert", rendered)
        self.assertNotIn("javascript:alert", markdown)


class StubSettings:
    def __init__(self, data_dir: Path, detail: str):
        self.data_dir = data_dir
        self.output_dir = data_dir / "output"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = "test-key"
        self.api_base_url = "https://example.com/v1"
        self.model = "deepseek-chat"
        self.temperature = 0.3
        self.note_detail_level = detail
        self._config = {
            "custom_prompt": "",
            "use_custom_only": False,
            "note_include_solutions": False,
            "preset_prompt_key": "详细笔记（推荐）",
            "enable_video_timestamps": False,
            "auto_optimize_long_content": True,
            "max_tokens": 0,
        }

    def get(self, key, default=None):
        return self._config.get(key, default)


class DetailLevelTemplateTests(unittest.TestCase):
    def setUp(self):
        self.test_root = Path(__file__).resolve().parent / "_tmp"
        self.test_root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.test_root / f"case_{uuid.uuid4().hex}"
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_plain_note_template_changes_across_three_detail_levels(self):
        simple = AISummarizer(StubSettings(self.temp_dir / "simple", "simple"))
        standard = AISummarizer(StubSettings(self.temp_dir / "standard", "standard"))
        detailed = AISummarizer(StubSettings(self.temp_dir / "detailed", "detailed"))

        simple_template = simple._build_plain_note_template("这是一段测试字幕")
        standard_template = standard._build_plain_note_template("这是一段测试字幕")
        detailed_template = detailed._build_plain_note_template("这是一段测试字幕")

        self.assertIn("精炼语言", simple_template)
        self.assertIn("必要背景", standard_template)
        self.assertIn("判断依据", detailed_template)
        self.assertNotEqual(simple_template, standard_template)
        self.assertNotEqual(standard_template, detailed_template)

    def test_plain_note_template_uses_dynamic_structure_instead_of_placeholders(self):
        summarizer = AISummarizer(StubSettings(self.temp_dir / "dynamic", "standard"))
        template = summarizer._build_plain_note_template(
            "DeepSeek V4 Pro 大战 GPT-5.5，测试前端、写作、代码能力和性价比。"
        )

        self.assertIn("智能结构策略", template)
        self.assertIn("对比评测", template)
        self.assertIn("章节标题要根据视频内容动态生成", template)
        self.assertNotIn("[知识点名称]", template)
        self.assertNotIn("## 🎯 核心知识点", template)

    def test_long_content_segment_and_merge_prompts_remove_mechanical_titles(self):
        summarizer = AISummarizer(StubSettings(self.temp_dir / "long", "detailed"))
        segment = summarizer._build_plain_segment_template(
            "这里讲模型测试维度、证据和最后选型建议。", 2, 5
        )
        merge = summarizer._build_merge_note_template(
            "## 分段摘要 1\n### 前端能力\n证据...", title="模型评测"
        )

        self.assertIn("可合并的结构化素材", segment)
        self.assertIn("不要写全文 H1 标题", segment)
        self.assertIn("删除“分段摘要”", merge)
        self.assertIn("重新组织成一条连贯主线", merge)
        self.assertNotIn("[步骤/模块名称]", segment)

    def test_image_note_finalize_keeps_missing_image_references(self):
        summarizer = AISummarizer(StubSettings(self.temp_dir / "image", "standard"))
        finalized = summarizer._finalize_image_note_markdown(
            "# 标题\n\n## 关键画面\n\n正文只有一张图。\n\n![图1](images/1.png)",
            ["![图1](images/1.png)", "![图2](images/2.png)"],
        )

        self.assertIn("![图1](images/1.png)", finalized)
        self.assertIn("![图2](images/2.png)", finalized)


if __name__ == "__main__":
    unittest.main()

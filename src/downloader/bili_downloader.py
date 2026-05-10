"""
B站音频下载模块 - yt-dlp 封装
下载B站视频的最低音质音频，体积最小，速度最快
"""

import logging
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

# Attempt to import yt_dlp; fallback to dummy if unavailable
try:
    import yt_dlp
except Exception:
    yt_dlp = None  # Stub; functionality disabled in this environment

try:
    from yt_dlp.cookies import extract_cookies_from_browser
except Exception:
    extract_cookies_from_browser = None

try:
    import requests
except Exception:
    requests = None


class BiliDownloader:
    """B站视频音频下载器"""

    DEFAULT_USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    )
    DEFAULT_HEADERS = {
        "User-Agent": DEFAULT_USER_AGENT,
        "Referer": "https://www.bilibili.com",
        "Origin": "https://www.bilibili.com",
    }
    TRACKING_QUERY_KEYS = {
        "spm_id_from",
        "vd_source",
        "from_spmid",
        "share_source",
        "share_medium",
        "share_plat",
        "share_session_id",
        "bbid",
        "ts",
        "unique_k",
        "buvid",
        "is_story_h5",
        "mid",
        "plat_id",
    }
    COOKIE_SITE_PRESETS = {
        "youtube": {
            "domains": ("youtube.com", "youtu.be"),
        },
        "bilibili": {
            "domains": ("bilibili.com", "b23.tv"),
        },
    }
    SUPPORTED_COOKIE_BROWSERS = {
        "chrome",
        "edge",
        "firefox",
        "brave",
        "chromium",
        "vivaldi",
        "opera",
        "safari",
        "whale",
    }

    def __init__(
        self,
        output_dir: str = "data/audio",
        ffmpeg_path: str = "",
        settings=None,
    ):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ffmpeg_path = ffmpeg_path
        self.settings = settings
        self.video_dir = Path(output_dir).parent / "video"
        self.video_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(__name__)
        self._cancel_requested = False
        self._browser_cookie_jar_cache = {}

    def reset_cancel(self):
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def _ensure_not_cancelled(self):
        if self._cancel_requested:
            raise RuntimeError("Download cancelled")

    @classmethod
    def normalize_bilibili_url(cls, url: str, keep_page: bool = True) -> str:
        """Remove tracking parameters that can trigger Bilibili 412 responses."""
        if not url or not isinstance(url, str):
            return url

        url = url.strip()
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            return url

        host = parsed.netloc.lower()
        if "bilibili.com" not in host and host != "b23.tv":
            return url

        allowed_keys = {"p"} if keep_page else set()
        cleaned_query = []
        for key, value in parse_qsl(parsed.query, keep_blank_values=True):
            lower_key = key.lower()
            if lower_key in cls.TRACKING_QUERY_KEYS:
                continue
            if lower_key in allowed_keys:
                cleaned_query.append((key, value))

        path = parsed.path
        if "bilibili.com" in host and "/video/" in path and not path.endswith("/"):
            path = path + "/"

        return urlunparse(
            parsed._replace(
                path=path,
                query=urlencode(cleaned_query, doseq=True),
                fragment="",
            )
        )

    def _build_ydl_opts(self, source_url: str = "", **overrides) -> dict:
        """Build shared yt-dlp options for Bilibili probes and downloads."""
        opts = {
            "quiet": True,
            "no_warnings": True,
            "http_headers": dict(self.DEFAULT_HEADERS),
            "retries": 10,
            "fragment_retries": 10,
            "socket_timeout": 30,
        }
        for key, value in overrides.items():
            if value is not None:
                opts[key] = value
        self._apply_cookie_options(opts, source_url=source_url)
        return opts

    def _settings_get(self, key: str, default=None):
        if self.settings is None:
            return default
        getter = getattr(self.settings, "get", None)
        if callable(getter):
            return getter(key, default)
        return getattr(self.settings, key, default)

    def _apply_cookie_options(self, opts: dict, source_url: str = ""):
        browser_cookie = self._browser_cookie_for_url(source_url)
        if browser_cookie:
            opts["cookiesfrombrowser"] = browser_cookie
            return

        cookie = self._cookie_for_url(source_url)
        if cookie:
            headers = dict(opts.get("http_headers") or {})
            headers["Cookie"] = cookie
            opts["http_headers"] = headers

    def _apply_cookie_header(self, headers: dict, source_url: str) -> dict:
        headers = dict(headers or {})
        cookie = self._cookie_for_url(source_url) or self._browser_cookie_header_for_url(
            source_url
        )
        if cookie:
            headers["Cookie"] = cookie
        return headers

    def _cookie_site_presets(self) -> dict:
        presets = getattr(self.settings, "COOKIE_SITE_PRESETS", None)
        return presets if isinstance(presets, dict) else self.COOKIE_SITE_PRESETS

    def _cookie_source(self) -> str:
        source = str(self._settings_get("yt_dlp_cookie_source", "browser") or "browser")
        return source.strip().lower()

    def _browser_cookie_for_url(self, source_url: str):
        if self._cookie_source() != "browser" or not self._matching_cookie_site(source_url):
            return None
        browser = str(self._settings_get("yt_dlp_cookie_browser", "chrome") or "chrome")
        browser = browser.strip().lower()
        if browser not in self.SUPPORTED_COOKIE_BROWSERS:
            browser = "chrome"
        return (browser,)

    def _browser_cookie_header_for_url(self, source_url: str) -> str:
        browser_cookie = self._browser_cookie_for_url(source_url)
        if not browser_cookie or extract_cookies_from_browser is None:
            return ""

        browser = browser_cookie[0]
        try:
            jar = self._browser_cookie_jar_cache.get(browser)
            if jar is None:
                jar = extract_cookies_from_browser(browser, logger=self.logger)
                self._browser_cookie_jar_cache[browser] = jar
            return jar.get_cookie_header(source_url) or ""
        except Exception as exc:
            self.logger.debug(
                "Unable to read %s browser Cookie for %s: %s",
                browser,
                source_url,
                exc,
            )
            return ""

    def _matching_cookie_site(self, source_url: str) -> str:
        if not source_url:
            return ""

        host = urlparse(source_url).netloc.lower()
        if not host:
            return ""
        host = host.split("@")[-1].split(":")[0]

        for site_key, preset in self._cookie_site_presets().items():
            domains = preset.get("domains", ()) if isinstance(preset, dict) else ()
            if self._host_matches_domains(host, domains):
                return site_key
        return ""

    def _cookie_for_url(self, source_url: str) -> str:
        if self._cookie_source() != "manual":
            return ""
        if not source_url:
            return ""

        host = urlparse(source_url).netloc.lower()
        if not host:
            return ""
        host = host.split("@")[-1].split(":")[0]

        site_cookies = self._settings_get("yt_dlp_site_cookies", {})
        if not isinstance(site_cookies, dict):
            site_cookies = {}

        for site_key, preset in self._cookie_site_presets().items():
            domains = preset.get("domains", ()) if isinstance(preset, dict) else ()
            if self._host_matches_domains(host, domains):
                cookie = self._normalize_cookie_header(site_cookies.get(site_key, ""))
                return cookie or self._legacy_cookie_for_url(source_url)

        return self._legacy_cookie_for_url(source_url)

    def _legacy_cookie_for_url(self, source_url: str) -> str:
        mode = str(self._settings_get("yt_dlp_cookie_mode", "none") or "none")
        if mode.strip().lower() != "manual":
            return ""
        if not self._legacy_cookie_applies(source_url):
            return ""
        return self._normalize_cookie_header(self._settings_get("yt_dlp_cookie_raw", ""))

    @staticmethod
    def _normalize_cookie_header(value: str) -> str:
        text = str(value or "").strip()
        if not text:
            return ""

        lines = [line.strip() for line in text.splitlines() if line.strip()]
        for line in lines:
            if line.lower().startswith("cookie:"):
                return line.split(":", 1)[1].strip()

        if len(lines) > 1:
            return "; ".join(lines)
        return text

    @staticmethod
    def _host_matches_domains(host: str, domains) -> bool:
        normalized = [
            str(domain or "").strip().lower().lstrip(".")
            for domain in domains
            if str(domain or "").strip()
        ]
        return any(
            host == domain or host.endswith(f".{domain}") for domain in normalized
        )

    def _legacy_cookie_applies(self, source_url: str) -> bool:
        if not source_url:
            return False

        host = urlparse(source_url).netloc.lower()
        if not host:
            return False
        host = host.split("@")[-1].split(":")[0]

        raw_domains = str(
            self._settings_get("yt_dlp_cookie_domains", "youtube.com,youtu.be") or ""
        )
        domains = [
            item.strip().lower().lstrip(".")
            for item in re.split(r"[,;\s]+", raw_domains)
            if item.strip()
        ]
        if not domains:
            domains = ["youtube.com", "youtu.be"]

        return self._host_matches_domains(host, domains)

    @staticmethod
    def _extract_bvid(value: str) -> str:
        """Extract a BV id from a Bilibili URL or raw text."""
        match = re.search(r"\b(BV[0-9A-Za-z]+)\b", value or "")
        return match.group(1) if match else ""

    def _fetch_bilibili_view_data(self, bvid: str) -> dict:
        """Fetch Bilibili web-interface metadata for UGC season fallback."""
        if not bvid or requests is None:
            return {}
        api_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
        headers = self._apply_cookie_header(self.DEFAULT_HEADERS, api_url)
        headers["Referer"] = f"https://www.bilibili.com/video/{bvid}/"
        response = requests.get(api_url, headers=headers, timeout=20)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != 0:
            self.logger.info(
                f"B站合集API未返回有效数据: code={payload.get('code')}, "
                f"message={payload.get('message')}"
            )
            return {}
        return payload.get("data") or {}

    @classmethod
    def _parse_ugc_season_result(cls, view_data: dict) -> dict:
        """Convert Bilibili ugc_season data into the app's playlist result shape."""
        result = {
            "is_playlist": False,
            "playlist_title": "",
            "entries": [],
            "total": 0,
        }
        if not isinstance(view_data, dict):
            return result

        season = view_data.get("ugc_season")
        if not isinstance(season, dict):
            return result

        entries = []
        seen = set()
        sections = season.get("sections") or []
        for section in sections:
            if not isinstance(section, dict):
                continue
            section_title = section.get("title", "")
            episodes = section.get("episodes") or []
            for episode in episodes:
                if not isinstance(episode, dict):
                    continue
                arc = episode.get("arc") if isinstance(episode.get("arc"), dict) else {}
                bvid = episode.get("bvid") or arc.get("bvid") or ""
                aid = episode.get("aid") or arc.get("aid")
                if bvid:
                    unique_key = f"BV:{bvid}"
                    entry_url = f"https://www.bilibili.com/video/{bvid}/"
                elif aid:
                    unique_key = f"AV:{aid}"
                    entry_url = f"https://www.bilibili.com/video/av{aid}/"
                else:
                    continue
                if unique_key in seen:
                    continue
                seen.add(unique_key)

                title = (
                    episode.get("title")
                    or arc.get("title")
                    or f"第{len(entries) + 1}集"
                )
                duration = (
                    episode.get("duration")
                    or arc.get("duration")
                    or (episode.get("page") or {}).get("duration")
                    or 0
                )
                try:
                    duration = int(duration)
                except Exception:
                    duration = 0

                entries.append(
                    {
                        "index": len(entries) + 1,
                        "title": title,
                        "duration": duration,
                        "url": entry_url,
                        "bvid": bvid,
                        "aid": aid,
                        "section_title": section_title,
                    }
                )

        if len(entries) <= 1:
            return result

        result["is_playlist"] = True
        result["playlist_title"] = season.get("title") or view_data.get("title") or "合集"
        result["entries"] = entries
        result["total"] = len(entries)
        return result

    def _extract_ugc_season_playlist(self, url: str, info: dict = None) -> dict:
        """Fallback for Bilibili UGC collections that yt-dlp exposes as one video."""
        bvid = ""
        if isinstance(info, dict):
            bvid = self._extract_bvid(info.get("id", "")) or self._extract_bvid(
                info.get("webpage_url", "")
            )
        bvid = bvid or self._extract_bvid(url)
        if not bvid:
            return {}
        try:
            view_data = self._fetch_bilibili_view_data(bvid)
            playlist = self._parse_ugc_season_result(view_data)
            if playlist.get("total", 0) > 1:
                self.logger.info(
                    f"B站UGC合集兜底探测完成: {playlist.get('playlist_title')}, "
                    f"共 {playlist.get('total')} 个视频"
                )
                return playlist
        except Exception as e:
            self.logger.info(f"B站UGC合集兜底探测失败，继续使用yt-dlp结果: {e}")
        return {}

    def _maybe_expand_ugc_season_info(
        self,
        url: str,
        info: dict,
        noplaylist: bool = None,
        playlist_items: str = None,
    ) -> dict:
        """Expand Bilibili UGC collections when playlist handling is enabled."""
        if noplaylist is True or not isinstance(info, dict):
            return info
        if playlist_items and noplaylist is not False:
            return info
        entries = info.get("entries")
        if entries is not None and len(entries) > 1:
            return info
        playlist = self._extract_ugc_season_playlist(url, info)
        if not playlist:
            return info
        expanded = dict(info)
        expanded["title"] = playlist.get("playlist_title") or info.get("title")
        expanded["entries"] = playlist.get("entries", [])
        expanded["_type"] = "playlist"
        return expanded

    def _friendly_download_error(self, error: Exception) -> RuntimeError:
        message = self._strip_ansi(str(error))
        lower = message.lower()
        if (
            "sign in to confirm" in lower
            or "not a bot" in lower
            or "cookies-from-browser" in lower
            or "use --cookies" in lower
            or "cookie database" in lower
        ):
            return RuntimeError(
                "yt-dlp 需要登录态 Cookie 才能访问该视频。请到【设置 → 下载认证】中选择"
                "“自动读取浏览器 Cookie（推荐）”，确认已在对应浏览器登录；"
                "如果提示浏览器 Cookie 数据库被占用，请先关闭浏览器后重试。原始错误: "
                + message
            )
        if "failed to extract play info" in lower:
            return RuntimeError(
                "B站解析失败：当前 yt-dlp 版本可能已过期。请确认已安装 requirements.txt "
                "中的 yt-dlp==2026.3.17，程序会自动清洗链接并设置浏览器请求头。"
            )
        if "http error 412" in lower or "precondition failed" in lower:
            return RuntimeError(
                "B站拒绝了本次请求(HTTP 412)。程序已自动移除 spm_id_from/vd_source "
                "等追踪参数并设置浏览器请求头；如果仍失败，请到【设置 → 下载认证】中使用"
                "自动读取浏览器 Cookie，或切换到手动粘贴 Cookie 后重试。"
            )
        return RuntimeError(message)

    @staticmethod
    def _strip_ansi(message: str) -> str:
        return re.sub(r"\x1b\[[0-9;]*m", "", message or "")

    def _build_progress_hook(self, progress_hook=None):
        def _hook(data):
            self._ensure_not_cancelled()
            if progress_hook:
                progress_hook(data)

        return _hook

    def extract_info(self, url: str, noplaylist: bool = None) -> dict:
        """
        探测链接信息（不下载），返回视频列表供用户选择。

        Args:
            url: B站视频链接
            noplaylist: False=强制展开合集，True=仅当前视频，None=yt-dlp自动判断

        Returns:
            {
                "is_playlist": bool,
                "playlist_title": str,
                "entries": [{"index": int, "title": str, "duration": int, "url": str}, ...],
                "total": int,
            }
        """
        result = {
            "is_playlist": False,
            "playlist_title": "",
            "entries": [],
            "total": 0,
        }
        if yt_dlp is None:
            self.logger.error("yt_dlp not available; cannot extract info.")
            return result
        try:
            self._ensure_not_cancelled()
            clean_url = self.normalize_bilibili_url(url, keep_page=True)
            opts = self._build_ydl_opts(source_url=clean_url, noplaylist=noplaylist)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                # 在 with 块内将惰性 entries 物化为 list，避免 ydl 关闭后无法求值
                if info.get("entries") is not None:
                    info["entries"] = list(info["entries"])

            entries_raw = info.get("entries")
            if noplaylist is False and (
                entries_raw is None or len(entries_raw) <= 1
            ):
                ugc_playlist = self._extract_ugc_season_playlist(clean_url, info)
                if ugc_playlist:
                    return ugc_playlist

            if entries_raw is None:
                # 单个视频
                result["is_playlist"] = False
                result["playlist_title"] = info.get("title", "")
                result["entries"] = [
                    {
                        "index": 1,
                        "title": info.get("title", "unknown"),
                        "duration": info.get("duration", 0),
                        "url": info.get("webpage_url") or url,
                    }
                ]
                result["total"] = 1
            else:
                # 合集 / 多P
                result["is_playlist"] = True
                result["playlist_title"] = info.get("title", "合集")
                entries = []
                for idx, entry in enumerate(entries_raw, 1):
                    if entry is None:
                        continue
                    entries.append(
                        {
                            "index": idx,
                            "title": entry.get("title", f"P{idx}"),
                            "duration": entry.get("duration", 0),
                            "url": entry.get("webpage_url") or entry.get("url") or url,
                        }
                    )
                result["entries"] = entries
                result["total"] = len(entries)

            self.logger.info(
                f"链接探测完成: {'合集' if result['is_playlist'] else '单个视频'}, "
                f"共 {result['total']} 个"
            )
        except Exception as e:
            friendly = self._friendly_download_error(e)
            self.logger.error(f"链接探测失败: {friendly}")
            raise friendly from e

        return result

    def download_audio(
        self,
        url: str,
        progress_hook=None,
        playlist_items: str = None,
        pre_info=None,
        noplaylist: bool = None,
    ) -> list:
        """
        下载B站视频的音频（最低音质 mp3），支持合集/多P视频。
        已存在的同名 mp3 会自动跳过下载。

        Args:
            url: B站视频链接（BV号、av号、完整URL均可）
            progress_hook: yt-dlp 进度回调
            playlist_items: yt-dlp playlist_items 过滤
            pre_info: 预先探测的 yt-dlp info dict，传入则跳过重复 extract_info
            noplaylist: 是否禁用播放列表。False=强制展开合集，True=仅当前视频，None=yt-dlp自动判断

        Returns:
            list of {"file_path": Path, "title": str, "duration": int, "skipped": bool}
            单个视频返回长度为1的列表，合集/多P返回多个。
        """
        if yt_dlp is None:
            self.logger.error("yt_dlp not available; download_audio disabled.")
            return []  # No download possible
        self.reset_cancel()
        # 复用预探测结果，或重新提取
        if pre_info is not None:
            info = pre_info
        else:
            self._ensure_not_cancelled()
            clean_url = self.normalize_bilibili_url(url, keep_page=True)
            extract_opts = self._build_ydl_opts(
                source_url=clean_url,
                playlist_items=playlist_items,
                noplaylist=noplaylist,
            )
            with yt_dlp.YoutubeDL(extract_opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                # 在 with 块内将惰性 entries 物化为 list，避免 ydl 关闭后无法求值
                if info.get("entries") is not None:
                    info["entries"] = list(info["entries"])
        clean_url_for_expand = self.normalize_bilibili_url(url, keep_page=True)
        info = self._maybe_expand_ugc_season_info(
            clean_url_for_expand, info, noplaylist, playlist_items
        )

        entries = info.get("entries")
        if entries is None:
            entries = [info]

        # 分离：需要下载 vs 已存在
        results = []
        to_download_urls = []

        for entry in entries:
            self._ensure_not_cancelled()
            if entry is None:
                continue
            title = entry.get("title", "unknown")
            file_path = self.output_dir / f"{title}.mp3"
            if file_path.exists():
                self.logger.info(f"音频已存在，跳过下载: {file_path.name}")
                results.append(
                    {
                        "file_path": file_path,
                        "title": title,
                        "duration": entry.get("duration", 0),
                        "skipped": True,
                    }
                )
            else:
                webpage_url = entry.get("webpage_url") or entry.get("url") or url
                to_download_urls.append((webpage_url, entry))

        self.logger.info(
            f"探测到 {len(entries) if isinstance(entries, list) else '?'} 个视频，"
            f"已存在 {len(results)} 个，待下载 {len(to_download_urls)} 个"
        )

        # 批量下载需要下载的
        if to_download_urls:
            ydl_opts = self._build_ydl_opts(
                source_url=url,
                format="worstaudio/worst",
                outtmpl=str(self.output_dir / "%(title)s.%(ext)s"),
                noplaylist=True,
                postprocessors=[
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": "64",
                    }
                ],
                concurrent_fragment_downloads=4,
            )

            if self.ffmpeg_path:
                ydl_opts["ffmpeg_location"] = self.ffmpeg_path

            ydl_opts["progress_hooks"] = [self._build_progress_hook(progress_hook)]

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                for dl_url, entry in to_download_urls:
                    self._ensure_not_cancelled()
                    try:
                        clean_dl_url = self.normalize_bilibili_url(dl_url, keep_page=True)
                        dl_info = ydl.extract_info(clean_dl_url, download=True)
                        resolved = self._resolve_audio_file(dl_info)
                        resolved["skipped"] = False
                        results.append(resolved)
                    except Exception as e:
                        title = entry.get("title", "unknown")
                        friendly = self._friendly_download_error(e)
                        self.logger.error(f"下载失败 [{title}]: {friendly}")
                        # 仍然加入结果，让上层知道
                        results.append(
                            {
                                "file_path": self.output_dir / f"{title}.mp3",
                                "title": title,
                                "duration": entry.get("duration", 0),
                                "skipped": False,
                                "error": str(friendly),
                            }
                        )

        self.logger.info(
            f"下载完成: 共 {len(results)} 个，"
            f"跳过 {sum(1 for r in results if r.get('skipped'))} 个，"
            f"新下载 {sum(1 for r in results if not r.get('skipped') and 'error' not in r)} 个"
        )
        return results

    def _resolve_audio_file(self, info: dict) -> dict:
        """根据 yt-dlp 返回的 info 定位实际的 mp3 文件"""
        title = info.get("title", "unknown")
        file_path = self.output_dir / f"{title}.mp3"

        # 如果文件名被 sanitize 了，尝试用 requested_downloads 定位
        if not file_path.exists():
            # yt-dlp 在 info 中记录了实际输出路径
            requested = info.get("requested_downloads")
            if requested:
                for dl in requested:
                    filepath_str = dl.get("filepath", "")
                    p = Path(filepath_str).with_suffix(".mp3")
                    if p.exists():
                        file_path = p
                        break

        # 最终兜底：找最新的 mp3
        if not file_path.exists():
            mp3_files = sorted(
                self.output_dir.glob("*.mp3"),
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )
            if mp3_files:
                file_path = mp3_files[0]

        self.logger.info(f"音频下载完成: {file_path}")
        return {
            "file_path": file_path,
            "title": title,
            "duration": info.get("duration", 0),
        }

    def _resolve_video_file(self, info: dict) -> dict:
        """根据 yt-dlp 返回的 info 定位实际的 mp4 文件"""
        title = info.get("title", "unknown")
        file_path = self.video_dir / f"{title}.mp4"

        # 如果文件名被 sanitize 了，尝试用 requested_downloads 定位
        if not file_path.exists():
            requested = info.get("requested_downloads")
            if requested:
                for dl in requested:
                    filepath_str = dl.get("filepath", "")
                    p = Path(filepath_str)
                    if p.suffix != ".mp4":
                        p = p.with_suffix(".mp4")
                    if p.exists():
                        file_path = p
                        break

        # 最终兜底：找最新的 mp4
        if not file_path.exists():
            mp4_files = sorted(
                self.video_dir.glob("*.mp4"),
                key=lambda f: f.stat().st_mtime,
                reverse=True,
            )
            if mp4_files:
                file_path = mp4_files[0]

        self.logger.info(f"视频下载完成: {file_path}")
        return {
            "file_path": file_path,
            "title": title,
            "duration": info.get("duration", 0),
        }

    def download_video(
        self,
        url: str,
        quality: str = "720p",
        progress_hook=None,
        playlist_items: str = None,
        pre_info=None,
        noplaylist: bool = None,
    ) -> list:
        """
        下载B站视频文件（用于截图），支持合集/多P。
        已存在的同名视频会自动跳过。

        Args:
            url: B站视频链接
            quality: 视频画质 - "480p", "720p", "1080p"
            progress_hook: yt-dlp 进度回调
            playlist_items: yt-dlp playlist_items 过滤，如 "1" 或 "1-3,5"
            pre_info: 预先探测的 yt-dlp info dict，传入则跳过重复 extract_info
            noplaylist: 是否禁用播放列表。False=强制展开合集，True=仅当前视频，None=yt-dlp自动判断

        Returns:
            list of {"file_path": Path, "title": str, "duration": int, "skipped": bool}
        """
        quality_map = {"480p": 480, "720p": 720, "1080p": 1080}
        height = quality_map.get(quality, 720)

        if yt_dlp is None:
            self.logger.error("yt_dlp not available; download_audio disabled.")
            return []  # No download possible
        self.reset_cancel()
        # 复用预探测结果，或重新提取
        if pre_info is not None:
            info = pre_info
        else:
            self._ensure_not_cancelled()
            clean_url = self.normalize_bilibili_url(url, keep_page=True)
            extract_opts = self._build_ydl_opts(
                source_url=clean_url,
                playlist_items=playlist_items,
                noplaylist=noplaylist,
            )
            with yt_dlp.YoutubeDL(extract_opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                # 在 with 块内将惰性 entries 物化为 list，避免 ydl 关闭后无法求值
                if info.get("entries") is not None:
                    info["entries"] = list(info["entries"])
        clean_url_for_expand = self.normalize_bilibili_url(url, keep_page=True)
        info = self._maybe_expand_ugc_season_info(
            clean_url_for_expand, info, noplaylist, playlist_items
        )

        entries = info.get("entries")
        if entries is None:
            entries = [info]

        # 分离：需要下载 vs 已存在
        results = []
        to_download_urls = []

        for entry in entries:
            self._ensure_not_cancelled()
            if entry is None:
                continue
            title = entry.get("title", "unknown")
            file_path = self.video_dir / f"{title}.mp4"
            if file_path.exists():
                self.logger.info(f"视频已存在，跳过下载: {file_path.name}")
                results.append(
                    {
                        "file_path": file_path,
                        "title": title,
                        "duration": entry.get("duration", 0),
                        "skipped": True,
                    }
                )
            else:
                webpage_url = entry.get("webpage_url") or entry.get("url") or url
                to_download_urls.append((webpage_url, entry))

        self.logger.info(
            f"探测到 {len(entries) if isinstance(entries, list) else '?'} 个视频，"
            f"已存在 {len(results)} 个，待下载 {len(to_download_urls)} 个"
        )

        # 批量下载需要下载的
        if to_download_urls:
            ydl_opts = self._build_ydl_opts(
                source_url=url,
                format=f"bestvideo[height<={height}]+bestaudio/best[height<={height}]",
                outtmpl=str(self.video_dir / "%(title)s.%(ext)s"),
                merge_output_format="mp4",
                noplaylist=True,
                concurrent_fragment_downloads=8,
            )

            if self.ffmpeg_path:
                ydl_opts["ffmpeg_location"] = self.ffmpeg_path

            ydl_opts["progress_hooks"] = [self._build_progress_hook(progress_hook)]

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                for dl_url, entry in to_download_urls:
                    self._ensure_not_cancelled()
                    try:
                        clean_dl_url = self.normalize_bilibili_url(dl_url, keep_page=True)
                        dl_info = ydl.extract_info(clean_dl_url, download=True)
                        resolved = self._resolve_video_file(dl_info)
                        resolved["skipped"] = False
                        results.append(resolved)
                    except Exception as e:
                        title = entry.get("title", "unknown")
                        friendly = self._friendly_download_error(e)
                        self.logger.error(f"视频下载失败 [{title}]: {friendly}")
                        results.append(
                            {
                                "file_path": self.video_dir / f"{title}.mp4",
                                "title": title,
                                "duration": entry.get("duration", 0),
                                "skipped": False,
                                "error": str(friendly),
                            }
                        )

        self.logger.info(
            f"视频下载完成: 共 {len(results)} 个，"
            f"跳过 {sum(1 for r in results if r.get('skipped'))} 个，"
            f"新下载 {sum(1 for r in results if not r.get('skipped') and 'error' not in r)} 个"
        )
        return results

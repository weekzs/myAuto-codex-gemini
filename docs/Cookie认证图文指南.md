# 凌一笔记 Cookie 图文配置指南

本文用于解决 YouTube 或 B站 链接解析、字幕获取、合集信息获取时出现的登录态或风控问题。

适用错误包括：

```text
Sign in to confirm you're not a bot
Use --cookies-from-browser or --cookies
Could not copy Chrome cookie database
B站拒绝了本次请求(HTTP 412)
```

首页使用 `在线视频链接` 时，直接粘贴 B站 或 YouTube 视频链接即可。遇到登录态问题时，先打开：

```text
设置 -> 下载认证
```

## 推荐方式：自动读取浏览器 Cookie

![自动读取浏览器 Cookie](../data/ui_previews/settings_cookie_browser_normal.png)

设置页选择：

```text
认证方式：自动读取浏览器 Cookie（推荐）
浏览器：选择你已经登录 B站 / YouTube 的浏览器
```

然后点击 `保存设置`，回到首页重新处理链接。这个方式由 yt-dlp 直接读取浏览器 Cookie，本软件不会把完整 Cookie 文本保存到 `data/config.json`。

如果提示浏览器 Cookie 数据库被占用，先关闭对应浏览器，再重试一次。

支持的浏览器选项包括 Chrome、Edge、Firefox、Brave、Chromium、Vivaldi、Opera、Safari 和 Whale。

## 兜底方式：手动粘贴 Cookie

只有自动读取失败时，再切换到：

```text
认证方式：手动粘贴 Cookie
站点：YouTube 或 B站
Cookie：粘贴完整 Request Headers -> Cookie
```

![YouTube 手动 Cookie 设置](../data/ui_previews/settings_cookie_youtube_normal.png)

![B站 手动 Cookie 设置](../data/ui_previews/settings_cookie_bilibili_normal.png)

![Cookie 已粘贴示例](../data/ui_previews/settings_cookie_filled_normal.png)

### YouTube Cookie 复制方法

1. 用浏览器打开 YouTube，并确认已经登录自己的账号。
2. 打开一个能正常观看的视频页面。
3. 按 `F12`，切换到 `Network / 网络`。
4. 保持开发者工具打开，按 `F5` 刷新页面。
5. 在请求列表里点开 `watch?v=...`、`youtubei/v1/player` 或 `youtubei/v1/next`。
6. 在 `Headers / 标头` 中找到 `Request Headers / 请求标头`。
7. 复制 `Cookie` 右侧的完整内容。

![YouTube Cookie 复制位置](./YOUTUBE_COOKIE_AUTH_GUIDE.assets/image-20260507143407319.png)

### B站 Cookie 复制方法

1. 用浏览器打开 B站，并确认已经登录自己的账号。
2. 打开一个能正常播放的视频页面。
3. 按 `F12`，切换到 `Network / 网络`。
4. 保持开发者工具打开，按 `F5` 刷新页面。
5. 在请求列表里点开 `www.bilibili.com/video/...`、`api.bilibili.com/x/web-interface/view` 或其他 B站主站请求。
6. 在 `Headers / 标头` 中找到 `Request Headers / 请求标头`。
7. 复制 `Cookie` 右侧的完整内容。

![B站 Cookie 复制位置](./COOKIE_AUTH_GUIDE.assets/image-20260507150404258.png)

## 安全提醒

- 自动读取浏览器 Cookie 是推荐方式，因为软件不保存完整 Cookie 文本。
- 手动粘贴 Cookie 会写入本地配置文件，请只作为兜底。
- YouTube Cookie 只会用于 `youtube.com` 和 `youtu.be`。
- B站 Cookie 只会用于 `bilibili.com` 和 `b23.tv`。
- 不要复制 `Response Headers` 里的 `set-cookie`。
- Cookie 等同于登录凭证，不要发给别人、不要发到群里、不要上传到公开链接、不要提交到 Git 仓库。

## 参考

- yt-dlp README：<https://github.com/yt-dlp/yt-dlp/blob/master/README.md>
- yt-dlp FAQ：<https://github.com/yt-dlp/yt-dlp/wiki/FAQ>

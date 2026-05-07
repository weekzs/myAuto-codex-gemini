# 凌一笔记 Cookie 图文配置指南

本文用于解决 YouTube 或 B站 链接解析、字幕获取、合集信息获取时出现的登录态或风控问题。

适用错误包括：

```text
Sign in to confirm you're not a bot
Use --cookies-from-browser or --cookies
Could not copy Chrome cookie database
B站拒绝了本次请求(HTTP 412)
```

推荐方式：在浏览器里手动复制对应站点请求的 `Cookie`，再粘贴到凌一笔记的 `设置 -> 下载认证` 中保存。

首页使用 `在线视频链接` 时，直接粘贴 B站 或 YouTube 视频链接即可。

# 1、youtube

## 第一步：打开下载认证

在凌一笔记主界面打开：

```text
设置 -> 下载认证
```

![YouTube Cookie 设置](../data/ui_previews/settings_cookie_youtube_normal.png)

设置页只有三个核心项：

- `站点`：选择 `YouTube` 或 `B站`。
- `Cookie`：粘贴所选站点的完整 Cookie。
- `显示 Cookie`：需要检查粘贴内容时临时开启。

## 第二步：复制 YouTube Cookie

1. 用 Chrome、Edge 或 Firefox 打开 YouTube，并确认已经登录自己的账号。
2. 打开一个能正常观看的视频页面。
3. 按 `F12`，切换到 `Network / 网络`。
4. 保持开发者工具打开，按 `F5` 刷新页面。
5. 在请求列表里点开 `watch?v=...`、`youtubei/v1/player` 或 `youtubei/v1/next`。
6. 在 `Headers / 标头` 中找到 `Request Headers / 请求标头`。
7. 复制 `Cookie` 右侧的完整内容。

![YouTube Cookie 复制位置](./YOUTUBE_COOKIE_AUTH_GUIDE.assets/image-20260507143407319.png)

# 2、b站

## 第一步：复制 B站 Cookie

1. 用 Chrome、Edge 或 Firefox 打开 B站，并确认已经登录自己的账号。
2. 打开一个能正常播放的视频页面。
3. 按 `F12`，切换到 `Network / 网络`。
4. 保持开发者工具打开，按 `F5` 刷新页面。
5. 在请求列表里点开 `www.bilibili.com/video/...`、`api.bilibili.com/x/web-interface/view` 或其他 B站主站请求。
6. 在 `Headers / 标头` 中找到 `Request Headers / 请求标头`。
7. 复制 `Cookie` 右侧的完整内容。

![B站 Cookie 设置](../data/ui_previews/settings_cookie_bilibili_normal.png)

![image-20260507150404258](./COOKIE_AUTH_GUIDE.assets/image-20260507150404258.png)

## 第二步：粘贴并保存

回到凌一笔记：

```text
站点：选择 YouTube 或 B站
Cookie：粘贴刚才复制的完整 Cookie
```

![Cookie 已粘贴示例](../data/ui_previews/settings_cookie_filled_normal.png)

然后点击 `保存设置`，重新粘贴视频链接并重试。

## 注意事项

- YouTube Cookie 只会发给 `youtube.com` 和 `youtu.be`。
- B站 Cookie 只会发给 `bilibili.com` 和 `b23.tv`。
- 某个站点的 Cookie 留空，就表示该站点不启用 Cookie。
- 不要复制 `Response Headers` 里的 `set-cookie`。
- 不要只复制其中一小段，要复制整行 Cookie。

Cookie 等同于登录凭证，请按密码级别保护：不要发给别人、不要发到群里、不要上传到公开链接、不要提交到 Git 仓库。

## 最短流程

```text
浏览器已登录对应网站
    -> F12 -> Network
    -> F5 刷新页面
    -> 点开对应网站请求
    -> Headers -> Request Headers -> Cookie
    -> 复制完整 Cookie
    -> 凌一笔记 -> 设置 -> 下载认证
    -> 选择站点并粘贴 Cookie
    -> 保存设置后重试
```

## 参考资料

- yt-dlp FAQ：<https://github.com/yt-dlp/yt-dlp/wiki/FAQ>
- yt-dlp Chrome Cookie 数据库复制问题：<https://github.com/yt-dlp/yt-dlp/issues/7271>

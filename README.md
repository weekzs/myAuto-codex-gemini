# 凌一笔记

凌一笔记是一款 PyQt6 桌面软件，用来把 B站 / YouTube 在线视频、本地字幕和本地视频转换成结构化 AI 学习笔记。

## 主要功能

- 在线链接：粘贴 B站或 YouTube 视频链接后生成笔记。
- 本地字幕：导入 `.srt`、`.vtt`、`.txt` 字幕文件批量生成笔记。
- 本地视频：先进行 ASR 转写，再生成笔记。
- Cookie 认证：优先自动读取浏览器 Cookie，手动粘贴 Cookie 作为兜底。
- 账号登录：用户点击“开始生成”时才需要登录；没有账号时用兑换码注册。
- 管理后台：管理员在 Cloudflare 后台生成兑换码 CSV、查看用户、作废兑换码。

## 快速启动

```bat
conda create -n myAuto python=3.10
conda activate myAuto
pip install -r requirements.txt
python main_pyqt.py
```

Windows 下也可以双击：

```bat
start.bat
```

维护、配置和打包入口：

```bat
manage.bat
```

## 账号服务架构

正式账号服务使用 Cloudflare 托管：

```text
桌面客户端
  -> https://weekzs.xyz/api/v1/account/...
  -> Cloudflare Workers
  -> Cloudflare D1

管理员浏览器
  -> https://weekzs.xyz/admin
  -> Cloudflare Pages
  -> /admin/api/*
  -> Cloudflare Workers
  -> Cloudflare D1
```

不再推荐 Docker、frp、宝塔反代或 Cloudflare Tunnel 转发本地端口。旧 Python FastAPI 账号服务保留在源码中，仅作为本地回退和测试参考。

## Cloudflare 部署目录

```text
deploy/cloudflare/account-worker/   # TypeScript + Hono Worker API
deploy/cloudflare/admin-pages/      # Cloudflare Pages 静态管理后台
deploy/cloudflare/deploy-cloudflare.bat
```

详细部署步骤见：

```text
docs/在线账号服务部署文档.md
```

## 兑换码与登录逻辑

- 管理员在后台填写数量并生成 CSV。
- CSV 中有原始兑换码，D1 只保存兑换码哈希。
- 普通用户第一次使用生成笔记时才会看到登录窗口。
- 用户用“账号 + 密码 + 兑换码”注册。
- 注册成功后自动登录并继续本次生成。
- 同一账号在新设备登录后，旧设备会话失效。
- 每次开始生成前会联网校验 session、机器码和产品 ID。

## 常用命令

桌面端检查：

```bat
conda run -n myAuto python -m py_compile main_pyqt.py src/config/settings.py tools/lingyi_manager.py
conda run -n myAuto python -m unittest tests.test_downloader_and_output
```

Worker 检查：

```bat
cd deploy\cloudflare\account-worker
npm install
npm run typecheck
npx wrangler deploy --dry-run
```

Pages 部署：

```bat
cd deploy\cloudflare\admin-pages
npm install
npm run deploy
```

## 文档入口

- `docs/在线账号服务部署文档.md`：Cloudflare Pages / Workers / D1 详细部署步骤。
- `docs/配置总览.md`：`.env`、Cloudflare、ASR、打包参数说明。
- `docs/管理前端使用说明.md`：线上后台和 `manage.bat` 使用说明。
- `docs/Cookie认证图文指南.md`：B站 / YouTube Cookie 配置说明。
- `docs/打包加密发布说明.md`：Windows 打包和代码保护说明。

## 安全提醒

不要把 `.env`、Workers Secrets、D1 数据库导出、兑换码 CSV、私钥、`data/config.json`、`node_modules`、`.wrangler` 或内部工具发给普通用户。正式服务端密钥通过 `wrangler secret put` 写入 Cloudflare，不要提交到仓库。

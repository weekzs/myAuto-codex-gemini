# 凌一笔记

> 一个 PyQt6 桌面软件，用来把 B站/YouTube 在线视频、本地字幕、本地视频转换成结构化 AI 学习笔记。

## 项目简介

凌一笔记目前是一个单体 PyQt6 桌面应用，核心流程是“视频/字幕 -> 转写或下载 -> AI 总结 -> 导出笔记”。

- 支持 B站/YouTube 在线链接生成笔记
- 支持单集、智能识别、全部分集、自定义分集
- 支持本地字幕批量处理
- 支持本地视频 ASR 转写后生成笔记
- 支持纯文本笔记和带截图的图文笔记
- 支持浏览器 Cookie 自动读取，手动粘贴 Cookie 作为兜底
- 支持长内容自动分段、续写和优化
- 支持账号登录、兑换码注册和 Windows 打包发布

## 技术栈

- Python 3.10+
- PyQt6
- OpenAI 兼容接口，默认适配 DeepSeek 接口
- yt-dlp + ffmpeg
- 本地配置文件和本地导出目录

## 快速启动

### 1. 创建运行环境

```bash
conda create -n myAuto python=3.10
conda activate myAuto
pip install -r requirements.txt
```

### 2. 准备 `ffmpeg.exe`

把 `ffmpeg.exe` 放到项目根目录，或者启动软件后在设置里配置 ffmpeg 路径。

### 3. 启动软件

```bash
python main_pyqt.py
```

Windows 下也可以双击：

```bat
start.bat
```

## 打包发布

维护、部署和打包都从统一管理前端进入：

```bat
manage.bat
```

打开后进入 `打包` 页，填写版本号并点击 `开始打包`。

打包输出：

- `dist\LingYiNotes\`
- `dist\LingYiNotes_v版本号_时间.zip`

发布包仍按 `build_exe.spec` 生成，不会把 `tools`、`tests`、账号服务私钥或兑换码 CSV 打进客户端。

## 主要功能

### 输入方式

- `在线链接`：粘贴 B站或 YouTube 链接后生成笔记
- `本地字幕`：处理已有 `.srt`、`.txt`、`.vtt` 字幕文件
- `本地视频`：先转写本地视频，再生成笔记

### 处理范围

- `仅当前单集`：只处理当前视频
- `智能识别`：自动判断单集或列表
- `全部分集`：处理整个合集/列表
- `自定义选集`：先探测分集，再手动选择要处理的分集

### 笔记控制

- 可选择简洁/标准/详细笔记
- 可选择预设笔记风格
- 可补充自定义生成要求
- 数学/解题类视频可生成完整解题过程
- 可开启图文笔记并自动截取关键画面

### 下载认证

- 推荐使用：`设置 -> 下载认证 -> 自动读取浏览器 Cookie`
- 支持 Chrome、Edge、Firefox、Brave、Chromium、Vivaldi、Opera、Safari、Whale
- 自动读取失败时，可切换到 `手动粘贴 Cookie`

### 账号登录

- 未登录也可以进入主界面
- 点击开始生成笔记时需要先登录账号
- 没有账号时，用兑换码注册账号并自动登录
- 保存登录状态后，每次开始生成前会联网校验账号状态
- 同一账号新设备登录后，旧设备登录状态会失效
- 账号服务带网页管理后台，可生成 CSV、查看用户和作废兑换码

### 长内容策略

- 长字幕/长转写自动分段
- 输出疑似截断时自动续写
- 可选择保存中间分段摘要
- 自动控制 token 预算，减少生成失败

## 项目结构

```text
myAuto/
├── main_pyqt.py                 # PyQt6 主入口
├── start.bat                    # 启动软件
├── manage.bat                   # 打开统一管理前端
├── deploy/docker/start.bat      # 一键启动 Docker 账号服务
├── .env.example                 # .env 配置示例
├── build_exe.spec               # PyInstaller 配置
├── Dockerfile                   # 账号服务 Docker 镜像
├── docker-compose.yml           # 账号服务本地 Docker 部署
├── requirements-activation.txt  # 账号服务最小依赖
├── requirements.txt             # Python 依赖
├── src/
│   ├── asr/                     # 本地视频转写
│   ├── config/                  # 配置管理
│   ├── downloader/              # 在线视频下载/探测
│   ├── gui_pyqt/                # PyQt6 界面
│   ├── licensing/               # 账号登录和兑换码注册
│   ├── screenshot/              # 视频截图
│   ├── security/                # 安全相关工具
│   ├── summarizer/              # AI 总结与导出
│   └── utils/                   # 通用工具
├── docs/                        # 文档
├── tests/                       # 测试
└── tools/                       # 管理工具
```

## 设置界面说明

近期设置页已经整理为更紧凑的表单布局：

- API、路径、高级选项使用统一表单行
- 下载认证默认使用浏览器 Cookie 自动读取
- 说明文字尽量放在提示区，避免界面太挤
- 下拉框使用稳定字体和 SVG 箭头，避免 Windows 下显示异常

## 常见问题

### 软件打不开

- 确认已执行 `conda activate myAuto`
- 确认 `python -c "import PyQt6"` 能正常运行
- 确认 `python -c "import openai, yt_dlp"` 能正常运行

### 打包失败

- 确认当前环境已安装 `pyinstaller`
- 确认项目根目录有 `ffmpeg.exe`
- 确认 `build_exe.spec` 里的路径仍然匹配当前 conda 环境

### API 连接失败

- 在设置页确认 API Key 是否填写
- 确认 API 地址是否正确，例如 `https://api.deepseek.com`
- 点击设置页里的测试连接按钮确认接口可用

### YouTube 或 B站 提示需要登录

- 打开 `设置 -> 下载认证`
- 保持 `自动读取浏览器 Cookie（推荐）`
- 选择已经登录对应网站的浏览器
- 如果自动读取失败，再切换到 `手动粘贴 Cookie`
- 图文步骤见 `docs/Cookie认证图文指南.md`

### 如何生成兑换码

- 双击 `manage.bat` 打开统一管理前端
- 第一次部署账号服务前，在 `账号服务` 页生成服务端私钥
- 在 `账号服务` 页启动 Docker 服务后，打开 `http://127.0.0.1:18743/admin/register`
- 也可以双击 `deploy/docker/start.bat` 直接走 Docker 部署启动
- 第一个注册账号自动成为管理员，后续账号需要管理员启用
- 后台或管理前端的 `兑换码` 页都可生成 CSV；生成几个，CSV 就有几行
- `.env` 可在管理前端里编辑，常用服务端口、账号接口、Pepper、后台 API Key 都集中在这里
- Docker、frp、宝塔反代和在线校验流程见 `docs/在线账号服务部署文档.md`

## 文档入口

- `docs/文档索引.md`：文档索引
- `docs/Cookie认证图文指南.md`：Cookie 图文配置指南
- `docs/在线账号服务部署文档.md`：在线账号服务部署文档
- `docs/项目状态.md`：当前项目状态
- `docs/更新日志.md`：变更记录
- `docs/架构设计文档.md`：架构说明

## 使用提醒

本仓库包含软件源码和内部工具。`.env`、私钥、兑换码 CSV、打包成品等文件不要随便上传或发给别人，除非你明确知道它们可以公开。

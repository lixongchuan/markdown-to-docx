# Markdown Master

> 优雅、专注的 Markdown 写作与 Word 导出工具。  
> Crafted with ❤️ by LXC.

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10+-green.svg)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/Flask-3.x-blue.svg)](https://flask.palletsprojects.com/)

Markdown Master 面向中文写作与排版场景：左侧编辑 Markdown，右侧实时预览，支持自定义版式后一键导出规范 `.docx`，内置 AI 写作助手。

## 功能特性

### 编辑与预览
- 实时 Markdown 渲染（markdown-it，关闭原始 HTML，避免 XSS）
- MathJax 数学公式渲染
- 编辑器 / 预览区滚动同步
- 草稿自动保存到 localStorage，刷新不丢失
- 导入本地 `.md` / `.markdown` / `.txt` 文件（最大 2MB）
- 实时字数、字符数与预计阅读时间统计
- 支持拖拽调整分栏宽度（兼容鼠标与触摸），双击恢复 50/50
- 亮色 / 暗色主题（跟随链接配色、原生控件与保存状态）

### Word 导出
- 完整支持常见 Markdown 语法：
  - H1–H6 标题（使用 Word 内置标题样式，保留导航大纲）
  - 粗体、斜体、删除线、行内代码、超链接
  - 软换行 / 硬换行
  - 有序列表、无序列表、嵌套列表、任务列表
  - 引用块、分隔线
  - 表格（表头加粗、底色、对齐、跨页重复表头、列宽自适应）
  - 代码块（语言标签 + 等宽字体 + 独立底色）
  - 图片（`data:` 内嵌图片与 http(s) 远程图片；抓取失败回退为文字占位）
- 中文排版参数可配置：
  - 页边距、行距、段前段后、首行缩进 2 字符
  - 正文 / 标题 / 代码字体，正文字号
  - 纵向 / 横向、对齐方式
  - 页码开关（默认页脚居中“第 X 页”）
  - 统一的“列表标记”设置：默认跟随 Markdown（有序 `1.` / 无序 `•`），也可全局统一替换为 7 种有序编号（`1.`、`1)`、`（1）`、`一、`、`（一）`、分级编号、`①`）或 4 种无序标记（`•`、`◦`、`▪`、不显示）
  - 使用 Word 原生编号（`numbering.xml`）并采用空格后缀，WPS/Word 可正确识别列表与内容间距
  - 按标题分组编号：每个新标题开启一组新序号，同一标题下多个有序列表连续编号，嵌套层级按标准重置
- A4 纸张，自动写入文档标题元数据
- 导出配置自动持久化，刷新后保留

### AI 助手
- 基于 Qwen 的流式对话，多模型自动降级
- 服务端注入系统提示词，前端无法覆盖
- 已开始输出后不再切换模型，避免两段回答拼接
- AI 返回支持 Markdown 渲染，代码块内容安全转义
- AI 接口与导出接口均限制请求体大小与上下文长度
- 未配置 API Key 时服务照常启动，聊天接口返回明确提示

### 其他
- 彩蛋：像素模式（连续点击 Logo 3 次）、独角兽模式（Konami 秘技）、弹幕诗句、切标签页标题互动
- 本地演示登录：可选择写作者 / 开发者 / 访客身份，仅保存在浏览器，不涉及真实账号系统

## 技术栈

- 后端：Python 3.10+、Flask 3、python-docx、markdown-it-py、openai
- 前端：原生 ES Modules、Markdown-it（CDN）、MathJax（CDN）
- 配置：python-dotenv

## 快速开始

### 1. 克隆仓库

```bash
git clone https://github.com/lixongchuan/markdown-to-docx.git
cd markdown-to-docx
```

### 2. 安装依赖

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`：

```dotenv
MODELSCOPE_API_KEY=你的 ModelScope Token
MODELSCOPE_BASE_URL=https://api-inference.modelscope.cn/v1
# 可选：自定义模型降级顺序
# MODELSCOPE_MODELS=Qwen/Qwen3.8-Flash-Next,Qwen/Qwen3.8-27B
```

> `.env` 已被 `.gitignore` 忽略，请勿把真实密钥提交到仓库。  
> 不配置 Key 也可以正常使用 Markdown 编辑与 Word 导出功能。

### 4. 启动

```bash
python app.py
```

访问 `http://127.0.0.1:5000`。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MODELSCOPE_API_KEY` | 空 | AI 服务密钥；为空时聊天接口提示未配置 |
| `MODELSCOPE_BASE_URL` | `https://api-inference.modelscope.cn/v1` | OpenAI 兼容接口地址 |
| `MODELSCOPE_MODELS` | 内置模型列表 | 逗号分隔的模型优先级列表 |
| `AI_TIMEOUT_SECONDS` | `90` | 单次模型请求超时 |
| `MAX_REQUEST_MB` | `4` | 请求体大小上限（MB） |
| `MAX_CHAT_MESSAGES` | `40` | 发送给模型的最大消息条数 |
| `MAX_MESSAGE_CHARS` | `20000` | 单条消息最大字符数 |
| `ALLOW_REMOTE_IMAGES` | `1` | 是否允许导出时抓取 http(s) 图片（内网地址会被拦截） |

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 编辑器页面 |
| `GET` | `/healthz` | 健康检查，返回 `{"status":"ok"}` |
| `POST` | `/convert` | 表单字段 `markdown` + 导出配置，返回 `.docx` 文件 |
| `POST` | `/chat_stream` | `{"messages":[...]}`，返回 `text/plain` 流式回复 |

## Markdown 支持说明

| 语法 | 导出效果 |
|---|---|
| `#` ~ `######` | Word 内置 Heading 1–6，H1 居中 |
| `**粗体**` / `*斜体*` / `~~删除线~~` | 对应 Word 字符格式 |
| `` `行内代码` `` | 等宽字体 + 浅灰底色 |
| `[文字](url)` | 可点击超链接（仅 http/https/mailto/tel） |
| `![alt](src)` | 内嵌图片；仅支持 data URI 与 http(s)，失败回退占位文字 |
| 引用 `>` | 缩进 + 左边框 |
| `---` | 水平分隔线 |
| 列表 / 任务列表 | Word 原生多级编号（`w:suff=space`）、☐/☑ 复选框；默认跟随 Markdown，支持全局统一列表标记与标题分组重启 |
| 表格 | 表头加粗底色、对齐、重复表头、列宽分配 |
| 代码块 | 语言标签栏 + 等宽代码区 |
| 原始 HTML | 按纯文本显示（不在预览与文档中执行） |

## 项目结构

```text
markdown-to-docx/
├── app.py                     # Flask 入口与路由
├── config.py                  # 环境变量、字体映射、默认导出参数
├── services/
│   ├── ai_service.py          # AI 流式对话与模型降级
│   └── docx_service.py        # Markdown -> docx 排版引擎
├── static/
│   ├── css/                   # 模块化样式
│   └── js/
│       ├── app.js             # 入口
│       ├── editor.js          # 编辑器、预览、草稿、导出、导入
│       ├── settings.js        # 导出配置持久化
│       ├── chat.js            # AI 聊天窗口
│       └── ui.js              # 主题、弹窗、拖拽、彩蛋
├── templates/index.html
├── tests/                     # 单元测试
├── .env.example
├── requirements.txt
└── LICENSE
```

## 测试

```bash
source venv/bin/activate
python -m unittest discover -s tests -v
```

测试覆盖：
- docx 排版引擎：标题、行内样式、链接、换行、图片、引用、分隔线、嵌套/任务列表（原生编号、标题分组、重启、旧配置迁移）、表格、代码块、配置校验、页码与元数据
- Flask 路由：页面、健康检查、转换成功/失败/超大请求、聊天参数清洗与上下文限制
- AI 服务：未配置 Key、模型降级、已输出后中断不切换模型、全部模型失败兜底

## 部署提示

示例 systemd 单元：

```ini
[Unit]
Description=Markdown Master
After=network.target

[Service]
WorkingDirectory=/path/to/markdown-to-docx
ExecStart=/path/to/markdown-to-docx/venv/bin/python app.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

生产环境建议通过 Nginx/Caddy 反向代理并启用 HTTPS。

## 作者

**LXC**
- Email: lixongchuan@outlook.com
- GitHub: [@lixongchuan](https://github.com/lixongchuan)

## License

[MIT](LICENSE)

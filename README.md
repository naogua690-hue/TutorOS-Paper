# TutorOS Paper

TutorOS Paper 是轻量化的 TutorOS，面向教师的智能出卷与印刷级排版需求。

**本地优先的教师智能出卷与印刷级排版工作台** — 用一句话生成试题、免费整理提示词给任意 AI、或直接粘贴已有试题，一键导出带原生可编辑数学公式与标准作文格的 Word (`.docx`) 与 PDF 试卷。

> 完全本地运行，无云端账号强制绑定，API Key 仅保存在你的本机（Windows 下经系统 DPAPI 加密，macOS/Linux 下仅当前用户可读）。

## 界面与成品试卷预览

| 首页 · 三条入口零门槛开工 | 编辑与印刷级实时预览 · 一键导出 Word / PDF / 打印 |
| :---: | :---: |
| ![首页界面](docs/images/home-desktop.png) | ![预览与导出界面](docs/images/workspace-preview.png) |

| 八年级数学（原生公式 + 紧凑单页学生卷） | 七年级历史（中文卷头 + 材料分析手写线） |
| :---: | :---: |
| ![数学真卷示例](docs/images/paper-math-sample.png) | ![历史真卷示例](docs/images/paper-history-sample.png) |

---

## 核心特性

- **三种灵活入口，零门槛开工**
  1. **直接出题（自填 API Key）**：支持 DeepSeek、通义千问、Kimi、豆包、OpenAI、Gemini 及任意 OpenAI 兼容接口；理科自动开启深度推理。
  2. **免费生成提示词（零 API 成本）**：本机整理结构化出题要求，一键复制给豆包、ChatGPT、DeepSeek 网页版等常用 AI，拿回回答粘贴即可自动排版成卷。
  3. **粘贴已有试题排版**：直接粘贴带题号的试题文本，无需调用 AI，自动识别大题、小题、选项、分值与答案并排成标准试卷。
- **印刷级 Word + PDF 同源导出**
  - **Word (`.docx`)**：数学公式采用原生可编辑 OMML（不是糊图片），选项智能 1×4 / 2×2 排布，自带词库框与答题线。
  - **PDF（Typst 引擎）**：A4 单栏 / B4 双栏、装订密封线、8mm 标准作文格（带字数角标）、跨页防断题、紧凑省纸模式。
  - **三版一键切换**：学生卷（答案与解析硬隔离，绝不泄题）、教师版（含详细解析与采分点）、答案简版。
- **全学科与地区模板支持**
  - 覆盖小学、初中、高中语文、数学、英语、物理、化学、生物、科学、社会/历史等常见题型；支持按地区考纲或真题风格保存「地区模板」。
- **100% 离线编辑与安全备份**
  - 零外部 CDN 依赖，内嵌 KaTeX 离线公式渲染；支持 `.paper.zip` 整卷备份与恢复。

---

## 快速开始（3 步本地启动）

### 环境要求

- **Python 3.11+**（推荐 3.11–3.14）
- **Node.js 20+**（仅首次构建前端或二次开发时需要；仓库已包含构建配置）

### Windows 一键启动

双击仓库根目录的 `start.bat`，或在终端中执行：

```bat
start.bat
```

脚本会自动创建本机虚拟环境 `.venv`、安装 Python 依赖、构建前端（如尚未构建），并在默认浏览器打开 `http://127.0.0.1:18799`。

### macOS / Linux 启动

```bash
chmod +x start.sh
./start.sh
```

### 手动启动（开发者）

```bash
# 1. 安装后端依赖
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 2. 构建前端
cd web
npm install
npm run build
cd ..

# 3. 启动本地服务（仅监听 127.0.0.1:18799）
uvicorn backend.main:app --host 127.0.0.1 --port 18799
```

打开浏览器访问 `http://127.0.0.1:18799` 即可使用。

---

## 配置 AI 接口（可选）

即使不配置任何 API Key，你依然可以完整使用**「生成提示词给其他 AI」**和**「粘贴已有试题排版」**功能。

如需启用**「直接出题」**：
1. 打开页面底部的 **AI 设置**，选择服务商（如 DeepSeek / 通义千问 / Kimi / OpenAI / Gemini 或自定义兼容接口）并填入 API Key。
2. 也可以通过环境变量配置：`TUTOROS_PAPER_API_KEY`（配合 `TUTOROS_PAPER_BASE_URL` / `TUTOROS_PAPER_MODEL`）或 `DEEPSEEK_API_KEY` / `OPENAI_API_KEY`。

---

## 项目结构

```text
TutorOS-Paper/
├── backend/           # FastAPI 本地服务、出题/质检、Word (OMML) 与 PDF 渲染
├── tutoros_typst/     # Typst 印刷级试卷排版引擎与组件模板（作文格/密封线/双栏等）
├── packages/paper-core/ # 前后端共享的零依赖核心（文档模型、解析器、提示词与编号）
├── web/               # React + TypeScript + Vite 前端工作台（离线 KaTeX）
├── contracts/         # PaperDocument 1.0 JSON Schema 与 TypeScript 类型定义
├── education/         # 教学方法与命题设计技能（含第三方许可声明）
├── sync-worker/       # 可选的自部署 Cloudflare 多端同步 Worker（默认关闭）
└── tests/             # 后端、排版与回归测试套件
```

---

## 运行测试

```bash
# 后端测试
pytest tests -q

# 核心包测试
node --test packages/paper-core/tests/*.test.ts

# 前端类型检查与构建
cd web && npm run build
```

---

## 常见问题（首次启动）

- **首次运行需要安装哪些环境？** 只需安装 Python 3.11+（Windows 安装时请勾选 *Add Python to PATH*）和 Node.js 20+。双击 `start.bat`（或运行 `./start.sh`）会自动创建 `.venv` 并安装依赖。
- **PDF 导出提示缺少中文字体怎么办？** Windows 与 macOS 默认系统字体即可直接编译；Linux 服务器/桌面若缺少中文宋体/黑体，安装 `fonts-noto-cjk` 即可。
- **不想花钱买 API 能不能用？** 可以。直接点击首页「生成提示词（免费）」复制给常用 AI 网页版，再粘贴回本工具即可免费完成全套排版与 Word/PDF 导出。

---

## 开源协议与致谢

本项目采用 [MIT License](./LICENSE) 开源。部分内置教学设计技能源自第三方开源项目，详见 [`education/README.md`](./education/README.md) 中的来源与许可说明。

# 澄明 · 自动化安全评估系统

**v0.8.0 开发版 · 审计复核与整改复测**　Vue 3 + TypeScript · FastAPI · SQLite · SSE

用于学习多技术栈工程接入、依赖管理检查、实时任务和报告导出。默认在本机运行，支持多个本地账号。无需模型密钥，ZIP 和多栈示例无需 Docker。仅内置合成字段回归使用 Docker。未实现通用漏洞扫描或攻击推演，请勿对公网开放。

## 升级与快速验证

停止旧服务，备份 .local/runs.db 和关联产物后运行 `.\scripts\start.ps1 -Setup`，启动时自动迁移数据库。已完成安装与构建时可直接运行 `.\scripts\start.ps1`。

- 内置演示需要 Git 和 Docker。用所有人或审计员创建回归基线，完成后导入工作台的审计 JSON 模板。定位后输入 `["display_name"]`，生成并校验 Diff、登记采纳、保存复核快照。创建修订版时绑定该基线，检查 T01 恢复通过、T02 保持通过。
- 普通 ZIP 需保留源码才能定位并校验单行修订。请导入已有的脱敏审计记录。系统不会运行上传代码或自动改写原文件。手工流程无需模型。

[v0.7 审计证据与复核](docs/项目文档/14-审计证据与复核.md) · [v0.8 整改与版本复测](docs/项目文档/15-整改与版本复测.md)

[版本记录与升级说明](docs/版本记录.md) · [v0.4–v0.5 开发与升级](docs/项目文档/12-项目权限与独立执行器.md) · [验收进度](docs/项目文档/09-测试与验收.md)

## 修改工作流

[整图编排](backend/workflows/graph.py) · [独立节点](backend/workflows/nodes) · [统一配置](backend/workflows/workflow.toml) · [修改指南](docs/项目文档/13-LangGraph工作流.md)

默认使用 LangGraph，不需要模型密钥。旧环境先停止服务、备份数据库并运行 `.\scripts\start.ps1 -Setup`。

## 克隆后的第一次启动

准备 Python 3.12、uv、Node.js 22.12+ 和 npm。克隆仓库后进入含 README 的目录。Windows PowerShell 执行

```powershell
.\scripts\start.ps1 -Setup
```

第一次运行交互创建管理员，口令为 10–256 个字符，输入时不回显。升级前请先停止旧服务并备份数据库。当前已有构建物时可直接执行 `.\scripts\start.ps1`。

之后用 `.\scripts\start.ps1` 启动。如已修改前端，追加 `-Build`。若本机不运行 PowerShell 脚本，可直接按以下步骤执行。以下命令也适用于 macOS 和 Linux。

```sh
uv venv --python 3.12
uv pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
uv run --no-project --offline python -m backend.accounts init
uv run --no-project --offline python -m backend.launch
```

打开 [工作台](http://127.0.0.1:8000/) 和 [交互式接口文档](http://127.0.0.1:8000/docs)。按 Ctrl+C 停止。首次安装需能访问依赖仓库。启动器会同时启动 API 和独立 Worker。

1. 点击「运行多栈示例」，或在「新建评估」选择「多栈示例」。预期显示五种技术栈、十条检查、四项待复核。
2. 在工作台勾选「只看待复核」，查看依据文件与建议。预览报告，下载 Markdown、HTML，或在打印窗口保存 PDF。
3. 回到概览，上传自己的 ZIP。系统在内存中解析清单，不执行上传的源码。缺少约束或配套文件只是复核提示，不等同于确认漏洞。
4. 可选体验「回归基线」「修订版」。需要 Docker Linux 容器服务并预先准备 `python:3.12-alpine` 镜像。未安装时可跳过。

## 镜像与运行监控

运行监控使用 psutil 和 packaging，旧环境先执行 `.\scripts\start.ps1 -Setup`。镜像匹配、指标口径与真实故障演练命令见[运行与恢复记录](docs/项目文档/12-项目权限与独立执行器.md)。

## 开发与测试

- 后端入口 [backend/main.py](backend/main.py)，任务接口 [runs.py](backend/api/runs.py)，执行服务 [runner.py](backend/services/runner.py)。
- 前端入口 [main.ts](frontend/src/main.ts)，页面 [views](frontend/src/views)，接口 [api](frontend/src/api)，事件订阅 [useRun.ts](frontend/src/composables/useRun.ts)。
- 开发时保持后端运行，另开终端执行 `npm --prefix frontend run dev`，访问 Vite 打印的网址。/api 代理到 8000 端口。
- 数据库默认位于 .local/runs.db，可通过 CHENGMING_DB 指定文件。SQLite 自动建表。无需导入 SQL 或配置远程服务。

```powershell
uv pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\ruff.exe check backend tests app.py
# 可选，运行前确认 Docker 镜像与 Edge 可用
$env:TEST_DOCKER='1'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tests.browser_check
```

## Git 复用

上一个发布标签为 `v0.3`（提交 `e78af1e`）。如收到离线包，可在包所在目录执行以下命令。不需要配置远端仓库。

```sh
git clone Chengming-v0.3.bundle Chengming
cd Chengming
git describe --tags --always
```

进入项目后按照上方首次启动步骤安装。Git 用于分发平台源码，开发版支持 ZIP、白名单 HTTPS Git 和内置样例。

版本库保留源码、中文注释、测试、脚本、文档、Python 依赖清单和 npm 锁文件。不要提交 .venv、node_modules、dist、数据库、上传包、凭据和缓存。静态资源由克隆者构建。仓库没有附带个人账号或模型密钥。

[当前接口与模块说明](docs/项目文档/11-v0.3前端及接口功能实现.md) · [项目计划](docs/项目文档/00-工程化项目计划书.md) · [原始需求](docs/需求.md)

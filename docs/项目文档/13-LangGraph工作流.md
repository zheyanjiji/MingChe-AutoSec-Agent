# v0.6｜LangGraph 工作流修改指南

[返回项目](../../README.md) · [配置文件](../../backend/workflows/workflow.toml) · [整图](../../backend/workflows/graph.py) · [节点目录](../../backend/workflows/nodes)

## 先确定要改什么

|目标|文件与入口|生效时机|
|---|---|---|
|改显示名、开关、重试、恢复上限|workflow.toml|保存后新建任务，无需重启|
|改执行顺序或分支|graph.py 的 build_graph 和 route|重启 Worker 后|
|改某一步的业务|nodes/ 下对应文件的 run(ctx)|重启 Worker 后|
|扩展共享状态或运行期资源|[state.py](../../backend/workflows/state.py)|重启后|
|改配置字段和校验范围|[config.py](../../backend/workflows/config.py)，同时修改 TOML|重启 API 与 Worker 后|
|改事件、去重与恢复策略|[execution.py](../../backend/workflows/execution.py)|重启后|

工作流自己的可编辑配置集中在一个 TOML。v0.5 既有的容器等待上限仍在环境配置页，受信仓库和候选镜像列表仍由部署环境管理，详见[运行手册](12-项目权限与独立执行器.md)。

## 读图

```mermaid
flowchart LR
  START --> inventory --> profile --> baseline
  baseline -->|内置 v1 或 v2 且开启回归| regression
  baseline -->|其他输入或关闭回归| skip
  regression --> collect
  skip --> collect
  collect --> report --> END
```

每次走 6 个业务节点。排队、容器清理和最终状态提交由 Worker 负责。图实例按任务创建，thread_id 取任务 ID。无需模型服务或密钥。

|节点|输入与输出|
|---|---|
|[inventory](../../backend/workflows/nodes/inventory.py)|校验持久化版本快照，输出文件数和内容摘要|
|[profile](../../backend/workflows/nodes/profile.py)|读取版本声明和候选表，输出本地镜像匹配记录|
|[baseline](../../backend/workflows/nodes/baseline.py)|按快照中已有的规则结果统计待复核项。调整接入时的判定规则请改 [policy.py](../../backend/services/policy.py) 并重新导入|
|[regression](../../backend/workflows/nodes/regression.py)|仅运行固定合成样例，记录断言值|
|[skip](../../backend/workflows/nodes/skip.py)|登记跳过原因，不将未运行计为通过|
|[collect](../../backend/workflows/nodes/collect.py)|归集合成断言与清单项，可选调用 [四类本地说明函数](../../backend/workflows/assistants.py)|
|[report](../../backend/workflows/nodes/report.py)|记录报告数据引用，按冻结版本和节点结果组装摘要。下载格式由 reports.py 负责|

## 配置练习

在 workflow.toml 中修改现有键，开关写在 [labels] 上方。不要重复添加相同键。

- engine 为 "langgraph" 时使用 StateGraph；"sequential" 走 [顺序对照执行器](../../backend/workflows/sequential.py)。两种模式共用节点，适合排查图调度差异。
- enable_regression 设为 false 后新建内置基线任务，应出现跳过原因。match_images 单独控制本地镜像查询。要完全不访问 Docker，请同时关闭两项。
- retries 为 0–3 次额外重试，仅处理非回归节点的临时 I/O 异常。resume_limit 为 0–3 次中断接管上限。设为 0 即关闭对应功能。
- explanations 控制本地确定性说明。未接入外部模型。修改 [labels] 下 profile 的中文名称，即可在新任务日志中看到新名称；不要修改键名。

配置不合法时创建任务会返回 503，旧任务沿用入队时保存的副本。可先在仓库根目录校验配置。

```powershell
.\\.venv\\Scripts\\python.exe -c "from backend.workflows.config import load; print(load())"
```

## 新增节点的顺序

1. 在 nodes/ 中创建独立文件，定义 run(ctx)，返回 JSON 可序列化字典。前序数据用 ctx.results[节点标识] 读取。不要返回源码、凭据或整段终端日志。
2. 在 graph.py 导入并注册节点，用两条新边替换原边。例如插入 collect 和 report 之间时，删除旧的 collect → report 直连。
3. 在 workflow.toml 的 [labels] 添加名称，在 config.py 校验集合中加入同名标识。如保留顺序模式，同步修改 sequential.py。
4. 新节点默认应是可重复执行的本地计算。涉及外部副作用的操作必须另定禁止重复执行和清理策略。先排空旧队列再更改拓扑，配置快照不包含 Python 实现。
5. 如需写入最终报告，在 report.py 的 materialize 中明确映射字段，扩充前端类型和对应测试。

## 恢复与验证

采用 SQLite 业务节点日志恢复，不使用 LangGraph 内置检查点。迁移 006 新增 workflow_steps 和 runs.resumes。每个任务与节点仅有一条记录，输入键绑定版本、规则、节点引用和任务配置。已完成节点按输入键复用结果；恢复从图入口重新调度，命中记录时不再调用业务函数。

仅当租约过期、已回收容器、已有节点全部完成、未要求停止且未超过上限时接管。正在执行的节点状态不确定时标记失败，不重放。停止服务、备份数据库后再升级。首次安装执行 README 的 -Setup 步骤。

测试入口见 [test_app.py](../../tests/test_app.py)。test_graph_resume 在前两个节点完成后中断再接管，test_workflow_options 检查配置冻结、非法配置和双执行器输出，test_workflow_retry 检查暂时性错误重试。本轮开启 TEST_DOCKER 和 TEST_RECOVERY 后 20 项测试通过，Edge 验证了执行器名称、耗时和报告页面。业务规则版本仍为 0.5，程序版本为 0.6.0。

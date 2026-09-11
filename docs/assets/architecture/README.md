# 架构图资产

根目录 README 使用 [AfterSaleFlow-Agent-architecture.svg](AfterSaleFlow-Agent-architecture.svg)。
图示按 `main@730fc1c6` 的源码与当前权威文档核对，绘制日期为 2026-09-11。
它描述逻辑职责与状态权威，不代表生产开关已经启用。

## 图示粒度与阅读顺序

这是一张按系统关系组织的架构图。参与者通过前端接入 Java；Java 与 Temporal 协作完成
持久编排，并向 Python 发起认知请求；Python 经 LiteLLM 调用模型，向 Java 返回建议。
业务能力归入所属服务，认知能力在房间图内部继续分解，存储按状态权威归属分组。

按 design-taste-frontend（文件内标题为 tasteskill）的审视、层级和排版原则设计：
采用浅灰画布、白色服务区域、墨蓝文字和单一钴蓝强调色，品牌标识保留原色，业务图标
统一采用 Phosphor Duotone。设计参数为 `4 / 1 / 6`（变化、动效、密度），以清晰的工程
阅读顺序为优先。原生 SVG 应用该 skill 的重设计、字体、留白与图标规则。

原图采用四条纵向窄栏，接入与依赖侧栏下方留白过大，房间能力过度拉长，Java 和 Python
的文字被挤入同宽列。重设计将服务改为宽幅分层布局：接入单独占一行，业务与编排并列，
房间认知横向展开；信息空间按职责多少分配。仅服务、存储及核心房间使用容器，内部能力
用分支、对齐与留白分组，统一 10 px 容器圆角。MinIO 原始品牌底板保留直角。
标题使用 Bahnschrift / Segoe UI，中文与正文使用系统无衬线字体栈，无远程字体依赖。

在保留该分层布局的基础上，图标按职责精修：接待使用双会话、证据使用文档放大镜、
庭审使用天平、只读审核使用剪贴板；控制 Worker 使用树状结构，Agent Worker 使用认知
回路，OCR 使用扫描框。主要业务图标统一为 36 px，庭审内部子职责为 28 px；品牌图标
根据实际视觉面积调整大小并保留宽高比。Qwen 与 Micrometer 改用官方矢量图形。
新增内容限于角色授权、SSE 回放、冻结卷宗、引用校验、草案差异和可观测信息等模块职责。

| 区域 | 展示深度 | 内容边界 |
| --- | --- | --- |
| 接入关系 | 参与者与界面 | 用户、商家、审核员通过 Vue / Nginx 接入 Java 的公共业务 API |
| 服务边界 | 调用与状态权威 | Java、Temporal、Python、LiteLLM 与模型服务，分别承担领域写入、过程调度、有界认知和模型调用 |
| Java 运行进程 | 三个独立进程 | API 服务、控制 Worker、Agent Worker；属于同一 Java 构件，共享领域能力 |
| Java 领域内核 | 两组领域、六类模块 | 案件协作包含参与方、会话和证据；裁决与执行包含庭审、人工审核、受控执行与审计 |
| Python 执行入口 | 请求与版本管理 | Graph Gateway / GraphRegistry，负责版本注册、请求校验与执行恢复 |
| Python 房间认知 | 房间、角色与能力子模块 | Intake、Evidence、Outcome 保持紧凑的能力树；核心 Hearing 增加一层，展示四组认知职责及各自的工作内容 |
| Python 共用运行基座 | 运行约束与依赖 | LangGraph / Harness / LCEL 提供上下文、角色、工具、预算、Schema 与安全校验 |
| 持久状态 | 存储与权威归属 | Domain、Temporal History 和 Graph 状态放在各自所属边界内，不能理解为同一个库 |
| 证据支撑 | 存储、解析与授权关系 | MinIO、OCR / Parser 紧邻 Evidence，保持在 Python 服务边界之外；Java 管理授权和解析任务，Python 读取授权材料 |
| 运行支撑 | 调用方与用途 | Redis 位于 Java 下方，承担实时唤醒、缓存与短期状态 |
| 全链路可观测性 | 横切系统的观测职责 | 底部横向层覆盖 API、持久编排、Agent / Graph、模型调用和结果回传，区分 OpenTelemetry、Micrometer 与 Langfuse 的职责 |

2000 × 1680 画布按调用与责任关系从上向下阅读：

- 接入行只放参与者与 Vue / Nginx，直接连到 Java，图例利用右侧余下空间。
- 业务与编排行中，Java 展开三个运行进程、两组共用领域和正式存储；Temporal 与其并列，
  两种状态存储底部对齐。Redis 紧邻 Java 下方。
- Python 独占宽幅认知行，入口与版本管理位于上沿，四类房间横向分配空间，运行约束和
  Graph 存储收于下沿。主请求向下、建议向上，主线保持短且无交叉。
- Hearing 位于认知行中部，占约两倍的普通房间宽度，浅蓝背景强调其核心地位。内部左列
  为问答与证据准备，右列为主审与合议；保留冻结卷宗和非最终草案的职责边界。
- MinIO 与 OCR / Parser 位于 Evidence 下方，模型网关与提供方位于认知行右下方。
  各依赖保持在应用服务边界之外，箭头与文案说明真实调用方。
- 全宽可观测层位于最下方，贯穿接入、编排、认知、模型调用与结果回传。

展示深度依据职责确定：服务内展示模块；核心 Hearing 再展开一层职责说明；外围组件
展示用途与调用方。图中不展开协议字段、类与方法、执行步骤或 Graph Node 边。

图形语义：

- 主容器表示服务职责边界；缩进与无箭头树状分支表示领域模块和认知能力的归属，不表示执行顺序。
- 实线箭头表示服务调用或逻辑任务调度；蓝色虚线表示建议返回；灰色点线表示支撑依赖。
- 通信箭头连接服务边界，不表示 SDK 的底层轮询方向，也不把 Worker 放入 Temporal 进程。
- Evidence 的支撑箭头表示授权材料读取，不表示 Python 派发 OCR；Java 的授权、解析派发和结果回传职责在支撑区内标明。
- 全宽可观测层表示横切职责，不使用仅由 Python 指向观测组件的箭头，不把它画成单个房间的专属能力。
- 蓝色存储块表示独立的状态权威。它们是不同逻辑存储，不声明独占物理 PostgreSQL 实例。

四类认知图与当前源码的对应关系：

| 图 | 图中展开内容 | 源码依据 |
| --- | --- | --- |
| Intake | 对话接待与诉求抽取、卷宗整理与缺项追问、质量与受理建议 | [Intake 认知图](../../../apps/agent-runtime/app/graphs/intake/parallel_graph.py) |
| Evidence | 真实性与一致性核验、事实证据矩阵、补证与人工复核建议 | [Evidence 认知图](../../../apps/agent-runtime/app/graphs/evidence/graph.py) |
| Hearing | 接待问答：问题生成、陈述与争点综合；证据综合：补证请求、逐件核验与综合；AI 主审：事实与规则、草案生成及修订；Critic 合议：多维独立评审、风险与修订建议 | [Hearing 认知图](../../../apps/agent-runtime/app/graphs/hearing/graph.py)、[四组生产契约](../../../apps/agent-runtime/app/graphs/hearing/contracts.py) |
| Outcome | Review Copilot 只读解释冻结材料与授权引用、草案差异、审核焦点与不确定性 | [Outcome 生产绑定](../../../apps/agent-runtime/app/graphs/outcome/production_runtime.py)、[项目角色职责](../../../README.md) |

这里的 Outcome 对应源码中的 `outcome/review`，生产命令类型为 `REVIEW`，不具有审批
或执行权限。正式裁决和回执的展示属于 Java 提供的业务投影，不与这一认知图等同。

可观测层表达从业务接入到模型调用与结果回传的架构覆盖范围，不代表所有部署与旧入口
已经具备完整父子 Trace。现有审核解释旧入口没有可信租户与 traceparent，独立记录模型
观测；具体采集状态和限制以 [Langfuse 当前实现](../../deployment/langfuse.md) 为准。

人工终审位于 Java 领域边界中。模型输出与人类审批分属不同职责；Tool Executor
只处理已获批准的动作，默认模拟执行状态没有因文档绘图而改变。

## 编辑与核验

- SVG 是唯一编辑源：文字、组件、箭头、业务图标和品牌图形均为矢量。
- 组件按 `access`、`temporal-service`、`model-services`、`java-application`、
  `python-application`、`service-connections`、`supporting-services` 分组。
- Java 下设 `java-processes`、`case-collaboration`、`adjudication-and-execution`、
  `domain-store`；Python 下设 `graph-gateway`、四类 `room-*`、`cognitive-foundation`、`graph-store`。
- `room-hearing` 下设准备与合议两列，包含 `hearing-intake`、`hearing-evidence`、`hearing-judge`、`hearing-jury` 四个职责分组。
- `supporting-services` 中的 `evidence-support` 邻接 Evidence，`runtime-cache` 位于 Java 下方，`observability` 横跨图底。
- 实际进程名保留在 `java-api-service`、`java-control-worker`、`java-agent-worker` 子分组 ID 中。
- 图标通过内嵌 `<symbol>` 与 `<use>` 复用；无脚本、位图、远程字体或外部图片依赖。
- 品牌图形保持源文件配色和宽高比；内部引用 ID 加前缀，避免 clipPath、渐变重名。
- 更改文字或图标后，检查原始尺寸与 README 展示宽度下的文字、图标留白和箭头落点。
- 旧 PNG 保留作为历史资产，根目录 README 不再引用它。

架构依据：

- [总体架构与状态权威](../../architecture/temporal-first-agent-platform.md)
- [Intake V4 三 Frame](../../architecture/intake-room-context-and-streaming.md)
- [当前 Langfuse 实现](../../deployment/langfuse.md)
- Java：`apps/domain-service/src/main/` 与 `src/production-runtime/`
- Python：`apps/agent-runtime/app/graph_runtime/`、`app/graphs/intake/parallel_graph.py` 与受治理 Harness
- 部署：根目录 `docker-compose.yml` 与 `infra/compose/langfuse.yml`

## 品牌素材来源

以下品牌源文件于 2026-09-10 获取，Qwen 与 Micrometer 于 2026-09-11 补充，并内嵌到架构图。商标与品牌图形属于各自所有者，
仅用于说明本项目的技术依赖，不表示品牌方赞助或背书。

| 标识 | 矢量来源 | 说明 |
| --- | --- | --- |
| Vue | [vuejs/art 官方 SVG](https://raw.githubusercontent.com/vuejs/art/master/logo.svg) | Evan You 设计；[CC BY-NC-SA 4.0 及官方额外使用条件](https://github.com/vuejs/art#readme)，用于说明 Vue 集成 |
| Java | [Devicon Java SVG](https://raw.githubusercontent.com/devicons/devicon/master/icons/java/java-original.svg) | Java 品牌图形的 Devicon 版本，并非 Oracle 官方发布文件；Devicon MIT 许可见下文 |
| Temporal | [官网 SVG](https://temporal.io/favicon.svg) | 官方品牌图形与原始渐变 |
| Python | [官方文档 SVG](https://docs.python.org/3/_static/py.svg) | Python Software Foundation 品牌标识 |
| PostgreSQL | [官方 Wiki SVG](https://wiki.postgresql.org/images/a/a4/PostgreSQL_logo.3colors.svg) | [官方 Logo 说明](https://wiki.postgresql.org/wiki/Logo)，保留三色 elephant |
| LangGraph | [官方品牌页](https://www.langchain.com/brand-assets) · [SVG](https://cdn.prod.website-files.com/65b8cd72835ceeacd4449a53/6a994264a64b3afcdd880f6b_LangGraph_OSS%20Lockup_light%201.svg) | 完整 OSS lockup，不拆分或重新绘制图形与字标 |
| MinIO | [官网](https://www.min.io/) · [官方站点 SVG](https://cdn.prod.website-files.com/681c8426519d8db8f867c1e8/681c8426519d8db8f867c1f7_MinIO.svg) | 白色原始图形置于独立深色底板上，未改色 |
| Redis | [官网](https://redis.io/) | 复用官网导航中 `aria-label="Redis"` 的完整内联 SVG 字标；viewBox 为 `0 0 85 27` |
| Langfuse | [官方品牌页](https://langfuse.com/brand) · [彩色 SVG](https://langfuse.com/brand-assets/icon/color/langfuse-icon.svg) | 官方彩色图形，保持原始颜色和比例 |
| OpenTelemetry | [CNCF 官方 artwork SVG](https://raw.githubusercontent.com/cncf/artwork/main/projects/opentelemetry/icon/color/opentelemetry-icon-color.svg) | CNCF 项目品牌资产 |
| Qwen | [QwenLM 官方仓库 SVG](https://raw.githubusercontent.com/QwenLM/Qwen-MM-Plugins/main/src/capabilities/video-edit/skill/assets/images/qwen-icon.svg) | 官方仓库中的 Qwen 图标，保留原始路径、颜色和比例 |
| Micrometer | [官方网站](https://micrometer.io/) · [官方 SVG](https://micrometer.io/img/logo-no-title.svg) | 保留原始圆形标识、配色、路径和变换，仅去除编辑器元数据并为内部 ID 加前缀 |

用户、授权、Worker、文件解析、接待、庭审、审核和模型网关职责图标使用
[Phosphor Icons 官方 Duotone SVG](https://github.com/phosphor-icons/core/tree/main/assets/duotone)，
于 2026-09-11 获取，统一使用双层样式和原始 20% 背景填充。模型网关使用 network 职责符号；
本次核对的 [LiteLLM 官方网站](https://www.litellm.ai/) 导航标识为 WebP，未将其转描为矢量。
所有业务图标通过内嵌 `ph-*` symbol 复用，无需引入前端运行依赖。SVG 共复用 12 个品牌
symbol 与 13 个业务图标 symbol。

## Phosphor Icons MIT 许可

MIT License

Copyright (c) 2023 Phosphor Icons

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Devicon MIT 许可

The MIT License (MIT)

Copyright (c) 2015 konpa

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
the Software, and to permit persons to whom the Software is furnished to do so,
subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS
FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN
CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

# Langfuse

Langfuse 只保存可观测信息，不是业务事实、流程决策或模型输出的正式权威。

## 当前实现

- Python SDK 固定 `langfuse==4.11.0`。服务端采用官方 `3.176.0` web/worker 镜像，
  digest 固定在 `infra/compose/langfuse.yml`；不再使用不兼容 SDK 4 的服务端 v2。
- 独立 PostgreSQL 16、ClickHouse 25.8、Redis 和 MinIO；所有新卷带 `langfuse_` 前缀。
  它们不连接业务、Graph 或 Temporal 数据库。只有 web 发布 `127.0.0.1:13000`。
- Redis 启用 AOF 和 `noeviction`；worker 与 web 使用一致的项目、加密和存储配置。
- 生产 Harness 的同步、原生异步、同步流和异步流模型调用均产生 generation。
  Graph 装配将追踪器注入接待并行图、证据和庭审；旧 Intake/Evaluation 的追踪接口保留。
- 每次受治理节点调用记录模型、Prompt 版本、耗时、Token、内部尝试/修复次数；
  generation 包含该节点的内部重试，不会为了追踪再调用模型。可信 W3C traceparent 用于关联。
  case/user/workflow/request 仅保存按租户隔离的哈希标识（伪名化，不是匿名化保证）。
- 输入、输出一律只保存 `redacted/sha256/bytes`，不上传原文、图片/base64、内部推理、
  任意 provider metadata 或异常消息。异常只保存类型，exporter 故障不改变业务结果或重试次数。
- 应用关闭时在 Graph 工作排空后 flush/shutdown。禁用模式不初始化 SDK。

## 固定配置和启动

运行 `tools/generate/generate-secrets.sh` 补齐 `.env.example` 的缺失项；它不会轮换已有值。
除原有项目 Key、SALT、NEXTAUTH_SECRET 外，还需要 `LANGFUSE_ENCRYPTION_KEY`（64 位十六进制）、
`LANGFUSE_CLICKHOUSE_PASSWORD`、`LANGFUSE_REDIS_PASSWORD`、`LANGFUSE_MINIO_PASSWORD`、
`LANGFUSE_INIT_USER_PASSWORD`。密钥只能保存在 Git 忽略的 `.env` 或工作区外私有配置。

默认管理员邮箱是 `admin@aflow.local`，密码取自 `LANGFUSE_INIT_USER_PASSWORD`；禁止公开注册。
首次初始化后修改 env 不会自动重置既有用户密码。管理页面：<http://localhost:13000>。

Windows 在仓库根使用同一 Compose 项目名和同一 env 文件：

```powershell
# 只校验，不启动；不会输出渲染后的密钥。
./tools/observability/start-langfuse.ps1 -EnvFile .env -Stage Validate
# 新安装可直接 Start。旧版本升级必须先执行下一节的备份/恢复门。
./tools/observability/start-langfuse.ps1 -EnvFile .env -Stage Start
```

这个入口只操作 Langfuse 的七个服务，不拉取新镜像、不升级其他组件、不启动 ES。
所需 digest 镜像必须事先准备好。根 `docker-compose.yml` 通过 `extends` 复用同一配置；
不可用另一个项目名对同一份数据创建第二套 writer。不要使用 `--remove-orphans` 或 `down -v`。

## v2 升级与回退边界

1. 停止旧 Langfuse writer；记录旧镜像、项目配置和私有凭据；备份旧 Langfuse PostgreSQL。
   备份需 SHA-256 和 `pg_restore --list` 校验，不能仅确认文件存在。
2. `-Stage Storage` 只建立专用存储。在**新建且空的专用 Langfuse PostgreSQL**恢复备份，
   校验项目、API Key、用户和历史行数；未验证前不启动 web/worker。保留原数据库不变。
3. 旧镜像替换需在核对恢复结果后显式使用 `-Stage Start -UpgradeAfterVerifiedBackup`。
   默认入口拒绝未确认的镜像变化。由匹配镜像完成专用库的前向迁移；检查 web/worker 健康和
   `background_migrations` 全部完成，再做真实追踪回读。
4. 保留旧数据库、旧镜像与受保护的配置，并保留新 PostgreSQL/ClickHouse/Redis/MinIO 卷。
   回退只能停止新 writer 后恢复旧环境；不能让 v2 读取已迁移的 v3 库，不得反向修改 schema。
   如需保留升级后追踪，回退前另备份新存储。

2026-09-06 本机：已验证旧库备份并恢复到专用库，原项目/API Key 保留；10 项 background
migration 完成。首个真实 Harness/Qwen3.8 Flash 回读成功（1597 Token），没有业务案件写入。
镜像 digest 对应 `3.176.0` 标签；此官方镜像 health API 自报 `3.175.0`，运维以固定 digest
识别部署，不把 health 中的包版本当作镜像来源证明。

## 验收（不是仅检查 HTTP 200）

```powershell
# 使用已安装 agent-runtime 依赖的 Python；只调用一次模型，不创建业务案件。
python tools/observability/verify-langfuse.py --env-file .env --model-env-file .env
```

脚本经真实 Harness、真实 Qwen3.8 Flash、真实 SDK 导出，再从服务端查询同一 trace/generation，
核对结束时间、模型、非零 Token 及精确脱敏结构。只输出非敏感验收回执。
SDK 4 读取服务端 v3 时须使用 legacy trace API；不能以服务端 v4 专用 observations API 验收 v3。

## 隔离 UAT 的接入边界

固定 `tools/uat/production-runtime/start.py` 读取同一 `.env` 的 `LANGFUSE_ENABLED` 和项目 Key。
新 run 自动生成只允许 OTLP POST 的 `langfuse-gateway.conf`，复用已有 egress proxy 的独立
3001 监听端口；模型 4000 路由不变。Python 仍在内部网络，不直接连接 Langfuse 存储。
本机受控 upstream 固定 `host.docker.internal:13000`，不允许由案件数据指定 URL。

配置变更不能覆盖现有 run 的冻结配置：startup/preflight 必须拒绝漂移。
本轮没有重新构建旧隔离 UAT，它仍运行旧镜像且关闭 Langfuse；真实回读验证针对当前源码的
Harness。业务 UI 的新代码接入需在审核/提交后通过正式备份、重建与签名流程部署，不得热改旧 run。

参考：[官方兼容矩阵](https://langfuse.com/self-hosting/upgrade/versioning)、
[v2 到 v3 升级](https://langfuse.com/self-hosting/upgrade/upgrade-guides/upgrade-v2-to-v3)、
[初始化](https://langfuse.com/self-hosting/administration/headless-initialization)。

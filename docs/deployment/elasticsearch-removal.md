# Elasticsearch 移除边界

当前代码没有 Elasticsearch 检索读取链路。此前仅在 Java 证据上传后写入元数据，
以及 OCR 向 Java 回传解析结果后写入文本索引；这些旁路写入及其配置、初始化脚本已移除。
这不是把检索功能替换为另一个搜索引擎，也不改变领域协议或数据库迁移。

## 当前启动与数据链路

- 根 `docker-compose.yml` 和隔离 `infra/compose/production-runtime-uat.yml` 均不再定义
  Elasticsearch 或其初始化服务，也不再声明依赖、端口、专用网络或数据卷。
- 固定 UAT 的镜像清单、预检和就绪检查同步使用无 Elasticsearch 的精确资源清单。
- 证据原文件仍写入 MinIO；证据元数据、解析任务及回调结果仍由 Java/PostgreSQL 管理。
  OCR 成功/失败均只向 Java 回调，回调错误继续向上抛出，不静默吞掉。
- 当前变更不启动、重建或升级任何服务，不删除索引数据，也不运行数据库迁移。

## 已存在的容器和历史 UAT

移除 Compose 声明不会自动删除旧容器或数据卷，也不会修改旧容器的 restart policy。
2026-09-06 已按用户要求，将本项目 root、production-runtime UAT 和历史 target-e2e
三套遗留 Elasticsearch 容器的重启策略改为 `no`，避免随 Docker 重启自动拉起；
三个初始化容器原本就是 `no`。此次未停止正在运行的容器，未删除镜像或数据卷。
手动启动旧容器或使用旧 Compose 重新创建仍可能启动 ES，不属于当前受支持启动流程。

旧 UAT 的镜像锁、host lock、run context 和签名回执绑定原候选代码的精确资源清单。
含 Elasticsearch 的旧锁不能用当前工具继续复用，也不得改写其签名、哈希或资源列表。
移除前基线为 Git 提交 `00ed5e04b6c365b6a1e6d34851abd6b2c2f2e09a`；
需处理该基线创建的旧环境时，先使用原候选工具导出证据，再经独立授权精确清理或重建。
禁止用 `docker compose down -v`、`--remove-orphans` 或全局 prune 绕过旧环境的归属核验。

历史验收记录中对 Elasticsearch 的实际观察保留，不回写成新拓扑的验收证据。
当前源码的定向回归不能代替重新构建后的端到端验收。

## 定向验证（2026-09-06）

- Java 主源码及测试源码编译通过；`EvidenceApplicationServiceTest`、`AppPropertiesTest`、
  `InfrastructureClientConfigurationTest`、`TemporalPayloadCodecConfigurationTest`、
  `EvidenceWindowCoordinatorTest` 共 23 项通过，覆盖上传与 OCR 异常、配置装配和邻接行为。
- OCR `test_clients.py`、`test_service.py`、`test_api.py` 共 11 项通过；包含精确单次 Java
  成功/失败回调、身份头、无索引请求和 HTTP 错误传播。
- 静态检查 `test_elasticsearch_removal.py`、`test_phase15_deployment_contract.py`、
  `test_production_runtime_start.py`、`test_phase9_production_runtime_provisioning.py`、
  `test_repository_contract.py` 共 64 项通过、9 项环境依赖测试跳过。
- `test_phase9_production_runtime_deployment.py` 中精确 Compose 清单、镜像锁、数据面隔离、
  预检网络、锁路径防重定向和精确 teardown 边界的 7 项检查通过。
- 两套 Compose 的 `config --no-interpolate --quiet`、修改后的 PowerShell 脚本 AST
  解析及 `git diff --check` 均通过。未启动浏览器 E2E 或重新构建运行环境。

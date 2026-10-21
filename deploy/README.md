# 生产适配交付

本目录定义独立 `sales-agentscope` Compose 项目。只负责新项目。已有 443 Nginx、业务 API、Redis、MinIO、RDS 和保留资源继续使用。当前入口是 `https://ai-dev.xcjk.com:8090`，业务上游仍是 `https://ai-dev.xcjk.com`。不要对旧混合 Compose 项目执行整体 down，不执行全局 prune。

## 1. 构建并冻结发布

在受控本地构建机或 Linux CI 执行。构建会下载依赖，不调用模型或业务 API。Node 22.14、Java 21、Harness 2.0.4、Python 3.12、AgentScope 2.0.9；基础镜像默认值已固定为 `@sha256` 引用，记录见 `base-images.lock.json`。更换基础镜像时重新审核摘要并执行验证，同时保存产物实际镜像 digest。Python 顶级依赖已固定；传递依赖在镜像内 `/app/python-dependencies.txt` 留存。重新构建前不要假设传递解析不变；回退使用已保存的镜像。

```sh
python3 scripts/build_release.py --release-id sales-20261016-01 --output /absolute/new-release-dir
cd /absolute/new-release-dir/context
sha256sum -c SHA256SUMS
export SALES_RUNTIME_IMAGE=registry.example.com/sales-runtime:sales-20261016-01
export SALES_WEB_IMAGE=registry.example.com/sales-web:sales-20261016-01
docker buildx build --platform linux/amd64 -f deploy/Dockerfile.runtime -t "$SALES_RUNTIME_IMAGE" --load .
docker buildx build --platform linux/amd64 -f deploy/Dockerfile.web -t "$SALES_WEB_IMAGE" --load .
```

打包器只收集白名单源码、依赖声明、前端锁文件和部署模板，生成 `release.json`、`SHA256SUMS` 和源码压缩包。不读取 `.secrets`、`.agentscope`、`.tools`、`outputs`，也不复制 macOS venv/node_modules。`source_sha256` 是有序源码路径及内容 SHA-256 清单的规范 JSON 摘要。`release.json` 的 `image_digests: null` 表示尚未生成镜像摘要，不能用此字段宣称构建成功。

构建后核对镜像 `Architecture=amd64`，记录 Java/Python 版本、pip freeze、jar 依赖摘要及镜像 ID。推送仓库后将仓库 digest、源码包 SHA-256、发布身份和验收记录保存在该发布目录；部署时将两项 `SALES_*_IMAGE` 改成实际 `repo@sha256:...`。源码身份在镜像内保持不变，镜像摘要使用独立记录，避免自引用。至少保留当前和上一版新项目镜像与源码包。

## 2. 配置文件与权限

建议服务器结构：`/opt/sales-agentscope/releases/<release-id>/`、`data/.agentscope/`、`secrets/`、`backups/`。将 release context 内的 deploy 配置复制到独立项目目录。配置由宿主 shell export 提供，无需创建 `.env`。

```sh
export SALES_STATE_DIR=/opt/sales-agentscope/data/.agentscope
export SALES_BUSINESS_AUTH_FILE=/opt/sales-agentscope/secrets/business-auth.json
export SALES_DEEPSEEK_KEY_FILE=/opt/sales-agentscope/secrets/deepseek-api-key
export SALES_MAINTENANCE_TOKEN_FILE=/opt/sales-agentscope/secrets/maintenance-token
export SALES_TLS_CERT=/absolute/existing/certificate/fullchain.pem
export SALES_TLS_KEY=/absolute/existing/certificate/privkey.pem
```

证书复用已保留目录中的真实文件，核对域名、完整链、有效期及自动更新方式。证书文件是只读 bind mount；原子替换证书后需让新项目 web 重新挂载并检查 Nginx，再重载或重建 web。不要改动现有 443 入口的证书和生命周期。

业务认证 JSON 的非真实格式模板如下。实际部署必须安全复制现有已核验的同一业务身份，不能使用模板值启动验收。

```json
{
  "base_url": "https://ai-dev.xcjk.com",
  "account_name": "REPLACE_FROM_VERIFIED_CONFIG",
  "password": "REPLACE_FROM_VERIFIED_CONFIG",
  "expected_user_id": "REPLACE_FROM_VERIFIED_CONFIG",
  "expected_enterprise_id": "REPLACE_FROM_VERIFIED_CONFIG"
}
```

DeepSeek 文件是一行密钥；维护 token 文件是一行独立高强度随机值。工作台直接打开，业务 Token 由服务端自动获取和续期，维护 token 独立管理。不得把真实配置、密码或密钥写入发布包、镜像层、命令参数或日志。

runtime 固定 UID/GID `10001:10001`。提前建立数据目录并赋予该 UID 读写权限；只给服务所需账号读取 secret 的权限。Compose 本地文件 secrets 通常保留源文件权限，`uid/gid/mode` 不会自动修复宿主权限；三个 runtime secret 必须实际对 UID 10001 可读。web 的 TLS 文件需对 Nginx 所需进程可读。不要将私密文件改为全局可读。

## 3. 排空、迁移与唯一实例

同一份 `.agentscope` 只能交给一个 Java 进程；运行目录锁和 Compose 单副本共同约束同机共享状态。不同目录的状态副本仍可能处理同一客户，不能用副本启动第二个正式处理实例。

具备新维护功能的实例先开启维护，阻止全部新写入及自动任务领取；旧本地进程按下方旧进程步骤冻结。新生产容器的维护接口只在容器内可调用；Nginx 拒绝 `/api/maintenance` 及其后缀。下面命令不在命令行暴露 token：

```sh
docker compose -f deploy/compose.yaml exec -T runtime python - <<'PY'
import json, os, urllib.request
from pathlib import Path
token = Path(os.environ['SALES_MAINTENANCE_TOKEN_FILE']).read_text().strip()
req = urllib.request.Request('http://127.0.0.1:8098/api/maintenance',
    data=json.dumps({'enabled': True}).encode(), method='POST',
    headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
print(urllib.request.urlopen(req).read().decode())
PY
```

已经运行的旧本地进程不会热加载新 Java 代码，可能没有维护接口。先冻结所有浏览器入口和自动任务来源，核对队列及遗留请求，并停止原服务；不能假定新源码的维护功能已在旧进程生效。若已使用新代码重启本地实例，才能使用本地维护接口和已配置 token；不能向本地 `.agentscope` 启动临时第二个实例。使用 GET `/api/maintenance` 回读 `enabled, drained, active_requests, accepted_work, unfinished_jobs, review_jobs, analysis_active, analysis_queued, stopping`。必须等待 `enabled=true`、`drained=true`，并核对所有 `review_jobs` 和未知回执。维护期间除 health/info/maintenance 外所有 API（包括可能写入绑定状态的 GET）返回 503；已建立 SSE 只发送心跳，不阻塞排空。执行中请求可能仍在完成，不以维护 POST 成功或 330 秒 stop grace period（Java 正常退出最多等待 300 秒） 当作排空完成。排空后停止旧实例，再整体复制 `.agentscope`，保留原请求、回执、workspace、诊断和 SOP 状态。使用相对路径文件清单与 SHA-256 逐项核对；数据迁移单独进行，发布包没有状态。

服务器目标目录如已有数据，先保留独立备份，不合并覆盖。旧 Dify 数据库或 SQLite 不能覆盖 AgentScope 状态。复制后检查 UID 10001 权限。维护状态会持久化；首次启动应保持维护，只做只读与隔离验证。业务开放前重新确认旧实例已停止、所有不确定请求已核对，再明确关闭维护。

对独立新项目执行配置检查与启动：

```sh
docker compose -f deploy/compose.yaml config --quiet
docker compose -f deploy/compose.yaml up -d
```

runtime 没有宿主端口映射，Java/Python 同容器；只有 web 发布 `8090:443`。独立 bridge 允许出网。runtime 3 GiB、Java 堆 1 GiB，web 256 MiB；stdout 使用 10 MiB × 3 文件上限。`.agentscope` 业务日志禁止按年龄删除或直接套用 logrotate。

## 4. 验收边界

静态配置、镜像构建、本地隔离烟测、线上完整验收分别记录。健康返回和容器 running 都不能替代业务验收。上线前按本次变更及已授权范围完成必要检查：

- 工作台可以直接打开，静态资源内容与发布源码一致；TLS、精确 Origin、维护接口外网拒绝；8098 不向宿主发布；release_id/source_sha256 与交付一致。
- runtime 可以访问 DeepSeek 与原业务 HTTPS；原 443 API、MinIO 及其数据继续正常。另行授权业务读写验证后，使用隔离客户，保存原 request_id、message_id、seq 和分析回读证据。
- SSE 无代理缓冲，空闲时每 30 秒心跳可见，业务事件立即推送；刷新、断网、跨标签接管和正式历史替换保持同一回复气泡。
- 重启恢复原状态，中断任务转待核对，无模型自动重放和重复业务发送；隔离恢复演练不允许恢复副本连接正式业务后自动处理。
- 部署准备不默认执行真实客户发送、业务写入或压力测试。需要验证时先确定单独授权范围；只读与 SSE 结果不能证明真实消息处理容量，当前资源限制只是初始预算。

## 5. 备份与回退

每日备份采用维护排空、停止写入后整体复制 `.agentscope`，或采用经过独立验证的一致性方案。保留文件清单和 SHA-256；备份、发布和密钥分别受限保存。复制运行中的状态目录不能当作已验证的一致备份。

新项目尚未产生上游写入时，可依据切换记录恢复原入口和处理方式。已经产生上游写入时，优先回退到兼容当前状态的上一版新项目镜像，继续使用最新 `.agentscope` 与回执；不通过恢复旧状态撤销已发送消息和客户创建。状态不兼容则保持维护并修复。未知结果必须按原请求核对，不能新建 ID 重试掩盖失败。

本目录不执行服务器删除、旧栈停机、证书修改或资源清理。旧资源清理仍需最新身份核对和完整切换验收。历史审计快照不是当前运行证据。

隔离镜像检查命令：`python3 scripts/check_production_container.py --runtime-image <runtime-image> --web-image <web-image> --output <new-report.json>`。脚本使用合成凭据、空状态、随机本机端口及禁止出网的 runtime 专属网络，把正式 Nginx 配置复制到临时目录后只读挂载，核对直接访问、医生图片内容、精确 Origin、维护接口隔离、SSE 与维护恢复，结束后清理其自身容器。该检查不能替代上一节的线上业务验收。

参考：[Docker Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/)；[Nginx proxy buffering](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_buffering)。

工作台 Nginx 配置以只读 bind 挂载 `deploy/nginx.conf`。业务凭据与 Token 仅由服务端使用。

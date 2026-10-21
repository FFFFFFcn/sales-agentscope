# Harness 增量状态存储

自 `sales-20261019-latency01` 起，服务同步保存变更分片，并原子替换提交清单。消息发送前的原始请求保存与发送后的正式回执保存仍是同步屏障。

- `web-store.json` 保留迁移前完整快照，迁移后不随每轮更新。
- `web-store.json.state/manifest.json` 指向当前完整逻辑状态。
- `web-store.json.state/blobs/` 保留不可变客户元数据与任务分片。分片按内容 SHA-256 命名，读取时校验。
- `business-receipts.json`、事件日志、SOP 和工作空间沿用原路径。完整备份必须保留整个 `.agentscope`，不能只复制旧 JSON。

读取当前状态须使用 `HarnessStateStore.read`；直接读取旧 `web-store.json` 只能看到迁移前快照。状态清单或已引用分片损坏时停止加载，不能自动回退旧快照。孤立临时文件不构成提交。

## 维护工具

以下命令只读取状态，不启动业务服务、推理或消息发送。生产目录应先进入维护并排空；比较较大状态可在独立容器中用 `-Xmx2g`。

```sh
java -cp '/app/app.jar:/app/lib/*' local.sales.HarnessStateStore compare /before/web-store.json /after/web-store.json
java -cp '/app/app.jar:/app/lib/*' local.sales.HarnessStateStore summary /app/.agentscope/web-store.json
java -cp '/app/app.jar:/app/lib/*' local.sales.HarnessStateStore export /app/.agentscope/web-store.json /backup/latest-complete-state.json
```

`export` 要求全新目标路径。回退旧程序前，先关闭接入、排空和停止当前进程，保留完整备份，再导出最新逻辑状态；确认导出语义相等后才可调整旧程序的读取入口。不能在已有新消息后恢复迁移前快照，也不能删除新分片来强制旧程序启动。

`/api/health` 的 `state_store` 提供最近一次保存耗时、写入字节数及变更分片数。首次迁移会保存全量分片；后续正常保存只写发生变化的分片。分片清理和历史归档不属于本次修复。

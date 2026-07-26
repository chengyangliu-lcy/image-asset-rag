# HTTP API

默认开发地址为 `http://localhost:8020`。可通过 `API_HOST`、`API_PORT` 和
`PUBLIC_BASE_URL` 配置部署地址。

## 接口总览

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/health` | 服务和 Milvus 健康状态 |
| `GET` | `/stats` | 当前 Collection 统计 |
| `POST` | `/search` | Dense 或 Hybrid 检索 |
| `POST` | `/ingest/path` | 从服务端目录触发入库 |
| `GET` | `/assets/{asset_type}/{source_id}/{filename}` | 静态图片 |
| `GET` | `/downloads/{asset_type}/{source_id}/{filename}` | SCH 下载 |

FastAPI 自动生成的 OpenAPI 页面位于 `/docs`。

## `GET /health`

```bash
curl -s http://localhost:8020/health
```

成功示例：

```json
{
  "status": "ok",
  "milvus": {
    "collection_name": "configured_collection",
    "num_entities": 120,
    "embedding_dim": 2560
  }
}
```

无法访问 Milvus 时返回 `status: degraded` 和错误信息。

## `GET /stats`

```bash
curl -s http://localhost:8020/stats
```

返回当前 Collection 的存储统计，具体字段由 Milvus store 实现决定。

## `POST /search`

请求：

```json
{
  "query": "要找一个隔离采样模块",
  "top_k": 5,
  "asset_type": "schematic",
  "latest_only": true,
  "score_threshold": 0.5,
  "retrieval_mode": "hybrid",
  "debug": false
}
```

字段说明：

| 字段 | 必填 | 默认值 | 说明 |
|---|---|---|---|
| `query` | 是 | - | 非空自然语言查询 |
| `top_k` | 否 | 5 | 返回数量，范围 1–100 |
| `asset_type` | 否 | `null` | 按资产类型过滤 |
| `latest_only` | 否 | `true` | 只检索最新版本 |
| `score_threshold` | 否 | `null` | Dense query confidence 的查询级阈值 |
| `retrieval_mode` | 否 | 环境配置 | `dense` 或 `hybrid` |
| `debug` | 否 | `false` | 返回候选与融合诊断 |

响应：

```json
{
  "results": [
    {
      "score": 0.031,
      "asset_id": "schematic:example-module:p001:1a2b3c4d",
      "asset_type": "schematic",
      "source_id": "example-module",
      "page_no": 1,
      "title": "示例模块",
      "summary": "模块的简要功能描述",
      "category": "示例分类",
      "image_url": "http://localhost:8020/assets/schematic/example-module/p001.png",
      "sch_url": "http://localhost:8020/downloads/schematic/example-module/example.SCH",
      "retrieval_context": "供下游模型直接使用的精简上下文"
    }
  ],
  "query_confidence": 0.73
}
```

Hybrid 响应中的 `score` 是融合排序分数，不是 cosine 相似度。可用于拒识的值是顶层
`query_confidence`。若 confidence 低于请求中的 `score_threshold`，`results` 整体为空。

`debug: true` 时会额外返回：

```json
{
  "diagnostics": {
    "mode": "hybrid",
    "candidate_k": 30,
    "query_confidence": 0.73
  }
}
```

诊断对象还可能包含各检索通道候选、融合权重和拒识信息；调用方应把它用于调试，不应依赖
其内部字段作为稳定业务协议。

完整调用示例：

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "要找一个隔离采样模块",
    "top_k": 5,
    "retrieval_mode": "hybrid",
    "debug": true
  }'
```

## `POST /ingest/path`

请求中的路径是 API 所在服务器的本地路径：

```json
{
  "input_dir": "data/incoming",
  "dry_run": false
}
```

该接口同步执行入库。大批量数据更适合通过
`bash scripts/ingest_dir.sh data/incoming` 运行，以便管理日志和资源。生产环境应限制此
接口的访问权限，不能把任意服务器路径暴露给不受信调用方。

## 静态图片与 SCH

`GET /assets/...` 读取 `IMAGE_RAG_ASSET_ROOT` 下的图片。搜索结果会按当前请求 Host 重写
`image_url`，便于同一服务通过不同域名或 IP 访问。

`GET /downloads/...` 只允许下载资产目录内的 `.SCH` 文件，并使用附件响应。中文文件名需
URL 编码，正常情况下直接使用搜索响应中的 `sch_url`。

## 错误处理

- 请求字段不合法：FastAPI 返回 `422`。
- `retrieval_mode` 非 `dense`/`hybrid`：返回 `400`。
- Query embedding 失败：返回 `400`。
- 入库路径或 SCH 不存在：返回 `404`。
- `/health` 的 Milvus 异常以 `degraded` 响应呈现，调用方应检查 JSON 状态而非只看 HTTP
  状态码。

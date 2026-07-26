# 系统架构

本文说明 Image Asset RAG 的组件边界、数据流和扩展原则。部署步骤见
[DEPLOYMENT.md](DEPLOYMENT.md)，数据入库见 [INGESTION.md](INGESTION.md)，检索算法见
[RETRIEVAL.md](RETRIEVAL.md)。

## 设计目标

- 用自然语言检索原理图或通用图片资产。
- 原始文件、静态资产、归档元数据和增量状态彼此隔离。
- Dense 向量和 BM25 检索画像独立演进，避免为优化关键词召回而破坏语义向量。
- 新增资产类型时只扩展解析器，不改变公共 API 和 Milvus 基础结构。
- 所有路径、集合名、模型和服务地址由环境变量配置。

## 总体数据流

```text
                           ┌──────────────────────────────┐
incoming ──> parser ─────> │ rich embedding_text         │
                │          │ document embedding          │ ──> Milvus / Dense
                │          └──────────────────────────────┘
                │
                └────────> retrieval profile ───────────────> in-memory BM25

user query ──> query embedding ──> Dense candidates ─┐
          └──────────────────────> BM25 candidates ──┼─> adaptive RRF
                                                     └─> query rejection ─> results
```

入库和在线检索共用同一个文档向量集合。BM25 画像是原始原理图元数据的可重建派生物，
只服务词法候选、约束解析和可选重排，不写回 Milvus，也不替换 Dense 的
`embedding_text`。

## 数据分区

```text
data/
├── incoming/    # 业务方持续追加的原始输入
├── assets/      # API、Nginx 或对象存储实际托管的图片/SCH
├── metadata/    # 入库后的描述文件归档
├── manifests/   # 成功、跳过和失败记录
├── retrieval/   # 可重建的 BM25 检索画像
└── evaluation/  # 评测数据与报告
```

生产环境可以把这些目录放到独立数据盘。代码不依赖固定绝对路径。

## 组件职责

| 组件 | 职责 | 不负责 |
|---|---|---|
| `app/parsers/` | 把不同输入格式转换为统一 `ParsedAsset` | 向量写入、在线排序 |
| `app/embedder.py` | 文档与查询 embedding | 资产解析、结果融合 |
| `app/ingest.py` | 哈希、归档、去重、增量写入 | BM25 在线索引 |
| `app/milvus_store.py` | Collection schema、Dense 写入和查询 | 静态文件存储 |
| `app/retrieval.py` | BM25、Dense 候选融合、诊断 | 原始文件入库 |
| `app/api.py` | HTTP 校验、检索编排、URL 重写 | 持久化业务状态 |
| `scripts/build_retrieval_profiles.py` | 从原始原理图重建画像 | 修改 Dense 向量 |

## 统一资产模型

解析器至少产出以下语义与定位信息：

- `asset_type`、`source_id`、`page_no`
- `title`、`summary`、`category`
- `keywords`、`tags`
- `embedding_text`
- `image_file`、`metadata_file`

原理图还可以产出 `sch_url`、拓扑状态、元件/网络统计和
`retrieval_context`。坐标、完整网表和长脚本保存在归档文件中，不默认塞入下游模型上下文。

## Milvus 数据模型

Collection 名和向量维度来自 `.env`。主键格式为：

```text
asset_id = {asset_type}:{source_id}:p{page_no}:{content_hash8}
```

主要字段分为四组：

- 身份：`asset_id`、`asset_type`、`source_id`、`page_no`、`is_latest`
- 语义：`title`、`summary`、`category`、`keywords`、`tags`、`embedding_text`
- 资源：`image_path`、`image_url`、`sch_url`、`source_filename`
- 追踪：`content_hash`、`image_hash`、`metadata_hash`、`source_path`

向量字段为 `embedding`。默认查询只返回 `is_latest == true` 的记录。图片和 SCH
二进制不存入 Milvus。

## Dense 与检索画像

Dense 文档文本保留完整的功能、器件和电气上下文，以维持模糊语义查询的召回能力。
查询侧可单独添加 retrieval prompt，文档侧不添加该 prompt。

检索画像对原始字段做统一抽取、统计去重和规范化，避免手工维护某个资产 ID 或某个功能词
的特殊规则。画像目前只覆盖 `schematic`；其他资产类型仍可通过 Dense 检索。

## 解析器扩展

新增图片类型时：

1. 在 `app/parsers/` 实现 `AssetParser`。
2. 输出统一的 `ParsedAsset`，保证 `source_id + page_no` 在该类型内稳定。
3. 在 `app/parsers/__init__.py` 注册解析器。
4. 增加最小输入、异常输入和增量更新测试。

Milvus schema 和 HTTP 搜索接口通常不需要修改。若新类型也需要 BM25，应新增通用画像适配，
而不是把资产 ID 或专用关键词写进公共排序代码。

## 必须保持的系统不变量

- 同一 Collection 的入库与查询必须使用相同模型和 `EMBEDDING_DIM`。
- 增量入库不得用精简画像替换既有丰富文档向量。
- 相同内容重复入库应跳过；内容变化应产生新主键并替换 latest 记录。
- `score_threshold` 是查询级拒识阈值，不是逐结果裁剪阈值。
- 画像重建后必须重启 API，已有 Dense 向量无需重建。
- Hash embedding 只用于链路 smoke test，不用于语义质量验收。

## 可替换边界

- 静态文件：FastAPI `StaticFiles` 可替换为 Nginx 或对象存储。
- Embedding：本地 Sentence Transformers 可替换为 OpenAI-compatible 服务。
- Dense 存储：当前为 Milvus，公共 API 不暴露其内部实现。
- 图片理解：可在解析器前增加 OCR、视觉 caption 或多页文档拆分。

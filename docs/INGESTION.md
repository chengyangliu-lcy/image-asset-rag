# 数据格式与增量入库

本文说明输入目录、支持格式、哈希去重和 Dense/BM25 的更新顺序。

## 目录职责

```text
data/
├── incoming/     # 唯一需要业务方持续投放的原始输入
├── assets/       # 程序归档并对外托管的图片和 SCH
├── metadata/     # 程序归档的描述文件
├── manifests/    # 成功、跳过和失败状态
└── retrieval/    # 可重建的原理图检索画像
```

不要把 `assets` 当作原始数据入口。各目录可通过 `.env` 改为生产数据盘路径。

## 支持的输入格式

### 原理图 `schematic`

一个资产一个目录：

```text
data/incoming/schematic/example-module/
├── asset.json
├── image.png
└── example-module.SCH
```

当前解析器支持 `module_rag_card.v1`，也识别包含 `module_id` 的兼容 JSON。图片可以使用
JSON 指定的文件名，也可以命名为 `image.png` 或 `p001.png` 等常见名称。

Dense 文档文本会保留工程功能、应用场景、约束、器件和网络等丰富上下文。SCH 文件也参与
内容哈希，因此电路源文件变化会触发新版本。

### 通用图片 `generic_image`

最小输入：

```text
data/incoming/generic_image/example-image/
├── image.jpg
└── description.md
```

也可以提供 `asset.json`：

```json
{
  "asset_type": "generic_image",
  "source_id": "example-image",
  "title": "图片标题",
  "summary": "用于语义检索的主要描述",
  "category": "可选分类",
  "keywords": ["关键词"],
  "tags": ["标签"],
  "page_no": 1,
  "image_file": "image.jpg"
}
```

## 首次入库

先做解析和哈希演练：

```bash
python -m app.ingest --input-dir data/incoming --dry-run
```

正式执行：

```bash
bash scripts/ingest_dir.sh data/incoming
```

不传目录时，脚本依次使用 `IMAGE_RAG_INCOMING_ROOT` 和项目内 `data/incoming`。

`--drop-collection` 会删除并重建 Collection，只适用于明确的全量重建或测试。常规首次创建
不需要它，后续增量更不能使用它。

## 增量判断

每条资产计算：

```text
image_hash    = sha256(image file)
metadata_hash = sha256(metadata file or normalized metadata)
sch_hash      = sha256(SCH source file, schematic only)
content_hash  = hash(embedding_text + image_hash + metadata_hash + sch_hash)
```

处理规则：

- manifest 已有相同 `asset_type + source_id + page_no + content_hash`：记录
  `skipped_same_content`，不重复 embedding。
- manifest 缺失但 Milvus 已有同一 `asset_id`：记录
  `reconciled_existing_milvus`，不重复写入。
- 同一 `asset_type + source_id + page_no` 的内容变化：写入新主键，并移除旧 latest 记录。
- 单条失败：写入失败记录，批任务继续处理其他目录。

Manifest 保存处理历史；Milvus 默认只保留当前可检索的 latest 版本。

## Dense + BM25 的正确增量流程

### 1. 增量写入 Dense

把新资产或修改后的目录放入 `incoming`，然后运行：

```bash
bash scripts/ingest_dir.sh data/incoming
```

这一步继续使用原来的丰富 `embedding_text`，只处理新增或内容变化的资产。既有向量不需要
重建，也不应精简。

### 2. 重建检索画像

画像由全部原理图 JSON 统一重建：

```bash
python scripts/build_retrieval_profiles.py \
  --incoming-root data/incoming/schematic

python scripts/build_retrieval_profiles.py \
  --incoming-root data/incoming/schematic \
  --check
```

画像只用于 BM25、约束解析和可选重排，不向 Milvus 写向量。生成逻辑基于通用字段优先级、
统计去重和数值/型号规范化，不应加入某个资产 ID 的特殊规则。

### 3. 重启 API

```bash
bash scripts/start_api.sh
```

启动脚本会停止旧实例并在后台启动新 API。API 在进程启动时加载画像和 BM25 索引，所以
重建后必须重启。当前画像构建器只覆盖 `schematic`；其他资产类型仍能通过 Dense 检索。

## 完成后检查

```bash
curl -s http://localhost:8020/stats

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "新增资产的自然语言需求",
    "top_k": 10,
    "retrieval_mode": "hybrid",
    "debug": true
  }'
```

检查新增资产是否出现在 Dense、BM25 或 union candidate 中。完整请求字段见
[API.md](API.md)，质量回归见 [RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md)。

## 运维建议

- 原始 `incoming` 和 `manifests` 应纳入备份；`retrieval` 可由原始数据重建。
- 同一 Collection 固定使用同一 embedding 模型和维度。
- 大批量导入前先运行 `--dry-run`，并在独立环境做小批验证。
- 不要因 BM25 效果变化而重写 Dense 文档文本；二者是独立索引。
- API 的 `/ingest/path` 会读取服务端路径，生产环境应只允许受信调用方访问。

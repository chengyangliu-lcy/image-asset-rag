# Image Asset RAG Design

## 目标

系统面向不定期、大批量追加的图片资产。图片可以是原理图，也可以是普通图片、检测图、设备图、表格截图等。Milvus 只承担语义召回，不保存图片二进制；图片由静态文件服务、Nginx 或对象存储托管。

## 数据分区

```text
incoming  -> 原始输入区，业务方持续追加，不强制移动
assets    -> 图片托管区，服务直接暴露此目录
metadata  -> 描述文件归档区
manifests -> 入库状态、跳过记录、失败记录
```

路径全部由环境变量控制：

```env
IMAGE_RAG_INCOMING_ROOT=/data/image_rag/incoming
IMAGE_RAG_ASSET_ROOT=/data/image_rag/assets
IMAGE_RAG_METADATA_ROOT=/data/image_rag/metadata
IMAGE_RAG_MANIFEST_ROOT=/data/image_rag/manifests
PUBLIC_BASE_URL=http://your-server:8020
ASSET_URL_PREFIX=/assets
DOWNLOAD_URL_PREFIX=/downloads
```

## 标准 URL

入库时图片会复制到：

```text
{ASSET_ROOT}/{asset_type}/{source_id}/p{page_no}.{ext}
```

返回 URL：

```text
{PUBLIC_BASE_URL}{ASSET_URL_PREFIX}/{asset_type}/{source_id}/p{page_no}.{ext}
```

原理图下载 URL：

`{PUBLIC_BASE_URL}{DOWNLOAD_URL_PREFIX}/{asset_type}/{source_id}/{source_filename}`

Milvus/API 检索结果返回 `image_url`、`sch_url` 和 `retrieval_context`，不返回 Markdown。

## 解析器扩展

解析器输入是一个包含图片和可选描述文件的目录，输出统一 `ParsedAsset`：

- `asset_type`
- `source_id`
- `page_no`
- `title`
- `summary`
- `category`
- `keywords`
- `tags`
- `embedding_text`
- `image_file`
- `metadata_file`

新增图片类型时，在 `app/parsers/` 下实现 `AssetParser`，再加入 `app/parsers/__init__.py` 的 `PARSERS`。Milvus schema 和 API 不需要变化。

## 当前支持格式

### `schematic`

识别 `schema_version == "module_rag_card.v1"` 或包含 `module_id` 的 JSON。语义文本优先来自：

- `engineering_description.function_summary`
- `engineering_description.function_detail`
- `engineering_description.application_scenarios`
- `engineering_description.design_constraints`
- `engineering_description.layout_notes`
- `engineering_description.retrieval_keywords`
- `raw_facts.source_text`
- `raw_facts.components_list`
- `raw_facts.netlist`

### `generic_image`

识别任意含图片的目录。可配同名 `asset.json`、`description.md` 或 `description.txt`。

## Milvus Schema

Collection 默认 `image_asset_rag_v2`。

主键：

```text
asset_id = {asset_type}:{source_id}:p{page_no}:{content_hash8}
```

主要字段：

- `asset_type`
- `source_id`
- `page_no`
- `title`
- `summary`
- `category`
- `keywords`
- `tags`
- `embedding_text`
- `image_path`
- `image_url`
- `sch_url`
- `source_filename`
- `topology_status`
- `component_count`
- `net_count`
- `connection_count`
- `retrieval_context`
- `metadata_path`
- `source_path`
- `content_hash`
- `image_hash`
- `metadata_hash`
- `is_latest`
- `embedding`

默认检索过滤 `is_latest == true`。

## 增量入库

每条资产计算：

```text
image_hash = sha256(image file)
metadata_hash = sha256(metadata file or metadata json)
sch_hash = sha256(SCH source file, schematic only)
content_hash = sha256(embedding_text + image_hash + metadata_hash + sch_hash)
```

判断规则：

- manifest 中已有相同 `asset_type + source_id + page_no + content_hash`：跳过。
- 同一 `asset_type + source_id + page_no` 出现新 hash：插入新版本，并删除 Milvus 中旧的 latest 记录，默认检索只返回新版本。
- 单条失败写入 `failed_ingest.jsonl`，批量继续。

说明：当前实现为了检索简洁，会删除旧 latest 记录；完整入库历史保留在 manifest。若后续需要 Milvus 中保留所有历史版本，可增加稳定版本字段和 update/upsert 逻辑。

## 运行脚本

- `scripts/create_conda_env.sh`：根据 `environment.yml` 创建或更新 Conda 环境。
- `scripts/run_demo.sh`：复制样例、入库、打印测试命令。
- `scripts/ingest_dir.sh <dir>`：批量增量入库。
- `scripts/start_api.sh`：启动 FastAPI。

## 生产替换点

- 图片服务：FastAPI `StaticFiles` 可替换为 Nginx 或 MinIO。
- embedding：默认 `sentence_transformers`，可替换为远程 embedding 服务。
- parser：可加入 OCR、视觉 caption、多页 PDF 图片拆分等。

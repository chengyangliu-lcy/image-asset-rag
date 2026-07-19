# Image Asset RAG

通用图片资产检索服务。入库时只对图片描述/元信息做文本 embedding，Milvus 保存向量和必要元数据；检索时返回 `image_url`、`sch_url` 和供下游模型使用的 `retrieval_context`，不返回 Markdown。调用方需要 Markdown 时自行拼接：

```markdown
![title](image_url)
```

## 目录约定

默认目录在项目内，也可以通过 `.env` 指向生产大盘：

```text
data/
├── incoming/     # 待入库原始数据，可持续追加
├── assets/       # FastAPI/Nginx/MinIO 实际托管图片和 SCH 源文件
├── metadata/     # 归档后的描述文件
└── manifests/    # 增量状态和失败记录
```

正常使用时只需要维护 `incoming`：

- `incoming`：你或业务方手工放待入库原始文件。
- `assets`：入库程序自动复制图片和 SCH 到这里，API 的 `/assets/*` 和 `/downloads/*` 直接暴露对应文件。
- `metadata`：入库程序自动归档描述文件到这里。
- `manifests`：入库程序自动写入状态记录，包括已入库、已跳过和失败记录。

不要把 `assets` 当作原始数据入口；它是服务托管目录。后续换成 Nginx 或 MinIO 时，也只需要替换这一层的托管方式。

推荐生产配置：

```env
IMAGE_RAG_INCOMING_ROOT=/data/image_rag/incoming
IMAGE_RAG_ASSET_ROOT=/data/image_rag/assets
IMAGE_RAG_METADATA_ROOT=/data/image_rag/metadata
IMAGE_RAG_MANIFEST_ROOT=/data/image_rag/manifests
PUBLIC_BASE_URL=http://10.24.116.22:8020
ASSET_URL_PREFIX=/assets
```

配置方式：

```bash
cd /path/to/image-asset-rag
cp .env.example .env
# 然后编辑 .env，把路径和 PUBLIC_BASE_URL 改成你的服务器配置
```

Python 服务和 `scripts/*.sh` 都会自动读取项目根目录下的 `.env`。如果命令行里已经显式 export 了同名环境变量，则命令行变量优先。

最终 URL：

```text
{PUBLIC_BASE_URL}{ASSET_URL_PREFIX}/{asset_type}/{source_id}/p{page_no}.{ext}
```

`/search` 返回时会按当前 API 请求的 `Host` 重写 `image_url`，因此用服务器 IP 调用接口时，召回结果也会返回同一个服务器 IP，不会返回历史入库时保存的 `localhost`。

示例：

```text
http://localhost:8020/assets/schematic/CHM-10-30-001/p001.png
```

## 输入数据格式

### 原理图

支持当前 `module_rag_card.v1`：

```text
data/incoming/schematic/CHM-10-30-001/
├── asset.json
├── image.png
└── 编码：CHM-10-30-001.SCH
```

图片也可以命名为 `p001.png`，解析器会自动查找常见图片名。

### 通用图片

最小输入：

```text
data/incoming/generic_image/demo-image-001/
├── image.jpg
└── description.md
```

结构化输入：

```json
{
  "asset_type": "generic_image",
  "source_id": "demo-image-001",
  "title": "图片标题",
  "summary": "用于 embedding 的主要描述",
  "category": "可选分类",
  "keywords": ["关键词1", "关键词2"],
  "tags": ["标签1"],
  "page_no": 1,
  "image_file": "image.jpg"
}
```

## 快速验证

### 安装 Conda 环境

GPU 环境默认使用 CUDA 12.1 版 PyTorch：

```bash
cd /path/to/image-asset-rag
bash scripts/create_conda_env.sh
conda activate image-asset-rag
```

如果只是跑链路 smoke test 或机器没有可用 CUDA，可以使用 CPU 环境：

```bash
bash scripts/create_conda_env.sh environment.cpu.yml
conda activate image-asset-rag-cpu
```

真实语义召回需要确认 `BGE_MODEL_PATH` 指向可用 embedding 模型；快速 demo 默认使用 `hash` embedding，只验证数据流。

启动脚本会先执行依赖预检：

```bash
python scripts/check_env.py
```

如果当前 conda 环境缺包，脚本会输出可直接执行的修复命令。项目脚本默认设置 `PYTHONNOUSERSITE=1`，不会读取 `~/.local` 下的用户级 Python 包；依赖必须安装到当前 conda 环境内。

`run_demo.sh` 会把本次上传的原理图 JSON/PNG 复制到 `data/incoming/schematic/CHM-10-30-001/`，并使用 hash embedding 做 smoke test。真实入库时建议切回 `sentence_transformers`。

```bash
cd /path/to/image-asset-rag
bash scripts/run_demo.sh
```

启动 API：

```bash
bash scripts/start_api.sh
```

启动脚本不绑定 Conda 的安装绝对路径。可通过环境变量指定环境名：

```bash
IMAGE_RAG_CONDA_ENV=image-asset-rag-cpu bash scripts/start_api.sh
```

如果不设置 `IMAGE_RAG_CONDA_ENV`，脚本使用当前 Python 环境。

如果默认端口 `8020` 已被占用，可以临时指定端口：

```bash
API_PORT=8021 bash scripts/start_api.sh
```

后台启动 API：

```bash
mkdir -p logs
nohup bash scripts/start_api.sh > logs/api.log 2>&1 &
```

查看日志和 PID：

```bash
tail -f logs/api.log
grep '^API_PID=' logs/api.log | tail -1
```

停止后台 API：

```bash
kill "$(grep '^API_PID=' logs/api.log | tail -1 | cut -d= -f2)"
```

后台启动时也可以临时指定端口：

```bash
API_PORT=8021 nohup bash scripts/start_api.sh > logs/api-8021.log 2>&1 &
```

检索：

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"TM1640 LED驱动 3.3V转5V通讯"}'
```

### Query Demo

下面示例用于验证当前 8 个原理图样例中新增的 7 个模块可以被召回。`top_k` 和 `asset_type` 都可以不传：

- `top_k` 默认是 `5`。
- `asset_type` 默认是 `null`，表示不过滤类型。

为了做确定性验证，下面每条显式传 `top_k: 1`，并传 `asset_type: "schematic"` 限定只查原理图；生产调用可以按需要省略。

> 注意：如果当前使用 `IMAGE_RAG_EMBED_BACKEND=hash`，它只能验证链路，不代表真实语义召回质量。真实验证应使用 `sentence_transformers` embedding 重新入库后再跑这些 query。

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-012 888LED排列数码 MCU大电流口扫描驱动","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-012

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-024 LED状态指示 MCU大电流口扫描驱动 RGB脚位","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-024

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-031 数码管带按键扫描驱动 4位数码管 key扫描","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-031

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-041 RGB三色AQI指示驱动 空气质量等级指示灯 PWM控制","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-041

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-051 LED高速扫描 变亮度 呼吸效果 多路扫描","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-051

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-066 LED PWM调亮度 背光 BackLight 调光","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-066

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"CHM-10-30-071 PWM驱动器 HTR调光方案 36路18路 LED状态指示","top_k":1,"asset_type":"schematic"}'
# 期望 source_id: CHM-10-30-071
```

无关内容过滤要使用 `score_threshold`。Milvus 向量搜索本身总会返回最近的 `top_k` 条，如果不设阈值，无关 query 也会有返回。

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"咖啡机水箱容量和研磨刀盘材质","score_threshold":0.35}'
# 期望 results: []
```

`score_threshold` 需要按真实 embedding 模型校准。建议做法：

- 先用上面 7 条正例 query 记录各自 Top1 score。
- 再用 5-10 条无关 query 记录最高 score。
- 阈值取在“无关最高分”和“正例最低分”之间。

## 批量增量入库

```bash
bash scripts/ingest_dir.sh /data/image_rag/incoming
```

如果不传目录，默认使用 `IMAGE_RAG_INCOMING_ROOT`，再退回项目内 `data/incoming`。

正式使用时可以先准备目录：

```bash
mkdir -p /data/image_rag/incoming
mkdir -p /data/image_rag/assets
mkdir -p /data/image_rag/metadata
mkdir -p /data/image_rag/manifests
```

其中只有 `incoming` 需要业务方持续放文件，其他目录入库程序会自动写入。

增量判断基于：

- `image_hash`
- `metadata_hash`
- `sch_hash = sha256(SCH source file)`
- `content_hash = hash(embedding_text + image_hash + metadata_hash + sch_hash)`

相同 `source_id + page_no + content_hash` 会跳过；同一 `source_id + page_no` 内容变化时写入新版本，并删除旧的 latest 记录，避免默认检索返回多个版本。完整历史可从 manifest 追溯。

## 召回自动评测

从成功入库的资产生成带标准答案的评测数据集：

```bash
python scripts/generate_eval_dataset.py
```

数据集写入 `data/evaluation/retrieval_queries.jsonl`。每条记录包含自然语言 `query` 和标准答案 `answer`，答案按 `asset_type + source_id + page_no` 判断。

确保 API 已启动后，通过真实 `/search` 链路执行评测：

```bash
python scripts/evaluate_retrieval.py \
  --api-url http://localhost:8020 \
  --dataset data/evaluation/retrieval_queries.jsonl \
  --output data/evaluation/retrieval_report.json
```

脚本输出 Top1、Top3、Top5 命中率、MRR 和每条 query 的标准答案、召回结果及排名。评测只调用搜索接口，不修改 Milvus。

入库有两层去重：

- 第一层：读取 `manifests/ingest_manifest.jsonl`，相同 `asset_type + source_id + page_no + content_hash` 直接跳过。
- 第二层：查询 Milvus 主键 `asset_id`，即使 manifest 丢失或换了 manifest 目录，Milvus 中已有相同记录也会跳过并补一条 `reconciled_existing_milvus` 状态。

## API

内部 Milvus 访问已使用 `pymilvus.MilvusClient`，不再依赖旧 ORM 风格 API。CLI 和 HTTP API 用法不变。

### `GET /health`

检查服务和 Milvus。

### `GET /stats`

返回 collection 统计。

### `POST /search`

请求：

```json
{
  "query": "TM1640 LED驱动",
  "top_k": 5,
  "asset_type": null,
  "latest_only": true,
  "score_threshold": 0.35
}
```

可选参数说明：

- `top_k`：默认 `5`。
- `asset_type`：默认 `null`，不过滤类型；传 `"schematic"` 时只检索原理图。
- `latest_only`：默认 `true`，只返回最新版本。
- `score_threshold`：默认 `null`，不过滤分数。

响应：

```json
{
  "results": [
    {
      "score": 0.86,
      "asset_id": "schematic:CHM-10-30-001:p001:xxxx",
      "asset_type": "schematic",
      "source_id": "CHM-10-30-001",
      "title": "TM1640数码管/LED显示驱动模块",
      "summary": "基于TM1640-SOP28的LED显示驱动电路...",
      "category": "输出控制类",
      "image_url": "http://your-server:8020/assets/schematic/CHM-10-30-001/p001.png",
      "sch_url": "http://your-server:8020/downloads/schematic/CHM-10-30-001/%E7%BC%96%E7%A0%81%EF%BC%9ACHM-10-30-001.SCH",
      "retrieval_context": "模块：CHM-10-30-001\\n功能：TM1640 LED显示驱动...\\n图片预览链接：...\\n原理图下载链接：...",
      "topology_status": "partial"
    }
  ]
}
```

### `GET /downloads/{asset_type}/{source_id}/{filename}`

原理图源文件下载。入库时 `.SCH` 会归档到 `data/assets`，搜索结果中的 `sch_url` 指向该接口；中文原始文件名会进行 URL 编码，响应会以附件方式下载。

示例：

```text
http://localhost:8020/downloads/schematic/CHM-00-30-001/%E5%90%8D%E7%A7%B0%EF%BC%9ACHM-00-30-001.SCH
```

### `GET /assets/{asset_type}/{source_id}/{filename}`

静态图片服务。生产可替换为 Nginx 或 MinIO，只要保持 `image_url` 可访问即可。

搜索结果还会返回精简的 `retrieval_context`，供下游模型直接使用。坐标、方向明细、完整脚本和原始结构化拓扑保存在归档 JSON/SCH 中，不默认塞入模型上下文。

## Embedding 后端

本项目只对图片描述和元信息做文本 embedding。入库和查询使用同一个 `Embedder`：

- 入库：`scripts/ingest_dir.sh` / `app.ingest` 会把资产描述转成向量写入 Milvus。
- 查询：`/search` 会把用户 query 转成向量，再去 Milvus 检索。

因此，入库和查询必须使用同一个 embedding 后端、同一个模型、同一个 `EMBEDDING_DIM`。切换本地/云端模型后，不要混用旧 collection；建议换一个新的 `IMAGE_RAG_COLLECTION`，或 `--drop-collection` 后重新入库。

### 本地模型，默认生产配置

当前默认使用本地 `sentence_transformers` 模型，不需要云端 API Key：

```env
IMAGE_RAG_EMBED_BACKEND=sentence_transformers
BGE_MODEL_PATH=/data/music/models/Qwen3-Embedding-4B
EMBEDDING_DIM=2560
IMAGE_RAG_ALLOW_HASH_EMBEDDING=false
```

这也是当前 `.env` 的默认流程。入库和 `/search` query 都会使用 `/data/music/models/Qwen3-Embedding-4B`。

### 云端模型，OpenAI-compatible / 阿里百炼

如果要改用阿里百炼等 OpenAI 兼容 embedding 接口，显式切换后端：

```env
IMAGE_RAG_EMBED_BACKEND=openai_compatible
DASHSCOPE_API_KEY=sk-xxx
OPENAI_EMBEDDING_BASE_URL=https://{WorkspaceId}.cn-beijing.maas.aliyuncs.com/compatible-mode/v1
OPENAI_EMBEDDING_MODEL=text-embedding-v4
OPENAI_EMBEDDING_TIMEOUT=60
OPENAI_EMBEDDING_NORMALIZE=true
EMBEDDING_DIM=按实际模型返回维度填写
```

如果使用新加坡地域，把 `OPENAI_EMBEDDING_BASE_URL` 换成：

```env
OPENAI_EMBEDDING_BASE_URL=https://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1
```

也可以不用 `DASHSCOPE_API_KEY`，改用通用变量：

```env
OPENAI_EMBEDDING_API_KEY=sk-xxx
```

推荐云端测试时使用独立 collection，避免影响当前本地向量库：

```env
IMAGE_RAG_COLLECTION=image_asset_rag_dashscope_v4
```

云端配置完成后，先检查环境：

```bash
conda activate image-asset-rag-cpu
python scripts/check_env.py
```

然后重新入库：

```bash
bash scripts/ingest_dir.sh
```

启动 API 后，`/search` 的 query embedding 也会走同一个云端模型：

```bash
bash scripts/start_api.sh
```

### Hash 后端，只用于 smoke test

```env
IMAGE_RAG_EMBED_BACKEND=hash
IMAGE_RAG_ALLOW_HASH_EMBEDDING=true
```

hash embedding 只用于链路验证，不适合生产语义召回。

## `run_demo.sh` 和正式入库的区别

`scripts/run_demo.sh` 是演示脚本，用来快速确认本项目的完整链路能跑通。它会：

1. 把本次上传的样例 JSON/PNG 复制到 `data/incoming/schematic/CHM-10-30-001/`。
2. 使用 `hash` embedding 做 smoke test。
3. 执行一次入库。
4. 打印 API 启动和检索示例。

正式入库不要依赖 `run_demo.sh`，而是把业务数据放进 `incoming` 后执行：

```bash
bash scripts/ingest_dir.sh /data/image_rag/incoming
```

如果 `.env` 已配置 `IMAGE_RAG_INCOMING_ROOT`，可以直接：

```bash
bash scripts/ingest_dir.sh
```

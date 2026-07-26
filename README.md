# Image Asset RAG

面向原理图和通用图片的自然语言检索服务。系统将图片描述与工程元信息写入 Milvus，
在线使用 Dense + BM25 混合召回，返回图片、SCH 下载链接和供下游模型使用的精简上下文。

## 核心架构

```text
incoming ──> parser ──> rich document embedding ──> Milvus / Dense
                └────> retrieval profile ─────────> BM25

user query ──> query embedding ──> Dense candidates ─┐
          └──────────────────────> BM25 candidates ──┼─> adaptive RRF
                                                     └─> query rejection ─> results
```

- Dense 保留完整功能、器件和电气上下文，负责模糊语义泛化。
- BM25 读取独立检索画像，负责型号、参数和信号等显式条件。
- 短 query 更偏 Dense，信息丰富的 query 逐步增加 BM25 权重。
- 无答案判断使用 Dense `query_confidence`，不逐条裁剪 Hybrid 结果。
- 画像与 Dense 向量独立；新增资产不需要重建既有向量。
- 配置不绑定机器路径、固定 Collection 或固定资产数量。

## 快速开始

### 1. 配置项目

```bash
cd /path/to/image-asset-rag
cp .env.example .env
```

```env
MILVUS_HOST=localhost
MILVUS_PORT=19530
IMAGE_RAG_COLLECTION=replace_with_collection_name
BGE_MODEL_PATH=/path/to/embedding-model
EMBEDDING_DIM=replace_with_model_dimension
PUBLIC_BASE_URL=http://localhost:8020
```

### 2. 创建 Conda 环境

GPU 环境：

```bash
bash scripts/create_conda_env.sh
conda activate image-asset-rag
```

CPU 环境：

```bash
bash scripts/create_conda_env.sh environment.cpu.yml
conda activate image-asset-rag-cpu
```

检查依赖、模型与配置：

```bash
python scripts/check_env.py
```

### 3. 放入原始数据

原理图：

```text
data/incoming/schematic/example-module/
├── asset.json
├── image.png
└── example-module.SCH
```

通用图片：

```text
data/incoming/generic_image/example-image/
├── image.jpg
└── description.md
```

完整格式和目录职责见 [数据格式与增量入库](docs/INGESTION.md)。

### 4. 入库并构建画像

```bash
bash scripts/ingest_dir.sh data/incoming

python scripts/build_retrieval_profiles.py \
  --incoming-root data/incoming/schematic
python scripts/build_retrieval_profiles.py \
  --incoming-root data/incoming/schematic \
  --check
```

画像构建器当前只覆盖原理图；其他图片类型仍可使用 Dense 检索。

### 5. 启动与检查

启动脚本会停止当前项目的旧 API 实例，再通过 `nohup` 启动新的后台进程：

```bash
bash scripts/start_api.sh
```

```bash
curl -s http://localhost:8020/health
curl -s http://localhost:8020/stats
```

### 6. 发起检索

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "想找个隔离采样后送给控制器的电路",
    "top_k": 5,
    "asset_type": "schematic",
    "retrieval_mode": "hybrid"
  }'
```

响应包含 `results` 和 `query_confidence`；传入 `"debug": true` 可查看候选与融合诊断。接口只
返回 URL 和 `retrieval_context`，需要 Markdown 时由调用方拼接：

```markdown
![title](image_url)
```

## 增量更新

新增或修改资产后的固定顺序：

```bash
# 1. 只增量写入新增/变化的 Dense 文档
bash scripts/ingest_dir.sh data/incoming

# 2. 从全部原理图重建 BM25 画像并校验
python scripts/build_retrieval_profiles.py
python scripts/build_retrieval_profiles.py --check

# 3. 重启 API，重新加载画像
bash scripts/start_api.sh
```

常规增量不要使用 `--drop-collection`。相同内容会按哈希跳过；画像重建不会修改 Milvus，
已有 Dense 向量不需要精简或重新入库。

## 文档导航

| 文档 | 职责 |
|---|---|
| [系统架构](docs/ARCHITECTURE.md) | 组件边界、数据流、Milvus 模型和扩展原则 |
| [部署与运行](docs/DEPLOYMENT.md) | Conda、Milvus、embedding、后台运行和排障 |
| [数据格式与增量入库](docs/INGESTION.md) | 输入格式、哈希去重、画像重建和更新顺序 |
| [检索设计与调优](docs/RETRIEVAL.md) | Dense、BM25、自适应 RRF、拒识与诊断 |
| [HTTP API](docs/API.md) | 端点、请求响应、字段语义与错误处理 |
| [检索评测](docs/RETRIEVAL_EVALUATION.md) | 人工模糊集、详细集、指标、阈值和当前基线 |
| [使用示例](docs/EXAMPLES.md) | 模糊查询、无答案、debug 和样例回归命令 |

## 运行约束

- 同一 Collection 的入库和查询必须使用相同 embedding 模型与 `EMBEDDING_DIM`。
- 切换模型或维度时使用新 Collection 并重新入库，不要混用旧向量。
- `IMAGE_RAG_EMBED_BACKEND=hash` 只用于链路 smoke test，不用于语义质量评测。
- 检索阈值应在 calibration 数据上确定，再冻结到 test 和线上环境。
- 生产环境应限制 `/ingest/path`，静态文件可交给 Nginx 或对象存储。

## 开发验证

```bash
python -m unittest discover -s tests
python scripts/build_curated_eval_dataset.py --check
python scripts/build_retrieval_profiles.py --check
```

评测调用真实 `/search`，不修改 Milvus。完整命令和指标解释见
[检索评测](docs/RETRIEVAL_EVALUATION.md)。

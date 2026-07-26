# 部署与运行

本文说明如何在新机器上配置 Python、Milvus、embedding 和 API。数据格式与增量流程见
[INGESTION.md](INGESTION.md)。

## 前置条件

- Linux 与 Bash
- Conda
- 可访问的 Milvus 2.x 服务
- 本地 Sentence Transformers 模型，或 OpenAI-compatible embedding 服务
- 足够存放原始文件、归档和模型的数据空间

## 1. 创建环境

GPU 环境默认使用 `environment.yml`：

```bash
cd /path/to/image-asset-rag
bash scripts/create_conda_env.sh
conda activate image-asset-rag
```

无 CUDA 或只使用云端 embedding 时可创建 CPU 环境：

```bash
bash scripts/create_conda_env.sh environment.cpu.yml
conda activate image-asset-rag-cpu
```

脚本只按环境名工作，不依赖 Conda 的安装绝对路径。也可以不让启动脚本切换环境，而是在已经
激活的环境中直接运行。

## 2. 配置 `.env`

```bash
cp .env.example .env
```

至少确认以下配置：

| 配置 | 说明 |
|---|---|
| `MILVUS_HOST`、`MILVUS_PORT` | Milvus 地址 |
| `IMAGE_RAG_COLLECTION` | 本部署使用的 Collection 名 |
| `IMAGE_RAG_EMBED_BACKEND` | `sentence_transformers` 或 `openai_compatible` |
| `BGE_MODEL_PATH` | 本地模型目录；云端后端不使用 |
| `EMBEDDING_DIM` | 模型实际向量维度 |
| `PUBLIC_BASE_URL` | 外部访问 API/文件的基地址 |
| `IMAGE_RAG_*_ROOT` | 原始数据、资产、归档和 manifest 目录 |
| `API_PID_FILE`、`API_LOG_FILE` | 后台 API 的 PID 文件和追加日志 |

`.env.example` 使用项目相对路径，适合开发和单机部署。生产数据放到独立磁盘时，直接在
`.env` 中改为该机器的绝对路径。Shell 中显式导出的同名变量优先于 `.env`。

运行预检：

```bash
python scripts/check_env.py
```

项目脚本设置 `PYTHONNOUSERSITE=1`，依赖必须安装在当前 Conda 环境，不能依赖
用户目录下的 Python 包。

## 3. 选择 embedding 后端

### 本地模型

```env
IMAGE_RAG_EMBED_BACKEND=sentence_transformers
BGE_MODEL_PATH=/path/to/embedding-model
EMBEDDING_DIM=2560
IMAGE_RAG_ALLOW_HASH_EMBEDDING=false
```

`EMBEDDING_DIM` 必须按实际模型设置。已经写入数据的 Collection 不可改用不同模型或维度
继续查询；切换模型时应使用新的 Collection 并重新入库。

### OpenAI-compatible 服务

```env
IMAGE_RAG_EMBED_BACKEND=openai_compatible
OPENAI_EMBEDDING_API_KEY=replace_with_api_key
OPENAI_EMBEDDING_BASE_URL=https://embedding-service.example/v1
OPENAI_EMBEDDING_MODEL=replace_with_model_name
OPENAI_EMBEDDING_TIMEOUT=60
OPENAI_EMBEDDING_NORMALIZE=true
EMBEDDING_DIM=replace_with_model_dimension
```

也支持 `DASHSCOPE_API_KEY`。密钥只写入本机 `.env`，不要提交到仓库。

### Hash smoke test

```env
IMAGE_RAG_EMBED_BACKEND=hash
IMAGE_RAG_ALLOW_HASH_EMBEDDING=true
```

Hash 后端只验证解析、Milvus、API 和静态文件链路，不能代表真实语义召回效果。

## 4. 准备 Milvus 与数据

确认 Milvus 可连接后，按 [INGESTION.md](INGESTION.md) 放置和入库数据。Collection 会在
首次使用时创建。正式增量更新不要传 `--drop-collection`。

## 5. 启动 API

启动脚本执行环境预检后，会停止当前项目之前启动的 API 进程，再通过 `nohup` 启动新的后台
进程。PID 和日志默认分别写入 `logs/api.pid` 与 `logs/api.log`：

```bash
bash scripts/start_api.sh
```

命令返回成功不代表健康检查一定通过；它表示后台进程在启动后仍存活。随后应调用
`/health` 检查 Milvus。

重复执行同一命令会安全替换旧实例。脚本优先读取 PID 文件，同时兼容查找旧版脚本启动且
没有 PID 文件的 `python -m app.api`，但只停止工作目录属于当前项目的进程，不会宽泛
`pkill` 其他项目。

指定 Conda 环境、端口或运行文件：

```bash
IMAGE_RAG_CONDA_ENV=image-asset-rag-cpu API_PORT=8021 \
  bash scripts/start_api.sh

API_PID_FILE=logs/api-8021.pid API_LOG_FILE=logs/api-8021.log API_PORT=8021 \
  bash scripts/start_api.sh
```

查看日志、进程号和健康状态：

```bash
cat logs/api.pid
tail -f logs/api.log
curl -s http://localhost:8020/health
curl -s http://localhost:8020/stats
```

不再需要在命令外层添加 `nohup ... &`。如果需要停止且暂不重启，可先读取
`API_PID_FILE`，确认进程命令属于本项目后发送 `SIGTERM`。

`/health` 返回 `status: ok` 表示 API 能访问 Milvus；`degraded` 会附带异常类型。

## 文件服务与公网 URL

开发环境由 FastAPI 暴露：

```text
{PUBLIC_BASE_URL}{ASSET_URL_PREFIX}/{asset_type}/{source_id}/{filename}
{PUBLIC_BASE_URL}{DOWNLOAD_URL_PREFIX}/{asset_type}/{source_id}/{filename}
```

搜索响应会根据当前 HTTP 请求的 Host 重写图片和 SCH URL。生产环境可以用 Nginx 或对象
存储托管 `IMAGE_RAG_ASSET_ROOT`，但必须保证返回 URL 对调用方可访问，并限制
`POST /ingest/path` 的网络权限。

## 常见问题

### 模型加载失败

确认 `BGE_MODEL_PATH` 存在、依赖装在当前 Conda 环境，并重新执行
`python scripts/check_env.py`。

### Milvus 维度不一致

Collection 创建后的向量维度不能原地改变。检查模型和 `EMBEDDING_DIM`；切换模型时新建
Collection 并完整入库。

### 修改画像后检索没有变化

画像在 API 进程启动时加载。运行画像构建与 `--check` 后重启 API，不需要重算 Dense 向量。

### 无关查询也返回结果

最近邻检索总能返回候选。使用经过独立 calibration 数据校准的 `score_threshold` 做查询级
拒识，方法见 [RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md)。

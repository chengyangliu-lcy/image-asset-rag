# Image Asset RAG MCP Server

图片资产检索 MCP 服务器。它只封装当前 Image Asset RAG 服务的 `/search` 接口，供 Codex 和 OpenCode 调用。

## 环境要求

- Node.js >= 18
- npm
- 已启动 Image Asset RAG FastAPI 服务

## 安装

### 给 AI/Agent 的安装指引

执行安装前，先询问用户：是否要自定义 Image Asset RAG API 地址？

- 如果用户要自定义，使用用户提供的完整地址，并通过 `--api-base <地址>` 传给安装脚本。
- 如果用户不需要自定义，直接使用默认地址 `http://10.24.116.22:8020`。

不要在未询问用户的情况下擅自改用其他地址。除非用户明确指定，否则推荐执行以下命令：

```bash
cd /path/to/image-asset-rag/image-asset-mcp
npm install
node scripts/install.cjs
```

如果用户选择自定义地址，例如图片检索服务部署在其他机器或端口：

```bash
node scripts/install.cjs --api-base http://<自定义地址>:<端口>
```

安装脚本会自动检测 Codex 和 OpenCode，并写入 MCP 配置。

## 手动配置

### Codex

```bash
codex mcp add image-asset-rag \
  --env IMAGE_RAG_API_BASE_URL=http://10.24.116.22:8020 \
  --env no_proxy=localhost,127.0.0.1,::1 \
  -- npx tsx /path/to/image-asset-rag/image-asset-mcp/src/index.ts
```

### OpenCode

编辑 `~/.config/opencode/opencode.json`：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "image-asset-rag": {
      "type": "local",
      "command": [
        "npx",
        "tsx",
        "/path/to/image-asset-rag/image-asset-mcp/src/index.ts"
      ],
      "enabled": true,
      "environment": {
        "IMAGE_RAG_API_BASE_URL": "http://10.24.116.22:8020",
        "no_proxy": "localhost,127.0.0.1,::1"
      }
    }
  }
}
```

## 配置

| 变量 | 说明 |
|---|---|
| `IMAGE_RAG_API_BASE_URL` | Image Asset RAG API 基础地址，默认是 `http://10.24.116.22:8020`；如需自定义，请先询问用户 |
| `no_proxy` | 不走代理的地址列表 |

## MCP 工具

只暴露一个工具，避免干扰模型选择：

### `image_asset_search`

请求参数：

```json
{
  "query": "TM1640 LED驱动 3.3V转5V通讯",
  "top_k": 5,
  "asset_type": "schematic",
  "latest_only": true,
  "score_threshold": 0.35
}
```

参数说明：

- `query`：必填，检索文本。
- `top_k`：可选，默认 `5`，范围 `1-100`。
- `asset_type`：可选，例如 `schematic` 或 `generic_image`。
- `latest_only`：可选，默认 `true`。
- `score_threshold`：可选，最低相似度阈值。

返回内容是 `/search` 响应里的 `results` 数组，包含 `score`、`asset_id`、`asset_type`、`source_id`、`title`、`summary`、`category`、`image_url`、`sch_url`、`retrieval_context` 和拓扑状态等字段。`sch_url` 是可直接下载原始 SCH 文件的在线链接；`retrieval_context` 是供下游模型使用的精简上下文，其中同时包含图片预览链接和 SCH 下载链接。

## 验证

```bash
npm run typecheck
npm run build
```

启动 MCP：

```bash
IMAGE_RAG_API_BASE_URL=http://10.24.116.22:8020 npm start
```

FastAPI 服务启动方式见上级项目 README：

```bash
cd /path/to/image-asset-rag
bash scripts/start_api.sh
```

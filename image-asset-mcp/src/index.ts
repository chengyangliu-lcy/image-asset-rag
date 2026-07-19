import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";

function envRequired(name: string): string {
  const value = process.env[name];
  if (!value) {
    console.error(`Fatal: ${name} environment variable is not set`);
    process.exit(1);
  }
  return value;
}

const IMAGE_RAG_API_BASE_URL = envRequired("IMAGE_RAG_API_BASE_URL").replace(
  /\/+$/,
  ""
);
const SEARCH_API_URL = `${IMAGE_RAG_API_BASE_URL}/search`;

interface ImageAssetSearchHit {
  score?: number;
  asset_id?: string;
  asset_type?: string;
  source_id?: string;
  title?: string;
  summary?: string;
  category?: string;
  image_url?: string;
  sch_url?: string;
  source_filename?: string;
  retrieval_context?: string;
  topology_status?: string;
  metadata_path?: string;
  [key: string]: unknown;
}

interface ImageAssetSearchResponse {
  results?: ImageAssetSearchHit[];
}

async function searchImageAssets(
  query: string,
  topK: number = 5,
  assetType: string | null = null,
  latestOnly: boolean = true,
  scoreThreshold: number | null = null
): Promise<string> {
  const payload = {
    query,
    top_k: topK,
    asset_type: assetType,
    latest_only: latestOnly,
    score_threshold: scoreThreshold,
  };

  const response = await fetch(SEARCH_API_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(60_000),
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(
      `HTTP error from image search service: ${response.status} - ${text}`
    );
  }

  const data = (await response.json()) as ImageAssetSearchResponse;
  return JSON.stringify(data.results ?? [], null, 2);
}

const server = new McpServer({
  name: "image-asset-rag",
  version: "1.0.0",
});

server.tool(
  "image_asset_search",
  "搜索图片资产库。根据文本 query 召回相关图片，返回精简模型上下文、图片预览 URL、SCH 下载 URL 和工程元数据。",
  {
    query: z.string().min(1).describe("The image asset search query"),
    top_k: z
      .number()
      .int()
      .min(1)
      .max(100)
      .default(5)
      .describe("Maximum number of image assets to return"),
    asset_type: z
      .string()
      .min(1)
      .nullable()
      .default(null)
      .describe("Optional asset type filter, such as schematic or generic_image"),
    latest_only: z
      .boolean()
      .default(true)
      .describe("Whether to return only the latest version of each asset"),
    score_threshold: z
      .number()
      .nullable()
      .default(null)
      .describe("Optional minimum similarity score threshold"),
  },
  async ({ query, top_k, asset_type, latest_only, score_threshold }) => {
    try {
      const result = await searchImageAssets(
        query,
        top_k,
        asset_type,
        latest_only,
        score_threshold
      );
      return {
        content: [{ type: "text" as const, text: result }],
      };
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      return {
        content: [{ type: "text" as const, text: `Error: ${message}` }],
        isError: true,
      };
    }
  }
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((error) => {
  console.error("Fatal error:", error);
  process.exit(1);
});

# 检索设计与调优

在线检索由丰富文档向量、通用 BM25 和自适应 RRF 组成。本方案不针对某个资产 ID 或某组
固定关键词写特殊规则，新增元器件后沿用同一条流程。

## 检索流程

```text
query ──> query embedding ──> Milvus Dense Top-K ─┐
    └──> tokenize / normalize ──> BM25 Top-K ─────┼─> weighted RRF
                                                  └─> query-level rejection
                                                        └─> Top-K results
```

`retrieval_mode=dense` 只使用 Milvus；`retrieval_mode=hybrid` 使用 Dense 与 BM25 的候选
并集并融合排序。

## Dense：负责语义泛化

文档 embedding 使用入库解析器生成的丰富 `embedding_text`，保留功能、器件、电气条件和
必要网络上下文。查询 embedding 使用 `encode_query`，可通过
`IMAGE_RAG_QUERY_PROMPT_ENABLED` 启用查询侧 prompt。

Prompt 只加在 query 侧。入库与查询必须使用同一个 embedding 模型和维度，但文档不重复
添加查询指令。

## BM25：负责显式词法条件

BM25 从 `IMAGE_RAG_RETRIEVAL_PROFILE_PATH` 加载原理图画像。画像由原始 JSON 统一派生，
适合处理用户明确给出的型号、封装、数值、信号名和功能短语。

它与 Dense 文档向量完全独立：

- 重建画像不会写 Milvus。
- 增量入库不会自动让运行中的 API 重新加载画像。
- 新增原理图后应重建画像并重启 API。
- 当前非原理图资产没有画像时仍可由 Dense 召回。

## 自适应加权 RRF

系统按查询信息量在短 query 与长 query 的 Dense 权重间线性过渡：

- 短、口语、描述不完整的 query 更依赖 Dense 语义。
- 型号、参数和约束较丰富的 query 增加 BM25 权重。
- RRF 使用名次而不是直接混合两种不可比的原始分数。

主要配置：

| 环境变量 | 默认值 | 作用 |
|---|---:|---|
| `IMAGE_RAG_RETRIEVAL_CANDIDATE_K` | 30 | 每路候选深度 |
| `IMAGE_RAG_SHORT_QUERY_DENSE_WEIGHT` | 0.80 | 短 query 的 Dense 权重 |
| `IMAGE_RAG_LONG_QUERY_DENSE_WEIGHT` | 0.20 | 长 query 的 Dense 权重 |
| `IMAGE_RAG_RICH_QUERY_START_TOKENS` | 24 | 开始降低 Dense 权重 |
| `IMAGE_RAG_RICH_QUERY_FULL_TOKENS` | 48 | 达到长 query 权重 |
| `IMAGE_RAG_RRF_K` | 5 | RRF 平滑常数 |

这些参数应通过独立评测集整体校准，不能按个别失败题硬编码补丁。

## 结构化约束

画像可抽取型号、封装、电压、电流等显式条件。当前匹配奖励和冲突惩罚默认均为 `0.0`，
即保留诊断可见性而不主动改变排序：

```env
IMAGE_RAG_CONSTRAINT_MATCH_BOOST=0.0
IMAGE_RAG_CONSTRAINT_CONFLICT_PENALTY=0.0
```

启用前应在 calibration 集验证总体收益、近邻混淆和新器件泛化，避免把抽取误差放大成排序
错误。

## Query confidence 与拒识

最近邻系统即使面对库外问题也会返回候选。接口用 Dense 第一候选相似度作为
`query_confidence`，并把 `score_threshold` 作为查询级开关：

- confidence 达到阈值：返回完整 Hybrid Top-K。
- confidence 低于阈值：整个 `results` 返回空数组。

阈值不逐条过滤 RRF 结果，因为 RRF 分数和 Dense cosine 不在同一尺度，逐条裁剪会损害
Top-K 召回。线上阈值必须只在 calibration split 选择，再原样应用到 test。

## Debug 诊断

请求传入 `"debug": true` 后，响应包含 `diagnostics`，可用于判断问题阶段：

- Dense 候选是否已包含正确答案。
- BM25 候选是否补回显式条件。
- union candidate 是否召回但在融合排序中下沉。
- 实际 Dense/BM25 权重、query confidence 与拒识状态。

典型诊断请求：

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "隔离采样后送给控制器",
    "top_k": 10,
    "retrieval_mode": "hybrid",
    "debug": true
  }'
```

如果正确答案不在 union candidates，应改进解析、embedding 或画像字段；如果候选已存在但
排名低，才应调融合。不要仅根据最终 Top1 给排序器增加资产特例。

## 调优顺序

1. 验证原始资产事实、解析字段和人工标注。
2. 分别查看 Dense、BM25 和并集候选 Recall@K。
3. 再调候选深度、自适应权重与 RRF。
4. 单独用无答案 calibration 调查询级阈值。
5. 在冻结的 test 和详细历史集上做回归。
6. 按表达风格、答案模式和功能族检查切片，确认不是平均分掩盖退化。

评测命令、指标定义和当前基线见
[RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md)。

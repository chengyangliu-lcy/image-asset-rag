# 检索评测数据与标注规范

本文负责评测数据、标注、指标、阈值和基线。在线检索原理见
[RETRIEVAL.md](RETRIEVAL.md)，接口字段见 [API.md](API.md)，可复制请求见
[EXAMPLES.md](EXAMPLES.md)。

## 数据集

| 文件 | 数量 | 用途 |
|---|---:|---|
| `data/evaluation/retrieval_queries.jsonl` | 121 | 详细元数据输入的历史回归 |
| `data/evaluation/retrieval_queries_fuzzy.jsonl` | 303 | 真实短输入、近邻混淆和无答案评测 |

模糊集包含 242 条正例（121 项资产各两条）和 61 条无答案 query。两条正例分别采用简短需求和口语表达。

## 原始证据

人工标注以 `data/incoming/schematic/<source_id>` 为事实来源，按以下顺序判断：

1. PNG 中的功能、拓扑和可见标注。
2. JSON 的 `visible_notes`、`source_text`。
3. `components_list` 的核心器件、参数和封装。
4. `netlist.named_nets` 的电源、输入输出和控制信号。
5. SCH 文件，用于解决近重复资产差异。
6. 派生的工程描述和入库摘要只用于交叉检查。

每条正例保存 `evidence.source_dir` 和 `evidence.facts`。构建器会确认事实原文存在，且 121 个正式目录均具备一份 JSON、PNG 和 SCH。备份目录不参与评测。

## 答案模式

- `exact`：显式条件只能匹配一个资产。
- `set`：多个资产都满足自然需求，均视为正确。
- `none`：全库没有满足显式条件的资产。

相关资产按 `(asset_type, source_id, page_no)` 判断。当前人工集中的可接受答案均标为 `grade: 3`，未列出资产视为不相关。评估器同时支持以后加入 1–3 级相关性。

query 不得包含 source ID、文件名、元件总数、完整 BOM 或完整网络列表。允许型号、输入输出、封装、通道数、隔离方式和特殊功能等用户会提供的条件。

## 阈值与数据隔离

同一资产的两种表达始终位于同一 split：

- `calibration`：48 条正例和 12 条无答案 query。
- `test`：194 条正例和 49 条无答案 query。

`--calibrate-threshold` 只在 calibration 上选择全局阈值，目标是在指定正例覆盖率下最大化有答案/无答案宏平均 F1。当前验收使用 `--minimum-positive-recall 0.95`；阈值随后原样应用于 test，禁止用 test 调整。

阈值是查询级开关：Dense 最近邻相似度判断整个 query 是否在库内；一旦接受，保留完整的 Hybrid Top-K，不逐条删除低分候选。Hybrid RRF 只负责排序，避免把拒识和召回混成一个指标。

## 指标解释

- `Success@K`：Top-K 是否至少包含一个可接受答案，是模糊检索主指标。
- `ExactHit@K`：唯一答案 query 是否命中。
- `Recall@K`：多答案集合中有多少被召回。
- `Precision@K`：Top-K 中相关结果占比。
- `MRR`：首个相关结果的倒数排名。
- `NDCG@K`：考虑相关性等级和排名位置。
- `correct_reject_rate`：无答案 query 被正确返回空结果的比例。
- `false_accept_rate`：无答案 query 仍返回结果的比例。
- `positive_false_reject_rate`：有答案 query 被阈值过滤为空的比例。
- `dense/lexical/union_candidate_recall_at_30`：判断损失发生在候选生成还是重排。
- `latency_ms.p50/p95/mean`：端到端 `/search` 延迟。

主报告以 test 为准。`summary_unthresholded` 是纯排序主指标，`summary` 是查询级拒识后的线上指标；两者不可混用。报告同时输出 calibration、表达风格、难度、答案模式和功能族切片。旧数据集仍提供兼容的 Top1/3/5 命中率字段。

## 重建与校验

```bash
python scripts/build_curated_eval_dataset.py --check
python scripts/build_retrieval_profiles.py --check
python scripts/build_curated_eval_dataset.py
python -m unittest discover -s tests
```

人工 query 的唯一来源是 `manual_fuzzy_annotations.json`。构建脚本只做覆盖检查、证据校验和 JSONL 序列化，不根据当前检索结果修改题目。

## 当前基线与最终方案

2026-07-26 使用 CPU conda 环境 `image-asset-rag-cpu`、`Qwen3-Embedding-4B`、2560 维、COSINE/FLAT。正式方案继续使用 `image_asset_rag_v2` 的丰富文档向量，在其上叠加通用 BM25 与按查询信息量自适应的 RRF；未切换到实验性的 v3 精简向量。

增量入库继续生成与 v2 相同的丰富 `embedding_text`；检索画像只由 BM25、约束解析和重排读取，绝不替换 Dense 文档文本。

无阈值纯排序对比：

| Test 指标 | v2 Dense | v2 Hybrid（最终） | 变化 |
|---|---:|---:|---:|
| Success@1 | 61.86% | 62.37% | +0.51pp |
| Success@3 | 92.27% | 92.27% | 0 |
| Success@5 | 97.42% | 98.45% | +1.03pp |
| Success@10 | 98.97% | 99.48% | +0.51pp |
| MRR | 0.765 | 0.769 | +0.004 |

calibration 在正例召回不低于 95% 的约束下选择 Dense 查询阈值 `0.507173`。查询级拒识后的最终 test 指标：

| Test 指标 | v2 Hybrid（最终） |
|---|---:|
| Success@1 | 59.79% |
| Success@3 | 85.57% |
| Success@5 | 91.24% |
| Success@10 | 92.27% |
| MRR | 0.725 |
| NDCG@5 | 0.772 |
| 无答案正确拒绝率 | 71.43% |
| 无答案误召回率 | 28.57% |
| 正例误拒绝率 | 7.22% |

详细旧集从 Dense 的 Top1 86.78%、Top5 99.17%、MRR 0.924，提升到 Hybrid 的 Top1 96.69%、Top3/5/10 100%、MRR 0.983。模糊集仍显著难于详细集，因此不能只用详细输入判断线上效果。

实验性 `image_asset_rag_v3` 的精简向量在模糊集无阈值结果为 Top1 53.61%、Top5 91.24%，低于 v2 丰富向量，故保留但不作为正式集合。这个消融结果说明：减少设计ator/噪声是必要的，但不能同时丢掉用户会描述的功能、器件和电气上下文。

完整逐题结果保存在本地生成的 `data/evaluation/retrieval_report_fuzzy.json`；报告记录数据集 SHA256、模型、向量维度、索引和阈值，便于复现。

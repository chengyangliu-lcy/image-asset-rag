# 使用示例

本文集中保存可复制的 API 示例。请求字段的正式定义见 [API.md](API.md)，以下命令默认服务
运行在 `http://localhost:8020`。

## 模糊自然语言检索

用户通常只会描述目标功能，不会提供完整元数据：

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

## 查看混合检索诊断

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "多路灯的亮度渐变怎么做",
    "top_k": 10,
    "retrieval_mode": "hybrid",
    "debug": true
  }'
```

重点查看 Dense、BM25、候选并集、融合权重和 `query_confidence`，用于区分候选未召回与候选
排序靠后的问题。

## 无答案拒识

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "咖啡机水箱容量和研磨刀盘材质",
    "score_threshold": 0.5,
    "retrieval_mode": "hybrid"
  }'
```

若 Dense query confidence 低于阈值，期望 `"results": []`。示例阈值不是通用推荐值，应按
[RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md) 的 calibration 流程确定。

## Dense 与 Hybrid 对照

```bash
curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"带按键扫描的数码显示","top_k":5,"retrieval_mode":"dense"}'

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{"query":"带按键扫描的数码显示","top_k":5,"retrieval_mode":"hybrid"}'
```

## 当前样例资产的确定性回归

下面 7 条来自仓库现有样例，显式包含 source ID，目的是检查指定样例是否已经入库和可访问。
它们不是用户风格评测，也不能用于证明模糊检索质量。正式质量评测应使用不含 source ID 的
人工模糊集。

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

## 增量入库后的抽查

```bash
curl -s http://localhost:8020/stats

curl -s http://localhost:8020/search \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "新增资产解决的自然语言需求",
    "top_k": 10,
    "retrieval_mode": "hybrid",
    "debug": true
  }'
```

增量入库、画像重建和 API 重启的完整顺序见 [INGESTION.md](INGESTION.md)。

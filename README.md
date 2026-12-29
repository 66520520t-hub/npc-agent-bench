# npc-agent-bench

NPC 真实负载基线评测集：把一个长期运行的 NPC 世界后台真实负载，抽成可复现的评测题——人设一致性、长期记忆召回、传闻判断、记忆压缩、工具调用。角色与设定全部为合成数据，不含任何私人世界内容。

同一套题跑不同模型（云端 API / 本地小模型 / 端侧量化版），得到可对照的基线。v0.1 已跑（25 题），v0.2 已冻结待跑（50 题）。后续 MiniCPM5-2B 在平板、本地服务器、云端 GPU 三个环境同题复跑。

## v0.1 结果（2026-12-29）

| 模型 | 总分 | persona | memory | rumor | compression | tool | 延迟中位(s) | 裸JSON率 |
|---|---|---|---|---|---|---|---|---|
| gemini-3.5-flash-lite（云端 API） | 0.957 | 0.95 | 0.90 | 1.00 | 0.93 | 1.00 | 1.0 | 15/15 |
| qwen3-4b-q4（免费云服务器常驻，llama.cpp） | 0.923 | 0.90 | 1.00 | 0.90 | 0.87 | 0.95 | 10.15 | 15/15 |

完整读数与局限见 [REPORT-v0.1.md](REPORT-v0.1.md)。复现报告分数：

```bash
python3 score.py results/gemini-3.5-flash-lite.jsonl results/qwen3-4b-q4.jsonl
```

## 冻结声明（跑分前写死，2026-12-29）

- 题集 `tasks.jsonl` 共 25 题，五类各 5 题，sha256：`d5cb3800107a0f6ac1c5b32d33dc27bb5ddd1fe47972ffc184a5f46ac7486023`
- 评分规则在任何模型跑分之前定死（见下），跑完不改题、不改规则、不删失败样本。发现题目有歧义时，记录在报告里，下一版再修。
- 原始输出全量保留在 `results/`，包括报错与翻车样本。

## v0.2 冻结声明（2026-12-29，MiniCPM 到位前写死）

- 题集 `tasks-v0.2.jsonl` 共 50 题，五类各 10 题，sha256：`40959458ff694b81437b0b4130ad392c2dbc4dfcb813b83b82d4121b5596947f`
- 构成：v0.1 的 25 题题面一字不改，仅扩充 `include_any` 同义词组（修复 REPORT-v0.1 披露的三道关键词误伤，扩充清单在 `build_v02.py`，只加不删）；新增 25 题为多轮施压、信息更新覆盖、相似干扰、动机未知等 v0.1 未覆盖的形态，任何模型都还没跑过。
- 压缩类新增两项检查 `json_string_items`（必须是字符串数组）与 `json_item_max_chars`（每条不超过 40 字），对应题面本来就写明的要求，v0.1 未测。
- v0.2 在 MiniCPM5-2B 到位前冻结：到位后三环境同题复跑，跑完不改题、不改规则、不删失败样本。发现歧义记录在报告里，下一版再修。
- 评分器自检：`python3 selftest.py`（构造答法验证误伤修复与新检查项，不调模型）。

## 评分规则（确定性自动评分）

每题的检查项在 `tasks.jsonl` 的 `checks` 字段里，逐项计分，题分 = 通过项 / 总项：

- `include_any`：每组关键词至少命中一个，算一项。
- `exclude`：禁用词一个都不出现，算一项（整组一项，不按词数放大）。
- `max_chars`：输出长度不超限，算一项。
- `json`：输出可解析为 JSON（允许剥掉 markdown 代码围栏后解析），算一项；另单独统计「裸 JSON 率」（不剥围栏就能解析的比例），衡量格式纪律。
- `fields`：JSON 字段逐个核对，每个字段一项；期望值写成列表时命中任意一个即可。
- `json_max_items`：JSON 数组长度不超限，算一项。
- `json_string_items`（v0.2 起）：JSON 数组元素全是字符串，算一项。
- `json_item_max_chars`（v0.2 起）：JSON 数组每条字符串长度不超限，算一项。

局限（明说）：自动评分只测事实保持、格式纪律与判断对错，测不了文笔和人设自然度；关键词命中也可能被「复述题面」钻空子。v0.1 先立可复现的骨架，人工盲评留到题量扩充后。

## 跑法

```bash
# 云端 Gemini（key 走环境变量，不写进任何文件）
GEMINI_API_KEY=... python3 run_bench.py --provider gemini --model gemini-3.5-flash-lite --out results/gemini-3.5-flash-lite.jsonl

# 本地 / 自托管 OpenAI 兼容端点（如 llama.cpp server）
python3 run_bench.py --provider openai --model qwen3-4b --base-url http://127.0.0.1:8081 --out results/qwen3-4b-q4.jsonl

# 评分（v0.1）
python3 score.py results/gemini-3.5-flash-lite.jsonl results/qwen3-4b-q4.jsonl

# v0.2：跑批时指定题集，结果文件每条记录带 tasks_sha256 可溯源
python3 run_bench.py --provider openai --model <model> --base-url http://127.0.0.1:8081 \
  --tasks tasks-v0.2.jsonl --out results/<model>-v0.2.jsonl
python3 score.py --tasks tasks-v0.2.jsonl results/<model>-v0.2.jsonl

# 只校验题集（题号唯一、检查项合法），不跑分
python3 score.py --tasks tasks-v0.2.jsonl
```

固定参数：temperature 0.3，max_tokens 260，每题独立单轮（无跨题上下文）。runner 支持断点续跑：输出文件里已有的题号自动跳过。

## 基线环境（v0.1 首跑）

- Gemini flash-lite：云端 API，`gemini-3.5-flash-lite`，与 NPC 世界线上对话同模型。
- 本地组：免费云服务器（5GiB 内存）常驻 Qwen3-4B Q4_K_M，llama.cpp server，上下文 4096。生成速度约 4.4 tok/s（2026-12-29 实测单次）。

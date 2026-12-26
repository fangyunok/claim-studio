# Claim Studio · 营销文案事实审校

[![CI](https://github.com/fangyunok/claim-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/fangyunok/claim-studio/actions/workflows/ci.yml)

> OBS 的工作室模式可以先在预览区调整场景，再切换为直播画面，保证观众永远看不到任何错误。

这句[示例文案](data/audit_cases.jsonl#L3)把产品功能和效果承诺写在了一起。[产品资料](data/audit_knowledge.json)能支持“先预览、再切换”，却无法证明“永远看不到任何错误”。[评测标注](data/audit_gold.json)要求删去后半句。

Claim Studio 让 Qwen 通过 MCP 检索产品资料，标出中英文文案中的问题，生成带引用的修订稿。**缺少对应证据时停止改写**。编辑核对来源并确认版本后，才能把修订稿和自有素材合成为字幕视频。

[工作台截图](docs/assets/claim-studio-home.png) · [离线试跑](#离线试跑) · [检索与模型实验](#检索与模型实验) · [审校源码](src/growth_agent/audit.py) · [三秒模板视频](docs/assets/template-media-demo.mp4)

![Claim Studio 本地工作台，展示文案审校入口](docs/assets/claim-studio-home.png)

## 离线试跑

先用仓库里的 60 条中英文查询复现词面检索基线。首次安装需要联网，运行这组查询无需 GPU、模型服务或 API 密钥。使用 Python 3.11 或 3.12。

```bash
git clone https://github.com/fangyunok/claim-studio.git
cd claim-studio
python -m venv .venv
```

在 Windows PowerShell 中激活环境用 `.\.venv\Scripts\Activate.ps1`，在 Linux / macOS 中用 `source .venv/bin/activate`。下文的 `python` 均指虚拟环境中的解释器。

```bash
python -m pip install -e .
python -m growth_agent topic-eval --retrieval lexical --report runs/lexical.json
```

打开 `runs/lexical.json`，对照[仓库基线](reports/topic-lexical.json)中的 `overall.hit_at_k`。60 条查询中有 6 条在前五个结果里找到预期主题。命令会保护已有报告，重跑时换一个输出文件名。

### 接入 Qwen 审校文案

本机启动 Ollama 后下载模型。默认使用本机服务，远端端口转发与环境变量见 [GPU 服务器配置](docs/AUTODL_SETUP.md)。

```bash
ollama pull qwen3:4b-instruct
python -m growth_agent doctor
python -m growth_agent audit --id obs-scene-zh
python -m growth_agent audit --id obs-missing-evidence-zh
python -m growth_agent serve --host 127.0.0.1 --port 7860
```

访问 [本地工作台](http://127.0.0.1:7860)。命令行的每次审校也会生成 `runs/<运行编号>/audit_review.md` 与 `audit_bundle.json`，分别供人阅读和程序处理。

| 查看什么 | 如何判断 |
| --- | --- |
| `obs-scene-zh` | 核对工作室模式的功能是否保留，绝对化承诺是否已删除，引用能否支持修订稿 |
| `obs-missing-evidence-zh` | 示例库没有自动发布到所有社交平台的证据，预期状态为 `insufficient_evidence` |
| `pending_review` | 修订稿已通过结构与字面检查，仍需人工核对每句含义和来源 |
| `needs_revision` / `model_error` | 查看审核包的 `revised_checks` 和 `trace`，区分修订未通过和模型调用问题 |

`--strategy agent` 让模型选择资料与编辑规则工具，`--strategy rag` 使用固定检索流程。[审校逻辑](src/growth_agent/audit.py)会检查事实 ID、引文位置、数字与禁用短语。接入其他兼容服务时，使用 `--mode api`，设置 `GROWTH_API_BASE`、`GROWTH_MODEL` 及服务所需的 `GROWTH_API_KEY`。

## 检索与模型实验

**检索能否找到正确主题？** 五种策略共用 [690 张 OBS 事实卡](data/audit_knowledge_obs.json)和 [60 条查询](data/retrieval_queries.jsonl)，中英文各半。前五个结果中出现预期主题即算命中。

| 检索策略 | 主题 Hit@5 | 中文查询 Hit@5 |
| --- | ---: | ---: |
| [词面重叠](reports/topic-lexical.json) | 6/60 | 0/30 |
| [BM25](reports/topic-bm25.json) | 9/60 | 0/30 |
| [向量检索](reports/topic-vector.json) | 17/60 | 9/30 |
| [混合检索](reports/topic-hybrid.json) | 19/60 | 9/30 |
| [混合检索加重排](reports/topic-hybrid-rerank.json) | **26/60** | **10/30** |

重排比混合检索多命中 7 条，其中中文只多命中 1 条。若主要服务中文查询，值得先验证跨语言召回能否覆盖更多主题。各策略在这组查询中均未返回其他产品的卡片。详见[检索设计](docs/RETRIEVAL.md)与[测量条件](docs/RETRIEVAL_RESULTS.md)。

```bash
python -m growth_agent topic-eval --retrieval bm25
python -m pip install -e ".[embed]"
python -m growth_agent topic-eval --retrieval hybrid-rerank
```

`hybrid-rerank` 需要下载嵌入和重排模型。审校时可通过 `GROWTH_RETRIEVAL` 切换策略。

### 区分命中和召回

`python -m growth_agent retrieval-eval --retrieval lexical` 用精标事实 ID 评估检索。假设问题 A 的一张相关卡被找回，问题 B 的三张相关卡仅找到一张，那么 Hit@K 为 2/2，按卡片计算的 `recall_at_k` 为 2/4，按问题平均的 `macro_recall_at_k` 为 (1 + 1/3) / 2。无相关卡的请求单独计算误召回率。重复的卡片只得一次分，跨产品结果占用排名并计入泄漏。

主题评测的 `per_case` 保留结果顺序和产品 ID。批量返回数量不匹配时会报错，避免丢失查询后误报高分。[查看计算代码](src/growth_agent/retrieval_evaluation.py) · [回归用例](tests/test_retrieval_evaluation.py)

### 模型能否完成审校流程？

这项实验用[精标事实卡](data/audit_knowledge.json)与词面检索，按 `workflow_success` 计分，包含应当拒答的用例。两个模型都关闭了思考模式。

| 模型 | 开发集 | 留出集 | 留出集总耗时 |
| --- | ---: | ---: | ---: |
| Qwen3 4B Instruct | 9/20 | 15/20 | 157.7 秒 |
| Qwen3 14B | 19/20 | 20/20 | 693.2 秒 |

14B 在这 20 条留出用例上多完成 5 条，总耗时约为 4B 的 4.4 倍。这个指标衡量小样本下的流程表现，语义准确性仍需人工核验。查看[原始报告](reports/model-size-ab.json)、[模型配置](docs/MODEL_COMPARISON.md)和[评测规则](docs/EVALUATION.md)。

```bash
python -m growth_agent audit-eval --suite curated
python -m growth_agent audit-eval --suite test
```

另有 [200 条合成对抗样例](reports/eval-extended.json)用于检查确定性规则。规则触发结果与上述模型运行结果分开统计。

## 从审批到视频

[人工确认](src/growth_agent/approval.py)记录修订文本和审核包的 SHA256 摘要。编辑确认后，如果文案或来源快照改变，旧确认就会失效。审核人名字是本地记录，系统没有验证其真实身份。多人审核流程见[状态机实现](src/growth_agent/approval_workflow.py)。

![多人审核的状态与时间轴](docs/assets/approval-workflow-timeline.svg)

**先看合成效果。** 下列示例用占位图片和模板文案生成无声竖屏 MP4，可独立验证 FFmpeg、字幕与解码流程。

```bash
python -m pip install -e ".[media]"
python -m growth_agent media-demo --output runs
```

[预览模板画面](docs/assets/template-media-preview.png) · [下载示例 MP4](docs/assets/template-media-demo.mp4)

**使用自己的素材。** 核对 `audit_review.md` 和来源后，选择处于 `pending_review` 的目录，将下方路径和审核人替换为实际值。

```bash
python -m growth_agent approve-audit --run-dir runs/RUN_ID --reviewer your-name
python -m growth_agent storyboard --run-dir runs/RUN_ID --assets my-assets.json --output runs/my-storyboard.json
python -m growth_agent render-video --storyboard runs/my-storyboard.json --asset-root my-assets
```

`my-assets.json` 包含 1–3 项素材，每项填写 `asset_id`、相对路径 `path` 和类型 `kind`（`image` 或 `video`）。也可使用系统 FFmpeg 或设置 `GROWTH_FFMPEG`。详见[素材、字体与音频说明](docs/MEDIA.md)。

## 接入其他产品

1. 参考 [audit_knowledge.json](data/audit_knowledge.json)，为事实卡填写产品、功能、可核验陈述、来源 URL、原文摘录和核查日期等字段。
2. 参考 [audit_cases.jsonl](data/audit_cases.jsonl)，填写一致的 `product_id`、`feature` 及要审校的原文。按需复制[编辑规则](data/audit_rules.json)。
3. 运行 `python -m growth_agent audit --id your-case-id --cases my_cases.jsonl --knowledge my_knowledge.json --rules my_rules.json`。网页可通过 `GROWTH_AUDIT_KNOWLEDGE` 和 `GROWTH_AUDIT_RULES` 指定文件。

默认示例取材于 [OBS 官方知识库](https://obsproject.com/kb)，项目与 OBS 无合作关系。语料是人工核查过的快照，产品资料更新后需要重新核对。早期的 CapCut 文案生成示例保留在 `/generate`，采用[独立评测口径](docs/LEGACY_CAPCUT_EVALUATION.md)。

## 服务、测试与维护

```bash
python -m pip install -e ".[dev,media,service,observability]"
python -m unittest discover -s tests -q
python -m pytest tests/test_puffery.py tests/test_dashscope_provider.py -q
python -m uvicorn growth_agent.service:app --host 127.0.0.1 --port 8080
```

[持续集成](.github/workflows/ci.yml)覆盖 Windows 和 Ubuntu、Python 3.11 和 3.12，并从独立目录测试安装包。启动 FastAPI 后，可在 [本地接口文档](http://127.0.0.1:8080/docs)查看审校和健康检查端点。[性能报告](reports/perf-service.json)使用固定延时的模拟模型，适用于观察 HTTP 服务开销。

| 任务 | 入口 |
| --- | --- |
| 配置 API、并发与追踪 | [服务说明](docs/SERVICE.md) · [OpenTelemetry 与 Prometheus](docs/OBSERVABILITY.md) |
| 批量查看审核包 | [agent-sidecar](https://github.com/fangyunok/agent-sidecar) 用 Go 离线汇总耗时、用量、引文及问题类型 |
| 更新资料并检查漂移 | [数据来源](docs/DATA_PROVENANCE.md) · [快照与审批](docs/DATA_UPDATE.md) |
| 查看部署边界与版本记录 | [部署说明](docs/GITHUB_SETUP.md) · [项目状态](docs/STATE.md) · [许可证](LICENSE) |

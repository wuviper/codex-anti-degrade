# Codex 近期模型防降智档案与配置调优手册

> 本文档按需加载，仅在排查 Codex 降智原因、调整 `config.toml` / `AGENTS.md` / `Skills`，或为任务选型模型与 `reasoning_effort` 时读取。

---

## 一、Codex 近期模型实测参数与退化诱因对照

数据参考 OpenAI / ChatGPT 官方提示词与迁移指南及 Codex 客户端官方模型元数据：

| 模型 Slug | 定位 | 官方默认推理档位 | 默认冗余度 | 上下文窗口 | 常见“降智”诱因与针对性对策 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `gpt-6.2-astra` | 旗舰：复杂编码、跨模块排错、专业工程 | `low` | `low` | 272K（95%有效） | 1) 默认推理为 `low`，未显式拉高时容易浅尝辄止；2) 默认风格已极简，叠加 `be concise` 会过度压缩；3) 中途改写历史前缀会丢弃服务端缓存的 reasoning items |
| `gpt-6.2-sol` | 高速主力：日常编码与高频迭代 | `low` | `low` | 500K（95%有效） | 同上；且基础提示词偏好在工具调用前频繁发 `commentary`，容易切碎深度思考链 |
| `gpt-6.1-sol` | 上一代主力编码模型 | `low` | `low` | 500K（95%有效） | 基础提示词要求**不超过 60 秒即发送一次 `commentary` 进度更新**，是长链推理被反复打断的主要来源之一 |
| `gpt-6.1-terra` | 视觉理解与 Computer Use 侧重 | `low` | `low` | 500K | 非纯复杂架构重构首选；复杂后端/算法任务建议切换 `gpt-6.2-astra` 或 `gpt-6.2-sol` |
| `gpt-6-astra` / `gpt-6-sol` | GPT-6 早期世代 | `low` / `medium` | `low` | 272K | 同系列老版本，复杂推理效率弱于 `gpt-6.2` |
| `gpt-5.6-sol` / `gpt-5.6-terra` | GPT-5.6 系列 | `low` / `medium` | `low` | 272K | 对冗长 System Prompt 敏感（Over-prompting 会产生明显噪声）；`commentary` 干扰同样显著 |

> **统一硬性截断注意**：上述 Codex 模型的工具输出截断策略（`truncation_policy`）普遍为 `10000 tokens`。长日志、大测试输出一旦被静默截断，模型极易在缺失堆栈关键行的情况下“猜修”。

---

## 二、五大真实降智根因与官方推荐对策

### 1. `commentary` 进度通道打断深推（最高频）
- **成因**：Codex 默认提示词鼓励频繁在 `commentary` 通道同步进度（`gpt-6.1-sol` 甚至带 60 秒更新偏好），会把本应连续推进的深层推理切碎，且中间旁白容易污染后续注意力。
- **对策**：在 `~/.codex/AGENTS.md`（全局）或项目 `AGENTS.md` 中加入精简覆盖指令：
  ```markdown
  ## Anti-Degrade Guardrails
  - DO NOT send optional commentary. Spend time on thinking and verification; only report progress on real blockers, strategy shifts, or irreversible actions.
  - Before editing code, trace full callers and root cause; if command output is truncated, narrow the search instead of guessing.
  - Never leave placeholders/TODOs or claim completion without running fresh verification commands after the final edit.
  ```

### 2. 推理档位（`model_reasoning_effort`）错配或退化
- **官方支持档位**：`low`、`medium`、`high`、`xhigh`、`max`、`ultra`（视具体模型而定）。
- **常见坑点**：
  - 全部近期主力模型的默认值都是 `low`，若配置未显式指定或中转代理未正确透传参数，就会以最低算力运行。
  - **严禁传入 `none`**：`gpt-6.1` / `gpt-6.2` 在 API 层面不支持 `reasoning_effort = "none"`，硬传会被拒绝或静默回退。
  - **并非所有任务都要 `ultra`**：OpenAI 官方建议日常交互用 `medium` / `high`，跨模块疑难排错与架构重构用 `high` / `xhigh` / `max` / `ultra`。在高峰流控或极长上下文下，盲目拉满到极高档位若叠加代理超时/重连，反而容易出现中途断链。
- **推荐 `config.toml` 示例**：
  ```toml
  # 复杂工程优先 gpt-6.2-astra；大上下文高速迭代可用 gpt-6.2-sol
  model = "gpt-6.2-astra"
  model_reasoning_effort = "high" # 疑难排错或长程重构时切至 xhigh / ultra
  ```

### 3. 提示词“过度压缩”与“过度臃肿”两极反转
- **过度臃肿（Context Bloat）**：OpenAI 官方明确指出，GPT-5.6 / GPT-6 系列原生指令遵循已足够强，几百行的 `AGENTS.md` 或几十个自动加载的 Skills 会吃掉注意力预算并制造规则冲突。建议 `AGENTS.md` 严格控制在 **150 行以内**，只写“能改变模型决策的硬信息”（构建/测试命令、不可破边界、代码规范）。
- **过度压缩（Over-Compression）**：`gpt-6.2` 默认已极度精炼（`default_verbosity: low`）。如果同时开启诸如“极简/懒人模式”或保留旧时代的 `Always be super brief / concise` 指令，会触发**双重压缩**，导致模型省略边界检查、测试覆盖和关键推理说明。
- **Skills 冲突治理**：对平时不需要自动介入、或风格与深度工程冲突的 Skill，在其 `agents/openai.yaml` 中关闭隐式触发（改为手动 `$skill-name` 点名）：
  ```yaml
  policy:
    allow_implicit_invocation: false
  ```

### 4. GPT-6.2 前缀改写导致推理缓存失效
- OpenAI 官方《Using GPT-6.2》迁移文档指出：从 GPT-6.2 起，如果在多轮对话中途改写历史前缀（prefix edits）或变更顶层 setup 参数，Responses API 会直接**丢弃缓存的 reasoning items**，导致推理连贯性下滑与 token 暴涨。
- **对策**：不要在中途反复修改早期系统指令或编辑历史消息；需要追加约束时在最新回合以追加消息或显式调用 Skill 的方式注入；一旦会话已产生严重错误累积（鬼打墙），直接开新会话（New Session）比原地拉扯更有效。

### 5. 客户端 / 代理路由静默降级
- 若通过第三方网关、中转或模型切换工具（如代理 Catalog）接入 Codex，配置表陈旧可能导致名义上选了高配模型，实际被路由到了轻量模型或丢失 `reasoning_effort` 字段。
- 遇到“突然秒回但代码水平断崖下跌”时，优先核对客户端实际生效的模型 ID、`config.toml` 以及代理日志中的真实上游 model 字段。

---

## 三、给用户的高质量 Prompt 模板（OpenAI 官方四段式）

当任务复杂、需要尽量榨干 Codex 智力时，引导或整理需求为以下紧凑结构：

```xml
<goal>明确要完成的功能、修复或重构目标</goal>
<context>精确到文件路径、函数名、报错原文与复现步骤</context>
<constraints>技术栈、架构边界、不可修改的范围与代码约定</constraints>
<done_when>客观验收标准：必须通过的构建/测试/检查命令与预期结果</done_when>
```

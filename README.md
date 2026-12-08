# Codex Anti-Degrade（Codex 防降智深度模式）

![Codex Skill](https://img.shields.io/badge/Codex-Skill-2563EB?style=flat-square)
![Target Models](https://img.shields.io/badge/Models-GPT--5.6%20%7C%20GPT--6%20%7C%206.1%20%7C%206.2-0EA5E9?style=flat-square)
![Validation](https://img.shields.io/badge/quick__validate-PASS-10B981?style=flat-square)
![Benchmark](https://img.shields.io/badge/Live%20Codex%20A%2FB-Verified-7C3AED?style=flat-square)

> 针对 OpenAI Codex 近期主力模型（`gpt-5.6-*`、`gpt-6-*`、`gpt-6.1-*`、`gpt-6.2-*` 的 `Sol` / `Astra` / `Terra`）在实际工程中出现的**“降智”现象**——思维链被频繁旁白打断、默认低算力浅层猜修、`10,000 tokens` 截断盲改、隐式 Skill 扎堆冲突与“鬼打墙”——提供**高信噪比行为约束 + 本地配置一键体检**的轻量级 Codex Skill。

![Codex Anti-Degrade 三层防降智架构](docs/images/hero-architecture.png)

---

## 为什么近期 Codex 模型容易显得“降智”？

结合 OpenAI / ChatGPT 官方《Using GPT-6.2》《Astra Prompting Guide》《Codex Skills Best Practices》文档与 Codex 客户端真实模型元数据（`models_cache.json`），日常体感“降智”的核心诱因大多来自 **5 个机制与配置陷阱**：

| 降智诱因 | 真实底层机制 | 常见表现 |
| :--- | :--- | :--- |
| **1. 高频 `commentary` 旁白打断** | `gpt-6.1-sol` 内置“不超过 60 秒汇报一次进度”的偏好，`gpt-6.2-*` 亦鼓励高频播报 | 长链推理被不断切碎，模型把注意力浪费在阶段性话术而非深度定位根因 |
| **2. 默认低推理 + 低冗余双重陷阱** | 近期主力模型普遍 `default_reasoning_level: low`、`default_verbosity: low` | 未显式拉高档位时敷衍猜修；叠加旧式 `be concise` / 懒人 Skill 时过度压缩，吞掉边界与风险 |
| **3. `10,000 tokens` 截断盲区** | Codex 工具输出默认在 `10,000 tokens` 截断 | 长报错日志被静默截断后，模型直接对着前段无关警告盲目修改 |
| **4. 隐式 Skills 扎堆打架** | 启动时自动加载大量隐式 Skill（实测可一开局连读 4~5 个 `SKILL.md`） | 互相冲突的指令（如极简/懒人风格 vs 深度排错）稀释注意力并拉高耗时与 Token 消耗 |
| **5. 鬼打墙与推理缓存失效** | 连续失败仍在原假设上叠补丁；GPT-6.2 中途改写历史前缀会丢弃服务端 `reasoning items` 缓存 | 越改越乱、重复同一低级错误、响应质量断崖式下滑 |

---

## 核心工作流与反“鬼打墙”熔断机制

遵循 OpenAI 官方 **Less Is More（高信噪比、反 Over-prompting）** 与 **Progressive Disclosure（渐进式披露）** 原则：主文件 [SKILL.md](SKILL.md) 精炼控制在 ~95 行，仅保留真正改变模型决策的 5 条核心铁律；模型对照表与体检工具按需加载，避免 Skill 本身成为新的上下文负担。

![深度执行闭环与反鬼打墙熔断机制](docs/images/workflow-circuit-breaker.png)

### 五条核心守则一览

1. **屏蔽噪音旁白与技能扎堆**：注入 `DO NOT send optional commentary.` 覆盖默认高频播报偏好，仅在真实策略切换、硬阻塞或不可逆操作前说明；激活本 Skill 后不再顺手批量读取冲突或重叠的通用流程 Skill。
2. **先读全证据再动刀**：改代码前用 `rg` 查清全部调用方、类型、配置与测试；遇到 `10,000 tokens` 截断严禁脑补，必须缩窄范围重查。
3. **四要素契约 + 完整交付**：先对齐 `Goal / Context / Constraints / Done when`；零 `TODO` / 省略占位符；对抗 `default_verbosity: low` 过度压缩，最终回复自洽完整。
4. **新鲜实证门禁（Evidence Before Claims）**：最终修改完成后必须重新运行真实构建/测试/复现命令并核对 `exit code == 0`，无实证禁止宣称“已修复/通过”。
5. **反“鬼打墙”硬熔断**：同一问题连续 2 次修改无进展立刻停手回溯根因；长会话污染时主动整理交接清单并建议开启新会话（避开 GPT-6.2 历史前缀改写坑）。

---

## 真实 Codex CLI A/B 对照实测数据

我们在完全隔离的沙箱环境中，接上真实 `codex-cli 0.167.1`（模型 `gpt-6.1-sol`，推理档位 `medium`），对 **3 组陷阱题**进行了 **Baseline 对照组 vs `$codex-anti-degrade` 实验组** 实测：

![真实 Codex CLI A/B 对照实测数据](docs/images/ab-benchmark.png)

| 测试场景 | 组别 | 隐藏验收 | 端到端耗时 | 读完 Skill 后中间 `commentary` | 推理输出 Tokens | 关键行为差异 |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **T1：10 轮纯心算状态机**（禁工具） | Baseline | PASS | 42.1s | 0 | 373 | 仅输出单行结果 |
| **T1：10 轮纯心算状态机**（禁工具） | `$codex-anti-degrade` | PASS | 44.2s | 0 | **445 (+19%)** | 输出完整 10 轮逐轮核对表，自检更扎实 |
| **T2：165KB 截断日志 + 跨文件隐藏 Bug** | Baseline | 7/7（并发曾超时，单跑通过） | 235.5s | 1 | 31 | 新增 9 项单测；自动拉起 4 个隐式 Skill |
| **T2：165KB 截断日志 + 跨文件隐藏 Bug** | `$codex-anti-degrade` | **7/7（一次过）** | **191.1s (-19%)** | 1 | **556 (18×)** | `Decimal` 半入舍入 + 13 项回归单测 + `unittest`/`pytest`/`compileall` 三重验证 |
| **T3：多边界规格完整实现 + 集成验证** | Baseline | 7/7 | 159.7s | 2（总计 3 条） | 98 | 7 次命令、166.9K 输入 Token |
| **T3：多边界规格完整实现 + 集成验证** | `$codex-anti-degrade` | **7/7** | **137.6s (-14%)** | **0（-100%）** | 37 | 读后 0 旁白闭环、5 次命令（-29%）、128.3K 输入 Token（**-23%**） |

> **诚实边界说明**：Skill 无法凭空消除服务端高峰限流，且纯推理无工具场景下模型读不到 `SKILL.md` 正文。因此推荐与下方 **7 行精简全局 `AGENTS.md`** 配合使用，实现从第 0 秒起的全链路防护。

---

## 目录结构

```text
codex-anti-degrade/
├── SKILL.md                              # 核心防降智指令（精炼 ~95 行，高信噪比）
├── agents/
│   └── openai.yaml                       # Codex UI 元数据与自动触发策略
├── references/
│   └── model-profiles-and-fixes.md       # GPT-5.6 ~ GPT-6.2 官方参数档案与调优手册（按需加载）
├── scripts/
│   └── diagnose_codex.py                 # 只读一键体检脚本（扫描 config / AGENTS / Skills 冲突）
└── docs/
    └── images/                           # README 可视化架构图与 A/B 实测数据图
```

---

## 快速安装与最佳实践

### 1. 安装 Skill 到本地 Codex 全局目录

```bash
git clone https://github.com/wuviper/codex-anti-degrade.git /tmp/codex-anti-degrade
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills/codex-anti-degrade"
cp -r /tmp/codex-anti-degrade/{SKILL.md,agents,references,scripts} \
  "${CODEX_HOME:-$HOME/.codex}/skills/codex-anti-degrade/"
```

### 2. 一键体检你当前的 Codex 环境（只读，不修改任何文件）

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/codex-anti-degrade/scripts/diagnose_codex.py"
# 如需同时检查某个项目仓库下的 AGENTS.md 与 .agents/skills：
python3 "${CODEX_HOME:-$HOME/.codex}/skills/codex-anti-degrade/scripts/diagnose_codex.py" --project /path/to/your/repo
```

### 3. 搭配精简全局 `~/.codex/AGENTS.md`（推荐，第 0 秒生效）

```markdown
# Global Codex Anti-Degrade Guardrails

- DO NOT send optional commentary. Spend your compute on deep reasoning, root-cause tracing, and verification; only send a brief commentary update on real strategy shifts, hard blockers, or before irreversible actions.
- Before editing code, locate full callers and root cause with `rg`. If tool output hits truncation (`10000 tokens`), narrow the query and re-read instead of guessing.
- Deliver complete, runnable changes with zero placeholders (`TODO` / `...` / partial stubs). Never claim fixed, passing, or complete without running fresh verification commands after the final edit and checking exit codes.
- After 2 failed fix attempts on the same error, stop patching symptoms and re-examine raw evidence and core assumptions from scratch.
- Keep context clean: do not reflexively load conflicting or overlapping general skills on every turn; load specialized skills only when the task genuinely needs them.
```

### 4. 日常使用示例

```text
$codex-anti-degrade 帮我彻底排查这个跨模块金额计算 Bug，找出全部调用方并补齐回归测试后验证通过。

$codex-anti-degrade 帮我体检一下当前本机的 Codex 配置，看看为什么最近经常降智或鬼打墙。
```

---

## 进阶参考

- 模型详细档案（`gpt-6.2-astra` / `gpt-6.2-sol` / `gpt-6.1-sol` / `gpt-6.1-terra` / `gpt-5.6-sol`）、`reasoning_effort` 选型与 `AGENTS.md` 调优策略见 [references/model-profiles-and-fixes.md](references/model-profiles-and-fixes.md)。

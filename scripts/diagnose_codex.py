#!/usr/bin/env python3
"""
Codex 本地防降智配置体检脚本（只读，不修改任何文件）。

检查项目：
1. config.toml：当前模型选型、model_reasoning_effort 配置与模型能力匹配度
2. models_cache.json：当前模型的默认推理档位、默认冗余度、截断上限与 commentary 提示词风险
3. AGENTS.md（全局与可选项目级）：是否缺失防旁白规则、是否超过 150 行臃肿、是否含过度压缩冲突词
4. 已安装 Skills：隐式自动触发数量（防止上下文稀释）、描述长度以及潜在风格冲突 Skill
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]


OVER_CONCISE_PATTERNS = [
    r"\bbe\s+(?:very\s+|super\s+|extremely\s+)?concise\b",
    r"\bkeep\s+(?:it|responses?)\s+(?:very\s+)?short\b",
    r"\blazy\s+senior\s+dev\b",
    r"\bminimal\s+explanation\b",
    r"越短越好|尽量简短|惜字如金",
]

COMMENTARY_SUPPRESS_PATTERNS = [
    r"do\s+not\s+send\s+optional\s+commentary",
    r"not\s+need\s+to\s+use\s+the\s+commentary\s+channel",
    r"屏蔽.*commentary|禁用.*commentary|不要.*commentary",
]


def parse_toml_fallback(text: str) -> dict[str, Any]:
    """当环境低于 Python 3.11 时，提取顶层简单键值对的降级解析器。"""
    data: dict[str, Any] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            break  # 只读取顶层配置，避免误解析子表
        match = re.match(r'^([A-Za-z0-9_.-]+)\s*=\s*"([^"]*)"', line)
        if match:
            data[match.group(1)] = match.group(2)
    return data


def load_config(config_path: Path) -> dict[str, Any]:
    if not config_path.exists():
        return {}
    raw = config_path.read_text(encoding="utf-8", errors="replace")
    if tomllib is not None:
        try:
            return tomllib.loads(raw)
        except Exception:
            return parse_toml_fallback(raw)
    return parse_toml_fallback(raw)


def load_models_cache(cache_path: Path) -> dict[str, dict[str, Any]]:
    if not cache_path.exists():
        return {}
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return {}
    models = payload.get("models", []) if isinstance(payload, dict) else []
    result: dict[str, dict[str, Any]] = {}
    for item in models:
        if isinstance(item, dict) and isinstance(item.get("slug"), str):
            result[item["slug"]] = item
    return result


def parse_skill_frontmatter(skill_md: Path) -> tuple[str, str]:
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    match = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return skill_md.parent.name, ""
    fm = match.group(1)
    name_m = re.search(r"^name:\s*(.+)$", fm, re.M)
    name = name_m.group(1).strip().strip("\"'") if name_m else skill_md.parent.name

    # 提取单行或多行 description
    desc = ""
    desc_m = re.search(r"^description:\s*(.*)$", fm, re.M)
    if desc_m:
        first = desc_m.group(1).strip()
        if first in (">", ">-", "|", "|-"):
            lines = fm[desc_m.end() :].splitlines()
            collected = []
            for ln in lines:
                if ln.startswith((" ", "\t")):
                    collected.append(ln.strip())
                elif ln.strip() == "":
                    continue
                else:
                    break
            desc = " ".join(collected)
        else:
            desc = first.strip("\"'")
    return name, desc


def check_implicit_invocation(skill_dir: Path) -> bool:
    yaml_path = skill_dir / "agents" / "openai.yaml"
    if not yaml_path.exists():
        return True
    text = yaml_path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"allow_implicit_invocation\s*:\s*false\b", text, re.I):
        return False
    return True


def scan_skills(skill_roots: list[Path]) -> list[dict[str, Any]]:
    seen_dirs: set[Path] = set()
    skills: list[dict[str, Any]] = []
    for root in skill_roots:
        if not root.exists() or not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            resolved = child.resolve()
            if resolved in seen_dirs:
                continue
            skill_md = child / "SKILL.md"
            if not skill_md.exists():
                continue
            seen_dirs.add(resolved)
            name, desc = parse_skill_frontmatter(skill_md)
            implicit = check_implicit_invocation(child)
            skills.append(
                {
                    "name": name,
                    "path": str(child),
                    "implicit": implicit,
                    "desc_len": len(desc),
                    "desc": desc,
                }
            )
    return skills


def audit_agents_md(path: Path, label: str, findings: list[tuple[str, str]]) -> None:
    if not path.exists():
        findings.append(("建议", f"{label} ({path}) 不存在；可在全局或项目根目录配置精简版防旁白守则。"))
        return

    text = path.read_text(encoding="utf-8", errors="replace")
    stripped = text.strip()
    lines = stripped.splitlines() if stripped else []

    if not stripped:
        findings.append(
            (
                "警告",
                f"{label} ({path}) 为空文件：未注入 `DO NOT send optional commentary.` 等全局防降智护栏。",
            )
        )
        return

    if len(lines) > 150:
        findings.append(
            (
                "警告",
                f"{label} ({path}) 共 {len(lines)} 行，超过 OpenAI 建议的 150 行上限，可能稀释注意力并导致降智。",
            )
        )
    else:
        findings.append(("正常", f"{label} ({path}) 长度精简（{len(lines)} 行）。"))

    has_suppress = any(re.search(pat, text, re.I) for pat in COMMENTARY_SUPPRESS_PATTERNS)
    if not has_suppress:
        findings.append(
            (
                "建议",
                f"{label} ({path}) 未包含禁用可选 `commentary` 汇报的指令，复杂长程任务中容易被频繁播报打断思维链。",
            )
        )

    over_concise_hits = [pat for pat in OVER_CONCISE_PATTERNS if re.search(pat, text, re.I)]
    if over_concise_hits:
        findings.append(
            (
                "警告",
                f"{label} ({path}) 检测到过度压缩/极简风格指令；在 `default_verbosity: low` 的 GPT-6.2 系列上易引发信息与边界检查漏失。",
            )
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Codex 本地防降智配置体检脚本（只读）")
    parser.add_argument(
        "--codex-home",
        default=os.environ.get("CODEX_HOME", str(Path.home() / ".codex")),
        help="Codex 配置目录（默认读取 CODEX_HOME 或 ~/.codex）",
    )
    parser.add_argument(
        "--project",
        default=None,
        help="可选：同时检查指定项目目录下的 AGENTS.md 与 .agents/skills",
    )
    args = parser.parse_args()

    codex_home = Path(args.codex_home).expanduser()
    config_path = codex_home / "config.toml"
    cache_path = codex_home / "models_cache.json"
    global_agents_md = codex_home / "AGENTS.md"

    findings: list[tuple[str, str]] = []

    print("=== Codex 防降智本地体检报告 ===")
    print(f"配置目录: {codex_home}")

    # 1. 检查 config.toml 与 models_cache.json
    cfg = load_config(config_path)
    models = load_models_cache(cache_path)

    model_slug = str(cfg.get("model", "")).strip()
    effort = str(cfg.get("model_reasoning_effort", "")).strip()
    service_tier = str(cfg.get("service_tier", "")).strip()

    print(f"当前模型: {model_slug or '(未显式设置)'}")
    print(f"推理档位: {effort or '(未显式设置，将回退到模型默认值)'}")
    if service_tier:
        print(f"服务档位: {service_tier}")

    if not config_path.exists():
        findings.append(("严重", f"未找到 {config_path}，无法确认当前生效的模型与推理档位。"))
    else:
        if effort.lower() == "none":
            findings.append(
                (
                    "严重",
                    "`model_reasoning_effort = \"none\"` 不被 GPT-6.1/6.2 系列支持，会触发报错或异常降级，请改为 `medium` / `high` / `xhigh`。",
                )
            )
        elif effort.lower() in ("", "low"):
            findings.append(
                (
                    "严重",
                    f"当前推理档位为 `{effort or '未设置(默认low)'}`，极易引发浅层猜修与漏边界；建议日常设为 `medium`/`high`，复杂工程设为 `high`/`xhigh`。",
                )
            )
        else:
            findings.append(("正常", f"已显式配置较高推理档位：`model_reasoning_effort = \"{effort}\"`。"))

    if model_slug and models:
        meta = models.get(model_slug)
        if not meta:
            findings.append(
                (
                    "警告",
                    f"模型 `{model_slug}` 未出现在本地 models_cache.json 中，请排查是否存在拼写或代理模型映射错位。",
                )
            )
        else:
            default_r = meta.get("default_reasoning_level", "unknown")
            default_v = meta.get("default_verbosity", "unknown")
            ctx = meta.get("context_window", "unknown")
            trunc = meta.get("truncation_policy", {})
            supported = [
                r.get("effort")
                for r in meta.get("supported_reasoning_levels", [])
                if isinstance(r, dict)
            ]
            print(
                f"模型元数据: default_reasoning={default_r}, default_verbosity={default_v}, "
                f"context_window={ctx}, truncation={trunc}"
            )
            if effort and supported and effort not in supported:
                findings.append(
                    (
                        "严重",
                        f"配置的 `model_reasoning_effort = \"{effort}\"` 不在 `{model_slug}` 支持列表 {supported} 中，可能触发静默回退。",
                    )
                )
            if default_r == "low" and not effort:
                findings.append(
                    (
                        "严重",
                        f"`{model_slug}` 官方默认推理档位为 `low`，未显式覆盖时极易表现降智。",
                    )
                )
            if default_v == "low":
                findings.append(
                    (
                        "建议",
                        f"`{model_slug}` 默认冗余度已为 `low`，请勿在提示词中叠加 `be concise` 等过度压缩指令。",
                    )
                )
            tpl = (meta.get("model_messages") or {}).get("instructions_template", "")
            if isinstance(tpl, str):
                if "60 seconds" in tpl and "commentary" in tpl.lower():
                    findings.append(
                        (
                            "警告",
                            f"`{model_slug}` 内置系统提示词含 60 秒频繁 `commentary` 汇报要求，极易打断长思维链；强烈建议用本 Skill 或在 AGENTS.md 中屏蔽可选 commentary。",
                        )
                    )
                elif "prefer sending consistent, frequent communication" in tpl.lower():
                    findings.append(
                        (
                            "建议",
                            f"`{model_slug}` 内置系统提示词鼓励高频 `commentary` 播报；深推任务建议使用本 Skill 抑制无关旁白。",
                        )
                    )

        # 检查是否仍停留在旧一代模型而本地缓存已有 6.2
        if model_slug.startswith(("gpt-5.", "gpt-6-", "gpt-6.1-")) and (
            "gpt-6.2-astra" in models or "gpt-6.2-sol" in models
        ):
            newer = [m for m in ("gpt-6.2-astra", "gpt-6.2-sol") if m in models]
            findings.append(
                (
                    "建议",
                    f"当前仍在使用 `{model_slug}`，但本地缓存已可用更新一代模型 {', '.join(newer)}；复杂编码可评估升级（`gpt-6.2-astra` 偏重深度推理，`gpt-6.2-sol` 兼顾 500K 上下文与速度）。",
                )
            )

    # 2. 检查全局与项目 AGENTS.md
    audit_agents_md(global_agents_md, "全局 AGENTS.md", findings)
    if args.project:
        proj_agents = Path(args.project).expanduser() / "AGENTS.md"
        audit_agents_md(proj_agents, "项目 AGENTS.md", findings)

    # 3. 扫描已安装 Skills（检查数量稀释与风格冲突）
    skill_roots = [codex_home / "skills", Path.home() / ".agents" / "skills"]
    if args.project:
        skill_roots.append(Path(args.project).expanduser() / ".agents" / "skills")
    skills = scan_skills(skill_roots)
    implicit_skills = [s for s in skills if s["implicit"]]

    print(f"已发现 Skills: 总计 {len(skills)} 个（其中允许自动隐式触发 {len(implicit_skills)} 个）")

    if len(implicit_skills) > 12:
        findings.append(
            (
                "警告",
                f"允许隐式自动触发的 Skills 多达 {len(implicit_skills)} 个，易挤压初始上下文并引发误触发；建议为低频 Skill 设置 `allow_implicit_invocation: false`。",
            )
        )
    else:
        findings.append(
            ("正常", f"隐式触发 Skills 数量可控（{len(implicit_skills)} 个），未明显挤压上下文。")
        )

    long_desc = sorted({s["name"] for s in implicit_skills if s["desc_len"] > 320})
    if long_desc:
        findings.append(
            (
                "建议",
                f"以下隐式 Skill 的 description 偏长（>320 字符），会增加初始上下文噪声：{', '.join(long_desc)}。",
            )
        )

    # 检测不同目录中重复安装的同名 Skill（会浪费初始上下文并引发优先级混淆）
    by_name: dict[str, list[str]] = {}
    for s in skills:
        by_name.setdefault(s["name"], []).append(s["path"])
    dup_names = {k: v for k, v in by_name.items() if len(v) > 1}
    if dup_names:
        dup_desc = "; ".join(f"{k} ({' & '.join(v)})" for k, v in sorted(dup_names.items()))
        findings.append(
            (
                "建议",
                f"检测到同名 Skill 在多个目录重复安装：{dup_desc}；建议去重以减少上下文冗余与行为不一致。",
            )
        )

    # 检测与深度模式存在潜在张力的“极简/懒人”类隐式 Skill
    lazy_conflicts = [
        s
        for s in implicit_skills
        if "ponytail" in s["name"].lower()
        or re.search(r"\blazy\s+senior\s+dev\b", s["desc"], re.I)
    ]
    if lazy_conflicts:
        names = ", ".join(sorted({s["name"] for s in lazy_conflicts}))
        findings.append(
            (
                "警告",
                f"检测到允许自动触发的极简/懒人风格 Skill（{names}）。在 `default_verbosity: low` 的 GPT-6.x 上自动触发时，容易叠加造成回答过短或过度省事；建议将其设为 `allow_implicit_invocation: false`，仅在需要时手动调用。",
            )
        )

    # 4. 汇总输出
    print("\n--- 体检结论 ---")
    order = {"严重": 0, "警告": 1, "建议": 2, "正常": 3}
    for level, msg in sorted(findings, key=lambda x: order.get(x[0], 9)):
        print(f"[{level}] {msg}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

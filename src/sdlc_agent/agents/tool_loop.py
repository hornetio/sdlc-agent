from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class ToolLoopError(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolStep:
    tool: str
    args: dict[str, Any]


@dataclass(frozen=True)
class ToolPlan:
    steps: list[ToolStep]
    done: bool
    summary: str


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(?P<body>[\s\S]*?)\s*```", re.IGNORECASE)
_FIRST_OBJ_RE = re.compile(r"[\{\[]", re.MULTILINE)


def _extract_json_candidate(text: str) -> str | None:
    """
    Best-effort extraction:
    1) ```json ... ```
    2) first balanced {...} or [...]
    """
    m = _JSON_FENCE_RE.search(text)
    if m:
        cand = (m.group("body") or "").strip()
        if cand:
            return cand

    m2 = _FIRST_OBJ_RE.search(text)
    if not m2:
        return None

    start = m2.start()
    s = text[start:].strip()
    if not s:
        return None

    opener = s[0]
    if opener not in "{[":
        return None
    closer = "}" if opener == "{" else "]"

    depth = 0
    in_str = False
    esc = False

    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if ch == '"':
                in_str = False
            continue

        if ch == '"':
            in_str = True
            continue

        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return s[: i + 1].strip()

    return None


def _toolcall_to_plan(obj: dict[str, Any]) -> ToolPlan | None:
    """
    Accept OpenAI-ish tool call JSON:
      {"name":"write_file","arguments":{...}}
    or
      {"tool":"write_file","args":{...}}  (single step)
    """
    name = obj.get("name")
    arguments = obj.get("arguments")
    if isinstance(name, str) and isinstance(arguments, dict):
        return ToolPlan(
            steps=[ToolStep(tool=name, args=arguments)], done=False, summary="tool-call"
        )

    tool = obj.get("tool")
    args = obj.get("args")
    if isinstance(tool, str) and isinstance(args, dict):
        return ToolPlan(steps=[ToolStep(tool=tool, args=args)], done=False, summary="single-step")

    return None


def _parse_plan(text: str) -> ToolPlan:
    cand = _extract_json_candidate(text)
    if not cand:
        raise ToolLoopError("Не удалось найти JSON в ответе LLM.")

    try:
        data = json.loads(cand)
    except Exception as e:  # noqa: BLE001
        raise ToolLoopError(f"Не удалось распарсить JSON: {e}") from e

    if isinstance(data, dict):
        toolcall_plan = _toolcall_to_plan(data)
        if toolcall_plan is not None:
            return toolcall_plan

    if not isinstance(data, dict):
        raise ToolLoopError("JSON должен быть объектом (dict).")

    steps_raw = data.get("steps", [])
    done_raw = data.get("done", False)
    summary_raw = data.get("summary", "")

    if not isinstance(steps_raw, list):
        raise ToolLoopError('"steps" должен быть списком.')
    if not isinstance(done_raw, bool):
        raise ToolLoopError('"done" должен быть bool.')
    if not isinstance(summary_raw, str):
        summary_raw = str(summary_raw)

    steps: list[ToolStep] = []
    for i, s in enumerate(steps_raw):
        if not isinstance(s, dict):
            raise ToolLoopError(f"steps[{i}] должен быть объектом.")
        tool = s.get("tool")
        args = s.get("args", {})
        if not isinstance(tool, str) or not tool.strip():
            raise ToolLoopError(f"steps[{i}].tool должен быть строкой.")
        if not isinstance(args, dict):
            raise ToolLoopError(f"steps[{i}].args должен быть объектом.")
        steps.append(ToolStep(tool=tool.strip(), args=args))

    return ToolPlan(steps=steps, done=done_raw, summary=summary_raw.strip())


def run_tool_loop(
    *,
    llm: Any,
    system_prompt: str,
    user_prompt: str,
    tool_runner: Callable[[str, dict[str, Any]], str],
    max_turns: int = 8,
    max_tool_result_chars: int = 4000,
) -> tuple[bool, list[dict[str, Any]], str, str]:
    """
    Runs an LLM-driven tool loop:
    - Ask LLM for JSON plan: {"steps":[...], "done":bool, "summary":str}
    - Execute steps via tool_runner(tool, args)
    - Feed results back

    Returns:
      ok, tool_results, summary, last_llm_text
    """
    transcript: list[str] = []
    tool_results: list[dict[str, Any]] = []
    last_llm_text = ""

    base_prompt = (
        f"{system_prompt.strip()}\n\n"
        f"---\n\n"
        f"{user_prompt.strip()}\n\n"
        f"---\n\n"
        "Отвечай ТОЛЬКО JSON (без пояснений вокруг). "
        "Если нужно действие — верни steps. Если готово — done=true.\n"
    )

    for turn in range(1, max_turns + 1):
        prompt = base_prompt
        if transcript:
            prompt += "\n\n---\n\nИстория выполнения:\n" + "\n\n".join(transcript[-10:])

        resp = llm.generate(prompt)
        last_llm_text = resp.text or ""

        plan = _parse_plan(last_llm_text)

        if not plan.steps and plan.done:
            return True, tool_results, plan.summary, last_llm_text

        if not plan.steps and not plan.done:
            transcript.append(
                f"[turn {turn}] LLM не дал шагов и не завершил задачу. "
                "Нужно либо steps, либо done=true."
            )
            continue

        step_lines: list[str] = [f"[turn {turn}] summary: {plan.summary or '<empty>'}"]
        for s in plan.steps:
            try:
                out = tool_runner(s.tool, s.args)
                out = (out or "").strip()
                if len(out) > max_tool_result_chars:
                    out = out[:max_tool_result_chars] + "\n...TRUNCATED..."
                tool_results.append({"tool": s.tool, "args": s.args, "result": out})
                step_lines.append(f"- {s.tool}({s.args}) -> OK\n{out}")
            except Exception as e:  # noqa: BLE001
                msg = str(e).strip()
                tool_results.append({"tool": s.tool, "args": s.args, "error": msg, "result": ""})
                step_lines.append(f"- {s.tool}({s.args}) -> ERROR\n{msg}")

        transcript.append("\n".join(step_lines))

        if plan.done:
            return True, tool_results, plan.summary, last_llm_text

    return False, tool_results, "Достигнут лимит ходов tool-loop.", last_llm_text

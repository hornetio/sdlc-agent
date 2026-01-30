from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sdlc_agent.llm.base import LLMClient, LLMResponse


@dataclass(frozen=True)
class ToolResult:
    tool: str
    ok: bool
    output: str


class ToolLoopError(RuntimeError):
    pass


def _extract_json(text: str) -> dict[str, Any]:
    t = text.strip()

    # Allow fenced json
    if t.startswith("```"):
        # Remove first/last fences
        t = t.strip().strip("`").strip()
        if t.lower().startswith("json"):
            t = t[4:].strip()

    try:
        obj = json.loads(t)
    except Exception as e:  # noqa: BLE001
        raise ToolLoopError(f"Не смог распарсить JSON от LLM.\nОтвет:\n{text}") from e

    if not isinstance(obj, dict):
        raise ToolLoopError("JSON от LLM должен быть объектом (dict).")
    return obj


def run_tool_loop(
    *,
    llm: LLMClient,
    system_prompt: str,
    user_prompt: str,
    tool_runner: Callable[[str, dict[str, Any]], str],
    max_turns: int = 8,
) -> tuple[bool, list[ToolResult], str, str]:
    """
    Runs iterative loop:
    LLM -> JSON {steps:[...], done:bool, summary:str} -> execute tools -> feed results back.
    Returns: (ok, results, summary, last_llm_text)
    """
    results: list[ToolResult] = []
    prompt = system_prompt + "\n\n" + user_prompt
    last_llm_text = ""

    for _ in range(max_turns):
        resp: LLMResponse = llm.generate(prompt)
        last_llm_text = resp.text

        data = _extract_json(resp.text)

        steps = data.get("steps", [])
        if not isinstance(steps, list):
            raise ToolLoopError("Поле steps должно быть массивом шагов.")

        for step in steps:
            if not isinstance(step, dict):
                raise ToolLoopError(f"Шаг должен быть объектом. Получено: {step}")

            tool = step.get("tool")
            args = step.get("args", {})

            if not isinstance(tool, str) or not isinstance(args, dict):
                raise ToolLoopError(f"Некорректный шаг: {step}")

            try:
                out = tool_runner(tool, args)
                results.append(ToolResult(tool=tool, ok=True, output=out))
            except Exception as e:  # noqa: BLE001
                results.append(ToolResult(tool=tool, ok=False, output=str(e)))

        done = bool(data.get("done", False))
        summary = str(data.get("summary", "")).strip()

        # Feedback = last up to 12 tool results (enough context, not too big)
        tail = results[-12:]
        feedback_lines: list[str] = []
        for r in tail:
            status = "OK" if r.ok else "FAIL"
            feedback_lines.append(f"- {r.tool}: {status}\n{r.output}\n")
        feedback = "\n".join(feedback_lines).strip()

        if done:
            return True, results, summary, last_llm_text

        prompt = (
            system_prompt
            + "\n\n"
            + user_prompt
            + "\n\n"
            + "Результаты выполненных шагов:\n"
            + feedback
            + "\n\n"
            + "Продолжай. Верни следующий JSON."
        )

    return False, results, "Достигнут лимит итераций tool-loop.", last_llm_text

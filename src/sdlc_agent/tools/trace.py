from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def _truncate(v: Any, max_len: int = 2000) -> Any:
    if isinstance(v, str) and len(v) > max_len:
        return v[:max_len] + "\n...TRUNCATED..."
    return v


@dataclass
class ToolTrace:
    records: list[dict[str, Any]] = field(default_factory=list)

    def add(self, tool: str, args: dict[str, Any], result: Any) -> None:
        self.records.append(
            {
                "ts": datetime.utcnow().isoformat() + "Z",
                "tool": tool,
                "args": args,
                "result": _truncate(result),
            }
        )

    def to_json(self) -> str:
        return json.dumps(self.records, ensure_ascii=False, indent=2)

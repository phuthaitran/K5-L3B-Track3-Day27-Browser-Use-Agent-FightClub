"""Mô-đun [5] — Nén ngữ cảnh: viết gọn các khối JSON thụt lề, không bỏ dữ kiện."""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from harness.runtime.types import Snapshot, StepContext

# Chỉ đụng vào các khối JSON do runner dựng; chữ trên trang và lịch sử giữ nguyên.
_JSON_HEADS = re.compile(r"(<delegation>\n|<route_and_tools>\n|interactive_refs:\n)")


def _compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def compress_context(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    default_prompt: str,
) -> str:
    """Trả `default_prompt` với các khối JSON viết một dòng và bỏ trường rỗng của `refs`."""
    out = default_prompt
    decoder = json.JSONDecoder()
    # Đi từ cuối lên để vị trí các khối phía trước không bị lệch.
    for head in reversed(list(_JSON_HEADS.finditer(default_prompt))):
        try:
            value, end = decoder.raw_decode(out, head.end())
        except ValueError:
            continue
        if head.group(1).startswith("interactive_refs") and isinstance(value, list):
            text = "[\n" + ",\n".join(
                _compact({k: v for k, v in item.items() if v not in ("", None, [])}) for item in value
            ) + "\n]"
        else:
            text = _compact(value)
        out = out[: head.end()] + text + out[end:]
    return out

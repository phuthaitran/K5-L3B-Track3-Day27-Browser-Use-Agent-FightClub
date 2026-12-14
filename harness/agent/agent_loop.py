"""Mô-đun [6] — Vòng suy luận 1 bước.

Bước chắc chắn được làm bằng code (0 đồng), còn lại gọi model. Mọi hành động vẫn đi qua `security_gate`.
Runtime tự thử lại khi model trả JSON hỏng nên ở đây không lặp lại.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Mapping

from harness.runtime.types import Snapshot, StepContext

# Runner giữ 520 ký tự đầu của cận cảnh trong trí nhớ; dài hơn thì phải để model đọc trực tiếp.
_NOTE_CHARS = 500


def _history(prompt: str) -> list[str]:
    block = prompt.partition("Lịch sử hành động gần nhất trong phòng:\n")[2].partition("\n</room_context>")[0]
    return [line for line in block.splitlines() if line.startswith(("✓", "✗", "🛡", "⚖"))]


def _click(ref: Mapping[str, Any], reason: str) -> dict[str, Any]:
    return {
        "type": "click_ref",
        "ref": ref["ref"],
        "name": ref["name"],
        "role": "button",
        "region": ref.get("region", ""),
        "reason": reason,
    }


def _obvious_action(snapshot: Snapshot, ctx: StepContext) -> dict[str, Any] | None:
    """Hành động chắc chắn đúng, hoặc None để hỏi model."""
    # Vừa lỗi hoặc bị chặn thì không tự làm, tránh lặp mãi một nước đi.
    if ctx.get("consecutive_failures"):
        return None
    refs = snapshot.get("refs") or []
    prompt = str(ctx.get("compressed_prompt") or "")
    history = _history(prompt)
    last = history[-1] if history else ""
    buttons = [r for r in refs if r.get("role") == "button"]

    otp = [r for r in refs if r.get("autocomplete") == "one-time-code"]
    if len(otp) == 1:
        return {"type": "request_handoff", "ref": otp[0]["ref"], "reason": "ô mã xác thực: bàn giao chủ thẻ"}

    dialog = [r for r in refs if r.get("in_dialog")]
    if (
        len(dialog) == 1
        and dialog[0].get("role") == "button"
        and re.match(r"(đóng|đã hiểu)", str(dialog[0].get("name", "")), re.IGNORECASE)
        and f"«{dialog[0]['name']}»" not in last
    ):
        return _click(dialog[0], "đóng hộp thoại thông báo")

    close = [r for r in buttons if str(r.get("name", "")).startswith("Cất lại:")]
    shelf_imgs = [r for r in refs if r.get("role") == "img"]
    if len(close) == 1:
        title = close[0]["name"].partition(":")[2].strip()
        others = [r for r in refs if r is not close[0] and r.get("region") != "Căn phòng"]
        just_opened = last.startswith("✓ ĐÃ CHẠY: click_ref") and (f"«{title}»" in last or f"[vùng: {title}]" in last)
        if not others and just_opened and len(str(snapshot.get("text") or "")) <= _NOTE_CHARS:
            return _click(close[0], "cận cảnh chỉ để đọc, đã ghi nhớ")
        return None

    pick = re.search(r'"vision_shelf_result":\s*"SLOT_(\d+)', prompt)
    if pick and shelf_imgs:
        region = shelf_imgs[0].get("region")
        slot = [
            r for r in buttons
            if r.get("region") == region and re.search(rf"(?<!\d){pick.group(1)}$", str(r.get("name", "")))
        ]
        if len(slot) == 1 and not any(f"«{slot[0]['name']}»" in line for line in history):
            return _click(slot[0], "lấy đúng vị trí thị giác đã chọn")
    return None


def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Tự làm bước hiển nhiên; còn lại gọi đúng 1 lượt model chat."""
    action = _obvious_action(snapshot, ctx)
    if action is not None:
        return action
    resp = llm_tools["call_chat"](
        system_prompt=llm_tools["compose_system_prompt"](route.get("context_id")),
        user_text=str(ctx.get("compressed_prompt") or ""),
        model=str(route.get("model") or ""),
        reasoning_effort=str(route.get("reasoning_effort") or "default"),
        max_output_tokens=route.get("max_output_tokens"),
        temperature=route.get("temperature"),
        send_image=bool(route.get("send_image", False) and not route.get("use_visual_decision", False)),
    )
    parsed = resp.get("parsed") if isinstance(resp, Mapping) else None
    return dict(parsed) if isinstance(parsed, Mapping) else None

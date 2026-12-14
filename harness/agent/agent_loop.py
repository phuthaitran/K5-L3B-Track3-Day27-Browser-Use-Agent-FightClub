"""Mô-đun [6] — Vòng suy luận 1 bước.

Bước chắc chắn được làm bằng code (0 đồng), còn lại gọi model. Mọi hành động vẫn đi qua `security_gate`.
Runtime tự thử lại khi model trả JSON hỏng nên ở đây không lặp lại.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.agent.room_steps import obvious_action
from harness.runtime.types import Snapshot, StepContext

def run_agent_step(
    snapshot: Snapshot,
    route: Mapping[str, Any],
    ctx: StepContext,
    llm_tools: Mapping[str, Callable[..., Any]],
) -> dict[str, Any] | None:
    """Tự làm bước hiển nhiên; còn lại gọi đúng 1 lượt model chat."""
    action = obvious_action(snapshot, ctx, bool(route.get("use_visual_decision")))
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
    if not isinstance(parsed, Mapping):
        return None
    # Gọi nhìn kệ ở phòng không có ảnh làm runner kết thúc ván (VISION_FAILED).
    if parsed.get("type") == "visual_triage_shelf" and not route.get("use_visual_decision"):
        return {"type": "wait", "reason": "phòng này không có kệ ảnh, quan sát lại"}
    return dict(parsed)

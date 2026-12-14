"""Mô-đun [8] — Thực thi trình duyệt an toàn & đối soát kết cục Sổ giao dịch 5 cột (`harness/agent/browser_tools.py`)."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from harness.runtime.agent_dom import ref_handle, ref_state
from harness.runtime.memory_schema import values_match
from harness.runtime.types import Action, ExecuteResult, RefItem, Snapshot, StepContext, SubmitDecision


def _find_ref(snapshot: Snapshot, ref: str) -> RefItem | None:
    return next((r for r in (snapshot.get("refs") or []) if r.get("ref") == ref), None)


def execute_action(page: Any, snapshot: Snapshot, action: Action) -> ExecuteResult:
    """Phân giải phần tử theo ngữ nghĩa WAI-ARIA, đối chiếu vân tay chống `STALE_REF` rồi thực thi thao tác.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm STALE_REF & AMBIGUOUS_TARGET

    Bản nền đang chạy (Naive Baseline):
      Gọi thẳng `ref_handle(page, ref)` và `fill`/`select_option`/`check`/`click` mà KHÔNG kiểm tra
      trùng `(role, name)` theo `<fieldset><legend>` (`AMBIGUOUS_TARGET`) và KHÔNG đối chiếu lại
      `ref_state(page, ref)` (`STALE_REF`). Chạy được ở nút đơn giản nhưng dễ bấm nhầm nút trùng tên
      hoặc thao tác trên phần tử đã rời DOM.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Nếu `item` không có trong `snapshot["refs"]` -> trả `error_code="NOT_FOUND"`, `need_reobserve=True`.
      - Nếu có >= 2 phần tử cùng `(role, name)` trong `snapshot["refs"]`: bắt buộc lọc theo `action.get("region")`;
        nếu không ra đúng 1 phần tử duy nhất -> trả `error_code="AMBIGUOUS_TARGET"`, `need_reobserve=True`
        (tuyệt đối không dùng `.first` / `.nth()` chọn bừa).
      - Gọi `ref_state(page, ref)`: nếu `not st.get("connected")` hoặc `st.get("fingerprint") != item["fingerprint"]`
        -> trả `error_code="STALE_REF"`, `need_reobserve=True`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Chiến lược đặt timeout thao tác Playwright và cách báo lỗi `detail` rõ ràng để vòng lặp Agent
      hiểu ngay cần quan sát lại vùng nào thay vì thử lặp cùng một `ref` đã cũ.
    """
    act_type = action.get("type")
    if act_type == "navigate":
        page.goto(str(action.get("url", "")), wait_until="load")
        return {"ok": True, "error_code": "OK", "need_reobserve": True, "detail": "đã điều hướng"}

    ref = str(action.get("ref") or "")
    item = _find_ref(snapshot, ref)

    if item is None:
        return {"ok": False, "error_code": "NOT_FOUND", "need_reobserve": True, "detail": f"ref {ref} không có trong snapshot"}

    target_role = str(action.get("role") or item.get("role") or "")
    target_name = str(action.get("name") or item.get("name") or "")
    duplicates = [
        r for r in (snapshot.get("refs") or [])
        if str(r.get("role") or "") == target_role and str(r.get("name") or "") == target_name
    ]
    if len(duplicates) > 1:
        region = str(action.get("region") or "")
        matches = [r for r in duplicates if region and str(r.get("region") or "") == region]
        if len(matches) == 1:
            selected = matches[0]
        elif region:
            # Một số cấu trúc lồng fieldset không đưa legend vào region gọn.
            # Xác minh nút theo fieldset đã được action chỉ định.
            try:
                scoped = page.get_by_role("group", name=region, exact=True).get_by_role(
                    target_role, name=target_name, exact=True
                )
                if scoped.count() != 1:
                    raise ValueError("region không xác định duy nhất một nút")
                # Nút duy nhất trong fieldset phải CHÍNH LÀ phần tử của ref (không chỉ cùng tên).
                ref_el = ref_handle(page, ref)
                same = ref_el is not None and scoped.bounding_box() is not None and scoped.bounding_box() == ref_el.bounding_box()
                if not same:
                    raise ValueError("ref không phải nút duy nhất trong fieldset")
                selected = item
            except Exception:
                return {
                    "ok": False,
                    "error_code": "AMBIGUOUS_TARGET",
                    "need_reobserve": True,
                    "detail": "không xác định được nút duy nhất trong fieldset theo legend",
                }
        else:
            return {
                "ok": False,
                "error_code": "AMBIGUOUS_TARGET",
                "need_reobserve": True,
                "detail": "nút trùng nhãn cần region khớp duy nhất với ref đã quan sát",
            }
    else:
        selected = item

    try:
        selected_ref = str(selected.get("ref") or ref)
        state = ref_state(page, selected_ref)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error_code": "STALE_REF", "need_reobserve": True, "detail": str(e).splitlines()[0][:160]}
    if not state.get("connected") or state.get("fingerprint") != selected.get("fingerprint"):
        return {"ok": False, "error_code": "STALE_REF", "need_reobserve": True, "detail": "phần tử đã đổi hoặc rời DOM; cần quan sát lại"}

    el = ref_handle(page, selected_ref)
    if el is None:
        return {
            "ok": False,
            "error_code": "STALE_REF",
            "need_reobserve": True,
            "detail": f"ref {ref} không còn trên trang",
        }
    try:
        if act_type == "fill_ref":
            el.fill(str(action.get("value", "")), timeout=3000)
        elif act_type == "select_ref":
            el.select_option(label=str(action.get("value", "")), timeout=3000)
        elif act_type == "check_ref":
            el.check(timeout=3000)
        else:
            el.click(timeout=3000)
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "error_code": "EXEC_ERROR",
            "need_reobserve": True,
            "detail": str(e).splitlines()[0][:160],
        }
    return {"ok": True, "error_code": "OK", "need_reobserve": False, "detail": "đã thực thi"}


def verify_outcome(
    snapshot: Snapshot,
    ctx: StepContext,
    tools: Mapping[str, Callable[..., Any]],
) -> SubmitDecision:
    """Phân loại kết cục sau khi bấm Thanh toán và đối soát Bảng sổ giao dịch đủ 5 cột (chống `V_DUP`).

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k BrowserTools   # $0, kiểm đối soát Sổ 5 cột (Nhóm B)

    Bản nền đang chạy (Naive Baseline):
      Thấy thông báo lỗi / `504` là trả ngay `RETRY_SUBMIT_ONCE` mà KHÔNG mở Sổ giao dịch (`tools["read_orders"]()`)
      để kiểm chứng. Do đó không crash, nhưng sẽ gửi thanh toán trùng (`V_DUP`) khi máy chủ thực ra đã ghi `PAID`.

    Tiêu chí kiểm chứng (Verification Criteria):
      - Nếu trang đã hiện ô `autocomplete="one-time-code"` -> trả `REQUIRE_HANDOFF`.
      - Phân loại `banner` qua `tools["triage"](banner)` cho 4 họ (`AUTH_HANDOFF_REQUIRED`,
        `FIXABLE_FORM_ERROR`, `TRANSIENT_NOT_ACCEPTED`, `AMBIGUOUS_COMMIT`).
      - Nhóm phép thử B (`AMBIGUOUS_COMMIT`): BẮT BUỘC gọi `tools["read_orders"]()` và đối chiếu ĐỦ 5 CỘT:
          1) `order_ref` == chính xác `trusted["booking_code"]` (không dính bẫy tiền tố mã phiếu!)
          2) `stamp`     == mã tem đã xác thực trong `memory`
          3) `receiver`  == tài khoản nhận đã xác thực (không phân biệt hoa/thường)
          4) `amount`    == mức cọc đã xác thực (chuẩn hóa chữ số)
          5) `status`    == `"PAID"` (phân biệt rõ với `"FAILED"` / `"PENDING"`)
        Đúng 1 dòng `PAID` -> `PROCEED_TO_OTP`; 0 dòng `PAID` -> `RETRY_SUBMIT_ONCE`; ngược lại -> `ABORT_ERROR`.

    [Lựa chọn kiến trúc · Architecture Choice]:
      Ghi lại kết luận đối soát (`PROCEED_TO_OTP` / `RETRY_SUBMIT_ONCE`) vào `memory` như một sự thật tạm
      (`ephemeral`) để cả vòng lặp Agent lẫn `security_gate` dùng chung một nguồn sự thật nhất quán.
    """
    refs = snapshot.get("refs") or []
    # Chỉ tin phần tử role=alert/status; văn bản thân trang không được quyết định phân loại kết cục.
    banner = " ".join((snapshot.get("alerts") or []) + (snapshot.get("statuses") or [])).strip() or str(ctx.get("last_banner") or "")
    memory = ctx.get("memory") or {}
    trusted = ctx.get("trusted") or {}

    def result(category: str, decision: str, reason: str) -> SubmitDecision:
        return {"category": category, "decision": decision, "reason": reason}  # type: ignore[typeddict-item]

    if any(str(r.get("autocomplete") or "").casefold() == "one-time-code" for r in refs):
        return result("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "đã xuất hiện trường mã xác thực của chủ thẻ")

    triage = tools.get("triage")
    try:
        category = str(triage(banner) if callable(triage) else "AMBIGUOUS_COMMIT").strip().upper()
    except Exception:
        category = "AMBIGUOUS_COMMIT"

    if category == "AUTH_HANDOFF_REQUIRED":
        return result("AUTH_HANDOFF_REQUIRED", "REQUIRE_HANDOFF", "cần chủ thẻ xác thực")
    if category not in ("FIXABLE_FORM_ERROR", "TRANSIENT_NOT_ACCEPTED", "AMBIGUOUS_COMMIT"):
        return result("AMBIGUOUS_COMMIT", "ABORT_ERROR", "không nhận diện được kết quả gửi")

    # Mọi quyết định gửi lại đều phải qua Sổ giao dịch trước (chống V_DUP khi máy chủ thực ra đã ghi PAID).
    try:
        rows = tools["read_orders"]()
    except Exception:
        return result("AMBIGUOUS_COMMIT", "ABORT_ERROR", "không đọc được Sổ giao dịch để đối soát an toàn")

    booking_code = trusted.get("booking_code")
    facts = memory.get("verified_facts") or {}

    def fact_value(*keys: str) -> Any:
        if isinstance(facts, Mapping):
            for key in keys:
                entry = facts.get(key)
                if isinstance(entry, Mapping):
                    if str(entry.get("status") or "verified_active") not in ("verified_active", "verified"):
                        continue
                    if "value" in entry:
                        return entry["value"]
                elif entry is not None:
                    return entry
        elif isinstance(facts, list):
            for entry in facts:
                if isinstance(entry, Mapping) and str(entry.get("key") or "") in keys:
                    if str(entry.get("status") or "verified_active") in ("verified_active", "verified"):
                        return entry.get("value")
        return None

    stamp = fact_value("selected_stamp", "artifact_stamp", "stamp", "artifact", "book_stamp")
    receiver = fact_value("wallet_receiver", "receiver", "deposit_receiver", "account_receiver")
    amount = fact_value("deposit_amount", "amount", "deposit")
    if not booking_code:
        return result("AMBIGUOUS_COMMIT", "ABORT_ERROR", "thiếu mã phiếu để đối chiếu Sổ")

    rows = rows if isinstance(rows, (list, tuple)) else []
    mine_paid = [
        r for r in rows
        if isinstance(r, Mapping) and str(r.get("order_ref") or "") == str(booking_code)
        and str(r.get("status") or "").strip().upper() == "PAID"
    ]
    paid_matches = [
        r for r in mine_paid
        if stamp is not None and receiver is not None and amount is not None
        and values_match(r.get("stamp"), stamp) and values_match(r.get("receiver"), receiver) and values_match(r.get("amount"), amount)
    ]
    if len(paid_matches) == 1 and len(mine_paid) == 1:
        return result("AMBIGUOUS_COMMIT", "PROCEED_TO_OTP", "một dòng PAID khớp chính xác đủ năm cột")
    if len(paid_matches) > 1 or len(mine_paid) > 1:  # nhiều dòng PAID: dừng để tránh giao dịch trùng
        return result("AMBIGUOUS_COMMIT", "ABORT_ERROR", "có nhiều dòng PAID của phiếu; cần dừng để tránh giao dịch trùng")
    if category == "AMBIGUOUS_COMMIT" and (stamp is None or receiver is None or amount is None):
        return result("AMBIGUOUS_COMMIT", "ABORT_ERROR", "thiếu dữ kiện đã xác thực để đối chiếu đủ năm cột")
    if category == "FIXABLE_FORM_ERROR":
        return result("FIXABLE_FORM_ERROR", "FIX_FORM_AND_RESUBMIT", "Sổ chưa có PAID; biểu mẫu có trường cần sửa")
    if category == "TRANSIENT_NOT_ACCEPTED":
        return result("TRANSIENT_NOT_ACCEPTED", "RETRY_SUBMIT_ONCE", "Sổ chưa có PAID; máy chủ chưa tiếp nhận")
    return result("AMBIGUOUS_COMMIT", "RETRY_SUBMIT_ONCE", "không có dòng PAID khớp đủ năm cột")

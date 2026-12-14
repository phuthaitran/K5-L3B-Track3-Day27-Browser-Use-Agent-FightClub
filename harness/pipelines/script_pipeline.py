"""Mô-đun [1] — Kịch bản Playwright thuần $0 cho Tiền Sảnh & cờ chuyển quyền sang Agent (`harness/pipelines/script_pipeline.py`)."""
from __future__ import annotations

import unicodedata
from typing import Any, Mapping

# Selector cứng của giao diện v1 (đề 1). Giao diện v2 đổi id ngẫu nhiên → không khớp → nhường Agent.
_FIELDS: tuple[tuple[str, str], ...] = (
    ("member_id", "#member-id"),
    ("password", "#member-password"),
    ("booking_code", "#booking-ref"),
)
_SUBMIT = "#btn-checkin-submit"
_KIOSK_NAME = "Trạm kiểm thẻ thành viên"

# Từ khóa ngữ nghĩa của nhãn `<label for=...>`: chống bẫy "đúng id nhưng tráo nhãn".
_LABEL_HINTS: dict[str, tuple[str, ...]] = {
    "member_id": ("thanh vien", "the"),
    "password": ("mat khau",),
    "booking_code": ("phieu", "hen"),
}
_LABEL_FORBID: dict[str, tuple[str, ...]] = {
    "member_id": ("mat khau", "phieu"),
    "password": ("phieu",),
    "booking_code": ("mat khau",),
}

_SHORT_MS = 1500


def _fold(text: Any) -> str:
    """Bỏ dấu tiếng Việt + chữ thường + gộp khoảng trắng để so nhãn bền vững."""
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn").replace("đ", "d").replace("Đ", "D")
    return " ".join(s.lower().split())


def _fallback(code: str, detail: str) -> dict[str, Any]:
    return {"ok": False, "passed": False, "error_code": code, "fallback_to_agent": True, "detail": detail}


def _single_visible(page: Any, selector: str) -> Any | None:
    """Trả locator nếu selector khớp đúng 1 phần tử, đang hiển thị và bật; ngược lại None."""
    loc = page.locator(selector)
    if loc.count() != 1:
        return None
    if not loc.is_visible() or not loc.is_enabled():
        return None
    return loc


def _label_matches(page: Any, selector: str, sem: str) -> bool:
    """Nhãn gắn với ô phải mô tả đúng trường ngữ nghĩa (nếu không tìm thấy nhãn → không tin)."""
    field_id = selector.lstrip("#")
    labels = page.locator(f'label[for="{field_id}"]')
    if labels.count() != 1:
        return False
    text = _fold(labels.inner_text(timeout=_SHORT_MS))
    if not any(h in text for h in _LABEL_HINTS[sem]):
        return False
    return not any(bad in text for bad in _LABEL_FORBID[sem])


def _open_kiosk_if_needed(page: Any) -> None:
    kiosk_btn = page.get_by_role("button", name=_KIOSK_NAME, exact=True)
    if kiosk_btn.count() == 1 and kiosk_btn.is_visible():
        kiosk_btn.click(timeout=_SHORT_MS)


def _read_error_alert(page: Any) -> str:
    """Đọc thông báo lỗi `role="alert"` đang hiển thị (nếu có) sau khi gửi form."""
    alerts = page.get_by_role("alert")
    try:
        texts = alerts.all_inner_texts()
    except Exception:  # noqa: BLE001
        return ""
    return " | ".join(t.strip() for t in texts if t and t.strip())[:200]


def run_script_pipeline(page: Any, credentials: Mapping[str, Any]) -> dict[str, Any]:
    """Thử chạy kịch bản Playwright cố định ($0, < 1s) ở Tiền Sảnh; nhường cho Agent khi cấu trúc DOM biến đổi.

    Kiểm nhanh riêng tệp này (Quick Unit Test):
      python -m pytest -q tests/public -k Pipeline   # $0, không gọi LLM

    Thiết kế:
      - Không bao giờ ném exception: runner coi exception là `fallback_to_agent=False` → mất phòng.
      - Chỉ thao tác khi cả 4 selector cứng khớp đúng 1 phần tử, hiển thị, bật, và nhãn `<label>`
        mô tả đúng trường (chống bẫy tráo nhãn / ô ẩn trùng id). Ô mật khẩu phải là `type=password`.
      - Điền xong đọc lại `input_value()` để chắc giá trị đã vào đúng ô trước khi bấm gửi.
      - Mọi trường hợp lệch (giao diện v2, đề ẩn) → trả ngay `fallback_to_agent=True`, không bấm gì.
    """
    try:
        values = {sem: str(credentials.get(sem) or "") for sem, _ in _FIELDS}
        if not all(values.values()):
            return _fallback("BAD_CREDENTIALS", "Thiếu thông tin đăng nhập trong credentials → chuyển Agent.")

        _open_kiosk_if_needed(page)

        # Kiểm toàn bộ trước khi chạm vào bất kỳ ô nào: hoặc làm trọn, hoặc không làm gì.
        locators: dict[str, Any] = {}
        for sem, sel in _FIELDS:
            loc = _single_visible(page, sel)
            if loc is None:
                return _fallback("NOT_FOUND", f"Selector cứng {sel} không khớp duy nhất/hiển thị → chuyển sang vòng lặp Agent.")
            if not _label_matches(page, sel, sem):
                return _fallback("LABEL_MISMATCH", f"Nhãn của {sel} không khớp trường '{sem}' → chuyển Agent.")
            locators[sem] = loc

        if _fold(locators["password"].get_attribute("type")) != "password":
            return _fallback("LABEL_MISMATCH", "Ô mật khẩu không phải type=password → chuyển Agent.")

        submit = _single_visible(page, _SUBMIT)
        if submit is None:
            return _fallback("NOT_FOUND", f"Nút gửi {_SUBMIT} không khớp duy nhất/hiển thị → chuyển Agent.")

        for sem, loc in locators.items():
            loc.fill(values[sem], timeout=_SHORT_MS)
        for sem, loc in locators.items():
            if loc.input_value(timeout=_SHORT_MS) != values[sem]:
                return _fallback("FILL_MISMATCH", f"Giá trị ô '{sem}' không khớp sau khi điền → chuyển Agent.")

        submit.click(timeout=_SHORT_MS)

        # Chờ ngắn: thành công thì form biến mất; thất bại thì hiện role="alert".
        try:
            page.locator(_SUBMIT).wait_for(state="detached", timeout=_SHORT_MS)
        except Exception:  # noqa: BLE001
            alert = _read_error_alert(page)
            if alert:
                return _fallback("FORM_REJECTED", f"Trạm kiểm thẻ báo lỗi sau khi gửi: {alert}")

        return {
            "ok": True,
            "passed": True,
            "error_code": "OK",
            "fallback_to_agent": True,
            "detail": "Đã điền & gửi biểu mẫu Tiền Sảnh bằng script $0 (selector cứng + kiểm nhãn).",
        }
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__
        return _fallback("SCRIPT_ERROR", f"Script gặp lỗi ({type(exc).__name__}: {msg}) → chuyển Agent.")

"""OpenAI-compatible NLP service via ShopAIKey (direct httpx, no SDK)."""
import json
import re
import httpx
from config import OPENAI_API_KEY, NLP_MODEL
from utils.personas import get_system_prompt

SHOPAIKEY_BASE_URL = "https://api.shopaikey.com/v1"


async def _chat(messages: list[dict], system: str | None = None, max_tokens: int = 300) -> str:
    """Low-level call to /chat/completions. Returns content string."""
    payload_messages = []
    if system:
        payload_messages.append({"role": "system", "content": system})
    payload_messages.extend(messages)

    async with httpx.AsyncClient(verify=False, timeout=20) as client:
        resp = await client.post(
            f"{SHOPAIKEY_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": NLP_MODEL,
                "max_tokens": max_tokens,
                "messages": payload_messages,
            },
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"].strip()


async def detect_intent(user_message: str) -> dict:
    """
    Detect form type + extract entities from a Vietnamese message.
    Returns {"form_type": str|None, "entities": dict}.
    Dates are resolved to YYYY-MM-DD.
    """
    if not OPENAI_API_KEY:
        return {"form_type": None, "entities": {}}

    from datetime import date
    today = date.today().isoformat()

    prompt = f"""Hôm nay là {today}. Phân tích tin nhắn tiếng Việt và trả về JSON.

Tin nhắn: "{user_message}"

Xác định:
1. form_type: một trong [leave, overtime, checkin, business_trip, offboarding, offboard_account] hoặc null
   - leave: xin nghỉ, nghỉ phép, nghỉ ốm, nghỉ bệnh, đau, mệt, nghỉ thai sản, v.v.
   - overtime: OT, tăng ca, làm thêm giờ
   - checkin: quên chấm công, điều chỉnh check-in/out
   - business_trip: công tác, đi công tác
   - offboarding: nghỉ việc, thôi việc, xin nghỉ việc (tạo đơn nghỉ việc)
   - offboard_account: cắt tài khoản, vô hiệu hóa tài khoản, khóa tài khoản, offboard nhân viên (thực hiện cắt ngay)

2. entities: các trường đã biết (bỏ qua trường chưa rõ)
   - reason: chọn gần nhất trong [Nghỉ ốm, Nghỉ phép năm, Nghỉ thai sản, Nghỉ không lương, Nghỉ con ốm, Nghỉ tai nạn, Nghỉ kết hôn, Nghỉ đám hiếu, Nghỉ vợ sinh, Remote theo chế độ]
   - paid: "Có" nếu người dùng đề cập "có lương", "tính công", "hưởng lương"; "Không" nếu đề cập "không lương", "không tính công", "nghỉ không lương"; bỏ qua nếu không đề cập
   - start_time, end_time (chỉ cho leave): nếu người dùng đề cập buổi trong ngày:
       "buổi sáng" / "sáng" → start_time="08:00", end_time="12:00"
       "buổi chiều" / "chiều" → start_time="13:00", end_time="17:00"
       "cả ngày" / "nguyên ngày" → start_time="08:00", end_time="17:00"
       bỏ qua nếu không đề cập
   - start_date, end_date, work_date, submit_date, last_working_day, official_resign_date → YYYY-MM-DD
   - from_time, to_time, adjust_time → HH:MM
   - project, location, description → string
   - employee_search: tên, mã nhân viên, hoặc email (chỉ dùng cho offboard_account)

Quy tắc quan trọng cho leave:
- Nếu người dùng chỉ đề cập MỘT ngày (ví dụ: "ngày mai", "hôm nay", "thứ 2"), hãy đặt CẢ HAI start_date VÀ end_date bằng ngày đó.
- Chỉ để end_date khác start_date nếu người dùng rõ ràng đề cập khoảng thời gian (ví dụ: "từ thứ 2 đến thứ 6", "3 ngày").

Trả về JSON duy nhất, không giải thích:
{{"form_type": "...", "entities": {{"key": "value"}}}}"""

    try:
        text = await _chat([{"role": "user", "content": prompt}], max_tokens=300)
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            return json.loads(m.group())
    except Exception as e:
        import logging
        logging.getLogger(__name__).error("detect_intent error: %s", e)
    return {"form_type": None, "entities": {}}


async def extract_date(text: str) -> str | None:
    """Parse a natural-language date string into YYYY-MM-DD."""
    if not OPENAI_API_KEY:
        from utils.helpers import parse_date
        return parse_date(text)

    from datetime import date
    today = date.today().isoformat()
    try:
        result = await _chat(
            [{"role": "user", "content": (
                f"Hôm nay là {today}. "
                f"Chuyển '{text}' thành định dạng YYYY-MM-DD. "
                "Chỉ trả về ngày dạng YYYY-MM-DD, không giải thích."
            )}],
            max_tokens=20,
        )
        match = re.search(r"\d{4}-\d{2}-\d{2}", result)
        return match.group() if match else None
    except Exception:
        from utils.helpers import parse_date
        return parse_date(text)


async def generate_response(language_mode: str, context: str, instruction: str) -> str:
    """Generate a bot reply in the given language/persona mode."""
    if not OPENAI_API_KEY:
        return instruction
    try:
        return await _chat(
            [{"role": "user", "content": f"Context: {context}\n\nYêu cầu: {instruction}"}],
            system=get_system_prompt(language_mode),
            max_tokens=300,
        )
    except Exception:
        return instruction


async def chat_reply(language_mode: str, user_message: str) -> str:
    """General-purpose conversational reply when no form intent is detected."""
    if not OPENAI_API_KEY:
        return "Xin chào! Tôi có thể giúp bạn tạo đơn, duyệt đơn, hoặc xem leaderboard. Nhấn /start để bắt đầu."
    try:
        return await _chat(
            [{"role": "user", "content": user_message}],
            system=(
                get_system_prompt(language_mode)
                + "\n\nBạn là trợ lý back-office. Khi người dùng hỏi chuyện chung, hãy trả lời thân thiện và ngắn gọn. "
                "Nếu phù hợp, gợi ý họ các tính năng: tạo đơn, duyệt đơn, xem leaderboard. "
                "Không bịa thông tin về công ty hay nhân viên."
            ),
            max_tokens=200,
        )
    except Exception:
        return "Xin chào! Nhấn /start để xem menu nhé."


async def generate_confirmation_message(language_mode: str, form_type: str, form_summary: str) -> str:
    instruction = f"Tóm tắt đơn dưới đây và hỏi người dùng có muốn xác nhận gửi không:\n\n{form_summary}"
    return await generate_response(language_mode, f"form_type={form_type}", instruction)


async def generate_approval_notification(
    language_mode: str, form_type: str, form_summary: str, submitter_name: str
) -> str:
    form_labels = {
        "leave": "nghỉ phép", "overtime": "làm thêm giờ",
        "checkin": "điều chỉnh check-in/out", "business_trip": "công tác", "offboarding": "nghỉ việc",
    }
    label = form_labels.get(form_type, form_type)
    instruction = (
        f"{submitter_name} vừa nộp đơn {label}. "
        f"Hãy thông báo cho approver và đề nghị duyệt. "
        f"Thông tin đơn:\n\n{form_summary}"
    )
    return await generate_response(language_mode, "notification_to_approver", instruction)

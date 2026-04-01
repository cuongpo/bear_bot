"""
Unified form handler.

Flow:
  menu_create → SELECT form_type (inline kb) → COLLECT fields one-by-one
  → CONFIRM (summary + optional AI image) → SUBMIT to real ERP API
"""
import logging
from datetime import datetime, timedelta

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from utils.form_definitions import FORMS
from utils.keyboards import (
    form_type_keyboard,
    choices_keyboard,
    confirm_keyboard,
    regen_image_keyboard,
    main_menu_keyboard,
)
from utils.helpers import parse_date, parse_time, format_request_summary, format_date_vn
from services import erp_service, claude_service, image_service
import database
from erp_client import ERPClient, AuthenticationError, APIError

logger = logging.getLogger(__name__)

VIETNAM_UTC_OFFSET = timedelta(hours=7)


# ── Menu entry ─────────────────────────────────────────────────────────────────

async def show_form_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text(
        "📝 *Tạo đơn mới*\n\nChọn loại đơn bạn muốn tạo:",
        parse_mode="Markdown",
        reply_markup=form_type_keyboard(),
    )


# ── Form type selected ─────────────────────────────────────────────────────────

async def start_form(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    form_type = query.data.replace("form_", "")
    form_def = FORMS.get(form_type)
    if not form_def:
        await query.edit_message_text("❌ Loại đơn không hợp lệ.")
        return

    # Check ERP session
    chat_id = query.from_user.id
    session = await database.get_session(chat_id)
    if not session:
        await query.edit_message_text(
            "⚠️ Bạn chưa đăng nhập ERP.\nDùng /login để đăng nhập trước.",
        )
        return

    context.user_data["form_type"] = form_type
    context.user_data["field_index"] = 0
    context.user_data["in_form"] = True
    client = ERPClient(chat_id)
    context.user_data["erp_client"] = client

    # For leave forms, fetch live leave types from ERP and cache name→id map
    if form_type == "leave":
        try:
            leave_types = await client.get_leave_types()
            # Map name → id for payload building; also update form choices to live names
            leave_type_map = {lt["name"]: lt["code"] for lt in leave_types}
            context.user_data["leave_type_map"] = leave_type_map
            # Overwrite hardcoded choices with live names so they always match
            FORMS["leave"]["fields"][0]["choices"] = list(leave_type_map.keys())
        except Exception as e:
            logger.warning("Could not fetch leave types: %s", e)
            context.user_data["leave_type_map"] = {}

    # Pre-fill default approvers so those fields are auto-skipped
    form_data = {}
    defaults = await database.get_default_approvers(chat_id)
    if defaults.get("approver1_id"):
        form_data["approver1"] = defaults["approver1_name"] or defaults["approver1_id"]
        context.user_data["approver1_id"] = defaults["approver1_id"]
    if defaults.get("approver2_id"):
        form_data["approver2"] = defaults["approver2_name"] or defaults["approver2_id"]
        context.user_data["approver2_id"] = defaults["approver2_id"]
    else:
        form_data["approver2"] = None  # auto-skip optional field

    context.user_data["form_data"] = form_data
    await _ask_field(update, context, edit=True)


# ── ERP Approver keyboard ─────────────────────────────────────────────────────

def _approver_name(a: dict) -> str:
    return (
        a.get("fullName")
        or f"{a.get('firstName', '')} {a.get('lastName', '')}".strip()
        or a.get("email", str(a.get("id", "?")))
    )


def _erp_approver_keyboard(approvers: list, optional: bool = False) -> InlineKeyboardMarkup:
    rows = []
    for a in approvers:
        name = _approver_name(a)
        rows.append([InlineKeyboardButton(name, callback_data=f"approver:{a['id']}")])
    if optional:
        rows.append([InlineKeyboardButton("⏭️ Bỏ qua", callback_data="approver:skip")])
    return InlineKeyboardMarkup(rows)


# ── Ask next field ─────────────────────────────────────────────────────────────

async def _ask_field(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False) -> None:
    form_type = context.user_data["form_type"]
    form_def = FORMS[form_type]
    fields = form_def["fields"]

    # Advance past already-filled or auto-skipped fields
    idx = context.user_data["field_index"]
    while idx < len(fields):
        field = fields[idx]
        key = field["key"]
        val = context.user_data["form_data"].get(key)
        if val is not None and val != "":
            idx += 1
        elif field["type"] in ("text_optional", "approver_optional"):
            # Auto-skip optional fields already resolved (None = skip)
            context.user_data["form_data"][key] = None
            idx += 1
        else:
            break
    context.user_data["field_index"] = idx

    if idx >= len(fields):
        await _show_confirmation(update, context, edit=False)
        return

    field = fields[idx]
    f_type = field["type"]
    label = field["label"]
    hint = field.get("hint", "")
    lang_mode = await erp_service.get_language_mode(update.effective_user.id)

    question = f"*{label}*"
    if hint:
        question += f"\n_{hint}_"

    markup = None

    if f_type == "choice":
        markup = choices_keyboard(field["choices"])
        context.user_data["_current_choices"] = field["choices"]
        question = f"📋 *{label}*\n\nChọn một trong các lựa chọn:"
    elif f_type in ("approver", "approver_optional"):
        client: ERPClient = context.user_data.get("erp_client")
        approvers = []
        if client:
            try:
                approvers = await client.get_potential_approvers()
            except Exception as e:
                logger.warning("Could not fetch ERP approvers: %s", e)
        markup = _erp_approver_keyboard(approvers, optional=(f_type == "approver_optional"))
        # Cache for callback use
        context.user_data["_approvers_cache"] = approvers
        question = f"👤 *{label}*\n\nChọn người duyệt:"
    elif f_type == "date":
        question = f"📅 *{label}*\n\n{hint or 'Nhập ngày (VD: 01/04/2026 hoặc ngày mai)'}"
    elif f_type == "time":
        question = f"🕐 *{label}*\n\n{hint or 'Nhập giờ (VD: 18:00)'}"
    elif f_type in ("text", "text_optional"):
        question = f"✏️ *{label}*\n\n{hint or 'Nhập nội dung'}"

    # Progress indicator
    total = len(fields)
    progress = f"_{idx + 1}/{total}_  "
    full_q = progress + question

    send_fn = (
        update.callback_query.edit_message_text
        if edit and update.callback_query
        else (
            update.callback_query.message.reply_text
            if update.callback_query
            else update.message.reply_text
        )
    )

    await send_fn(
        full_q,
        parse_mode="Markdown",
        reply_markup=markup,
    )


# ── Handle text input during form ─────────────────────────────────────────────

async def handle_form_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.user_data.get("in_form"):
        # Try NLP intent detection
        await _handle_nlp_intent(update, context)
        return

    idx = context.user_data["field_index"]
    form_type = context.user_data["form_type"]
    fields = FORMS[form_type]["fields"]

    if idx >= len(fields):
        # Already at confirmation screen — ignore stray text
        await update.message.reply_text("⏳ Vui lòng nhấn nút để xác nhận hoặc hủy đơn.")
        return

    field = fields[idx]
    f_type = field["type"]
    raw = update.message.text or context.user_data.pop("_voice_text", None)
    if not raw:
        return
    text = raw.strip()

    if text.lower() in ("/cancel", "hủy", "cancel"):
        await _cancel_form(update, context)
        return

    value = None
    error = None

    if f_type == "date":
        # Try local parser first, then Claude
        value = parse_date(text)
        if not value:
            value = await claude_service.extract_date(text)
        if not value:
            error = f"❌ Không hiểu ngày '{text}'. Hãy nhập dạng dd/mm/yyyy."
    elif f_type == "time":
        value = parse_time(text)
        if not value:
            error = f"❌ Không hiểu giờ '{text}'. Hãy nhập dạng HH:MM (VD: 18:00)."
    elif f_type in ("text", "text_optional"):
        if text == "-" and f_type == "text_optional":
            value = None  # optional, skip
        else:
            value = text
    elif f_type == "choice":
        # Shouldn't reach here via text normally, accept it anyway
        value = text
    else:
        value = text

    if error:
        await update.message.reply_text(error, parse_mode="Markdown")
        return

    # Store and advance
    context.user_data["form_data"][field["key"]] = value
    context.user_data["field_index"] += 1
    await _ask_field(update, context, edit=False)


# ── Handle callback during form ────────────────────────────────────────────────

async def handle_form_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data

    if not context.user_data.get("in_form"):
        return

    # confirm: callbacks don't need the current field — handle them first
    if data.startswith("confirm:"):
        action = data.split(":", 1)[1]
        if action == "yes":
            await _submit_form(update, context)
        elif action == "cancel":
            await _cancel_form(update, context)
        elif action == "gen_image":
            await _generate_and_show_image(update, context)
        elif action == "regen_image":
            await _generate_and_show_image(update, context, regen=True)
        return

    idx = context.user_data["field_index"]
    form_type = context.user_data["form_type"]
    fields = FORMS[form_type]["fields"]
    if idx >= len(fields):
        return
    field = fields[idx]

    if data.startswith("choice:"):
        raw = data.split(":", 1)[1]
        # raw is an index into _current_choices
        choices = context.user_data.get("_current_choices", [])
        try:
            value = choices[int(raw)]
        except (ValueError, IndexError):
            value = raw  # fallback: use raw value as-is
        context.user_data["form_data"][field["key"]] = value
        context.user_data["field_index"] += 1
        await _ask_field(update, context, edit=False)

    elif data.startswith("approver:"):
        raw = data.split(":", 1)[1]
        if raw == "skip":
            context.user_data["form_data"][field["key"]] = None
        else:
            approver_id = raw  # ERP UUID string
            # Find display name from cache
            cache = context.user_data.get("_approvers_cache", [])
            approver = next((a for a in cache if str(a.get("id")) == approver_id), None)
            name = _approver_name(approver) if approver else approver_id
            context.user_data["form_data"][field["key"]] = name
            # Store ERP UUID for payload building
            if field["key"] == "approver1":
                context.user_data["approver1_id"] = approver_id
            elif field["key"] == "approver2":
                context.user_data["approver2_id"] = approver_id
        context.user_data["field_index"] += 1
        await _ask_field(update, context, edit=False)


# ── Confirmation screen ────────────────────────────────────────────────────────

async def _show_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE, edit: bool = False) -> None:
    form_type = context.user_data["form_type"]
    form_data = context.user_data["form_data"]

    session = await database.get_session(update.effective_chat.id)
    submitter_name = session.get("full_name") if session else update.effective_user.full_name

    summary = format_request_summary(form_type, form_data, submitter_name)
    text = f"📋 *Xác nhận thông tin đơn*\n\n{summary}\n\n_Kiểm tra lại và xác nhận gửi đơn._"

    send_fn = (
        update.callback_query.message.reply_text
        if update.callback_query
        else update.message.reply_text
    )

    await send_fn(
        text,
        parse_mode="Markdown",
        reply_markup=confirm_keyboard(show_image_btn=True),
    )


# ── AI Image generation ────────────────────────────────────────────────────────

async def _generate_and_show_image(
    update: Update, context: ContextTypes.DEFAULT_TYPE, regen: bool = False
) -> None:
    query = update.callback_query
    await query.edit_message_reply_markup(reply_markup=None)

    msg = await query.message.reply_text("🎨 Đang tạo ảnh AI minh hoạ... ⏳")

    form_type = context.user_data["form_type"]
    form_data = context.user_data["form_data"]

    url = await image_service.generate_image(form_type, form_data)

    try:
        await msg.delete()
    except Exception:
        pass

    if url:
        session = await database.get_session(update.effective_chat.id)
        submitter_name = session.get("full_name") if session else update.effective_user.full_name
        caption = (
            format_request_summary(form_type, form_data, submitter_name)
            + f"\n\n{image_service.DISCLAIMER}"
        )
        await query.message.reply_photo(
            photo=url,
            caption=caption,
            parse_mode="Markdown",
            reply_markup=regen_image_keyboard(),
        )
    else:
        await query.message.reply_text(
            "❌ Không thể tạo ảnh. Vẫn tiếp tục gửi đơn?",
            reply_markup=confirm_keyboard(show_image_btn=False),
        )


# ── Submit form ────────────────────────────────────────────────────────────────

def _build_erp_payload(form_type: str, form_data: dict, approver1_id, approver2_id, leave_type_map: dict = None) -> dict:
    """Map form_data fields to the ERP API payload structure."""

    def to_iso_datetime(date_str: str, time_str: str) -> str:
        """Combine YYYY-MM-DD + HH:MM -> ISO UTC (Vietnam time - 7h)."""
        local_dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        utc_dt = local_dt - VIETNAM_UTC_OFFSET
        return utc_dt.strftime("%Y-%m-%dT%H:%M:00.000Z")

    approvers = []
    for idx, aid in enumerate(filter(None, [approver1_id, approver2_id])):
        approvers.append({"approverId": str(aid), "index": idx})

    payload: dict = {"approvers": approvers, "attachmentFileIds": []}

    if form_type == "leave":
        start_iso = to_iso_datetime(form_data["start_date"], form_data.get("start_time", "08:00"))
        end_iso = to_iso_datetime(form_data["end_date"], form_data.get("end_time", "17:00"))
        try:
            s = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
            e = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
            days = max(1, (e.date() - s.date()).days + 1)
        except Exception:
            days = 1
        reason_name = form_data.get("reason", "")
        # Look up the leave type UUID from cached map; fallback to the name itself
        leave_type_id = (leave_type_map or {}).get(reason_name, reason_name)
        payload.update({
            "type": "LEAVE",
            "leaveType": leave_type_id,
            "reason": reason_name,
            "leaveDates": [{"startTime": start_iso, "endTime": end_iso, "days": days}],
        })

    elif form_type == "overtime":
        ot_date = form_data["work_date"]
        start_iso = to_iso_datetime(ot_date, form_data.get("from_time", "18:00"))
        end_iso = to_iso_datetime(ot_date, form_data.get("to_time", "21:00"))
        try:
            s = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
            e = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
            hours = round((e - s).total_seconds() / 3600, 1)
        except Exception:
            hours = 0
        note = form_data.get("description", form_data.get("project", ""))
        payload.update({
            "type": "OVERTIME",
            "reason": note or "Tăng ca",
            "overtimeDetails": [{
                "otDate": ot_date,
                "startTime": start_iso,
                "endTime": end_iso,
                "hours": hours,
                "note": note,
            }],
        })

    elif form_type == "business_trip":
        start_iso = to_iso_datetime(form_data["start_date"], "08:00")
        end_iso = to_iso_datetime(form_data["end_date"], "17:00")
        desc = form_data.get("description", "")
        payload.update({
            "type": "BUSINESS_TRIP",
            "reason": desc or form_data.get("location", "Công tác"),
            "businessTripDetails": {
                "tripType": "DOMESTIC",
                "startTime": start_iso,
                "endTime": end_iso,
                "location": form_data.get("location", ""),
                "reason": "OTHER",
                "transportMethod": "PERSONAL",
                "description": desc,
            },
        })

    elif form_type == "checkin":
        check_iso = to_iso_datetime(form_data["adjust_date"], form_data.get("adjust_time", "08:00"))
        reason = form_data.get("reason", "")
        payload.update({
            "type": "CHECKIN",
            "reason": reason,
            "checkinDetails": [{"checkTime": check_iso, "reason": reason}],
        })

    return payload


async def _submit_form(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.edit_message_reply_markup(reply_markup=None)

    form_type = context.user_data["form_type"]
    form_data = context.user_data["form_data"]
    approver1_id = context.user_data.get("approver1_id")
    approver2_id = context.user_data.get("approver2_id")
    chat_id = query.from_user.id

    # offboarding stays local (no ERP endpoint)
    if form_type == "offboarding":
        req_id = await erp_service.create_request(
            form_type=form_type,
            submitter_telegram_id=chat_id,
            form_data=form_data,
            image_url=None,
        )
        await query.message.reply_text(
            f"✅ *Đơn #{req_id} đã được ghi nhận!*\n\nBộ phận HR sẽ liên hệ bạn sớm.",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
        context.user_data.clear()
        return

    # Validate dates
    if form_type in ("leave", "business_trip"):
        start = form_data.get("start_date")
        end = form_data.get("end_date")
        if start and end and end < start:
            await query.message.reply_text(
                "❌ Ngày kết thúc không được trước ngày bắt đầu!",
                reply_markup=confirm_keyboard(show_image_btn=False),
            )
            return

    if not approver1_id:
        await query.message.reply_text(
            "❌ Vui lòng chọn ít nhất 1 người duyệt.",
            reply_markup=confirm_keyboard(show_image_btn=False),
        )
        return

    processing_msg = await query.message.reply_text("⏳ Đang gửi đơn lên hệ thống ERP...")

    try:
        client: ERPClient = context.user_data.get("erp_client") or ERPClient(chat_id)
        leave_type_map = context.user_data.get("leave_type_map", {})
        payload = _build_erp_payload(form_type, form_data, approver1_id, approver2_id, leave_type_map)
        logger.info("Submitting ERP payload: %s", payload)

        result = await client.create_time_application(payload)
        app_id = result.get("id", "N/A")
        status = result.get("status", "PENDING")
        form_def = FORMS[form_type]

        await processing_msg.edit_text(
            f"✅ *{form_def['title']} đã được gửi thành công!*\n\n"
            f"🆔 Mã đơn: `{app_id}`\n"
            f"📊 Trạng thái: {status}\n\n"
            f"Bạn sẽ nhận thông báo khi đơn được duyệt.",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )

    except AuthenticationError as e:
        await processing_msg.edit_text(f"⚠️ {e}")
    except APIError as e:
        logger.error("ERP API error: %s", e)
        await processing_msg.edit_text(f"❌ {e}", reply_markup=main_menu_keyboard())
    except Exception as e:
        logger.error("Submit form error: %s", e)
        await processing_msg.edit_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())

    context.user_data.clear()



# ── NLP fallback (free text not in a form) ─────────────────────────────────────

async def _handle_nlp_intent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or context.user_data.pop("_voice_text", None)
    if not text:
        return

    # Check for project report intent → create Notion page directly
    from handlers.report import _detect_project_intent
    from services import notion_service
    from erp_client import ERPClient
    import database as _db

    intent, proj_name = _detect_project_intent(text)
    if intent:
        chat_id = update.effective_chat.id
        session = await _db.get_session(chat_id)
        if not session:
            await update.message.reply_text("⚠️ Bạn chưa đăng nhập. Dùng /login.")
            return
        erp_client = ERPClient(chat_id)
        msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
        try:
            from handlers.report import _notion_message, _summary_overview, _summary_detail, _summary_myprojects
            if intent == "myprojects":
                emp_id = session.get("erp_employee_id", "")
                if not emp_id:
                    profile = await erp_client.get_profile()
                    emp_id = (profile.get("profile") or {}).get("id", "")
                projects = await erp_client.get_employee_projects(emp_id)
                name = session.get("full_name", "Bạn")
                url = await notion_service.create_my_projects_report(projects, name)
                await msg.edit_text(
                    _notion_message(_summary_myprojects(projects, name), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
            elif intent == "project_detail":
                projects = await erp_client.get_projects(search=proj_name)
                if not projects:
                    await msg.edit_text(f"❌ Không tìm thấy dự án '{proj_name}'.")
                    return
                project = projects[0]
                members = await erp_client.get_project_members(project["id"])
                url = await notion_service.create_project_detail_report(project, members)
                await msg.edit_text(
                    _notion_message(_summary_detail(project, members), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
            else:  # project_overview
                projects = await erp_client.get_projects()
                url = await notion_service.create_project_overview_report(projects)
                await msg.edit_text(
                    _notion_message(_summary_overview(projects), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
        except Exception as e:
            logger.error("Notion NLP report error: %s", e, exc_info=True)
            await msg.edit_text(f"❌ Lỗi: {e}")
        return

    thinking_msg = await update.message.reply_text("🤔 Đang phân tích yêu cầu...")

    result = await claude_service.detect_intent(text)
    form_type = result.get("form_type")

    await thinking_msg.delete()

    if form_type == "offboard_account":
        from handlers.offboard import offboard_nlp
        employee_search = result.get("entities", {}).get("employee_search", "")
        await offboard_nlp(update, context, employee_search)
        return

    if not form_type or form_type not in FORMS:
        lang_mode = await erp_service.get_language_mode(update.effective_user.id)
        reply = await claude_service.chat_reply(lang_mode, text)
        await update.message.reply_text(reply)
        return

    entities = result.get("entities", {})
    form_def = FORMS[form_type]

    # For leave: if only start_date is given, treat it as a single-day request
    if form_type == "leave" and entities.get("start_date") and not entities.get("end_date"):
        entities["end_date"] = entities["start_date"]

    # For leave: detect paid/unpaid and morning/afternoon/full-day from keywords
    if form_type == "leave":
        txt_lower = text.lower()
        if "paid" not in entities:
            if any(kw in txt_lower for kw in ("không lương", "không tính công", "unpaid")):
                entities["paid"] = "Không"
            elif any(kw in txt_lower for kw in ("có lương", "tính công", "paid")):
                entities["paid"] = "Có"
        if "start_time" not in entities and "end_time" not in entities:
            if any(kw in txt_lower for kw in ("buổi sáng", "sáng nay", "nghỉ sáng")):
                entities["start_time"] = "08:00"
                entities["end_time"] = "12:00"
            elif any(kw in txt_lower for kw in ("buổi chiều", "chiều nay", "nghỉ chiều")):
                entities["start_time"] = "13:00"
                entities["end_time"] = "17:00"
            elif any(kw in txt_lower for kw in ("cả ngày", "nguyên ngày", "cả buổi")):
                entities["start_time"] = "08:00"
                entities["end_time"] = "17:00"

    chat_id = update.effective_chat.id
    client = ERPClient(chat_id)
    context.user_data["form_type"] = form_type
    context.user_data["form_data"] = entities
    context.user_data["field_index"] = 0
    context.user_data["in_form"] = True
    context.user_data["erp_client"] = client

    # Fetch leave type map so submission can use the correct code
    if form_type == "leave":
        try:
            leave_types = await client.get_leave_types()
            context.user_data["leave_type_map"] = {lt["name"]: lt["code"] for lt in leave_types}
            FORMS["leave"]["fields"][0]["choices"] = list(context.user_data["leave_type_map"].keys())
        except Exception as e:
            logger.warning("Could not fetch leave types (NLP path): %s", e)
            context.user_data["leave_type_map"] = {}

    # Pre-fill default approvers
    defaults = await database.get_default_approvers(chat_id)
    if defaults.get("approver1_id") and "approver1" not in entities:
        entities["approver1"] = defaults["approver1_name"] or defaults["approver1_id"]
        context.user_data["approver1_id"] = defaults["approver1_id"]
    if defaults.get("approver2_id") and "approver2" not in entities:
        entities["approver2"] = defaults["approver2_name"] or defaults["approver2_id"]
        context.user_data["approver2_id"] = defaults["approver2_id"]
    elif "approver2" not in entities:
        entities["approver2"] = None

    # Build summary of what was auto-detected
    field_labels = {f["key"]: f["label"] for f in form_def["fields"]}
    detected_lines = []
    for key, val in entities.items():
        if val and key in field_labels:
            from utils.helpers import format_date_vn
            display = format_date_vn(val) if len(str(val)) == 10 and "-" in str(val) else val
            detected_lines.append(f"  ✅ {field_labels[key]}: *{display}*")

    detected_text = "\n".join(detected_lines) if detected_lines else "  _(chưa có thông tin nào)_"

    await update.message.reply_text(
        f"🤖 Tôi hiểu bạn muốn tạo *{form_def['title']}*\n\n"
        f"Đã nhận được:\n{detected_text}\n\n"
        f"Hãy để tôi hỏi thêm thông tin còn thiếu:",
        parse_mode="Markdown",
    )

    await _ask_field(update, context, edit=False)


async def _cancel_form(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    send_fn = (
        update.callback_query.message.reply_text
        if update.callback_query
        else update.message.reply_text
    )
    await send_fn(
        "✅ Đã huỷ tạo đơn.",
        reply_markup=main_menu_keyboard(),
    )

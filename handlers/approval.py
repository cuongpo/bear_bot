"""Approval flow: list, approve, reject via real ERP API."""
import logging
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, Application

import database
from erp_client import ERPClient, AuthenticationError, APIError
from utils.keyboards import main_menu_keyboard

logger = logging.getLogger(__name__)


# ── Formatting helpers ────────────────────────────────────────────────────────

APP_TYPE_LABELS = {
    "LEAVE": "🏖️ Nghỉ phép",
    "OVERTIME": "⏰ Tăng ca",
    "BUSINESS_TRIP": "✈️ Công tác",
    "CHECKIN": "📋 Chấm công",
}

STATUS_LABELS = {
    "PENDING": "🟡 Chờ duyệt",
    "IN_PROGRESS": "🔵 Đang xử lý",
    "APPROVED": "🟢 Đã duyệt",
    "REJECTED": "🔴 Từ chối",
    "COMPLETED": "✅ Hoàn thành",
    "CANCELLED": "⚫ Đã hủy",
}


def _fmt_dt(dt_str: str) -> str:
    if not dt_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        # Convert UTC → Vietnam (+7)
        from datetime import timedelta
        vn_dt = dt + timedelta(hours=7)
        return vn_dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return dt_str


def _fmt_date(dt_str: str) -> str:
    if not dt_str:
        return "N/A"
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        from datetime import timedelta
        vn_dt = dt + timedelta(hours=7)
        return vn_dt.strftime("%d/%m/%Y")
    except Exception:
        return dt_str


def _format_card(app: dict) -> str:
    app_type = APP_TYPE_LABELS.get(app.get("type", ""), app.get("type", ""))
    employee = app.get("employee", {}) or {}
    emp_name = employee.get("fullName", "N/A")
    reason = app.get("reason", "")

    date_info = ""
    t = app.get("type", "")
    if t == "LEAVE":
        ld = app.get("leaveDate", app.get("leaveDates", []))
        if ld:
            start = _fmt_date(ld[0].get("startTime"))
            end = _fmt_date(ld[-1].get("endTime"))
            date_info = f"📅 {start} → {end}"
    elif t == "OVERTIME":
        ot = app.get("ot", app.get("overtimeDetails", []))
        if ot:
            date_info = f"📅 {_fmt_date(ot[0].get('otDate') or ot[0].get('startTime'))}"
    elif t == "BUSINESS_TRIP":
        bt = app.get("businessTripDetails", {}) or {}
        if bt:
            date_info = f"📅 {_fmt_date(bt.get('startTime'))} → {_fmt_date(bt.get('endTime'))}"
    elif t == "CHECKIN":
        ci = app.get("checkin", app.get("checkinDetails", []))
        if ci:
            date_info = f"📅 {_fmt_dt(ci[0].get('checkTime'))}"

    lines = [f"{app_type} — <b>{emp_name}</b>"]
    if date_info:
        lines.append(date_info)
    if reason:
        lines.append(f"📝 {reason[:100]}")
    return "\n".join(lines)


def _approval_keyboard(app_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Duyệt", callback_data=f"erp_approve:{app_id}"),
        InlineKeyboardButton("❌ Từ chối", callback_data=f"erp_reject:{app_id}"),
        InlineKeyboardButton("🔍 Chi tiết", callback_data=f"erp_detail:{app_id}"),
    ]])


# ── Handlers ──────────────────────────────────────────────────────────────────

async def show_pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show pending approvals — triggered by menu_approve callback or /duyetdon."""
    msg = update.message or update.callback_query.message
    if update.callback_query:
        await update.callback_query.answer()

    chat_id = update.effective_chat.id
    session = await database.get_session(chat_id)
    if not session:
        text = "⚠️ Bạn chưa đăng nhập. Dùng /login."
        if update.callback_query:
            await update.callback_query.edit_message_text(text)
        else:
            await msg.reply_text(text)
        return

    client = ERPClient(chat_id)
    try:
        data = await client.get_pending_approvals(page=1, limit=20)
        items = data.get("data", data.get("items", []))

        if not items:
            text = "✅ Không có đơn nào đang chờ duyệt!"
            if update.callback_query:
                await update.callback_query.edit_message_text(text, reply_markup=main_menu_keyboard())
            else:
                await msg.reply_text(text, reply_markup=main_menu_keyboard())
            return

        total = data.get("total", data.get("meta", {}).get("total", len(items)))
        header = f"📋 <b>Đơn chờ duyệt ({total}):</b>"
        if update.callback_query:
            await update.callback_query.edit_message_text(header, parse_mode="HTML")
        else:
            await msg.reply_text(header, parse_mode="HTML")

        for app in items:
            await msg.reply_text(
                _format_card(app),
                parse_mode="HTML",
                reply_markup=_approval_keyboard(app["id"]),
            )

    except AuthenticationError as e:
        await msg.reply_text(str(e))
    except Exception as e:
        logger.error("Error fetching pending approvals: %s", e)
        await msg.reply_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())


async def handle_approve(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    app_id = query.data.replace("erp_approve:", "")
    client = ERPClient(update.effective_chat.id)

    try:
        result = await client.approve_application(app_id, comments="Approved via Telegram Bot")
        status = STATUS_LABELS.get(result.get("status", ""), result.get("status", ""))
        employee = result.get("employee", {}) or {}
        emp_name = employee.get("fullName", "")

        await query.edit_message_text(
            f"✅ <b>Đã duyệt đơn!</b>\n\n"
            f"👤 {emp_name}\n"
            f"📊 Trạng thái: {status}\n"
            f"🆔 <code>{app_id}</code>",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
    except AuthenticationError as e:
        await query.edit_message_text(str(e))
    except APIError as e:
        await query.edit_message_text(f"❌ {e}", reply_markup=main_menu_keyboard())
    except Exception as e:
        logger.error("Approve error: %s", e)
        await query.edit_message_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())


async def handle_reject_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    app_id = query.data.replace("erp_reject:", "")
    context.user_data["pending_reject_id"] = app_id

    await query.edit_message_text(
        f"❌ <b>Từ chối đơn</b>\n\n"
        f"🆔 <code>{app_id}</code>\n\n"
        "Nhập lý do từ chối (hoặc /cancel để hủy):",
        parse_mode="HTML",
    )


async def handle_reject_reason(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Called from text handler. Returns True if handled."""
    app_id = context.user_data.get("pending_reject_id")
    if not app_id:
        return False

    reason = update.message.text.strip()
    if reason.lower() in ("/cancel", "cancel", "hủy"):
        context.user_data.pop("pending_reject_id", None)
        await update.message.reply_text("✅ Đã hủy từ chối.", reply_markup=main_menu_keyboard())
        return True

    context.user_data.pop("pending_reject_id", None)
    client = ERPClient(update.effective_chat.id)

    try:
        result = await client.reject_application(app_id, comments=reason)
        status = STATUS_LABELS.get(result.get("status", ""), result.get("status", ""))

        await update.message.reply_text(
            f"❌ <b>Đã từ chối đơn!</b>\n\n"
            f"🆔 <code>{app_id}</code>\n"
            f"📝 Lý do: {reason}\n"
            f"📊 Trạng thái: {status}",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
    except AuthenticationError as e:
        await update.message.reply_text(str(e))
    except APIError as e:
        await update.message.reply_text(f"❌ {e}", reply_markup=main_menu_keyboard())
    except Exception as e:
        logger.error("Reject error: %s", e)
        await update.message.reply_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())

    return True


async def handle_detail(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    app_id = query.data.replace("erp_detail:", "")
    client = ERPClient(update.effective_chat.id)

    try:
        app = await client.get_application_detail(app_id)
        t = app.get("type", "")
        app_type = APP_TYPE_LABELS.get(t, t)
        employee = app.get("employee", {}) or {}
        emp_name = employee.get("fullName", "N/A")
        emp_dept = employee.get("department", "")
        status = STATUS_LABELS.get(app.get("status", ""), app.get("status", ""))
        reason = app.get("reason", "N/A")

        lines = [
            f"📋 <b>{app_type}</b>",
            f"👤 {emp_name}" + (f" — {emp_dept}" if emp_dept else ""),
            f"📊 {status}",
            f"📝 {reason}",
        ]

        if t == "LEAVE":
            ld = app.get("leaveDate", app.get("leaveDates", []))
            lt_cfg = app.get("leaveTypeConfig", {}) or {}
            if lt_cfg.get("name"):
                lines.append(f"🏖️ {lt_cfg['name']}")
            for d in ld:
                lines.append(f"  📅 {_fmt_dt(d.get('startTime'))} → {_fmt_dt(d.get('endTime'))} ({d.get('days', '')} ngày)")
        elif t == "OVERTIME":
            for ot in app.get("ot", app.get("overtimeDetails", [])):
                lines.append(f"  ⏰ {_fmt_date(ot.get('otDate') or ot.get('startTime'))}: {_fmt_dt(ot.get('startTime'))} → {_fmt_dt(ot.get('endTime'))} ({ot.get('hours', '')}h)")
        elif t == "BUSINESS_TRIP":
            bt = app.get("businessTripDetails", {}) or {}
            if bt:
                lines.append(f"  📅 {_fmt_dt(bt.get('startTime'))} → {_fmt_dt(bt.get('endTime'))}")
                if bt.get("location"):
                    lines.append(f"  📍 {bt['location']}")
        elif t == "CHECKIN":
            for ci in app.get("checkin", app.get("checkinDetails", [])):
                lines.append(f"  📋 {_fmt_dt(ci.get('checkTime'))}")

        approvals = app.get("TimeApplicationApproval", app.get("approvals", []))
        if approvals:
            lines.append("\n👥 <b>Người duyệt:</b>")
            for a in approvals:
                approver = a.get("approver", {}) or {}
                a_name = approver.get("fullName", "N/A")
                a_status = STATUS_LABELS.get(a.get("status", ""), a.get("status", ""))
                lines.append(f"  {a_status} {a_name}")

        await query.edit_message_text(
            "\n".join(lines),
            parse_mode="HTML",
            reply_markup=_approval_keyboard(app_id),
        )
    except Exception as e:
        logger.error("Detail error: %s", e)
        await query.edit_message_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())


# ── Polling job ───────────────────────────────────────────────────────────────

_notified_ids: dict[int, set] = {}


async def check_new_approvals(context) -> None:
    sessions = await database.get_all_sessions()
    for session in sessions:
        chat_id = session["telegram_chat_id"]
        roles = session.get("roles", "")
        approver_roles = {"ADMIN", "HR", "MANAGER", "BOD", "MANAGEMENT"}
        user_roles = set(r.strip().upper() for r in roles.split(",")) if roles else set()
        if not user_roles & approver_roles:
            continue
        try:
            client = ERPClient(chat_id)
            data = await client.get_pending_approvals(page=1, limit=5)
            items = data.get("data", data.get("items", []))
            if not items:
                continue
            if chat_id not in _notified_ids:
                _notified_ids[chat_id] = set()
            new_apps = [a for a in items if a["id"] not in _notified_ids[chat_id]]
            for a in new_apps:
                _notified_ids[chat_id].add(a["id"])
            if new_apps:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"🔔 <b>Bạn có {len(new_apps)} đơn mới cần duyệt!</b>\nDùng /duyetdon để xem.",
                    parse_mode="HTML",
                )
        except AuthenticationError:
            continue
        except Exception as e:
            logger.error("Polling error for chat %s: %s", chat_id, e)


def setup_approval_polling(application: Application, interval: int = 60) -> None:
    application.job_queue.run_repeating(
        check_new_approvals,
        interval=interval,
        first=10,
        name="approval_polling",
    )

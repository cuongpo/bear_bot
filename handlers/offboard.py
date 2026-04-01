"""Feature: Cắt email & tài khoản ERP (Offboarding).

Admin/HR can offboard employees via /offboard command.
Also includes automated detection of approved OFFBOARDING applications.
"""

import logging
from typing import Set

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, Application

import database
from erp_client import ERPClient, AuthenticationError, APIError
from utils.keyboards import main_menu_keyboard

logger = logging.getLogger(__name__)

_processed_offboards: Set[str] = set()


def _is_admin_or_hr(session: dict) -> bool:
    roles = session.get("roles", "")
    user_roles = set(r.strip().upper() for r in roles.split(",")) if roles else set()
    return bool(user_roles & {"ADMIN", "HR", "BOD", "MANAGEMENT"})


def _format_employee_info(profile: dict) -> str:
    name = (
        profile.get("fullName")
        or f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
        or "N/A"
    )
    code = profile.get("employeeCode", "N/A")
    dept = profile.get("department", "")
    position = profile.get("position", "")
    status = profile.get("status", "N/A")
    user = profile.get("user", {}) or {}
    email = profile.get("email") or user.get("email", "N/A")

    lines = [
        f"👤 <b>{name}</b>",
        f"📧 Email: {email}",
        f"📊 Trạng thái: {status}",
    ]
    if code != "N/A":
        lines.append(f"🔢 Mã NV: {code}")
    if dept:
        lines.append(f"🏢 Phòng ban: {dept}")
    if position:
        lines.append(f"💼 Vị trí: {position}")
    return "\n".join(lines)


async def _do_offboard_search(
    update: Update, context: ContextTypes.DEFAULT_TYPE, search_term: str
) -> None:
    """Core search logic — shared by /offboard command and NLP path."""
    chat_id = update.effective_chat.id
    client = ERPClient(chat_id)
    reply = update.message.reply_text

    try:
        data = await client.get_employees(search=search_term, page=1, limit=5)
        items = data.get("data", data.get("items", []))

        if not items:
            await reply(
                f"❌ Không tìm thấy nhân viên: <b>{search_term}</b>",
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(),
            )
            return

        if len(items) == 1:
            emp = items[0]
            profile = emp.get("employeeProfile", emp)
            profile_id = profile.get("id", emp.get("id", ""))
            name = (
                profile.get("fullName")
                or f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
                or "N/A"
            )
            context.user_data["offboard_target"] = {
                "profile_id": profile_id,
                "name": name,
                "code": profile.get("employeeCode", "N/A"),
            }

            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("⚠️ Xác nhận OFF", callback_data=f"offboard_confirm:{profile_id}"),
                InlineKeyboardButton("❌ Hủy", callback_data="offboard_cancel"),
            ]])

            await reply(
                f"⚠️ <b>Offboard tài khoản</b>\n\n"
                f"{_format_employee_info(profile)}\n\n"
                f"Bạn có chắc muốn vô hiệu hóa tài khoản này?",
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        else:
            lines = [f"🔍 Tìm thấy {len(items)} tài khoản:\n"]
            for i, emp in enumerate(items, 1):
                profile = emp.get("employeeProfile", emp)
                name = (
                    profile.get("fullName")
                    or f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
                    or "N/A"
                )
                code = profile.get("employeeCode", "N/A")
                dept = profile.get("department", "")
                status = profile.get("status", "")
                lines.append(f"{i}. <b>{name}</b> ({code}) — {dept} [{status}]")
            lines.append("\nDùng /offboard với mã nhân viên cụ thể hơn.")

            await reply(
                "\n".join(lines),
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(),
            )

    except AuthenticationError as e:
        await reply(str(e))
    except Exception as e:
        logger.error("Offboard search error: %s", e)
        await reply(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())


async def offboard_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /offboard <search_term> — search and deactivate an employee."""
    chat_id = update.effective_chat.id
    session = await database.get_session(chat_id)

    if not session:
        await update.message.reply_text("⚠️ Bạn chưa đăng nhập. Dùng /login.")
        return

    if not _is_admin_or_hr(session):
        await update.message.reply_text(
            "⛔ Bạn không có quyền thực hiện chức năng này.\n"
            "Chỉ Admin/HR mới có thể offboard nhân viên.",
            reply_markup=main_menu_keyboard(),
        )
        return

    if not context.args:
        await update.message.reply_text(
            "⚠️ Vui lòng cung cấp mã nhân viên hoặc tên:\n"
            "<code>/offboard EMP001</code>\n"
            "<code>/offboard Nguyễn Văn A</code>",
            parse_mode="HTML",
        )
        return

    search_term = " ".join(context.args)
    await _do_offboard_search(update, context, search_term)


async def offboard_nlp(update: Update, context: ContextTypes.DEFAULT_TYPE, employee_search: str) -> None:
    """Called from NLP handler when offboard_account intent is detected."""
    chat_id = update.effective_chat.id
    session = await database.get_session(chat_id)

    if not session:
        await update.message.reply_text("⚠️ Bạn chưa đăng nhập. Dùng /login.")
        return

    if not _is_admin_or_hr(session):
        await update.message.reply_text(
            "⛔ Bạn không có quyền thực hiện chức năng này.\n"
            "Chỉ Admin/HR mới có thể offboard nhân viên.",
            reply_markup=main_menu_keyboard(),
        )
        return

    if not employee_search:
        await update.message.reply_text(
            "🔍 Bạn muốn offboard nhân viên nào? Vui lòng cung cấp tên hoặc mã NV:",
            parse_mode="HTML",
        )
        context.user_data["awaiting_offboard_search"] = True
        return

    await _do_offboard_search(update, context, employee_search)


async def handle_offboard_search_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Called from text handler when awaiting_offboard_search is set. Returns True if handled."""
    if not context.user_data.get("awaiting_offboard_search"):
        return False
    context.user_data.pop("awaiting_offboard_search", None)
    search_term = update.message.text.strip()
    await _do_offboard_search(update, context, search_term)
    return True

    try:
        data = await client.get_employees(search=search_term, page=1, limit=5)
        items = data.get("data", data.get("items", []))

        if not items:
            await update.message.reply_text(
                f"❌ Không tìm thấy nhân viên: <b>{search_term}</b>",
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(),
            )
            return

        if len(items) == 1:
            emp = items[0]
            profile = emp.get("employeeProfile", emp)
            profile_id = profile.get("id", emp.get("id", ""))
            name = (
                profile.get("fullName")
                or f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
                or "N/A"
            )
            context.user_data["offboard_target"] = {
                "profile_id": profile_id,
                "name": name,
                "code": profile.get("employeeCode", "N/A"),
            }

            keyboard = InlineKeyboardMarkup([[
                InlineKeyboardButton("⚠️ Xác nhận OFF", callback_data=f"offboard_confirm:{profile_id}"),
                InlineKeyboardButton("❌ Hủy", callback_data="offboard_cancel"),
            ]])

            await update.message.reply_text(
                f"⚠️ <b>Offboard tài khoản</b>\n\n"
                f"{_format_employee_info(profile)}\n\n"
                f"Bạn có chắc muốn vô hiệu hóa tài khoản này?",
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        else:
            lines = [f"🔍 Tìm thấy {len(items)} tài khoản:\n"]
            for i, emp in enumerate(items, 1):
                profile = emp.get("employeeProfile", emp)
                name = (
                    profile.get("fullName")
                    or f"{profile.get('firstName', '')} {profile.get('lastName', '')}".strip()
                    or "N/A"
                )
                code = profile.get("employeeCode", "N/A")
                dept = profile.get("department", "")
                status = profile.get("status", "")
                lines.append(f"{i}. <b>{name}</b> ({code}) — {dept} [{status}]")
            lines.append("\nDùng /offboard với mã nhân viên cụ thể hơn.")

            await update.message.reply_text(
                "\n".join(lines),
                parse_mode="HTML",
                reply_markup=main_menu_keyboard(),
            )

    except AuthenticationError as e:
        await update.message.reply_text(str(e))
    except Exception as e:
        logger.error("Offboard search error: %s", e)
        await update.message.reply_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())


async def handle_offboard_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle offboard_confirm:{id} callback — deactivate the employee."""
    query = update.callback_query
    await query.answer()

    session = await database.get_session(update.effective_chat.id)
    if not session or not _is_admin_or_hr(session):
        await query.edit_message_text("⛔ Không có quyền.")
        return

    profile_id = query.data.replace("offboard_confirm:", "")
    target = context.user_data.get("offboard_target", {})
    client = ERPClient(update.effective_chat.id)

    try:
        await client.update_employee_status(profile_id, "INACTIVE")

        await query.edit_message_text(
            f"✅ <b>Đã vô hiệu hóa tài khoản!</b>\n\n"
            f"👤 {target.get('name', 'N/A')}\n"
            f"🔢 Mã NV: {target.get('code', 'N/A')}\n"
            f"📊 Trạng thái: INACTIVE\n\n"
            f"📧 Tài khoản ERP đã bị khóa.",
            parse_mode="HTML",
            reply_markup=main_menu_keyboard(),
        )
    except AuthenticationError as e:
        await query.edit_message_text(str(e))
    except APIError as e:
        await query.edit_message_text(f"❌ {e}", reply_markup=main_menu_keyboard())
    except Exception as e:
        logger.error("Offboard confirm error: %s", e)
        await query.edit_message_text(f"❌ Lỗi: {e}", reply_markup=main_menu_keyboard())

    context.user_data.pop("offboard_target", None)


async def handle_offboard_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    context.user_data.pop("offboard_target", None)
    await query.edit_message_text("❌ Đã hủy offboard.", reply_markup=main_menu_keyboard())


# ── Auto-detect approved OFFBOARDING applications ─────────────────────────────

async def check_approved_offboarding(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Periodic job: detect newly approved OFFBOARDING applications and notify HR."""
    sessions = await database.get_all_sessions()

    for session in sessions:
        chat_id = session["telegram_chat_id"]
        roles = session.get("roles", "")
        user_roles = set(r.strip().upper() for r in roles.split(",")) if roles else set()

        if not (user_roles & {"ADMIN", "HR"}):
            continue

        try:
            client = ERPClient(chat_id)
            data = await client.get_pending_approvals(page=1, limit=10)
            items = data.get("data", data.get("items", []))

            for app in items:
                if app.get("type") != "OFFBOARDING":
                    continue
                if app.get("status") != "APPROVED":
                    continue
                app_id = app.get("id", "")
                if app_id in _processed_offboards:
                    continue
                _processed_offboards.add(app_id)

                employee = app.get("employee", {}) or {}
                emp_name = employee.get("fullName", "N/A")
                emp_code = employee.get("employeeCode", "")

                try:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=f"⚠️ <b>Đơn Offboarding đã được duyệt!</b>\n\n"
                             f"👤 {emp_name} ({emp_code})\n"
                             f"🆔 <code>{app_id}</code>\n\n"
                             f"Dùng /offboard {emp_code} để vô hiệu hóa tài khoản.",
                        parse_mode="HTML",
                    )
                except Exception as e:
                    logger.warning("Failed to notify offboarding chat %s: %s", chat_id, e)

        except AuthenticationError:
            continue
        except Exception as e:
            logger.error("Offboarding check error for chat %s: %s", chat_id, e)


def setup_offboarding_polling(application: Application, interval: int = 120) -> None:
    application.job_queue.run_repeating(
        check_approved_offboarding,
        interval=interval,
        first=30,
        name="offboarding_polling",
    )

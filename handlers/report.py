"""Report feature: AI-powered natural language ERP reports via /report."""

import logging

from telegram import Update
from telegram.ext import (
    ContextTypes,
    ConversationHandler,
    CommandHandler,
    MessageHandler,
    filters,
)

import database
from erp_client import ERPClient
from services.report_agent import ReportAgent
from services import notion_service
from config import REPORT_WAITING_INPUT, NOTION_API_KEY
from utils.keyboards import main_menu_keyboard
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

logger = logging.getLogger(__name__)
MAX_TG_MESSAGE = 4096

STATUS_EMOJI = {
    "ON_GOING": "🟢", "MAINTAIN": "🔧", "CLOSED": "🔴",
    "PENDING": "🟡", "ON_HOLD": "⏸️", "BIDDING": "💼",
}


def _notion_message(summary: str, url: str) -> str:
    return f"{summary}\n\n📄 <a href=\"{url}\">Mở báo cáo Notion</a>"


def _summary_overview(projects: list) -> str:
    from collections import Counter
    counts = Counter(p.get("status", "?") for p in projects)
    parts = [f"{STATUS_EMOJI.get(s, '')} {c}" for s, c in counts.most_common() if c]
    return f"📊 <b>{len(projects)} dự án</b> — {' | '.join(parts)}"


def _summary_detail(project: dict, members: list) -> str:
    name = project.get("name", "-")
    code = project.get("code", "-")
    status = project.get("status", "-")
    pm = (project.get("follower") or {}).get("fullName", "-")
    emoji = STATUS_EMOJI.get(status, "")
    return (
        f"🏗️ <b>{name}</b> ({code})\n"
        f"{emoji} {status} | PM: {pm} | {len(members)} thành viên"
    )


def _summary_myprojects(projects: list, emp_name: str) -> str:
    on_going = sum(1 for p in projects if p.get("status") == "ON_GOING")
    lines = [f"📁 <b>{emp_name}</b> — {len(projects)} dự án"]
    if on_going:
        lines.append(f"🟢 {on_going} đang chạy")
    names = [p.get("name", "-") for p in projects[:5]]
    if names:
        lines.append(", ".join(names) + ("..." if len(projects) > 5 else ""))
    return "\n".join(lines)


async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    chat_id = update.effective_chat.id
    session = await database.get_session(chat_id)

    if not session:
        await update.message.reply_text("⚠️ Bạn chưa đăng nhập. Dùng /login.")
        return ConversationHandler.END

    erp_client = ERPClient(chat_id)
    erp_employee_id = session.get("erp_employee_id", "")
    context.user_data["report_agent"] = ReportAgent(erp_client, erp_employee_id)

    # If subcommand passed inline, process immediately
    # e.g. /report project, /report project Bear, /report myprojects
    args = context.args or []
    if args:
        subcmd = args[0].lower()
        rest = " ".join(args[1:])

        if subcmd == "myprojects":
            msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
            try:
                agent: ReportAgent = context.user_data["report_agent"]
                if not agent.erp_employee_id:
                    profile = await erp_client.get_profile()
                    agent.erp_employee_id = (profile.get("profile") or {}).get("id", "")
                projects = await erp_client.get_employee_projects(agent.erp_employee_id)
                name = session.get("full_name", "Bạn")
                url = await notion_service.create_my_projects_report(projects, name)
                await msg.edit_text(
                    _notion_message(_summary_myprojects(projects, name), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
            except Exception as e:
                logger.error("Notion myprojects error: %s", e, exc_info=True)
                await msg.edit_text(f"❌ Lỗi: {e}")
            return REPORT_WAITING_INPUT

        elif subcmd == "project" and rest:
            msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
            try:
                projects = await erp_client.get_projects(search=rest)
                if not projects:
                    await msg.edit_text(f"❌ Không tìm thấy dự án '{rest}'.")
                    return REPORT_WAITING_INPUT
                project = projects[0]
                members = await erp_client.get_project_members(project["id"])
                url = await notion_service.create_project_detail_report(project, members)
                await msg.edit_text(
                    _notion_message(_summary_detail(project, members), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
            except Exception as e:
                logger.error("Notion project detail error: %s", e, exc_info=True)
                await msg.edit_text(f"❌ Lỗi: {e}")
            return REPORT_WAITING_INPUT

        elif subcmd == "project":
            msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
            try:
                projects = await erp_client.get_projects()
                url = await notion_service.create_project_overview_report(projects)
                await msg.edit_text(
                    _notion_message(_summary_overview(projects), url),
                    parse_mode="HTML", disable_web_page_preview=True,
                )
            except Exception as e:
                logger.error("Notion project overview error: %s", e, exc_info=True)
                await msg.edit_text(f"❌ Lỗi: {e}")
            return REPORT_WAITING_INPUT

        else:
            query = " ".join(args)
            await update.effective_chat.send_action("typing")
            agent: ReportAgent = context.user_data["report_agent"]
            response = await agent.process_message(query)
            await _send_long(update, response)
            return REPORT_WAITING_INPUT

    await update.message.reply_text(
        "🤖 <b>B.E.A.R Report Agent</b>\n\n"
        "Tôi có thể giúp bạn tạo báo cáo từ dữ liệu ERP.\n\n"
        "<b>Báo cáo dự án:</b>\n"
        "• /report project — Tổng quan dự án\n"
        "• /report project &lt;tên&gt; — Chi tiết dự án\n"
        "• /report myprojects — Dự án của tôi\n\n"
        "<b>Báo cáo khác:</b>\n"
        "• Thống kê đơn nghỉ phép tháng này\n"
        "• Danh sách đơn chờ duyệt\n"
        "• Nhân viên nào nghỉ nhiều nhất?\n\n"
        "Hoặc mô tả bằng ngôn ngữ tự nhiên. Gửi /cancel để thoát.",
        parse_mode="HTML",
    )
    return REPORT_WAITING_INPUT


def _detect_project_intent(text: str):
    """
    Returns ("myprojects", None), ("project_detail", "<name>"), ("project_overview", None),
    or (None, None) if no project intent detected.
    """
    t = text.lower().strip()

    # My projects
    my_kw = [
        "dự án của tôi", "du an cua toi", "dự án của mình", "tôi đang ở dự án",
        "tôi thuộc dự án", "tôi tham gia dự án", "my project", "myproject",
        "dự án tôi đang làm", "dự án mình đang làm",
    ]
    if any(k in t for k in my_kw):
        return "myprojects", None

    # Project detail — "dự án X", "chi tiết dự án X", "thông tin dự án X"
    import re
    detail_patterns = [
        r"chi ti[eế]t d[uự] [aá]n (.+)",
        r"th[oô]ng tin d[uự] [aá]n (.+)",
        r"d[uự] [aá]n (.+?) l[aà]",
        r"d[uự] [aá]n (.+)",
        r"project (.+)",
        r"b[aá]o c[aá]o d[uự] [aá]n (.+)",
    ]
    for pat in detail_patterns:
        m = re.search(pat, t)
        if m:
            name = m.group(1).strip().rstrip("?.,!")
            # Don't match if name is very generic (overview keywords)
            overview_kw = ["tất cả", "tat ca", "tổng", "tong", "all", "overview", "danh sách", "list"]
            if not any(k in name for k in overview_kw) and len(name) > 1:
                return "project_detail", name

    # Project overview
    overview_kw = [
        "tổng quan dự án", "tong quan du an", "tất cả dự án", "tat ca du an",
        "danh sách dự án", "danh sach du an", "list project", "all project",
        "project overview", "overview dự án", "báo cáo dự án", "bao cao du an",
        "thống kê dự án", "thong ke du an",
    ]
    if any(k in t for k in overview_kw):
        return "project_overview", None

    return None, None


async def report_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    agent: ReportAgent = context.user_data.get("report_agent")

    if agent is None:
        await update.message.reply_text("⚠️ Phiên báo cáo đã hết. Dùng /report để bắt đầu lại.")
        return ConversationHandler.END

    text = update.message.text.strip()
    intent, name = _detect_project_intent(text)

    if intent == "myprojects":
        msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
        try:
            if not agent.erp_employee_id:
                profile = await agent.erp_client.get_profile()
                agent.erp_employee_id = (profile.get("profile") or {}).get("id", "")
            projects = await agent.erp_client.get_employee_projects(agent.erp_employee_id)
            session = await database.get_session(update.effective_chat.id)
            emp_name = (session or {}).get("full_name", "Bạn")
            url = await notion_service.create_my_projects_report(projects, emp_name)
            await msg.edit_text(
                _notion_message(_summary_myprojects(projects, emp_name), url),
                parse_mode="HTML", disable_web_page_preview=True,
            )
        except Exception as e:
            logger.error("Notion myprojects NLP error: %s", e, exc_info=True)
            await msg.edit_text(f"❌ Lỗi: {e}")
        return REPORT_WAITING_INPUT

    elif intent == "project_detail":
        msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
        try:
            projects = await agent.erp_client.get_projects(search=name)
            if not projects:
                await msg.edit_text(f"❌ Không tìm thấy dự án '{name}'.")
                return REPORT_WAITING_INPUT
            project = projects[0]
            members = await agent.erp_client.get_project_members(project["id"])
            url = await notion_service.create_project_detail_report(project, members)
            await msg.edit_text(
                _notion_message(_summary_detail(project, members), url),
                parse_mode="HTML", disable_web_page_preview=True,
            )
        except Exception as e:
            logger.error("Notion project detail NLP error: %s", e, exc_info=True)
            await msg.edit_text(f"❌ Lỗi: {e}")
        return REPORT_WAITING_INPUT

    elif intent == "project_overview":
        msg = await update.message.reply_text("⏳ Đang tạo báo cáo Notion...")
        try:
            projects = await agent.erp_client.get_projects()
            url = await notion_service.create_project_overview_report(projects)
            await msg.edit_text(
                _notion_message(_summary_overview(projects), url),
                parse_mode="HTML", disable_web_page_preview=True,
            )
        except Exception as e:
            logger.error("Notion project overview NLP error: %s", e, exc_info=True)
            await msg.edit_text(f"❌ Lỗi: {e}")
        return REPORT_WAITING_INPUT

    # Fallback: AI agent for non-project queries
    await update.effective_chat.send_action("typing")
    response = await agent.process_message(text)
    await _send_long(update, response)
    return REPORT_WAITING_INPUT


async def handle_notion_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle Notion export callback."""
    query = update.callback_query
    await query.answer()

    if query.data == "report_notion_skip":
        await query.edit_message_text("👌 Đã bỏ qua xuất Notion.")
        return

    notion_type = context.user_data.get("report_notion_type")
    agent: ReportAgent = context.user_data.get("report_agent")

    if not notion_type or not agent:
        await query.edit_message_text("❌ Không tìm thấy dữ liệu báo cáo. Vui lòng chạy lại /report.")
        return

    await query.edit_message_text("⏳ Đang tạo trang Notion...")

    try:
        url = None
        if notion_type == "project_overview":
            projects = await agent.erp_client.get_projects()
            url = await notion_service.create_project_overview_report(projects)

        elif notion_type == "project_detail":
            search = context.user_data.get("report_notion_search", "")
            projects = await agent.erp_client.get_projects(search=search)
            if not projects:
                await query.edit_message_text(f"❌ Không tìm thấy dự án '{search}'.")
                return
            project = projects[0]
            members = await agent.erp_client.get_project_members(project["id"])
            url = await notion_service.create_project_detail_report(project, members)

        elif notion_type == "myprojects":
            if not agent.erp_employee_id:
                profile = await agent.erp_client.get_profile()
                agent.erp_employee_id = (profile.get("profile") or {}).get("id", "")
            projects = await agent.erp_client.get_employee_projects(agent.erp_employee_id)
            session = await database.get_session(update.effective_user.id)
            name = (session or {}).get("full_name", "Bạn")
            url = await notion_service.create_my_projects_report(projects, name)

        if url:
            await query.edit_message_text(
                f"✅ Đã tạo trang Notion!\n\n📄 <a href='{url}'>Mở báo cáo</a>",
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        else:
            await query.edit_message_text("❌ Không thể tạo trang Notion.")

    except Exception as e:
        logger.error("Notion export error: %s", e, exc_info=True)
        await query.edit_message_text(f"❌ Lỗi khi tạo Notion: {e}")


async def report_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop("report_agent", None)
    await update.message.reply_text("👋 Đã thoát chế độ báo cáo.", reply_markup=main_menu_keyboard())
    return ConversationHandler.END


def build_report_handler() -> ConversationHandler:
    return ConversationHandler(
        entry_points=[CommandHandler("report", report_command)],
        states={
            REPORT_WAITING_INPUT: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, report_message),
            ],
        },
        fallbacks=[CommandHandler("cancel", report_cancel)],
        allow_reentry=True,
    )


async def _send_long(update: Update, text: str) -> None:
    if len(text) <= MAX_TG_MESSAGE:
        try:
            await update.message.reply_text(text, parse_mode="HTML")
        except Exception:
            await update.message.reply_text(text)
        return

    chunks, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > MAX_TG_MESSAGE:
            if current:
                chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)

    for chunk in chunks:
        try:
            await update.message.reply_text(chunk, parse_mode="HTML")
        except Exception:
            await update.message.reply_text(chunk)

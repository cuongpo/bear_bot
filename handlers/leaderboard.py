"""Leaderboard handlers — real ERP attendance data."""
import database
from datetime import date
from telegram import Update
from telegram.ext import ContextTypes

from erp_client import ERPClient, AuthenticationError
from services.erp_service import (
    get_leaderboard_late,
    get_leaderboard_perfect,
    get_leaderboard_fine,
    get_personal_rank,
    get_user,
)
from utils.keyboards import leaderboard_keyboard, main_menu_keyboard


def _current_month() -> str:
    return date.today().strftime("%Y-%m")


def _month_label() -> str:
    from datetime import timedelta
    end = date.today()
    start = end - timedelta(days=29)
    return f"{start.strftime('%d/%m')} – {end.strftime('%d/%m/%Y')}"


async def _get_client(update: Update) -> ERPClient | None:
    tid = update.effective_user.id
    session = await database.get_session(tid)
    if not session:
        return None
    return ERPClient(tid)


# ── Build leaderboard strings ─────────────────────────────────────────────────

async def _build_late_text(month: str, client) -> str:
    rows = await get_leaderboard_late(month, client=client)
    medals = ["🥇", "🥈", "🥉"] + ["🔴"] * 20
    lines = ["🔴 *ĐI MUỘN NHIỀU NHẤT* 😴\n"]
    for i, r in enumerate(rows):
        lines.append(f"{medals[i]} {r['name']} — {r['late_count']} lần")
    return "\n".join(lines) if rows else "_(Không có dữ liệu)_"


async def _build_perfect_text(month: str, client) -> str:
    rows = await get_leaderboard_perfect(month, client=client)
    medals = ["🥇", "🥈", "🥉"] + ["🟢"] * 20
    # Detect mode: if pct looks like an absence count (integer), show "X ngày vắng"
    if rows and rows[0]["pct"] == int(rows[0]["pct"]) and rows[0]["pct"] <= 31:
        lines = ["🟢 *ÍT VẮNG MẶT NHẤT* ⏰\n"]
        for i, r in enumerate(rows):
            lines.append(f"{medals[i]} {r['name']} — {int(r['pct'])} ngày vắng")
    else:
        lines = ["🟢 *ĐI ĐÚNG GIỜ NHẤT* ⏰\n"]
        for i, r in enumerate(rows):
            lines.append(f"{medals[i]} {r['name']} — {r['pct']}%")
    return "\n".join(lines) if rows else "_(Không có dữ liệu)_"


async def _build_fine_text(month: str, client) -> str:
    rows = await get_leaderboard_fine(month, client=client)
    medals = ["🥇", "🥈", "🥉"] + ["💰"] * 20
    lines = ["💰 *MUỘN NHIỀU PHÚT NHẤT* 💸\n"]
    for i, r in enumerate(rows):
        lines.append(f"{medals[i]} {r['name']} — {r['total_fine']} phút")
    return "\n".join(lines) if rows else "_(Không có dữ liệu)_"


# ── Command / callback handlers ───────────────────────────────────────────────

async def show_leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    client = await _get_client(update)
    if not client:
        msg = "⚠️ Bạn cần đăng nhập để xem leaderboard.\nDùng /login trước nhé!"
        if update.callback_query:
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return

    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("⏳ Đang tải dữ liệu chấm công...")

    month = _current_month()
    label = _month_label()

    try:
        late_text = await _build_late_text(month, client)
        perfect_text = await _build_perfect_text(month, client)
        fine_text = await _build_fine_text(month, client)
    except AuthenticationError:
        msg = "⚠️ Phiên đăng nhập hết hạn. Dùng /login để đăng nhập lại."
        if update.callback_query:
            await update.callback_query.edit_message_text(msg)
        else:
            await update.message.reply_text(msg)
        return

    text = (
        f"🏆 *TWENDEE CHẤM CÔNG LEADERBOARD*\n_{label}_\n\n"
        f"{late_text}\n\n"
        f"{perfect_text}\n\n"
        f"{fine_text}"
    )

    if update.callback_query:
        await update.callback_query.edit_message_text(
            text, parse_mode="Markdown", reply_markup=leaderboard_keyboard()
        )
    else:
        await update.message.reply_text(
            text, parse_mode="Markdown", reply_markup=leaderboard_keyboard()
        )


async def handle_leaderboard_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    _, lb_type = query.data.split(":")
    month = _current_month()
    label = _month_label()

    client = await _get_client(update)
    if not client:
        await query.edit_message_text("⚠️ Cần đăng nhập để xem leaderboard.")
        return

    await query.edit_message_text("⏳ Đang tải...")

    try:
        if lb_type == "late":
            body = await _build_late_text(month, client)
        elif lb_type == "perfect":
            body = await _build_perfect_text(month, client)
        elif lb_type == "fine":
            body = await _build_fine_text(month, client)
        else:
            return
    except AuthenticationError:
        await query.edit_message_text("⚠️ Phiên đăng nhập hết hạn. Dùng /login.")
        return

    await query.edit_message_text(
        f"🏆 *LEADERBOARD — {label}*\n\n{body}",
        parse_mode="Markdown",
        reply_markup=leaderboard_keyboard(),
    )


async def rank_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/rank — personal attendance rank this month."""
    tid = update.effective_user.id
    session = await database.get_session(tid)
    if not session:
        await update.message.reply_text(
            "⚠️ Bạn chưa đăng nhập ERP.\nDùng /login để đăng nhập trước nhé!"
        )
        return

    client = ERPClient(tid)
    month = _current_month()
    label = _month_label()

    # erp_employee_id = HR profile ID (different from auth user ID)
    erp_employee_id = session.get("erp_employee_id", "")
    try:
        if not erp_employee_id:
            profile = await client.get_profile()
            erp_employee_id = (profile.get("profile") or {}).get("id", "")
        rank = await get_personal_rank(erp_employee_id, month, client=client)
    except AuthenticationError:
        await update.message.reply_text("⚠️ Phiên đăng nhập hết hạn. Dùng /login.")
        return

    if not rank:
        await update.message.reply_text(
            "_(Chưa có dữ liệu chấm công tháng này)_", parse_mode="Markdown"
        )
        return

    total = rank["total_employees"]
    username = update.effective_user.mention_markdown()

    text = (
        f"🎯 *RANK {username} — {label}*\n\n"
        f"😴 Đi muộn: #{rank['late_rank']}/{total} ({rank['late_count']} lần)\n"
        f"⏰ Đúng giờ: #{rank['perfect_rank']}/{total} ({rank['perfect_pct']}%)\n"
        f"💸 Tổng muộn: #{rank['fine_rank']}/{total} ({rank['total_fine']} phút)\n"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def leaderboard_subcommand(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /leaderboard late|fine|perfect subcommands."""
    args = context.args or []
    sub = args[0].lower() if args else ""
    month = _current_month()
    label = _month_label()

    client = await _get_client(update)
    if not client:
        await update.message.reply_text("⚠️ Cần đăng nhập. Dùng /login trước.")
        return

    try:
        if sub == "late":
            body = await _build_late_text(month, client)
        elif sub == "fine":
            body = await _build_fine_text(month, client)
        elif sub == "perfect":
            body = await _build_perfect_text(month, client)
        else:
            await show_leaderboard(update, context)
            return
    except AuthenticationError:
        await update.message.reply_text("⚠️ Phiên đăng nhập hết hạn. Dùng /login.")
        return

    await update.message.reply_text(
        f"🏆 *LEADERBOARD — {label}*\n\n{body}",
        parse_mode="Markdown",
    )

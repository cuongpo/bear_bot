"""Start handler and main menu."""
from telegram import Update
from telegram.ext import ContextTypes
from services.erp_service import upsert_user
import database
from utils.keyboards import main_menu_keyboard


WELCOME = (
    "🐻 Xin chào! Tôi là *BEAR BOT*\n"
    "_Back-office Efficiency Agent & Ranking_\n\n"
    "Tôi giúp bạn:\n"
    "• 📝 Tạo đơn nghỉ phép, OT, công tác...\n"
    "• ✅ Duyệt đơn ngay trên Telegram\n"
    "• 🏆 Xem leaderboard chấm công\n"
    "• 🎨 Tạo ảnh AI minh hoạ vui vẻ\n\n"
    "Chọn chức năng bên dưới:"
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    await upsert_user(user.id, user.full_name)
    context.user_data.clear()

    # Check ERP session
    session = await database.get_session(update.effective_chat.id)
    if not session:
        await update.message.reply_text(
            "🐻 Xin chào! Tôi là *BEAR BOT*\n"
            "_Back-office Efficiency Agent & Ranking_\n\n"
            "🔐 Để bắt đầu, hãy đăng nhập ERP:\n"
            "/login — Đăng nhập bằng username/password",
            parse_mode="Markdown",
        )
        return

    name = session.get("full_name", user.first_name)
    await update.message.reply_text(
        f"🐻 Xin chào, *{name}*! Tôi là *BEAR BOT*\n"
        "_Back-office Efficiency Agent & Ranking_\n\n"
        "Tôi giúp bạn:\n"
        "• 📝 Tạo đơn nghỉ phép, OT, công tác...\n"
        "• ✅ Duyệt đơn ngay trên Telegram\n"
        "• 🏆 Xem leaderboard chấm công\n\n"
        "Chọn chức năng bên dưới:",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "🐻 *BEAR BOT — Hướng dẫn*\n\n"
        "🔐 *Tài khoản ERP:*\n"
        "/login — Đăng nhập ERP\n"
        "/logout — Đăng xuất\n"
        "/status — Xem trạng thái đăng nhập\n\n"
        "📋 *Chung:*\n"
        "/start — Mở menu chính\n"
        "/cancel — Huỷ thao tác hiện tại\n"
        "/link — Liên kết tài khoản mock ERP\n"
        "/rank — Xem rank cá nhân\n"
        "/leaderboard — Bảng xếp hạng\n"
        "/mode — Đổi phong cách bot\n"
        "/setup — Cài đặt lại người duyệt mặc định\n\n"
        "Bạn cũng có thể nhắn tự nhiên:\n"
        "_'xin nghỉ ốm ngày mai'_\n"
        "_'OT tối nay đến 21h'_\n"
        "_'đi công tác Hà Nội 2 ngày'_",
        parse_mode="Markdown",
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()
    await update.message.reply_text(
        "✅ Đã huỷ. Nhấn /start để bắt đầu lại.",
        reply_markup=main_menu_keyboard(),
    )

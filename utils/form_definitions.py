LEAVE_REASONS = [
    "Nghỉ tai nạn",
    "Nghỉ phép năm",
    "Nghỉ đám hiếu",
    "Nghỉ kết hôn",
    "Nghỉ thai sản",
    "Nghỉ dưỡng sức sau thai sản",
    "Nghỉ dưỡng sức sau ốm đau",
    "Remote theo chế độ",
    "Remote (vợ sinh)",
    "Remote chế độ nhân viên nữ",
    "Nghỉ ốm",
    "Nghỉ con ốm",
    "Nghỉ hội nghị học tập",
    "Nghỉ không lương",
    "Nghỉ vợ sinh",
]

CHECKIN_REASONS = [
    "Forgot check-in",
    "Forgot check-out",
    "System Error",
    "Lỗi thiết bị",
    "Other",
]

TRANSPORT_MODES = ["Bay ✈️", "Xe máy 🛵", "Ô tô 🚗", "Tàu 🚂", "Xe khách 🚌"]

OFFBOARDING_REASONS = [
    "Lý do cá nhân",
    "Phát triển sự nghiệp",
    "Lý do gia đình",
    "Sức khoẻ",
    "Study",
    "Chuyển chỗ ở",
    "Other",
]

# Image prompt templates per request type (for AI image gen)
IMAGE_PROMPTS = {
    "leave_Nghỉ ốm": "anime style, cute character lying in bed with thermometer, sick, bandage on head, soft warm colors",
    "leave_Nghỉ con ốm": "anime style, parent carrying sick child to hospital, gentle expression, soft pastel colors",
    "leave_Nghỉ tai nạn": "anime style, character with leg/arm in cast and crutches, sympathetic expression",
    "leave_Nghỉ vợ sinh": "anime style, cute newborn baby with pink ribbon bow, hospital nursery, adorable",
    "leave_Nghỉ kết hôn": "anime style, happy wedding couple with flowers and confetti, joyful scene",
    "overtime": "anime style, office worker at desk late at night, tired eyes glowing red from monitor, pizza box nearby, city lights outside window",
    "business_trip": "anime style, character with suitcase at airport, world map and airplane in background, adventure vibes",
    "offboarding": "anime style, character waving goodbye at office door, confetti falling, bittersweet smile",
    "checkin": "anime style, confused character running late to office, clock showing wrong time, apologetic expression",
}

FORMS: dict = {
    "leave": {
        "title": "📝 Đơn Nghỉ Phép",
        "emoji": "🏖️",
        "fields": [
            {
                "key": "reason",
                "label": "Lý do nghỉ",
                "type": "choice",
                "choices": LEAVE_REASONS,
            },
            {
                "key": "paid",
                "label": "Tính công",
                "type": "choice",
                "choices": ["Có", "Không"],
            },
            {
                "key": "start_date",
                "label": "Ngày bắt đầu",
                "type": "date",
                "hint": "Nhập ngày (VD: 01/04/2026 hoặc ngày mai)",
            },
            {
                "key": "start_time",
                "label": "Giờ bắt đầu",
                "type": "choice",
                "choices": ["08:00", "09:00", "10:00", "13:00"],
            },
            {
                "key": "end_date",
                "label": "Ngày kết thúc",
                "type": "date",
                "hint": "Nhập ngày kết thúc",
            },
            {
                "key": "end_time",
                "label": "Giờ kết thúc",
                "type": "choice",
                "choices": ["12:00", "17:00", "17:30", "18:00"],
            },
            {"key": "approver1", "label": "Người duyệt 1", "type": "approver"},
            {
                "key": "approver2",
                "label": "Người duyệt 2 (tùy chọn)",
                "type": "approver_optional",
            },
            {
                "key": "description",
                "label": "Mô tả thêm",
                "type": "text_optional",
                "hint": "Nhập mô tả hoặc gõ - để bỏ qua",
            },
        ],
    },
    "overtime": {
        "title": "⏰ Đơn Làm Thêm Giờ (OT)",
        "emoji": "💼",
        "fields": [
            {
                "key": "work_date",
                "label": "Ngày làm OT",
                "type": "date",
                "hint": "Nhập ngày (VD: 01/04/2026)",
            },
            {
                "key": "from_time",
                "label": "Từ giờ",
                "type": "time",
                "hint": "VD: 18:00",
            },
            {
                "key": "to_time",
                "label": "Đến giờ",
                "type": "time",
                "hint": "VD: 21:00",
            },
            {
                "key": "project",
                "label": "Dự án",
                "type": "text",
                "hint": "Tên hoặc mã dự án",
            },
            {"key": "approver1", "label": "Người duyệt 1", "type": "approver"},
            {
                "key": "approver2",
                "label": "Người duyệt 2 (tùy chọn)",
                "type": "approver_optional",
            },
            {
                "key": "description",
                "label": "Nội dung công việc OT",
                "type": "text",
                "hint": "Mô tả công việc sẽ làm khi OT",
            },
        ],
    },
    "checkin": {
        "title": "🕐 Đơn Điều Chỉnh Check-in/out",
        "emoji": "✏️",
        "fields": [
            {
                "key": "reason",
                "label": "Lý do",
                "type": "choice",
                "choices": CHECKIN_REASONS,
            },
            {
                "key": "adjust_date",
                "label": "Ngày cần điều chỉnh",
                "type": "date",
                "hint": "Nhập ngày",
            },
            {
                "key": "adjust_time",
                "label": "Giờ check-in/out cần điều chỉnh",
                "type": "time",
                "hint": "VD: 08:30",
            },
            {"key": "approver1", "label": "Người duyệt 1", "type": "approver"},
            {
                "key": "approver2",
                "label": "Người duyệt 2 (tùy chọn)",
                "type": "approver_optional",
            },
            {
                "key": "description",
                "label": "Ghi chú thêm",
                "type": "text_optional",
                "hint": "Ghi chú hoặc - để bỏ qua",
            },
        ],
    },
    "business_trip": {
        "title": "✈️ Đơn Công Tác",
        "emoji": "🧳",
        "fields": [
            {
                "key": "start_date",
                "label": "Ngày bắt đầu công tác",
                "type": "date",
                "hint": "Nhập ngày bắt đầu",
            },
            {
                "key": "end_date",
                "label": "Ngày kết thúc công tác",
                "type": "date",
                "hint": "Nhập ngày kết thúc",
            },
            {
                "key": "transport",
                "label": "Hình thức di chuyển",
                "type": "choice",
                "choices": TRANSPORT_MODES,
            },
            {
                "key": "location",
                "label": "Địa điểm công tác",
                "type": "text",
                "hint": "VD: Hà Nội, Đà Nẵng...",
            },
            {"key": "approver1", "label": "Người duyệt 1", "type": "approver"},
            {
                "key": "approver2",
                "label": "Người duyệt 2 (tùy chọn)",
                "type": "approver_optional",
            },
            {
                "key": "description",
                "label": "Nội dung công việc",
                "type": "text",
                "hint": "Mô tả mục đích công tác",
            },
        ],
    },
    "offboarding": {
        "title": "👋 Đơn Nghỉ Việc",
        "emoji": "🎊",
        "fields": [
            {
                "key": "reason",
                "label": "Lý do thôi việc",
                "type": "choice",
                "choices": OFFBOARDING_REASONS,
            },
            {
                "key": "submit_date",
                "label": "Ngày nộp đơn",
                "type": "date",
                "hint": "Nhập ngày nộp đơn",
            },
            {
                "key": "last_working_day",
                "label": "Ngày làm việc cuối",
                "type": "date",
                "hint": "Nhập ngày làm việc cuối",
            },
            {
                "key": "official_resign_date",
                "label": "Ngày nghỉ việc chính thức",
                "type": "date",
                "hint": "Nhập ngày nghỉ chính thức",
            },
            {"key": "approver1", "label": "Người duyệt 1", "type": "approver"},
            {
                "key": "approver2",
                "label": "Người duyệt 2 (tùy chọn)",
                "type": "approver_optional",
            },
            {
                "key": "description",
                "label": "Mô tả chi tiết",
                "type": "text_optional",
                "hint": "Ghi chú thêm hoặc - để bỏ qua",
            },
        ],
    },
}

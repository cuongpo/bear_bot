import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN: str = os.environ["TELEGRAM_BOT_TOKEN"]
OPENAI_API_KEY: str = os.environ.get("OPENAI_API_KEY", "")
GROQ_API_KEY: str = os.environ.get("GROQ_API_KEY", "")
NOTION_API_KEY: str = os.environ.get("NOTION_API_KEY", "")
NOTION_PARENT_PAGE_ID: str = os.environ.get("NOTION_PARENT_PAGE_ID", "")
DATABASE_PATH: str = os.environ.get("DATABASE_PATH", "bear_bot.db")
IT_ADMIN_TELEGRAM_ID: int | None = (
    int(os.environ["IT_ADMIN_TELEGRAM_ID"])
    if os.environ.get("IT_ADMIN_TELEGRAM_ID")
    else None
)

# ── ERP API ───────────────────────────────────────────────────────────────────
ERP_BASE_URL: str = os.environ.get("ERP_BASE_URL", "https://staging-erp.twendeesoft.com")

API = {
    "login": "/api/auth/login",
    "profile": "/api/auth/profile",
    "refresh_token": "/api/auth/refresh-token",
    "logout": "/api/auth/logout",
    "time_applications": "/api/application/time-applications",
    "potential_approvers": "/api/application/time-applications/potential-approvers",
    "application_detail": "/api/application/time-applications/{id}/detail",
    "approve_application": "/api/application/time-applications/{id}/approve",
    "reject_application": "/api/application/time-applications/{id}/reject",
    "leave_types_active": "/api/config/leave-types/active",
    "employees": "/api/hr/employees",
    "employee_status": "/api/hr/profile/{id}/status",
    "my_applications": "/api/application/time-applications/my",
    "attendance_daily": "/api/attendance/daily-records",
    "projects": "/api/config/projects",
    "project_members": "/api/config/projects/{id}/members",
    "employee_projects": "/api/config/projects/employees/{employeeId}/projects",
}

# ── Login conversation states ─────────────────────────────────────────────────
LOGIN_ENTER_USERNAME, LOGIN_ENTER_PASSWORD = range(200, 202)

# ── Report conversation states ────────────────────────────────────────────────
REPORT_WAITING_INPUT = 300

LANGUAGE_MODES = {
    "normal": "🗂️ Normal",
    "boss": "🙏 Sếp ơi",
    "kawaii": "🌸 Kawaii",
    "meomeo": "🐱 Meo Meo",
}

DEFAULT_LANGUAGE_MODE = "normal"
NLP_MODEL = "gpt-4o-mini"
IMAGE_GEN_MODEL = "dall-e-3"

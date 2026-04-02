"""Seed mock employees and attendance data for demo."""
import random
from datetime import date, timedelta
from database import execute, fetch_all

MOCK_EMPLOYEES = [
    {"name": "Nguyễn Văn An",   "email": "an.nv@twendee.vn",    "department": "Engineering"},
    {"name": "Trần Thị Bình",   "email": "binh.tt@twendee.vn",   "department": "HR"},
    {"name": "Lê Văn Cường",    "email": "cuong.lv@twendee.vn",  "department": "Management"},
    {"name": "Phạm Thị Dung",   "email": "dung.pt@twendee.vn",   "department": "Engineering"},
    {"name": "Hoàng Văn Em",    "email": "em.hv@twendee.vn",     "department": "Design"},
    {"name": "Vũ Thị Fân",      "email": "fan.vt@twendee.vn",    "department": "Marketing"},
    {"name": "Đặng Văn Giang",  "email": "giang.dv@twendee.vn",  "department": "Engineering"},
    {"name": "Bùi Thị Hoa",     "email": "hoa.bt@twendee.vn",    "department": "Finance"},
    {"name": "Đỗ Văn Inh",      "email": "inh.dv@twendee.vn",    "department": "Engineering"},
    {"name": "Ngô Thị Kim",     "email": "kim.nt@twendee.vn",    "department": "QA"},
]


async def seed_employees():
    existing = await fetch_all("SELECT COUNT(*) as cnt FROM employees")
    if existing[0]["cnt"] > 0:
        return

    for emp in MOCK_EMPLOYEES:
        await execute(
            "INSERT INTO employees (name, email, department) VALUES (?, ?, ?)",
            (emp["name"], emp["email"], emp["department"]),
        )


async def seed_attendance():
    existing = await fetch_all("SELECT COUNT(*) as cnt FROM attendance")
    if existing[0]["cnt"] > 0:
        return

    employees = await fetch_all("SELECT id FROM employees")
    today = date.today()
    # seed last 30 days
    for emp in employees:
        eid = emp["id"]
        for days_ago in range(1, 31):
            work_date = today - timedelta(days=days_ago)
            if work_date.weekday() >= 5:  # skip weekends
                continue
            late_minutes = random.choices(
                [0, random.randint(5, 60)], weights=[70, 30]
            )[0]
            fine = (late_minutes // 15) * 50_000 if late_minutes > 0 else 0
            check_in_h = 8 + late_minutes // 60
            check_in_m = late_minutes % 60
            await execute(
                """INSERT OR IGNORE INTO attendance
                   (employee_id, work_date, check_in_time, check_out_time, late_minutes, fine_amount)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    eid,
                    work_date.isoformat(),
                    f"{check_in_h:02d}:{check_in_m:02d}",
                    "17:30",
                    late_minutes,
                    fine,
                ),
            )


async def run_seed():
    await seed_employees()
    await seed_attendance()

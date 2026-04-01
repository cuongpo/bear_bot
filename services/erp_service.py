"""Mock ERP service — all data lives in SQLite."""
import json
from datetime import date
from database import execute, fetch_one, fetch_all


# ── Users ──────────────────────────────────────────────────────────────────────

async def get_user(telegram_id: int) -> dict | None:
    return await fetch_one("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,))


async def upsert_user(telegram_id: int, name: str) -> None:
    await execute(
        """INSERT INTO users (telegram_id, name) VALUES (?, ?)
           ON CONFLICT(telegram_id) DO UPDATE SET name = excluded.name""",
        (telegram_id, name),
    )


async def link_user(telegram_id: int, employee_id: int) -> None:
    await execute(
        """UPDATE users SET erp_employee_id = ?, is_linked = 1
           WHERE telegram_id = ?""",
        (employee_id, telegram_id),
    )


async def set_language_mode(telegram_id: int, mode: str) -> None:
    await execute(
        "UPDATE users SET language_mode = ? WHERE telegram_id = ?",
        (mode, telegram_id),
    )


async def get_language_mode(telegram_id: int) -> str:
    row = await fetch_one(
        "SELECT language_mode FROM users WHERE telegram_id = ?", (telegram_id,)
    )
    return (row or {}).get("language_mode", "normal")


async def is_setup_done(telegram_id: int) -> bool:
    row = await fetch_one(
        "SELECT setup_done, default_approver1_id FROM users WHERE telegram_id = ?",
        (telegram_id,),
    )
    if not row:
        return False
    return bool(row.get("setup_done")) and bool(row.get("default_approver1_id"))


async def save_default_approvers(
    telegram_id: int,
    approver1_id: int,
    approver2_id: int | None,
) -> None:
    await execute(
        """UPDATE users
           SET default_approver1_id = ?, default_approver2_id = ?, setup_done = 1
           WHERE telegram_id = ?""",
        (approver1_id, approver2_id, telegram_id),
    )


async def get_default_approvers(telegram_id: int) -> tuple[int | None, int | None]:
    row = await fetch_one(
        "SELECT default_approver1_id, default_approver2_id FROM users WHERE telegram_id = ?",
        (telegram_id,),
    )
    if not row:
        return None, None
    return row.get("default_approver1_id"), row.get("default_approver2_id")


# ── Employees ──────────────────────────────────────────────────────────────────

async def get_all_employees() -> list[dict]:
    return await fetch_all(
        "SELECT * FROM employees WHERE is_active = 1 ORDER BY name"
    )


async def get_employee_by_id(emp_id: int) -> dict | None:
    return await fetch_one("SELECT * FROM employees WHERE id = ?", (emp_id,))


async def get_employee_by_telegram(telegram_id: int) -> dict | None:
    return await fetch_one(
        "SELECT * FROM employees WHERE telegram_id = ?", (telegram_id,)
    )


async def disable_employee(employee_id: int) -> None:
    await execute(
        "UPDATE employees SET is_active = 0 WHERE id = ?", (employee_id,)
    )


# ── Requests ───────────────────────────────────────────────────────────────────

async def create_request(
    form_type: str,
    submitter_telegram_id: int,
    form_data: dict,
    approver1_id: int | None = None,
    approver2_id: int | None = None,
    image_url: str | None = None,
) -> int:
    return await execute(
        """INSERT INTO requests
           (type, submitter_telegram_id, form_data, approver1_employee_id, approver2_employee_id, image_url)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            form_type,
            submitter_telegram_id,
            json.dumps(form_data, ensure_ascii=False),
            approver1_id,
            approver2_id,
            image_url,
        ),
    )


async def get_request(request_id: int) -> dict | None:
    row = await fetch_one("SELECT * FROM requests WHERE id = ?", (request_id,))
    if row:
        row["form_data"] = json.loads(row["form_data"])
    return row


async def update_request_status(
    request_id: int,
    status: str,
    rejection_reason: str | None = None,
) -> None:
    await execute(
        """UPDATE requests
           SET status = ?, rejection_reason = ?, updated_at = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (status, rejection_reason, request_id),
    )


async def get_pending_requests_for_approver(approver_employee_id: int) -> list[dict]:
    rows = await fetch_all(
        """SELECT * FROM requests
           WHERE status = 'pending'
             AND (approver1_employee_id = ? OR approver2_employee_id = ?)
           ORDER BY created_at DESC""",
        (approver_employee_id, approver_employee_id),
    )
    for r in rows:
        r["form_data"] = json.loads(r["form_data"])
    return rows


async def get_requests_by_submitter(telegram_id: int) -> list[dict]:
    rows = await fetch_all(
        "SELECT * FROM requests WHERE submitter_telegram_id = ? ORDER BY created_at DESC LIMIT 10",
        (telegram_id,),
    )
    for r in rows:
        r["form_data"] = json.loads(r["form_data"])
    return rows


async def get_approved_offboarding_due_today() -> list[dict]:
    today = date.today().isoformat()
    rows = await fetch_all(
        """SELECT * FROM requests
           WHERE type = 'offboarding'
             AND status = 'approved'
             AND json_extract(form_data, '$.last_working_day') = ?""",
        (today,),
    )
    for r in rows:
        r["form_data"] = json.loads(r["form_data"])
    return rows


# ── Attendance / Leaderboard (real ERP data) ──────────────────────────────────

def _last_30_days() -> tuple[str, str]:
    """Return (start_date, end_date) for the last 30 days."""
    from datetime import date, timedelta
    end = date.today()
    start = end - timedelta(days=29)
    return start.isoformat(), end.isoformat()


def _tally_attendance(records: list) -> dict:
    """Aggregate daily records by employeeId."""
    tally: dict[str, dict] = {}
    for r in records:
        eid = r.get("employeeId", "")
        emp = r.get("employee") or {}
        if eid not in tally:
            tally[eid] = {
                "name": emp.get("fullName") or emp.get("employeeCode", "?"),
                "dept": emp.get("department", ""),
                "late_count": 0,
                "late_minutes": 0,
                "present_count": 0,
                "on_time_count": 0,
                "absent_count": 0,
                "missed_checks": 0,
            }
        t = tally[eid]
        status = r.get("status", "")
        late_min = r.get("lateMinutes") or 0
        is_working = r.get("isWorkingDay", False)

        if status == "ABSENT" and is_working:
            t["absent_count"] += 1
            t["late_count"] += 1          # absent on working day = missed = late
        elif late_min > 0:
            t["late_count"] += 1
            t["late_minutes"] += late_min

        if status == "PRESENT":
            t["present_count"] += 1
            if late_min == 0:
                t["on_time_count"] += 1

        t["missed_checks"] += r.get("missedChecks") or 0
    return tally


async def get_leaderboard_late(month: str, top_n: int = 10, client=None) -> list[dict]:
    """Most late days in the last 30 days — uses real ERP attendance if client provided."""
    if client is None:
        return []
    start, end = _last_30_days()
    records = await client.get_attendance_daily(start, end)
    tally = _tally_attendance(records)
    rows = sorted(tally.values(), key=lambda x: -x["late_count"])
    return [{"name": r["name"], "late_count": r["late_count"]} for r in rows if r["late_count"] > 0][:top_n]


async def get_leaderboard_perfect(month: str, top_n: int = 10, client=None) -> list[dict]:
    """Fewest absences in the last 30 days — uses real ERP attendance if client provided."""
    if client is None:
        return []
    start, end = _last_30_days()
    records = await client.get_attendance_daily(start, end)
    tally = _tally_attendance(records)
    # Use on-time % if PRESENT data exists, otherwise rank by fewest absences
    has_present = any(t["present_count"] > 0 for t in tally.values())
    for t in tally.values():
        if has_present:
            total = t["present_count"]
            t["pct"] = round(100.0 * t["on_time_count"] / total, 1) if total > 0 else 0.0
        else:
            # Invert absent_count: fewer absences = higher score
            t["pct"] = t["absent_count"]
    if has_present:
        rows = sorted(tally.values(), key=lambda x: -x["pct"])
        return [{"name": r["name"], "pct": r["pct"]} for r in rows if r["present_count"] > 0][:top_n]
    else:
        rows = sorted(tally.values(), key=lambda x: x["pct"])  # ascending = fewer absences first
        return [{"name": r["name"], "pct": r["pct"]} for r in rows][:top_n]


async def get_leaderboard_fine(month: str, top_n: int = 10, client=None) -> list[dict]:
    """Most total late minutes in the last 30 days — uses real ERP attendance if client provided."""
    if client is None:
        return []
    start, end = _last_30_days()
    records = await client.get_attendance_daily(start, end)
    tally = _tally_attendance(records)
    rows = sorted(tally.values(), key=lambda x: -x["late_minutes"])
    return [{"name": r["name"], "total_fine": r["late_minutes"]} for r in rows if r["late_minutes"] > 0][:top_n]


async def get_personal_rank(employee_id: str, month: str, client=None) -> dict:
    if client is None:
        return {}
    start, end = _last_30_days()
    records = await client.get_attendance_daily(start, end)
    tally = _tally_attendance(records)

    total = len(tally)
    me = tally.get(employee_id)
    if not me:
        return {}

    for t in tally.values():
        total_p = t["present_count"]
        t["pct"] = round(100.0 * t["on_time_count"] / total_p, 1) if total_p > 0 else 0.0

    late_rank = sorted(tally.values(), key=lambda x: -x["late_count"]).index(me) + 1
    perfect_rank = sorted(tally.values(), key=lambda x: -x["pct"]).index(me) + 1
    fine_rank = sorted(tally.values(), key=lambda x: -x["late_minutes"]).index(me) + 1

    return {
        "late_count": me["late_count"],
        "late_rank": late_rank,
        "perfect_pct": me.get("pct", 0),
        "perfect_rank": perfect_rank,
        "total_fine": me["late_minutes"],
        "fine_rank": fine_rank,
        "total_employees": total,
    }


# ── Audit Log ──────────────────────────────────────────────────────────────────

async def log_action(action: str, actor_telegram_id: int, target_id: int = None, details: str = None):
    await execute(
        "INSERT INTO audit_log (action, actor_telegram_id, target_id, details) VALUES (?, ?, ?, ?)",
        (action, actor_telegram_id, target_id, details),
    )

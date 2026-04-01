import aiosqlite
import json
import time
from config import DATABASE_PATH


async def get_db():
    return aiosqlite.connect(DATABASE_PATH)


async def init_db():
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id          INTEGER PRIMARY KEY,
                name                 TEXT,
                erp_employee_id      INTEGER,
                language_mode        TEXT DEFAULT 'normal',
                is_linked            INTEGER DEFAULT 0,
                default_approver1_id INTEGER,
                default_approver2_id INTEGER,
                setup_done           INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS employees (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT,
                department    TEXT,
                telegram_id   INTEGER,
                is_active     INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS requests (
                id                    INTEGER PRIMARY KEY AUTOINCREMENT,
                type                  TEXT NOT NULL,
                submitter_telegram_id INTEGER NOT NULL,
                status                TEXT DEFAULT 'pending',
                form_data             TEXT NOT NULL,
                approver1_employee_id INTEGER,
                approver2_employee_id INTEGER,
                rejection_reason      TEXT,
                image_url             TEXT,
                created_at            DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at            DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS attendance (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id     INTEGER NOT NULL,
                work_date       DATE NOT NULL,
                check_in_time   TEXT,
                check_out_time  TEXT,
                late_minutes    INTEGER DEFAULT 0,
                fine_amount     INTEGER DEFAULT 0,
                UNIQUE(employee_id, work_date)
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                action           TEXT NOT NULL,
                actor_telegram_id INTEGER,
                target_id        INTEGER,
                details          TEXT,
                created_at       DATETIME DEFAULT CURRENT_TIMESTAMP
            );
        """)
        # ── ERP sessions ──────────────────────────────────────────────────
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                telegram_chat_id INTEGER PRIMARY KEY,
                erp_user_id TEXT,
                access_token TEXT NOT NULL,
                refresh_token TEXT,
                email TEXT,
                full_name TEXT,
                roles TEXT,
                default_approver1_id TEXT,
                default_approver1_name TEXT,
                default_approver2_id TEXT,
                default_approver2_name TEXT,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
        """)
        # Migrate existing user_sessions if columns missing
        for col, definition in [
            ("erp_employee_id", "TEXT"),
            ("default_approver1_id", "TEXT"),
            ("default_approver1_name", "TEXT"),
            ("default_approver2_id", "TEXT"),
            ("default_approver2_name", "TEXT"),
        ]:
            try:
                await db.execute(f"ALTER TABLE user_sessions ADD COLUMN {col} {definition}")
            except Exception:
                pass

        # Migrate existing users table if columns missing
        for col, definition in [
            ("default_approver1_id", "INTEGER"),
            ("default_approver2_id", "INTEGER"),
            ("setup_done", "INTEGER DEFAULT 0"),
        ]:
            try:
                await db.execute(f"ALTER TABLE users ADD COLUMN {col} {definition}")
            except Exception:
                pass  # column already exists
        await db.commit()


async def fetch_one(query: str, params: tuple = ()) -> dict | None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def execute(query: str, params: tuple = ()) -> int:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        async with db.execute(query, params) as cur:
            await db.commit()
            return cur.lastrowid


# ── ERP Session management ────────────────────────────────────────────────────

async def save_session(
    telegram_chat_id: int,
    access_token: str,
    refresh_token: str = "",
    erp_user_id: str = "",
    erp_employee_id: str = "",
    email: str = "",
    full_name: str = "",
    roles: str = "",
) -> None:
    now = time.time()
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """
            INSERT INTO user_sessions
                (telegram_chat_id, erp_user_id, erp_employee_id, access_token, refresh_token, email, full_name, roles, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_chat_id) DO UPDATE SET
                erp_user_id = excluded.erp_user_id,
                erp_employee_id = CASE WHEN excluded.erp_employee_id != '' THEN excluded.erp_employee_id ELSE user_sessions.erp_employee_id END,
                access_token = excluded.access_token,
                refresh_token = CASE WHEN excluded.refresh_token != '' THEN excluded.refresh_token ELSE user_sessions.refresh_token END,
                email = CASE WHEN excluded.email != '' THEN excluded.email ELSE user_sessions.email END,
                full_name = CASE WHEN excluded.full_name != '' THEN excluded.full_name ELSE user_sessions.full_name END,
                roles = CASE WHEN excluded.roles != '' THEN excluded.roles ELSE user_sessions.roles END,
                updated_at = excluded.updated_at
            """,
            (telegram_chat_id, erp_user_id, erp_employee_id, access_token, refresh_token, email, full_name, roles, now, now),
        )
        await db.commit()


async def get_session(telegram_chat_id: int) -> dict | None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM user_sessions WHERE telegram_chat_id = ?",
            (telegram_chat_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def update_token(telegram_chat_id: int, access_token: str, refresh_token: str = "") -> None:
    now = time.time()
    async with aiosqlite.connect(DATABASE_PATH) as db:
        if refresh_token:
            await db.execute(
                "UPDATE user_sessions SET access_token = ?, refresh_token = ?, updated_at = ? WHERE telegram_chat_id = ?",
                (access_token, refresh_token, now, telegram_chat_id),
            )
        else:
            await db.execute(
                "UPDATE user_sessions SET access_token = ?, updated_at = ? WHERE telegram_chat_id = ?",
                (access_token, now, telegram_chat_id),
            )
        await db.commit()


async def delete_session(telegram_chat_id: int) -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            "DELETE FROM user_sessions WHERE telegram_chat_id = ?",
            (telegram_chat_id,),
        )
        await db.commit()


async def get_all_sessions() -> list:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM user_sessions") as cursor:
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]


async def save_default_approvers(
    telegram_chat_id: int,
    approver1_id: str,
    approver1_name: str,
    approver2_id: str = "",
    approver2_name: str = "",
) -> None:
    now = time.time()
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            """UPDATE user_sessions
               SET default_approver1_id = ?, default_approver1_name = ?,
                   default_approver2_id = ?, default_approver2_name = ?,
                   updated_at = ?
               WHERE telegram_chat_id = ?""",
            (approver1_id, approver1_name, approver2_id, approver2_name, now, telegram_chat_id),
        )
        await db.commit()


async def get_default_approvers(telegram_chat_id: int) -> dict:
    """Returns dict with keys: approver1_id, approver1_name, approver2_id, approver2_name."""
    session = await get_session(telegram_chat_id)
    if not session:
        return {}
    return {
        "approver1_id": session.get("default_approver1_id", ""),
        "approver1_name": session.get("default_approver1_name", ""),
        "approver2_id": session.get("default_approver2_id", ""),
        "approver2_name": session.get("default_approver2_name", ""),
    }

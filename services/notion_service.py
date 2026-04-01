"""Notion service — creates report pages under BEAR BOT Reports."""
import logging
from datetime import date
from typing import Any

import httpx

from config import NOTION_API_KEY, NOTION_PARENT_PAGE_ID

logger = logging.getLogger(__name__)

NOTION_API = "https://api.notion.com/v1"
HEADERS = {
    "Authorization": f"Bearer {NOTION_API_KEY}",
    "Notion-Version": "2022-06-28",
    "Content-Type": "application/json",
}

# ── Block builders ─────────────────────────────────────────────────────────────

def _heading(text: str, level: int = 2) -> dict:
    t = f"heading_{level}"
    return {"object": "block", "type": t, t: {"rich_text": [{"type": "text", "text": {"content": text}}]}}


def _paragraph(text: str, bold: bool = False) -> dict:
    return {
        "object": "block", "type": "paragraph",
        "paragraph": {"rich_text": [{"type": "text", "text": {"content": text}, "annotations": {"bold": bold}}]},
    }


def _divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}


def _callout(text: str, emoji: str = "📌", color: str = "gray_background") -> dict:
    return {
        "object": "block", "type": "callout",
        "callout": {
            "icon": {"type": "emoji", "emoji": emoji},
            "rich_text": [{"type": "text", "text": {"content": text}}],
            "color": color,
        },
    }


def _table(headers: list[str], rows: list[list[str]]) -> list[dict]:
    """Build a Notion table block from headers + rows."""
    def _cell(text: str) -> list:
        return [{"type": "text", "text": {"content": str(text)}}]

    table_rows = []
    # Header row
    table_rows.append({
        "object": "block", "type": "table_row",
        "table_row": {"cells": [_cell(h) for h in headers]},
    })
    for row in rows:
        table_rows.append({
            "object": "block", "type": "table_row",
            "table_row": {"cells": [_cell(c) for c in row]},
        })

    return [{
        "object": "block", "type": "table",
        "table": {
            "table_width": len(headers),
            "has_column_header": True,
            "has_row_header": False,
            "children": table_rows,
        },
    }]


def _bullet(text: str) -> dict:
    return {
        "object": "block", "type": "bulleted_list_item",
        "bulleted_list_item": {"rich_text": [{"type": "text", "text": {"content": text}}]},
    }


# ── Page creation ──────────────────────────────────────────────────────────────

async def _create_page(title: str, emoji: str, blocks: list[dict]) -> str:
    """Create a Notion page and return its URL."""
    # Notion limits: max 100 children per request
    payload = {
        "parent": {"page_id": NOTION_PARENT_PAGE_ID},
        "icon": {"type": "emoji", "emoji": emoji},
        "properties": {
            "title": {"title": [{"text": {"content": title}}]}
        },
        "children": blocks[:100],
    }
    async with httpx.AsyncClient(timeout=30) as c:
        resp = await c.post(f"{NOTION_API}/pages", headers=HEADERS, json=payload)
        resp.raise_for_status()
        page = resp.json()
        page_id = page["id"]
        url = page.get("url", f"https://notion.so/{page_id.replace('-','')}")

        # Append remaining blocks if > 100
        remaining = blocks[100:]
        if remaining:
            for i in range(0, len(remaining), 100):
                await c.patch(
                    f"{NOTION_API}/blocks/{page_id}/children",
                    headers=HEADERS,
                    json={"children": remaining[i:i+100]},
                )
        return url


# ── Report builders ────────────────────────────────────────────────────────────

async def create_project_overview_report(projects: list[dict]) -> str:
    """Create a Notion page with project overview report."""
    today = date.today().strftime("%d/%m/%Y")
    title = f"Báo cáo Dự án — {today}"

    # Status breakdown
    status_map = {
        "ON_GOING": ("🟢", "Đang chạy"),
        "MAINTAIN": ("🔧", "Bảo trì"),
        "CLOSED": ("🔴", "Đã đóng"),
        "PENDING": ("🟡", "Chờ"),
        "ON_HOLD": ("⏸️", "Tạm dừng"),
        "BIDDING": ("💼", "Đấu thầu"),
    }
    from collections import Counter
    status_counts = Counter(p.get("status", "?") for p in projects)

    blocks = [
        _callout(f"Tổng số dự án: {len(projects)} | Ngày tạo: {today}", "🐻", "blue_background"),
        _divider(),
        _heading("📊 Tổng quan theo trạng thái", 2),
        *_table(
            ["Trạng thái", "Emoji", "Số lượng"],
            [
                [label, emoji, str(status_counts.get(s, 0))]
                for s, (emoji, label) in status_map.items()
                if status_counts.get(s, 0) > 0
            ]
        ),
        _divider(),
        _heading("🟢 Dự án đang chạy (ON_GOING)", 2),
    ]

    on_going = [p for p in projects if p.get("status") == "ON_GOING"]
    if on_going:
        rows = []
        for p in on_going:
            pm = (p.get("follower") or {}).get("fullName", "-")
            start = (p.get("startDate") or "-")[:10]
            end = (p.get("endDate") or "-")[:10] if p.get("endDate") else "Chưa xác định"
            members = len(p.get("projectMembers") or [])
            rows.append([p.get("code", "-"), p.get("name", "-"), pm, start, end, str(members)])
        blocks += _table(["Mã", "Tên dự án", "PM", "Bắt đầu", "Kết thúc", "Thành viên"], rows)
    else:
        blocks.append(_paragraph("Không có dự án đang chạy."))

    return await _create_page(title, "📊", blocks)


async def create_project_detail_report(project: dict, members: list[dict]) -> str:
    """Create a Notion page for a single project detail."""
    name = project.get("name", "Unknown")
    today = date.today().strftime("%d/%m/%Y")
    title = f"{name} — {today}"

    pm = (project.get("follower") or {}).get("fullName", "-")
    status_map = {"ON_GOING": "🟢 Đang chạy", "MAINTAIN": "🔧 Bảo trì", "CLOSED": "🔴 Đóng",
                  "PENDING": "🟡 Chờ", "ON_HOLD": "⏸️ Tạm dừng", "BIDDING": "💼 Đấu thầu"}
    status = status_map.get(project.get("status", ""), project.get("status", "-"))
    start = (project.get("startDate") or "-")[:10]
    end = (project.get("endDate") or "Chưa xác định")[:10] if project.get("endDate") else "Chưa xác định"
    client = project.get("clientName") or "-"
    jira = project.get("jiraKey") or "-"

    blocks = [
        _callout(f"Báo cáo chi tiết dự án • {today}", "🐻", "blue_background"),
        _divider(),
        _heading("📋 Thông tin dự án", 2),
        *_table(
            ["Thông tin", "Giá trị"],
            [
                ["Tên dự án", name],
                ["Mã", project.get("code", "-")],
                ["Trạng thái", status],
                ["PM phụ trách", pm],
                ["Ngày bắt đầu", start],
                ["Ngày kết thúc", end],
                ["Khách hàng", client],
                ["Jira Key", jira],
            ]
        ),
        _divider(),
        _heading(f"👥 Thành viên ({len(members)} người)", 2),
    ]

    if members:
        rows = []
        for m in members:
            emp = m.get("employee") or {}
            mstart = (m.get("startDate") or "-")[:10]
            mend = (m.get("endDate") or "Hiện tại")[:10] if m.get("endDate") else "Hiện tại"
            rows.append([
                emp.get("fullName", "-"),
                emp.get("employeeCode", "-"),
                m.get("position", "-"),
                mstart,
                mend,
            ])
        blocks += _table(["Họ tên", "Mã NV", "Vị trí", "Vào dự án", "Kết thúc"], rows)
    else:
        blocks.append(_paragraph("Chưa có thành viên nào được gán vào dự án này."))

    return await _create_page(title, "🏗️", blocks)


async def create_my_projects_report(projects: list[dict], employee_name: str) -> str:
    """Create a Notion page listing an employee's projects."""
    today = date.today().strftime("%d/%m/%Y")
    title = f"Dự án của {employee_name} — {today}"

    blocks = [
        _callout(f"{employee_name} • {len(projects)} dự án • {today}", "👤", "green_background"),
        _divider(),
        _heading("📁 Danh sách dự án", 2),
    ]

    if projects:
        status_map = {"ON_GOING": "🟢", "MAINTAIN": "🔧", "CLOSED": "🔴",
                      "PENDING": "🟡", "ON_HOLD": "⏸️", "BIDDING": "💼"}
        rows = []
        for p in projects:
            s = p.get("status", "-")
            emoji = status_map.get(s, "")
            pm = (p.get("follower") or {}).get("fullName", "-")
            rows.append([
                p.get("code", "-"),
                p.get("name", "-"),
                f"{emoji} {s}",
                pm,
                (p.get("startDate") or "-")[:10],
            ])
        blocks += _table(["Mã", "Tên dự án", "Trạng thái", "PM", "Bắt đầu"], rows)
    else:
        blocks.append(_paragraph("Bạn chưa được gán vào dự án nào."))

    return await _create_page(title, "📁", blocks)

"""Report Agent — orchestrates ShopAIKey (OpenAI-compatible) ↔ ERP API.

Uses OpenAI function/tool calling to let the AI fetch ERP data
and generate natural-language reports.
"""

import json
import logging
from datetime import date
from typing import Any, Dict

import httpx

from config import OPENAI_API_KEY, NLP_MODEL
from erp_client import ERPClient, AuthenticationError, APIError

logger = logging.getLogger(__name__)

SHOPAIKEY_BASE_URL = "https://api.shopaikey.com/v1"

SYSTEM_PROMPT = """\
You are B.E.A.R Report Agent — an AI assistant inside the B.E.A.R BOT \
(Back-office Efficiency Agent & Ranking) for Twendee ERP.

Your role is to help users generate reports by understanding their natural \
language requests and fetching data from the ERP system.

Guidelines:
1. If the user's request is unclear, ask a SHORT clarifying question.
2. When you have enough information, call the appropriate ERP function(s).
3. After receiving data, format a clear, well-structured report using emoji \
and simple Telegram-friendly text (no markdown tables, use bullet lists).
4. Keep reports concise but informative.
5. If no data is found, say so clearly and suggest alternatives.
6. Always respond in the SAME LANGUAGE the user uses (Vietnamese or English).
7. Today's date is {today}. Use this for relative date references.
8. For date ranges, use ISO format (YYYY-MM-DD) when calling functions.
9. You can call multiple functions to compile a comprehensive report.

Available data:
- Time applications: leave, overtime, business trips, check-in records
- Your own applications (get_my_applications)
- Employees: name, email, employee code, status
- Pending approvals waiting for your review
- Projects: list, status, members, PM, timeline (get_projects, get_project_members, get_my_projects)
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_time_applications",
            "description": (
                "Fetch all time applications (leave, overtime, business trip, check-in) "
                "with optional filters. Use for company-wide reports and statistics."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "description": "Filter by status: PENDING, IN_PROGRESS, APPROVED, REJECTED, COMPLETED, CANCELLED",
                    },
                    "type": {
                        "type": "string",
                        "description": "Filter by type: LEAVE, OVERTIME, BUSINESS_TRIP, CHECKIN",
                    },
                    "from_date": {
                        "type": "string",
                        "description": "Start date filter (YYYY-MM-DD)",
                    },
                    "to_date": {
                        "type": "string",
                        "description": "End date filter (YYYY-MM-DD)",
                    },
                    "page": {"type": "integer", "description": "Page number (default 1)"},
                    "limit": {"type": "integer", "description": "Items per page (default 20)"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_applications",
            "description": (
                "Fetch the current user's OWN time applications. "
                "Use when the user asks about their own leave/overtime history."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Filter by status"},
                    "type": {"type": "string", "description": "Filter by type"},
                    "page": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_employees",
            "description": "Search and list employees. Use for headcount reports or employee lookup.",
            "parameters": {
                "type": "object",
                "properties": {
                    "search": {"type": "string", "description": "Search by name, email, or employee code"},
                    "page": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_approvals",
            "description": "Fetch applications waiting for the current user's approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "page": {"type": "integer"},
                    "limit": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_projects",
            "description": (
                "Fetch list of company projects with status, PM, timeline, and member count. "
                "Use for project overview, status breakdown, or searching a specific project by name."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "description": "Filter by status: ON_GOING, MAINTAIN, CLOSED, PENDING, ON_HOLD, BIDDING",
                    },
                    "search": {
                        "type": "string",
                        "description": "Search project by name or code",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_project_members",
            "description": (
                "Fetch all members assigned to a specific project. "
                "Returns name, position, start/end date, working hours. "
                "Requires project_id (get it from get_projects first)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "project_id": {
                        "type": "string",
                        "description": "The project ID (from get_projects result)",
                    },
                },
                "required": ["project_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_my_projects",
            "description": (
                "Fetch projects the current user is assigned to. "
                "Use when user asks 'dự án của tôi', 'my projects', 'tôi đang ở dự án nào'."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


class ReportAgent:
    """Per-user report agent that manages conversation history and ERP calls."""

    def __init__(self, erp_client: ERPClient, erp_employee_id: str = ""):
        self.erp_client = erp_client
        self.erp_employee_id = erp_employee_id
        today = date.today().isoformat()
        self.messages = [
            {"role": "system", "content": SYSTEM_PROMPT.format(today=today)}
        ]

    async def process_message(self, user_message: str) -> str:
        self.messages.append({"role": "user", "content": user_message})

        try:
            max_rounds = 5
            for _ in range(max_rounds):
                response = await self._call_ai()
                choice = response["choices"][0]
                msg = choice["message"]

                # Add assistant turn to history
                self.messages.append(msg)

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    return msg.get("content") or "🤔 Không có phản hồi từ AI."

                # Execute each tool call
                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    try:
                        fn_args = json.loads(tc["function"]["arguments"])
                    except Exception:
                        fn_args = {}

                    result = await self._execute_function(fn_name, fn_args)
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(result, ensure_ascii=False, default=str),
                    })

            return "❌ Đã vượt quá số vòng xử lý. Vui lòng thử lại."

        except AuthenticationError as e:
            return f"⚠️ {e}"
        except APIError as e:
            return f"❌ Lỗi API: {e}"
        except Exception as e:
            logger.error("Report agent error: %s", e, exc_info=True)
            return f"❌ Đã xảy ra lỗi: {e}"

    async def _call_ai(self) -> dict:
        async with httpx.AsyncClient(verify=False, timeout=30) as client:
            resp = await client.post(
                f"{SHOPAIKEY_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENAI_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": NLP_MODEL,
                    "messages": self.messages,
                    "tools": TOOLS,
                    "tool_choice": "auto",
                },
            )
            resp.raise_for_status()
            return resp.json()

    async def _execute_function(self, name: str, args: Dict[str, Any]) -> Any:
        logger.info("Tool call: %s(%s)", name, args)
        try:
            if name == "get_time_applications":
                params: Dict[str, Any] = {
                    "page": args.get("page", 1),
                    "limit": args.get("limit", 20),
                    "sortOrder": "desc",
                }
                if args.get("status"):
                    params["status"] = args["status"]
                if args.get("type"):
                    params["type"] = args["type"]
                if args.get("from_date"):
                    params["fromDate"] = args["from_date"]
                if args.get("to_date"):
                    params["toDate"] = args["to_date"]
                from config import API
                resp = await self.erp_client._request(
                    "GET", API["time_applications"], params=params
                )
                resp.raise_for_status()
                return resp.json()

            elif name == "get_my_applications":
                return await self.erp_client.get_my_applications(
                    status=args.get("status", ""),
                    type=args.get("type", ""),
                    page=args.get("page", 1),
                    limit=args.get("limit", 20),
                )

            elif name == "get_employees":
                return await self.erp_client.get_employees(
                    search=args.get("search", ""),
                    page=args.get("page", 1),
                    limit=args.get("limit", 20),
                )

            elif name == "get_pending_approvals":
                return await self.erp_client.get_pending_approvals(
                    page=args.get("page", 1),
                    limit=args.get("limit", 20),
                )

            elif name == "get_projects":
                return await self.erp_client.get_projects(
                    status=args.get("status", ""),
                    search=args.get("search", ""),
                )

            elif name == "get_project_members":
                return await self.erp_client.get_project_members(args["project_id"])

            elif name == "get_my_projects":
                if not self.erp_employee_id:
                    # fallback: fetch from profile
                    profile = await self.erp_client.get_profile()
                    self.erp_employee_id = (profile.get("profile") or {}).get("id", "")
                if self.erp_employee_id:
                    return await self.erp_client.get_employee_projects(self.erp_employee_id)
                return {"error": "Could not determine employee ID"}

            else:
                return {"error": f"Unknown function: {name}"}

        except Exception as e:
            logger.error("Tool %s failed: %s", name, e)
            return {"error": str(e)}

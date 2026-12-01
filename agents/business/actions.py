"""
agents/business/actions.py
---------------------------
ActionSpec registry mapping approved Business ACTION: types to real
BusinessTools calls. Calendar is local SQLite; Gmail runs via Composio.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Awaitable, Callable

if TYPE_CHECKING:
    from agents.business.tools import BusinessTools
    from agents.business.tools.gmail import GmailTool
    from agents.business.tools.outlook import OutlookTool


class MissingRequiredArg(Exception):
    """Raised by resolve_args when a required key is missing."""


class BusinessToolError(Exception):
    """Raised when a tool action call returns an {"error": ...} result."""


# Mail providers supported by the ARCHIVE_EMAIL / MARK_READ actions.
MAIL_PROVIDERS = ("gmail", "outlook")
# Toolkits supported by AUTH_CONNECT's managed sign-in link.
AUTH_CONNECT_TOOLKITS = ("gmail", "outlook")


def _require_gmail(tools: "BusinessTools") -> "GmailTool":
    """Return the Gmail tool, or raise a scoped error if it is unavailable.

    Gmail is the only Composio-backed tool; the calendar is local SQLite and
    must never be blocked by a missing Google connection.
    """
    if tools.gmail is None:
        raise BusinessToolError(
            "Gmail unavailable — Google account not connected. "
            "Calendar and local files are unaffected."
        )
    return tools.gmail


def _require_mail_provider(
    tools: "BusinessTools", provider: str
) -> "GmailTool | OutlookTool":
    """Return the mail wrapper for ``provider``, or raise a scoped error.

    The error names only the affected integration — other integrations are
    never blocked by one provider being unavailable.
    """
    if provider == "gmail":
        return _require_gmail(tools)
    if provider == "outlook":
        outlook = getattr(tools, "outlook", None)
        if outlook is None:
            raise BusinessToolError(
                "Outlook unavailable — Microsoft account not connected. "
                "Gmail, calendar, and local files are unaffected."
            )
        return outlook
    raise BusinessToolError(
        f"Unknown mail provider '{provider}'. Supported providers: gmail, outlook."
    )


def _parse_message_ids(raw: str) -> list[str]:
    """Split a comma-separated message_ids string into a non-empty list."""
    ids = [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]
    if not ids:
        raise BusinessToolError(
            "message_ids must be a comma-separated list of message IDs"
        )
    return ids


@dataclass
class ActionSpec:
    required: list[str]
    defaults: dict[str, str]
    schema: dict[str, dict]
    description: str
    describe: Callable[[dict[str, Any]], str]
    execute: Callable[["BusinessTools", dict[str, Any]], Awaitable[str]]


def resolve_args(spec: ActionSpec, parsed_args: dict[str, Any]) -> dict[str, Any]:
    """Merge spec.defaults under parsed_args, then verify all required keys present."""
    resolved = {**spec.defaults, **parsed_args}
    for key in spec.required:
        if key not in resolved or resolved[key] in (None, ""):
            raise MissingRequiredArg(key)
    return resolved


async def _run_ask_user(_tools: "BusinessTools", _args: dict[str, str]) -> str:
    """Placeholder — ASK_USER is handled directly by the agent."""
    raise BusinessToolError("ASK_USER must be handled by the agent")


def _check_error(result: dict) -> None:
    if "error" in result:
        raise BusinessToolError(result["error"])


async def _run_send_email(tools: "BusinessTools", args: dict[str, str]) -> str:
    to = args["to"]
    gmail = _require_gmail(tools)
    result = await gmail.send_email(to=to, subject=args["subject"], body=args["body"])
    _check_error(result)
    return f"✅ Email sent to {to}"


async def _run_block_time(tools: "BusinessTools", args: dict[str, str]) -> str:
    title = args["title"]
    result = await tools.calendar.block_time(
        title=title,
        start=args["start"],
        end=args["end"],
    )
    _check_error(result)
    return f"✅ Time blocked: {title}"


async def _run_create_event(tools: "BusinessTools", args: dict[str, str]) -> str:
    title = args["title"]
    result = await tools.calendar.create_event(
        title=title,
        start=args["start"],
        end=args["end"],
        description=args.get("description", ""),
    )
    _check_error(result)
    return f"✅ Calendar event created: {title}"


async def _run_list_calendar(tools: "BusinessTools", args: dict[str, str]) -> str:
    """List calendar events for a day via the local calendar (read-only)."""
    from datetime import date as _date, datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    from core.config import settings

    tz = ZoneInfo(settings.user_timezone or "UTC")
    raw_date = (args.get("date") or "").strip()
    day = _date.fromisoformat(raw_date) if raw_date else datetime.now(tz).date()
    start_local = datetime(day.year, day.month, day.day, tzinfo=tz)
    end_local = start_local + timedelta(days=1)

    events = await tools.calendar.list_events(
        max_results=25,
        start_utc=start_local.astimezone(timezone.utc).isoformat(),
        end_utc=end_local.astimezone(timezone.utc).isoformat(),
    )
    if events and isinstance(events[0], dict) and "error" in events[0]:
        raise BusinessToolError(events[0]["error"])
    if not events:
        return f"📅 No events on the calendar for {day.isoformat()}."

    lines = []
    for ev in events:
        start = datetime.fromisoformat(str(ev["start_utc"])).astimezone(tz).strftime("%H:%M")
        end = datetime.fromisoformat(str(ev["end_utc"])).astimezone(tz).strftime("%H:%M")
        label = f"- {start}–{end} {ev['title']}"
        kind = ev.get("kind") or "event"
        if kind != "event":
            label += f" [{kind}]"
        lines.append(label)
    return f"📅 Calendar for {day.isoformat()} ({len(events)} events):\n" + "\n".join(lines)


def _format_email(index: int, email: dict) -> str:
    """One readable line per email; ids preserved verbatim for follow-up actions."""
    sender = email.get("from") or email.get("sender") or "?"
    if isinstance(sender, dict):
        # Graph shape: {"emailAddress": {"name": ..., "address": ...}}
        addr = sender.get("emailAddress") or {}
        sender = addr.get("address") or addr.get("name") or "?"
    subject = email.get("subject") or "(no subject)"
    date = (
        email.get("receivedDateTime")
        or email.get("dateSent")
        or email.get("date")
        or ""
    )
    email_id = email.get("id") or email.get("messageId") or ""
    line = f"{index}. [{sender}] {subject}"
    if date:
        line += f" ({date})"
    if email_id:
        line += f" — id={email_id}"
    return line


async def _run_list_emails(tools: "BusinessTools", args: dict[str, str]) -> str:
    """List recent inbox emails via the connected mail provider (read-only)."""
    provider = (args.get("provider") or "gmail").strip().lower()
    try:
        max_results = max(1, min(int(args.get("max_results") or 10), 25))
    except (TypeError, ValueError):
        max_results = 10

    wrapper = _require_mail_provider(tools, provider)
    emails = await wrapper.list_emails(max_results=max_results)
    if emails and isinstance(emails[0], dict) and "error" in emails[0]:
        raise BusinessToolError(str(emails[0]["error"]))
    if not emails:
        return f"📭 No emails found in the {provider} inbox."
    lines = [
        _format_email(i + 1, e)
        for i, e in enumerate(emails)
        if isinstance(e, dict)
    ]
    return f"📬 {len(lines)} most recent emails ({provider}):\n" + "\n".join(lines)


async def _run_draft_reply(tools: "BusinessTools", args: dict[str, str]) -> str:
    email_id = args["email_id"]
    gmail = _require_gmail(tools)
    result = await gmail.draft_reply(email_id=email_id, body=args["body"])
    _check_error(result)
    return f"✅ Draft reply created for {email_id}"


async def _run_archive_email(tools: "BusinessTools", args: dict[str, str]) -> str:
    """Archive messages via the selected mail provider (gmail or outlook)."""
    provider = args.get("provider") or "gmail"
    mail = _require_mail_provider(tools, provider)
    ids = _parse_message_ids(args["message_ids"])
    result = await mail.archive_emails(ids)
    _check_error(result)
    return f"✅ Archived {len(ids)} message(s) via {provider}"


async def _run_mark_read(tools: "BusinessTools", args: dict[str, str]) -> str:
    """Mark messages read via the selected mail provider (gmail or outlook)."""
    provider = args.get("provider") or "gmail"
    mail = _require_mail_provider(tools, provider)
    ids = _parse_message_ids(args["message_ids"])
    result = await mail.mark_read(ids)
    _check_error(result)
    return f"✅ Marked {len(ids)} message(s) read via {provider}"


async def _run_auth_connect(tools: "BusinessTools", args: dict[str, str]) -> str:
    """Mint a Composio sign-in link for a toolkit and return it to the user.

    SECURITY: the returned link binds whoever signs in to the agent identity
    — it must only be sent to authorized chats (``handle()`` already gates
    every event through the pairing check before actions can run).
    """
    toolkit = (args.get("toolkit") or "").strip().lower()
    if toolkit not in AUTH_CONNECT_TOOLKITS:
        raise BusinessToolError(
            f"Unknown toolkit '{toolkit}' for AUTH_CONNECT — "
            "supported toolkits: gmail, outlook."
        )
    composio = getattr(tools, "composio", None)
    if composio is None:
        raise BusinessToolError(
            "Composio unavailable — COMPOSIO_API_KEY not set or the SDK "
            "failed to initialise."
        )
    result = await composio.create_connection_link(toolkit)
    _check_error(result)
    url = result.get("redirect_url")
    if not url:
        raise BusinessToolError(
            "Composio did not return a sign-in link for the connection."
        )
    return (
        f"🔐 Connect your {toolkit.capitalize()} account — open this link "
        "in a browser, click it, and sign in:\n"
        f"{url}\n"
        "Once you sign in, the account is bound to the agent and mail "
        "actions will work."
    )


async def _run_read_local_file(tools: "BusinessTools", args: dict[str, str]) -> str:
    path = args["path"]
    result = await tools.local_file.read_file(path)

    if "error" in result:
        return f"❌ Could not read {path}: {result['error']}"

    content = result["content"]
    truncated = " (truncated)" if result.get("truncated") else ""
    return f"📄 {result['path']}{truncated}\n\n{content}"


async def _run_write_local_file(tools: "BusinessTools", args: dict[str, str]) -> str:
    path = args["path"]
    result = await tools.local_file.write_file(path, args["content"])

    if "error" in result:
        return f"❌ Could not write {path}: {result['error']}"

    return f"✅ Wrote {result['path']} ({result['bytes_written']} bytes)"


ACTIONS: dict[str, ActionSpec] = {
    "SEND_EMAIL": ActionSpec(
        required=["to", "subject", "body"],
        defaults={},
        schema={
            "to": {"type": "string", "description": "Recipient email address"},
            "subject": {"type": "string", "description": "Email subject line"},
            "body": {"type": "string", "description": "Email body text"},
        },
        description="Send an email via Gmail.",
        describe=lambda a: f"Send email to {a['to']}: {a['subject']}",
        execute=_run_send_email,
    ),
    "CALENDAR_WRITE": ActionSpec(
        required=["title", "start", "end"],
        defaults={"description": ""},
        schema={
            "title": {"type": "string", "description": "Event title"},
            "start": {"type": "string", "description": "ISO 8601 start datetime"},
            "end": {"type": "string", "description": "ISO 8601 end datetime"},
            "description": {"type": "string", "description": "Event description"},
        },
        description="Create a calendar event.",
        describe=lambda a: f"Create calendar event '{a['title']}' ({a['start']} → {a['end']})",
        execute=_run_create_event,
    ),
    "BLOCK_TIME": ActionSpec(
        required=["title", "start", "end"],
        defaults={},
        schema={
            "title": {"type": "string", "description": "Description of the time block"},
            "start": {"type": "string", "description": "ISO 8601 start datetime"},
            "end": {"type": "string", "description": "ISO 8601 end datetime"},
        },
        description="Block off time on the calendar.",
        describe=lambda a: f"Block time for '{a['title']}' ({a['start']} → {a['end']})",
        execute=_run_block_time,
    ),
    "LIST_CALENDAR": ActionSpec(
        required=[],
        defaults={"date": ""},
        schema={
            "date": {
                "type": "string",
                "description": "Optional date to list events for (YYYY-MM-DD). Defaults to today.",
            },
        },
        description="List calendar events for a day (read-only, uses the local calendar).",
        describe=lambda a: f"List calendar events for {a['date'] or 'today'}",
        execute=_run_list_calendar,
    ),
    "LIST_EMAILS": ActionSpec(
        required=[],
        defaults={"provider": "gmail", "max_results": "10"},
        schema={
            "provider": {
                "type": "string",
                "enum": ["gmail", "outlook"],
                "description": "Mail provider to read from (gmail or outlook). Default: the reader profile's mailbox preference.",
            },
            "max_results": {
                "type": "string",
                "description": "How many recent emails to list (1-25, default 10).",
            },
        },
        description="List recent inbox emails for a provider (read-only).",
        describe=lambda a: f"List {a['max_results'] or 10} recent emails ({a['provider']})",
        execute=_run_list_emails,
    ),
    "DRAFT": ActionSpec(
        required=["email_id", "body"],
        defaults={},
        schema={
            "email_id": {"type": "string", "description": "ID of the email to reply to"},
            "body": {"type": "string", "description": "Draft reply body text"},
        },
        description="Create a draft reply to an email.",
        describe=lambda a: f"Draft reply to message {a['email_id']}",
        execute=_run_draft_reply,
    ),
    "ARCHIVE_EMAIL": ActionSpec(
        required=["message_ids"],
        defaults={"provider": "gmail"},
        schema={
            "message_ids": {
                "type": "string",
                "description": "Comma-separated message IDs to archive",
            },
            "provider": {
                "type": "string",
                "enum": ["gmail", "outlook"],
                "description": "Mail provider to act on (default: gmail)",
            },
        },
        description=(
            "Archive email messages — remove them from the inbox without "
            "deleting (Gmail or Outlook)."
        ),
        describe=lambda a: (
            f"Archive messages {a['message_ids']} via {a.get('provider') or 'gmail'}"
        ),
        execute=_run_archive_email,
    ),
    "MARK_READ": ActionSpec(
        required=["message_ids"],
        defaults={"provider": "gmail"},
        schema={
            "message_ids": {
                "type": "string",
                "description": "Comma-separated message IDs to mark as read",
            },
            "provider": {
                "type": "string",
                "enum": ["gmail", "outlook"],
                "description": "Mail provider to act on (default: gmail)",
            },
        },
        description="Mark email messages as read (Gmail or Outlook).",
        describe=lambda a: (
            f"Mark messages {a['message_ids']} read via {a.get('provider') or 'gmail'}"
        ),
        execute=_run_mark_read,
    ),
    "AUTH_CONNECT": ActionSpec(
        required=["toolkit"],
        defaults={},
        schema={
            "toolkit": {
                "type": "string",
                "enum": ["gmail", "outlook"],
                "description": "Toolkit to connect (gmail or outlook)",
            },
        },
        description=(
            "Mint a sign-in link to connect a mail toolkit's account "
            "(Gmail or Outlook) via Composio managed OAuth."
        ),
        describe=lambda a: f"Connect {a['toolkit']} via a Composio sign-in link",
        execute=_run_auth_connect,
    ),
    "READ_LOCAL_FILE": ActionSpec(
        required=["path"],
        defaults={},
        schema={
            "path": {"type": "string", "description": "Path to file under a configured local_file_paths root"},
        },
        description="Read a text file from a configured local directory.",
        describe=lambda a: f"Read local file {a['path']}",
        execute=_run_read_local_file,
    ),
    "WRITE_LOCAL_FILE": ActionSpec(
        required=["path", "content"],
        defaults={},
        schema={
            "path": {"type": "string", "description": "Path to file under a configured local_file_paths root"},
            "content": {"type": "string", "description": "Text content to write"},
        },
        description="Write a text file to a configured local directory.",
        describe=lambda a: f"Write local file {a['path']}",
        execute=_run_write_local_file,
    ),
    "ASK_USER": ActionSpec(
        required=["question", "question_type"],
        defaults={"choices": "", "default": ""},
        schema={
            "question": {"type": "string", "description": "The clarification question to ask the user"},
            "question_type": {
                "type": "string",
                "enum": ["text", "choice", "confirm"],
                "description": "Question type: confirm (yes/no), choice (pick one), or text (returns default)",
            },
            "choices": {"type": "string", "description": "Comma-separated choices when question_type=choice"},
            "default": {"type": "string", "description": "Default answer if the user does not respond in time"},
        },
        description=(
            "Ask the user a clarifying question mid-task. "
            "Use confirm for yes/no, choice for a list of options, text when the default is acceptable."
        ),
        describe=lambda a: f"Ask user: {a['question']}",
        execute=_run_ask_user,
    ),
}
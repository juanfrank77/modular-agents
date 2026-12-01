"""
agents/business/tools/outlook.py
--------------------------------
Outlook (Microsoft Graph) integration for the Business agent via Composio.

Mirrors :mod:`agents.business.tools.gmail` — same shape, same dict contract:
each method returns the raw result dict from
:meth:`core.composio_tool.ComposioTool.execute`, which puts an ``"error"`` key
in the dict on failure and the tool's data on success.

Usage:
    from core.composio_tool import ComposioTool
    from agents.business.tools.outlook import OutlookTool

    composio = ComposioTool(api_key="...", user_id="alice")
    outlook = OutlookTool(composio=composio)

    emails = await outlook.list_emails(max_results=5)
    result = await outlook.send_email(to="bob@example.com", subject="Hi", body="Hello!")
    draft  = await outlook.draft_reply(email_id="msg_123", body="Thanks!")
    await outlook.archive_emails(["AAMk..."])   # move to the archive folder
    await outlook.mark_read(["AAMk..."])        # batch isRead=true
"""

from __future__ import annotations

from core.composio_tool import ComposioTool
from core.logger import get_logger

log = get_logger("outlook_tool")

# Microsoft Graph $batch sub-request limit — never send more than 20 message
# operations in a single OUTLOOK_BATCH_* call.
_BATCH_LIMIT = 20


def _chunks(ids: list[str], size: int) -> list[list[str]]:
    return [ids[i : i + size] for i in range(0, len(ids), size)]


class OutlookTool:
    """Outlook mail operations powered by Composio.

    Each method maps to Composio Outlook action slug(s) and returns the raw
    result dict produced by the SDK.  On error the dict will contain an
    ``"error"`` key (handled transparently by :meth:`ComposioTool.execute`).

    Args:
        composio: An initialised :class:`~core.composio_tool.ComposioTool`
                  instance shared across tools.
    """

    def __init__(self, composio: ComposioTool) -> None:
        self._composio = composio
        log.debug("OutlookTool initialised", event="outlook_init")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def list_emails(self, max_results: int = 10) -> list[dict]:
        """Fetch recent emails from the user's Outlook inbox.

        Args:
            max_results: Maximum number of email summaries to return.
                         Defaults to 10.

        Returns:
            List of email dicts, or a single-item list containing an error
            dict if the action fails.
        """
        log.debug(
            "list_emails",
            event="outlook_list_emails",
            max_results=max_results,
        )
        result = await self._composio.execute(
            "OUTLOOK_QUERY_EMAILS",
            top=max_results,
            folder="inbox",
        )
        if "error" in result:
            log.warning(
                "list_emails failed",
                event="outlook_list_emails_error",
                error=result["error"],
            )
            return [result]
        messages: list[dict] = result.get(
            "value", result.get("messages", result.get("data", [result]))
        )
        log.debug(
            "list_emails complete",
            event="outlook_list_emails_done",
            count=len(messages),
        )
        return messages

    async def send_email(self, to: str, subject: str, body: str) -> dict:
        """Send an email via Outlook.

        Uses draft-then-send: the draft is created first (returns message
        details) and then sent via ``OUTLOOK_SEND_DRAFT``.  Graph's direct
        send endpoint returns HTTP 202 with no message details, so the draft
        route is used to keep the send tracked and verifiable.

        Args:
            to: Recipient email address.
            subject: Email subject line.
            body: Plain-text email body.

        Returns:
            Result dict from Composio (contains the sent message details on
            success, or ``"error"`` on failure).
        """
        if not to.strip() or not subject.strip() or not body.strip():
            raise ValueError("send_email requires non-empty to, subject, and body")
        log.debug(
            "send_email",
            event="outlook_send_email",
            to=to,
            subject=subject,
        )
        draft = await self._composio.execute(
            "OUTLOOK_CREATE_DRAFT",
            subject=subject,
            body=body,
            to_recipients=[to],
        )
        if "error" in draft:
            log.warning(
                "send_email draft failed",
                event="outlook_send_email_error",
                to=to,
                error=draft["error"],
            )
            return draft
        draft_id = _extract_draft_id(draft)
        if not draft_id:
            error = "Outlook draft created but no draft ID in the response"
            log.warning(
                "send_email draft failed",
                event="outlook_send_email_error",
                to=to,
                error=error,
            )
            return {"error": error}
        result = await self._composio.execute(
            "OUTLOOK_SEND_DRAFT",
            message_id=draft_id,
        )
        if "error" in result:
            log.warning(
                "send_email failed",
                event="outlook_send_email_error",
                to=to,
                error=result["error"],
            )
        else:
            log.debug(
                "send_email complete",
                event="outlook_send_email_done",
                to=to,
            )
        return result

    async def draft_reply(self, email_id: str, body: str) -> dict:
        """Create a draft reply to an existing email thread.

        Args:
            email_id: The Microsoft Graph message ID to reply to.
            body: Plain-text body for the draft reply.

        Returns:
            Result dict from Composio (contains the draft details on
            success, or ``"error"`` on failure).
        """
        log.debug(
            "draft_reply",
            event="outlook_draft_reply",
            email_id=email_id,
        )
        result = await self._composio.execute(
            "OUTLOOK_CREATE_DRAFT_REPLY",
            message_id=email_id,
            comment=body,
        )
        if "error" in result:
            log.warning(
                "draft_reply failed",
                event="outlook_draft_reply_error",
                email_id=email_id,
                error=result["error"],
            )
        else:
            log.debug(
                "draft_reply complete",
                event="outlook_draft_reply_done",
                email_id=email_id,
            )
        return result

    async def reply(self, email_id: str, body: str) -> dict:
        """Reply to an existing email immediately (no draft, no approval gap
        beyond the caller's own gating).

        Args:
            email_id: The Microsoft Graph message ID to reply to.
            body: Plain-text reply body.

        Returns:
            Result dict from Composio (or ``"error"`` on failure).
        """
        if not email_id.strip() or not body.strip():
            raise ValueError("reply requires non-empty email_id and body")
        log.debug(
            "reply",
            event="outlook_reply",
            email_id=email_id,
        )
        result = await self._composio.execute(
            "OUTLOOK_REPLY_EMAIL",
            message_id=email_id,
            comment=body,
        )
        if "error" in result:
            log.warning(
                "reply failed",
                event="outlook_reply_error",
                email_id=email_id,
                error=result["error"],
            )
        else:
            log.debug(
                "reply complete",
                event="outlook_reply_done",
                email_id=email_id,
            )
        return result

    async def archive_emails(self, message_ids: list[str]) -> dict:
        """Move messages to the archive folder (out of the inbox).

        Uses ``OUTLOOK_BATCH_MOVE_MESSAGES`` with ``destination_id="archive"``.
        Batches are chunked to Microsoft Graph's 20-item sub-request limit.

        Args:
            message_ids: Non-empty list of Microsoft Graph message IDs.

        Returns:
            ``{"moved": N}`` on success, or ``"error"`` dict on failure.
        """
        _require_ids(message_ids, "archive_emails")
        log.debug(
            "archive_emails",
            event="outlook_archive_emails",
            count=len(message_ids),
        )
        moved = 0
        for batch in _chunks(message_ids, _BATCH_LIMIT):
            result = await self._composio.execute(
                "OUTLOOK_BATCH_MOVE_MESSAGES",
                message_ids=batch,
                destination_id="archive",
            )
            if "error" in result:
                log.warning(
                    "archive_emails failed",
                    event="outlook_archive_emails_error",
                    error=result["error"],
                )
                return result
            moved += len(batch)
        log.debug(
            "archive_emails complete",
            event="outlook_archive_emails_done",
            moved=moved,
        )
        return {"moved": moved}

    async def mark_read(self, message_ids: list[str]) -> dict:
        """Mark messages as read.

        Uses ``OUTLOOK_BATCH_UPDATE_MESSAGES`` with ``patch={"isRead": True}``.
        Batches are chunked to Microsoft Graph's 20-item sub-request limit.

        Args:
            message_ids: Non-empty list of Microsoft Graph message IDs.

        Returns:
            ``{"updated": N}`` on success, or ``"error"`` dict on failure.
        """
        _require_ids(message_ids, "mark_read")
        log.debug(
            "mark_read",
            event="outlook_mark_read",
            count=len(message_ids),
        )
        updated = 0
        for batch in _chunks(message_ids, _BATCH_LIMIT):
            result = await self._composio.execute(
                "OUTLOOK_BATCH_UPDATE_MESSAGES",
                updates=[
                    {"message_id": mid, "patch": {"isRead": True}} for mid in batch
                ],
            )
            if "error" in result:
                log.warning(
                    "mark_read failed",
                    event="outlook_mark_read_error",
                    error=result["error"],
                )
                return result
            updated += len(batch)
        log.debug(
            "mark_read complete",
            event="outlook_mark_read_done",
            updated=updated,
        )
        return {"updated": updated}


def _require_ids(message_ids: list[str], op: str) -> None:
    if not message_ids or any(not str(mid).strip() for mid in message_ids):
        raise ValueError(f"{op} requires a non-empty list of message IDs")


def _extract_draft_id(draft: dict) -> str | None:
    """Best-effort extraction of the draft's message ID from a Graph response."""
    for key in ("id", "draftId", "messageId"):
        value = draft.get(key)
        if value:
            return str(value)
    message = draft.get("message") if isinstance(draft.get("message"), dict) else None
    if message:
        for key in ("id", "draftId", "messageId"):
            value = message.get(key)
            if value:
                return str(value)
    return None

"""
test_outlook_tool.py
--------------------
Tests for agents/business/tools/outlook.py — the OutlookTool wrapper.
All Composio executions are mocked (AsyncMock on ComposioTool.execute);
verifies slug usage, the draft-then-send flow, batching for archive /
mark-read, and the {"error": ...} dict contract.

Run:
    python -m pytest tests/test_outlook_tool.py -x -q
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from agents.business.tools.outlook import OutlookTool

# Microsoft Graph well-known archive folder passed to OUTLOOK_BATCH_MOVE_MESSAGES
ARCHIVE_DESTINATION = "archive"


def _outlook(execute_side_effect=None, execute_return=None):
    """Build an OutlookTool whose ComposioTool.execute is an AsyncMock."""
    composio = MagicMock()
    composio.execute = AsyncMock(
        side_effect=execute_side_effect, return_value=execute_return
    )
    return OutlookTool(composio=composio), composio


class TestListEmails:
    @pytest.mark.asyncio
    async def test_queries_inbox_and_returns_message_list(self):
        tool, composio = _outlook(execute_return={"value": [{"id": "m1"}, {"id": "m2"}]})

        messages = await tool.list_emails(max_results=5)

        assert messages == [{"id": "m1"}, {"id": "m2"}]
        composio.execute.assert_awaited_once_with(
            "OUTLOOK_QUERY_EMAILS", top=5, folder="inbox"
        )

    @pytest.mark.asyncio
    async def test_error_result_returns_single_error_dict(self):
        tool, _ = _outlook(execute_return={"error": "no connected account"})

        messages = await tool.list_emails()

        assert messages == [{"error": "no connected account"}]


class TestSendEmailDraftThenSend:
    @pytest.mark.asyncio
    async def test_creates_draft_then_sends_it(self):
        tool, composio = _outlook(
            execute_side_effect=[{"id": "draft_1"}, {"id": "sent_1"}]
        )

        result = await tool.send_email(
            to="bob@example.com", subject="Hi", body="Hello!"
        )

        assert result == {"id": "sent_1"}
        assert composio.execute.await_count == 2
        first, second = composio.execute.await_args_list
        assert first.args[0] == "OUTLOOK_CREATE_DRAFT"
        assert first.kwargs["to_recipients"] == ["bob@example.com"]
        assert second.args[0] == "OUTLOOK_SEND_DRAFT"
        assert second.kwargs["message_id"] == "draft_1"

    @pytest.mark.asyncio
    async def test_draft_failure_returns_error_and_skips_send(self):
        tool, composio = _outlook(
            execute_side_effect=[{"error": "mailbox full"}]
        )

        result = await tool.send_email(to="b@x.com", subject="s", body="b")

        assert result == {"error": "mailbox full"}
        assert composio.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_draft_without_id_returns_error(self):
        tool, composio = _outlook(
            execute_side_effect=[{"subject": "no id in response"}]
        )

        result = await tool.send_email(to="b@x.com", subject="s", body="b")

        assert "error" in result
        assert composio.execute.await_count == 1

    @pytest.mark.asyncio
    async def test_send_failure_returns_error(self):
        tool, _ = _outlook(
            execute_side_effect=[{"id": "draft_1"}, {"error": "send failed"}]
        )

        result = await tool.send_email(to="b@x.com", subject="s", body="b")

        assert result == {"error": "send failed"}

    @pytest.mark.asyncio
    async def test_empty_fields_raise_value_error(self):
        tool, _ = _outlook()
        with pytest.raises(ValueError):
            await tool.send_email(to=" ", subject="s", body="b")


class TestDraftReply:
    @pytest.mark.asyncio
    async def test_uses_create_draft_reply_slug(self):
        tool, composio = _outlook(execute_return={"id": "draft_9"})

        result = await tool.draft_reply(email_id="msg_123", body="Thanks!")

        assert result == {"id": "draft_9"}
        composio.execute.assert_awaited_once_with(
            "OUTLOOK_CREATE_DRAFT_REPLY", message_id="msg_123", comment="Thanks!"
        )


class TestReply:
    @pytest.mark.asyncio
    async def test_uses_reply_email_slug(self):
        tool, composio = _outlook(execute_return={"ok": True})

        result = await tool.reply(email_id="msg_123", body="Right away.")

        assert result == {"ok": True}
        composio.execute.assert_awaited_once_with(
            "OUTLOOK_REPLY_EMAIL", message_id="msg_123", comment="Right away."
        )

    @pytest.mark.asyncio
    async def test_empty_fields_raise_value_error(self):
        tool, _ = _outlook()
        with pytest.raises(ValueError):
            await tool.reply(email_id="", body="hi")


class TestArchiveEmails:
    @pytest.mark.asyncio
    async def test_moves_to_archive_folder(self):
        tool, composio = _outlook(execute_return={"ok": True})

        result = await tool.archive_emails(["m1", "m2"])

        assert result == {"moved": 2}
        composio.execute.assert_awaited_once_with(
            "OUTLOOK_BATCH_MOVE_MESSAGES",
            message_ids=["m1", "m2"],
            destination_id=ARCHIVE_DESTINATION,
        )

    @pytest.mark.asyncio
    async def test_chunks_batches_over_graph_limit(self):
        ids = [f"m{i}" for i in range(45)]
        tool, composio = _outlook(execute_return={"ok": True})

        result = await tool.archive_emails(ids)

        assert result == {"moved": 45}
        assert composio.execute.await_count == 3
        sizes = [
            len(call.kwargs["message_ids"]) for call in composio.execute.await_args_list
        ]
        assert sizes == [20, 20, 5]
        for call in composio.execute.await_args_list:
            assert call.args[0] == "OUTLOOK_BATCH_MOVE_MESSAGES"
            assert call.kwargs["destination_id"] == ARCHIVE_DESTINATION

    @pytest.mark.asyncio
    async def test_batch_failure_returns_error(self):
        tool, _ = _outlook(execute_return={"error": "bad destination"})

        result = await tool.archive_emails(["m1"])

        assert result == {"error": "bad destination"}

    @pytest.mark.asyncio
    async def test_empty_ids_raise_value_error(self):
        tool, _ = _outlook()
        with pytest.raises(ValueError):
            await tool.archive_emails([])
        with pytest.raises(ValueError):
            await tool.archive_emails([" "])


class TestMarkRead:
    @pytest.mark.asyncio
    async def test_builds_is_read_updates(self):
        tool, composio = _outlook(execute_return={"ok": True})

        result = await tool.mark_read(["m1", "m2"])

        assert result == {"updated": 2}
        composio.execute.assert_awaited_once_with(
            "OUTLOOK_BATCH_UPDATE_MESSAGES",
            updates=[
                {"message_id": "m1", "patch": {"isRead": True}},
                {"message_id": "m2", "patch": {"isRead": True}},
            ],
        )

    @pytest.mark.asyncio
    async def test_chunks_batches_over_graph_limit(self):
        ids = [f"m{i}" for i in range(21)]
        tool, composio = _outlook(execute_return={"ok": True})

        result = await tool.mark_read(ids)

        assert result == {"updated": 21}
        assert composio.execute.await_count == 2
        sizes = [
            len(call.kwargs["updates"]) for call in composio.execute.await_args_list
        ]
        assert sizes == [20, 1]

    @pytest.mark.asyncio
    async def test_batch_failure_returns_error(self):
        tool, _ = _outlook(execute_return={"error": "one id invalid"})

        result = await tool.mark_read(["m1"])

        assert result == {"error": "one id invalid"}

"""
test_business_email_actions.py
------------------------------
Tests for the ARCHIVE_EMAIL, MARK_READ, and AUTH_CONNECT Business actions
(agents/business/actions.py + agents/business/agent.py):

- approval path: approved actions execute for real on the right wrapper
  (gmail by default, outlook via the provider arg)
- scoped-error path: unavailable provider / unknown provider / toolkit
  errors name only the affected integration
- AUTH_CONNECT: returns a user-facing message containing the sign-in URL
- AUTH_CONNECT for an unauthorized chat never executes (handle() gate)

Run:
    python -m pytest tests/test_business_email_actions.py -x -q
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from agents.business.agent import BusinessAgent
from agents.business.tools import BusinessTools
from core.protocols import EventType, AgentEvent, LLMResult, Message, ToolCall


def _make_agent(check_action_return=True):
    settings = MagicMock()
    settings.business_agent_autonomy = "supervised"
    settings.composio_api_key = "key123"
    settings.composio_user_id = "alice"
    agent = BusinessAgent(
        settings=settings,
        storage=MagicMock(),
        notifier=MagicMock(),
        llm=MagicMock(),
        memory=MagicMock(),
        safety=MagicMock(),
    )
    agent.safety.check_action = AsyncMock(return_value=check_action_return)
    return agent


def _tools(gmail=None, outlook=None, composio=None):
    return BusinessTools(
        gmail=gmail,
        calendar=AsyncMock(),
        local_file=AsyncMock(),
        outlook=outlook,
        composio=composio,
    )


class TestArchiveEmailAction:
    @pytest.mark.asyncio
    async def test_archives_via_gmail_by_default(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock())
        tools.gmail.archive_emails = AsyncMock(return_value={})
        agent._tools = tools

        response = "ACTION: ARCHIVE_EMAIL | message_ids=abc123,def456"
        result = await agent._handle_action_proposal("chat1", response)

        assert "✅ Archived 2 message(s) via gmail" in result
        assert "ACTION:" not in result
        tools.gmail.archive_emails.assert_awaited_once_with(["abc123", "def456"])
        call_kwargs = agent.safety.check_action.call_args.kwargs
        assert call_kwargs["action_type"].name == "WRITE_LOW"

    @pytest.mark.asyncio
    async def test_archives_via_outlook_when_provider_set(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock(), outlook=AsyncMock())
        tools.outlook.archive_emails = AsyncMock(return_value={})
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: ARCHIVE_EMAIL | message_ids=AAMk1 provider=outlook"
        )

        assert "✅ Archived 1 message(s) via outlook" in result
        tools.outlook.archive_emails.assert_awaited_once_with(["AAMk1"])
        tools.gmail.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_tool_error_surfaces_scoped_failure(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock())
        tools.gmail.archive_emails = AsyncMock(
            return_value={"error": "404 No connected account found for user u1"}
        )
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: ARCHIVE_EMAIL | message_ids=abc123"
        )

        assert "❌ Action failed: 404 No connected account found" in result


class TestMarkReadAction:
    @pytest.mark.asyncio
    async def test_marks_read_via_gmail_by_default(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock())
        tools.gmail.mark_read = AsyncMock(return_value={})
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: MARK_READ | message_ids=abc123"
        )

        assert "✅ Marked 1 message(s) read via gmail" in result
        tools.gmail.mark_read.assert_awaited_once_with(["abc123"])

    @pytest.mark.asyncio
    async def test_marks_read_via_outlook_native_tool_call_path(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock(), outlook=AsyncMock())
        tools.outlook.mark_read = AsyncMock(return_value={})
        agent._tools = tools
        agent.llm.complete = AsyncMock(return_value=LLMResult(text="Done."))

        llm_result = LLMResult(
            tool_calls=[
                ToolCall(
                    id="call_1",
                    name="MARK_READ",
                    args={"message_ids": "AAMk1,AAMk2", "provider": "outlook"},
                )
            ],
            raw_assistant={"raw": True},
        )
        result = await agent._handle_tool_call(
            "chat1",
            [Message(role="user", content="hi")],
            "system prompt",
            llm_result,
        )

        assert result == "Done."
        tools.outlook.mark_read.assert_awaited_once_with(["AAMk1", "AAMk2"])
        follow_up_kwargs = agent.llm.complete.call_args.kwargs
        # personal/main carries the F5 contract: ALL tool results are passed
        # back as a list (tool_results), not a single tool_result.
        assert "✅ Marked 2 message(s) read via outlook" in (
            follow_up_kwargs["tool_results"][0].content
        )


class TestScopedFailures:
    @pytest.mark.asyncio
    async def test_outlook_unavailable_names_outlook_only(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock(), outlook=None)
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1",
            "ACTION: ARCHIVE_EMAIL | message_ids=AAMk1 provider=outlook",
        )

        assert "❌ Action failed: Outlook unavailable" in result
        assert "Gmail, calendar, and local files are unaffected" in result

    @pytest.mark.asyncio
    async def test_gmail_unavailable_names_gmail_only(self):
        agent = _make_agent()
        tools = _tools(gmail=None)
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: MARK_READ | message_ids=abc123"
        )

        assert "❌ Action failed: Gmail unavailable" in result
        assert "Calendar and local files are unaffected" in result

    @pytest.mark.asyncio
    async def test_unknown_provider_is_scoped_error(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock(), outlook=AsyncMock())
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1",
            "ACTION: ARCHIVE_EMAIL | message_ids=abc123 provider=yahoo",
        )

        assert "❌ Action failed: Unknown mail provider 'yahoo'" in result
        tools.gmail.assert_not_awaited()
        tools.outlook.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_message_ids_fails_before_approval(self):
        agent = _make_agent()
        result = await agent._handle_action_proposal(
            "chat1", "ACTION: ARCHIVE_EMAIL | provider=outlook"
        )

        assert "missing required argument 'message_ids'" in result
        agent.safety.check_action.assert_not_called()


class TestAuthConnectAction:
    @pytest.mark.asyncio
    async def test_returns_message_with_sign_in_url(self):
        agent = _make_agent()
        composio = AsyncMock()
        composio.create_connection_link = AsyncMock(
            return_value={
                "redirect_url": "https://connect.composio.dev/abc123",
                "connection_request_id": "cr_1",
            }
        )
        tools = _tools(composio=composio)
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: AUTH_CONNECT | toolkit=outlook"
        )

        assert "https://connect.composio.dev/abc123" in result
        assert "sign in" in result
        composio.create_connection_link.assert_awaited_once_with("outlook")
        call_kwargs = agent.safety.check_action.call_args.kwargs
        assert call_kwargs["action_type"].name == "WRITE_LOW"

    @pytest.mark.asyncio
    async def test_unknown_toolkit_is_scoped_error(self):
        agent = _make_agent()
        composio = AsyncMock()
        composio.create_connection_link = AsyncMock()
        agent._tools = _tools(composio=composio)

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: AUTH_CONNECT | toolkit=slack"
        )

        assert "Unknown toolkit 'slack'" in result
        composio.create_connection_link.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_composio_unavailable_is_scoped_error(self):
        agent = _make_agent()
        agent._tools = _tools(composio=None)

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: AUTH_CONNECT | toolkit=gmail"
        )

        assert "❌ Action failed: Composio unavailable" in result

    @pytest.mark.asyncio
    async def test_link_error_surfaces_scoped_failure(self):
        agent = _make_agent()
        composio = AsyncMock()
        composio.create_connection_link = AsyncMock(
            return_value={"error": "404 auth config not found"}
        )
        agent._tools = _tools(composio=composio)

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: AUTH_CONNECT | toolkit=gmail"
        )

        assert "❌ Action failed: 404 auth config not found" in result

    @pytest.mark.asyncio
    async def test_unauthorized_chat_never_executes_auth_connect(self):
        agent = _make_agent()
        composio = AsyncMock()
        composio.create_connection_link = AsyncMock()
        agent._tools = _tools(composio=composio)
        # Unpaired chat → the handle() auth gate must short-circuit before
        # the agent ever mints or sends a sign-in link.
        agent.safety.pairing.is_paired = MagicMock(return_value=False)

        event = AgentEvent(
            type=EventType.USER_MESSAGE,
            agent_name="business",
            chat_id="stranger_chat",
            text="ACTION: AUTH_CONNECT | toolkit=outlook",
        )
        response = await agent.handle(event)

        assert response.text == "Unauthorized."
        assert response.success is False
        composio.create_connection_link.assert_not_awaited()
        agent.safety.check_action.assert_not_awaited()


class TestListEmailsAction:
    @pytest.mark.asyncio
    async def test_lists_via_gmail_by_default_with_ids_preserved(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock())
        tools.gmail.list_emails = AsyncMock(
            return_value=[
                {
                    "messageId": "1a2316c23ad26f1b",
                    "subject": "Security alert",
                    "from": "google.com",
                }
            ]
        )
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: LIST_EMAILS | max_results=3"
        )

        assert "1 most recent emails (gmail)" in result
        assert "[google.com] Security alert" in result
        # The message id must survive verbatim so ARCHIVE/MARK_READ/DRAFT can
        # target it afterwards — identifiers are never truncated.
        assert "id=1a2316c23ad26f1b" in result
        tools.gmail.list_emails.assert_awaited_once_with(max_results=3)
        call_kwargs = agent.safety.check_action.call_args.kwargs
        assert call_kwargs["action_type"].name == "READ"

    @pytest.mark.asyncio
    async def test_lists_via_outlook_with_graph_sender_shape(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock(), outlook=AsyncMock())
        tools.outlook.list_emails = AsyncMock(
            return_value=[
                {
                    "id": "AAMkLONGID=",
                    "subject": "Quarterly report",
                    "from": {"emailAddress": {"name": "Ana", "address": "ana@x.com"}},
                    "receivedDateTime": "2026-12-01T09:00:00Z",
                }
            ]
        )
        agent._tools = tools

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: LIST_EMAILS | provider=outlook"
        )

        assert "(outlook)" in result
        assert "[ana@x.com] Quarterly report (2026-12-01T09:00:00Z)" in result
        assert "id=AAMkLONGID=" in result
        tools.outlook.list_emails.assert_awaited_once_with(max_results=10)

    @pytest.mark.asyncio
    async def test_scoped_error_when_provider_unavailable(self):
        agent = _make_agent()
        agent._tools = _tools(gmail=AsyncMock(), outlook=None)

        result = await agent._handle_action_proposal(
            "chat1", "ACTION: LIST_EMAILS | provider=outlook"
        )

        assert "❌" in result
        assert "Outlook unavailable" in result

    @pytest.mark.asyncio
    async def test_empty_inbox_message(self):
        agent = _make_agent()
        tools = _tools(gmail=AsyncMock())
        tools.gmail.list_emails = AsyncMock(return_value=[])
        agent._tools = tools

        result = await agent._handle_action_proposal("chat1", "ACTION: LIST_EMAILS")

        assert "No emails found in the gmail inbox" in result

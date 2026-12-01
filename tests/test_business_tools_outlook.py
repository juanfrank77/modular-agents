"""
test_business_tools_outlook.py
------------------------------
Tests for the Outlook wrapper wiring in agents/business/tools/__init__.py:
OutlookTool builds whenever Gmail builds (same COMPOSIO_API_KEY prerequisite)
but degrades independently — an Outlook failure must never break Gmail, the
calendar, or local-file access, and must log a distinct warning event.

Run:
    python -m pytest tests/test_business_tools_outlook.py -x -q
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from agents.business.tools import BusinessTools, build_tools
from agents.business.tools.calendar import LocalCalendarTool


def _settings(calendar_db_path, api_key: str | None = "key123"):
    settings = MagicMock()
    settings.composio_api_key = api_key
    settings.composio_user_id = "alice"
    settings.calendar_db_path = calendar_db_path
    settings.local_file_paths = [Path("/tmp")]
    return settings


class TestOutlookBuildsAlongsideGmail:
    def test_outlook_built_when_composio_available(self, tmp_path):
        composio = MagicMock()
        with patch(
            "agents.business.tools.ComposioTool", return_value=composio
        ) as mock_ct:
            tools = build_tools(_settings(tmp_path / "cal.db"))

        mock_ct.assert_called_once_with(api_key="key123", user_id="alice")
        assert tools.gmail is not None
        assert tools.gmail._composio is composio
        assert tools.outlook is not None
        assert tools.outlook._composio is composio
        assert tools.composio is composio
        assert isinstance(tools.calendar, LocalCalendarTool)

    def test_outlook_shares_the_same_composio_instance(self, tmp_path):
        composio = MagicMock()
        with patch("agents.business.tools.ComposioTool", return_value=composio):
            tools = build_tools(_settings(tmp_path / "cal.db"))

        assert tools.gmail is not None
        assert tools.outlook is not None
        assert tools.gmail._composio is tools.outlook._composio


class TestOutlookDegradesIndependently:
    def test_no_api_key_degrades_gmail_and_outlook(self, tmp_path):
        tools = build_tools(_settings(tmp_path / "cal.db", api_key=""))

        assert tools.gmail is None
        assert tools.outlook is None
        assert tools.composio is None
        assert isinstance(tools.calendar, LocalCalendarTool)
        assert tools.local_file is not None

    def test_composio_init_failure_degrades_gmail_and_outlook(self, tmp_path):
        with patch(
            "agents.business.tools.ComposioTool",
            side_effect=RuntimeError("composio-anthropic is not installed"),
        ):
            tools = build_tools(_settings(tmp_path / "cal.db"))

        assert tools.gmail is None
        assert tools.outlook is None
        assert tools.composio is None
        assert isinstance(tools.calendar, LocalCalendarTool)

    def test_outlook_failure_keeps_gmail_calendar_and_files(self, tmp_path):
        composio = MagicMock()
        with patch("agents.business.tools.ComposioTool", return_value=composio):
            with patch(
                "agents.business.tools.outlook.OutlookTool",
                side_effect=RuntimeError("Outlook SDK exploded"),
            ):
                tools = build_tools(_settings(tmp_path / "cal.db"))

        assert tools.gmail is not None
        assert tools.outlook is None
        assert tools.composio is composio
        assert isinstance(tools.calendar, LocalCalendarTool)
        assert tools.local_file is not None

    def test_outlook_failure_never_raises(self, tmp_path):
        with patch("agents.business.tools.ComposioTool", return_value=MagicMock()):
            with patch(
                "agents.business.tools.outlook.OutlookTool",
                side_effect=Exception("boom"),
            ):
                tools = build_tools(_settings(tmp_path / "cal.db"))

        assert tools.gmail is not None
        assert tools.outlook is None


class TestDistinctWarningEvent:
    def test_outlook_failure_logs_outlook_unavailable_event(self, tmp_path, caplog):
        import logging

        with patch("agents.business.tools.ComposioTool", return_value=MagicMock()):
            with patch(
                "agents.business.tools.outlook.OutlookTool",
                side_effect=RuntimeError("sdk blew up"),
            ):
                with caplog.at_level(logging.WARNING):
                    tools = build_tools(_settings(tmp_path / "cal.db"))

        assert tools.outlook is None
        events = [r.getMessage() for r in caplog.records if "Outlook" in r.getMessage()]
        assert events, "expected an Outlook-specific warning log"

"""
test_composio_connection_link.py
--------------------------------
Tests for ComposioTool.create_connection_link (core/composio_tool.py) —
the managed-OAuth find-or-create + sign-in-link minting flow used by the
Business agent's AUTH_CONNECT action. All SDK calls are mocked.

Run:
    python -m pytest tests/test_composio_connection_link.py -x -q
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import core.composio_tool as mod


def _make_composio_tool(monkeypatch, auth_configs=None):
    """Build a ComposioTool with a fully mocked SDK.

    ``auth_configs`` is a list of (name, toolkit_slug, config_id) tuples
    returned by auth_configs.list().
    """
    fake_sdk = MagicMock()
    items = []
    for name, slug, config_id in auth_configs or []:
        cfg = MagicMock()
        cfg.model_dump.return_value = {
            "id": config_id,
            "name": name,
            "toolkit": {"slug": slug},
        }
        items.append(cfg)
    fake_sdk.auth_configs.list.return_value = MagicMock(items=items)
    fake_sdk.auth_configs.create.return_value = MagicMock(id="ac_new_1")

    monkeypatch.setattr(mod, "_COMPOSIO_AVAILABLE", True)
    monkeypatch.setattr(mod, "Composio", MagicMock(return_value=fake_sdk))
    tool = mod.ComposioTool(api_key="key", user_id="u1")
    return tool, fake_sdk


class TestCreateConnectionLink:
    @pytest.mark.asyncio
    async def test_reuses_existing_managed_auth_config(self, monkeypatch):
        tool, fake_sdk = _make_composio_tool(
            monkeypatch,
            auth_configs=[("business-outlook-managed", "outlook", "ac_existing")],
        )
        fake_sdk.connected_accounts.link.return_value = MagicMock(
            redirect_url="https://connect.composio.dev/xyz", id="cr_1"
        )

        result = await tool.create_connection_link("outlook")

        assert result == {
            "redirect_url": "https://connect.composio.dev/xyz",
            "connection_request_id": "cr_1",
        }
        fake_sdk.auth_configs.create.assert_not_called()
        fake_sdk.connected_accounts.link.assert_called_once_with("u1", "ac_existing")

    @pytest.mark.asyncio
    async def test_creates_config_for_gmail_with_managed_defaults(self, monkeypatch):
        tool, fake_sdk = _make_composio_tool(monkeypatch, auth_configs=[])
        fake_sdk.connected_accounts.link.return_value = MagicMock(
            redirect_url="https://connect.composio.dev/g", id="cr_2"
        )

        result = await tool.create_connection_link("gmail")

        assert result["redirect_url"] == "https://connect.composio.dev/g"
        assert result["connection_request_id"] == "cr_2"
        fake_sdk.auth_configs.create.assert_called_once_with(
            "gmail",
            {"type": "use_composio_managed_auth", "name": "business-gmail-managed"},
        )
        fake_sdk.connected_accounts.link.assert_called_once_with("u1", "ac_new_1")

    @pytest.mark.asyncio
    async def test_creates_config_for_outlook_with_oauth_scopes(self, monkeypatch):
        tool, fake_sdk = _make_composio_tool(monkeypatch, auth_configs=[])
        fake_sdk.connected_accounts.link.return_value = MagicMock(
            redirect_url="https://connect.composio.dev/o", id="cr_3"
        )

        await tool.create_connection_link("outlook")

        toolkit, options = fake_sdk.auth_configs.create.call_args.args
        assert toolkit == "outlook"
        assert options["type"] == "use_composio_managed_auth"
        assert options["name"] == "business-outlook-managed"
        assert options["credentials"]["oauth_scopes"] == (
            "Mail.Read,Mail.ReadWrite,Mail.Send,offline_access,User.Read"
        )

    @pytest.mark.asyncio
    async def test_ignores_configs_of_other_toolkits(self, monkeypatch):
        # A gmail config exists but the link is for outlook — must create.
        tool, fake_sdk = _make_composio_tool(
            monkeypatch,
            auth_configs=[("business-gmail-managed", "gmail", "ac_gmail")],
        )
        fake_sdk.connected_accounts.link.return_value = MagicMock(
            redirect_url="https://connect.composio.dev/o2", id="cr_4"
        )

        await tool.create_connection_link("outlook")

        fake_sdk.auth_configs.create.assert_called_once()
        fake_sdk.connected_accounts.link.assert_called_once_with("u1", "ac_new_1")

    @pytest.mark.asyncio
    async def test_sdk_failure_maps_to_error_dict(self, monkeypatch):
        tool, fake_sdk = _make_composio_tool(monkeypatch, auth_configs=[])
        fake_sdk.auth_configs.list.side_effect = RuntimeError("api down")

        result = await tool.create_connection_link("gmail")

        assert "error" in result
        assert "api down" in result["error"]

    @pytest.mark.asyncio
    async def test_link_failure_maps_to_error_dict(self, monkeypatch):
        tool, fake_sdk = _make_composio_tool(monkeypatch, auth_configs=[])
        fake_sdk.connected_accounts.link.side_effect = RuntimeError("link 400")

        result = await tool.create_connection_link("gmail")

        assert "error" in result
        assert "link 400" in result["error"]

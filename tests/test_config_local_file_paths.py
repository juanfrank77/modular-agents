"""
test_config_local_file_paths.py
--------------------------------
Tests for Settings.local_file_paths — the memory context dir AND the memory
solutions dir are always part of the allowlist (F1 in
docs/specs/known-failure-modes.md, extended 2026-12-01): agents read their
own context assets (projects.md, preferences.md, mission-state.md) from
memory/context/ and skills auto-save artefacts (e.g. email digests) to
memory/solutions/, so both directories must be allowed even when
LOCAL_FILE_PATHS is unset.

Run:
    python -m pytest tests/test_config_local_file_paths.py -x -q
"""

from __future__ import annotations

from pathlib import Path

import pytest

from core.config import load_settings


@pytest.fixture(autouse=True)
def _clear_local_file_env(monkeypatch):
    # Hermeticity: the operator's real .env may define these (load_dotenv
    # only fills vars not already in os.environ, so a value leaked into the
    # process environment would silently win over the test's tmp .env).
    monkeypatch.delenv("LOCAL_FILE_PATHS", raising=False)
    monkeypatch.delenv("MEMORY_SOLUTIONS_DIR", raising=False)
    monkeypatch.delenv("MEMORY_CONTEXT_DIR", raising=False)


def _write_env(tmp_path: Path, extra: str = "") -> Path:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TELEGRAM_BOT_TOKEN=test-token\n"
        "KILO_API_KEY=test-key\n"
        f"{extra}"
    )
    return env_file


def test_context_and_solutions_dirs_allowed_by_default(tmp_path, monkeypatch):
    """LOCAL_FILE_PATHS unset → allowlist is context dir + solutions dir."""
    env_file = _write_env(tmp_path)
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert settings.local_file_paths == [
        Path("memory/context"),
        Path("memory/solutions"),
    ]


def test_env_roots_and_default_dirs_combined(tmp_path, monkeypatch):
    """LOCAL_FILE_PATHS set → extra roots come first, defaults appended."""
    env_file = _write_env(tmp_path, extra="LOCAL_FILE_PATHS=/tmp,/var/notes\n")
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert settings.local_file_paths == [
        Path("/tmp"),
        Path("/var/notes"),
        Path("memory/context"),
        Path("memory/solutions"),
    ]


def test_no_duplicate_when_env_names_default_dirs(tmp_path, monkeypatch):
    """LOCAL_FILE_PATHS already naming the default dirs → each listed once."""
    env_file = _write_env(
        tmp_path, extra="LOCAL_FILE_PATHS=memory/context,memory/solutions\n"
    )
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert settings.local_file_paths == [
        Path("memory/context"),
        Path("memory/solutions"),
    ]


def test_memory_context_dir_env_override(tmp_path, monkeypatch):
    """MEMORY_CONTEXT_DIR override → the overridden dir is the allowed one."""
    env_file = _write_env(
        tmp_path, extra="MEMORY_CONTEXT_DIR=custom/context\n"
    )
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert Path("custom/context") in settings.local_file_paths
    assert Path("memory/context") not in settings.local_file_paths
    # The solutions default is still present.
    assert Path("memory/solutions") in settings.local_file_paths


def test_memory_solutions_dir_env_override(tmp_path, monkeypatch):
    """MEMORY_SOLUTIONS_DIR override → the overridden dir replaces the default."""
    env_file = _write_env(
        tmp_path, extra="MEMORY_SOLUTIONS_DIR=custom/solutions\n"
    )
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file)
    assert Path("custom/solutions") in settings.local_file_paths
    assert Path("memory/solutions") not in settings.local_file_paths
    assert Path("memory/context") in settings.local_file_paths

"""Application factory contract: importing ``app`` has no startup side effects.

``app`` used to be built eagerly at import time, which opened a database pool,
applied Alembic migrations and ran ``init_db`` for every importer. These tests
pin the factory-only contract: importing the module must succeed with no
configuration and no database, while ``create_app()`` must still fail closed
when the required settings are missing.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_STARTUP_ENV_VARS = ("SECRET_KEY", "DATABASE_URL", "APP_ENV", "FLASK_ENV")


def _run_in_clean_process(code: str, **env_overrides: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a fresh interpreter without startup configuration."""
    env = os.environ.copy()
    for key in _STARTUP_ENV_VARS:
        env.pop(key, None)
    env.update(env_overrides)
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_import_app_is_side_effect_free_without_configuration_or_database() -> None:
    result = _run_in_clean_process("import app\nprint('app' in vars(app))\n")

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False", "import app created an application instance"


def test_create_app_requires_secret_key() -> None:
    result = _run_in_clean_process(
        "import app\n"
        "try:\n"
        "    app.create_app()\n"
        "except RuntimeError as exc:\n"
        "    print(exc)\n"
        "else:\n"
        "    raise SystemExit('create_app() did not raise RuntimeError')\n"
    )

    assert result.returncode == 0, result.stderr
    assert "SECRET_KEY" in result.stdout


def test_create_app_requires_database_url() -> None:
    result = _run_in_clean_process(
        "import app\n"
        "try:\n"
        "    app.create_app()\n"
        "except RuntimeError as exc:\n"
        "    print(exc)\n"
        "else:\n"
        "    raise SystemExit('create_app() did not raise RuntimeError')\n",
        SECRET_KEY="test-secret-key",
    )

    assert result.returncode == 0, result.stderr
    assert "DATABASE_URL" in result.stdout

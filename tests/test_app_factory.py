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

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_STARTUP_ENV_VARS = ("SECRET_KEY", "DATABASE_URL", "APP_ENV", "FLASK_ENV")


def _run_in_clean_process(code: str, **env_overrides: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a fresh interpreter without startup configuration."""
    env = os.environ.copy()
    for key in _STARTUP_ENV_VARS:
        env.pop(key, None)
    # An inherited bootstrap password would make create_app() connect to the
    # database to initialize the administrator, which these tests must not do.
    env["BOOTSTRAP_ADMIN_PASSWORD"] = ""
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


@pytest.mark.parametrize("target", ["wsgi:app", "app:app"])
def test_gunicorn_entrypoints_expose_a_flask_app(target: str) -> None:
    """``wsgi:app`` is the documented entrypoint; legacy ``app:app`` must keep working."""
    module_name = target.split(":")[0]
    result = _run_in_clean_process(
        "from unittest.mock import patch\n"
        "from flask import Flask\n"
        "with patch('backend.db.apply_pending_migrations'), patch('backend.db.init_db'):\n"
        f"    import {module_name} as entrypoint\n"
        "    print(isinstance(entrypoint.app, Flask))\n",
        SECRET_KEY="test-secret-key-0123456789abcdef0123456789abcdef",
        DATABASE_URL="postgresql://localhost/osp_test",
        APP_ENV="testing",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "True"


def test_deployment_entrypoints_use_wsgi_app() -> None:
    for relative in ("Dockerfile", "etc/systemd/system/osp-logbook.service"):
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert "wsgi:app" in text, relative
        assert " app:app" not in text, relative


def test_direct_execution_uses_the_canonical_app_module_limiter() -> None:
    """`python app.py` runs as __main__; routes import the limiter from `app`.

    Both must be the same initialized limiter, otherwise the login rate limit
    is skipped when the app is launched directly.
    """
    result = _run_in_clean_process(
        "import runpy\n"
        "from unittest.mock import patch\n"
        "from flask import Flask\n"
        "with patch('backend.db.apply_pending_migrations'), patch('backend.db.init_db'), "
        "patch.object(Flask, 'run', lambda *a, **k: None):\n"
        "    executed = runpy.run_path('app.py', run_name='__main__')\n"
        "import app\n"
        "print(executed['app'] is app.app, app.get_limiter().initialized)\n",
        SECRET_KEY="test-secret-key-0123456789abcdef0123456789abcdef",
        DATABASE_URL="postgresql://localhost/osp_test",
        APP_ENV="testing",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "True True"

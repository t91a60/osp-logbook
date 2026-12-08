"""Bundled assets must ship inside the backend package and resolve when installed.

The checks below deliberately avoid trusting the checkout: one verifies that
``[tool.setuptools.package-data]`` covers every shipped file, the other copies
only what a wheel would contain into a temporary directory and boots the app
from there.
"""

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path, PurePosixPath

import app as app_module

REPO_ROOT = Path(app_module.__file__).resolve().parent
PACKAGE_ROOT = REPO_ROOT / "backend"
ASSET_DIRS = ("templates", "static", "alembic")
ASSET_ROOT_FILES = ("alembic.ini",)

_INSTALLED_LAYOUT_CHECK = """
from pathlib import Path
from unittest.mock import patch

import backend.db as db

with (
    patch.object(db, "apply_pending_migrations"),
    patch.object(db, "init_db"),
    patch.object(db, "log_schema_version"),
):
    import backend.bootstrap as bootstrap

    with patch.object(bootstrap, "ensure_bootstrap_admin"):
        import app

application = app.app
installed = Path(app.__file__).resolve().parent
assert Path(application.template_folder).resolve() == installed / "backend" / "templates"
assert Path(application.static_folder).resolve() == installed / "backend" / "static"

template_source, _, _ = application.jinja_env.loader.get_source(
    application.jinja_env, "base.html"
)
assert template_source

client = application.test_client()
for url in ("/static/app.js", "/sw.js"):
    response = client.get(url)
    assert response.status_code == 200, (url, response.status_code)
    assert response.data

assert db.ALEMBIC_INI_PATH.is_file()
assert (db.ALEMBIC_SCRIPT_PATH / "env.py").is_file()
print("installed-layout-ok")
"""


def _package_data_patterns() -> list[str]:
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = pyproject["tool"]["setuptools"]["package-data"]["backend"]
    return [str(pattern) for pattern in patterns]


def _bundled_assets() -> list[Path]:
    assets = [PACKAGE_ROOT / name for name in ASSET_ROOT_FILES]
    for directory in ASSET_DIRS:
        assets.extend(
            path
            for path in (PACKAGE_ROOT / directory).rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        )
    return sorted(assets)


def _is_packaged(relative: str, patterns: list[str]) -> bool:
    return any(PurePosixPath(relative).match(pattern) for pattern in patterns)


def _copy_installed_layout(destination: Path) -> None:
    """Copy only what a wheel contains: package modules plus declared data files."""
    patterns = _package_data_patterns()
    for path in PACKAGE_ROOT.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(PACKAGE_ROOT).as_posix()
        if path.suffix != ".py" and not _is_packaged(relative, patterns):
            continue
        target = destination / "backend" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    shutil.copy2(REPO_ROOT / "app.py", destination / "app.py")


def test_package_data_declares_every_bundled_asset():
    """A new template/static/alembic file must not be silently dropped from wheels."""
    patterns = _package_data_patterns()
    missing = [
        path.relative_to(PACKAGE_ROOT).as_posix()
        for path in _bundled_assets()
        if not _is_packaged(path.relative_to(PACKAGE_ROOT).as_posix(), patterns)
    ]

    assert missing == [], f"add these to [tool.setuptools.package-data]: {missing}"


def test_isolated_install_resolves_bundled_assets(tmp_path):
    """Templates, static files and Alembic scripts work outside the checkout."""
    install = tmp_path / "site"
    _copy_installed_layout(install)
    script = tmp_path / "check_installed_layout.py"
    script.write_text(_INSTALLED_LAYOUT_CHECK, encoding="utf-8")
    env = {
        **os.environ,
        "PYTHONPATH": str(install),
        "PYTHONDONTWRITEBYTECODE": "1",
        "FLASK_ENV": "development",
        "SECRET_KEY": "x" * 32,
        "DATABASE_URL": "postgresql://localhost/osp_packaging_test",
        "BOOTSTRAP_ADMIN_PASSWORD": "",
    }

    completed = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "installed-layout-ok" in completed.stdout

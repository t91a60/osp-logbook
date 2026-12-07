"""Bundled assets must live inside the backend package so wheels ship them."""

from pathlib import Path

import app as app_module
from backend import db as db_module

PACKAGE_ROOT = Path(app_module.__file__).resolve().parent / "backend"


def test_templates_and_static_are_packaged_with_backend():
    assert (PACKAGE_ROOT / "templates" / "base.html").is_file()
    assert (PACKAGE_ROOT / "static" / "app.js").is_file()
    assert (PACKAGE_ROOT / "static" / "icons" / "icon-192.png").is_file()


def test_alembic_environment_is_packaged_with_backend():
    assert db_module.ALEMBIC_INI_PATH.is_file()
    assert (db_module.ALEMBIC_SCRIPT_PATH / "env.py").is_file()
    assert (db_module.ALEMBIC_SCRIPT_PATH / "baseline.sql").is_file()
    assert (db_module.ALEMBIC_SCRIPT_PATH / "versions").is_dir()


def test_app_factory_uses_bundled_asset_dirs(app):
    assert Path(app.template_folder).resolve() == (PACKAGE_ROOT / "templates").resolve()
    assert Path(app.static_folder).resolve() == (PACKAGE_ROOT / "static").resolve()

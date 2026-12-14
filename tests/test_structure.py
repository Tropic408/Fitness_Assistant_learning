"""Check application imports and migration metadata without network requests."""
import unittest
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.config import PROJECT_ROOT
from app.db.base import Base
from app.main import app
from main import app as compatibility_app


class TestProjectStructure(unittest.TestCase):
    def test_compatibility_entry_point(self):
        self.assertIs(app, compatibility_app)

    def test_existing_routes_are_registered(self):
        paths = app.openapi()["paths"]
        for path in ["/", "/hello/{name}", "/mail/test", "/auth/code",
                     "/auth/register", "/auth/login", "/plan"]:
            self.assertIn(path, paths)

    def test_models_registered(self):
        self.assertEqual(set(Base.metadata.tables), {"user", "email_code"})

    def test_environment_root(self):
        self.assertEqual(PROJECT_ROOT, Path(__file__).resolve().parents[1])

    def test_migration_history(self):
        config = Config(str(PROJECT_ROOT / "alembic.ini"))
        scripts = ScriptDirectory.from_config(config)
        self.assertEqual(scripts.get_heads(), ["43ed62b3940b"])

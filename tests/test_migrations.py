import os
import subprocess
import sys


def test_migrations_apply_and_match_models(tmp_path):
    """La migración inicial crea el esquema completo y no queda ninguna diferencia con los modelos."""
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'm.db'}"}
    root = os.path.dirname(os.path.dirname(__file__))
    for args in (["upgrade", "head"], ["check"], ["downgrade", "base"]):
        r = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=root, env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

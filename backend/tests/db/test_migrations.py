import subprocess
import sys
from pathlib import Path


def test_the_migrations_match_the_models():
    """A new migration must only hold what its author changed."""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=Path(__file__).parents[2],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr

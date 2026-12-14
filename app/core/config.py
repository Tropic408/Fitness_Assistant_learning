"""Environment loading shared by the application and migrations."""
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_environment() -> None:
    """Load the project .env without overriding process environment variables."""
    load_dotenv(PROJECT_ROOT / ".env")

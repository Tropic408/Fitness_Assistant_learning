"""Import ORM models so migration metadata includes every table."""
from app.models.user import EmailCode, User

__all__ = ["EmailCode", "User"]

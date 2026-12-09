"""Request helpers and input validation."""
import re
from datetime import date

from flask import current_app, g, request

from .db import connect

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def get_db():
    if "db" not in g:
        g.db = connect(current_app.config["TC"].DB_PATH)
    return g.db


def client_ip():
    return request.remote_addr


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Request body must be a JSON object.")
    return data


def text(data, key, label, minimum=1, maximum=120, required=True):
    value = data.get(key)
    if value is None or value == "":
        if required:
            raise ApiError(f"{label} is required.")
        return ""
    if not isinstance(value, str):
        raise ApiError(f"{label} must be text.")
    value = value.strip()
    if not (minimum <= len(value) <= maximum) or any(ord(c) < 32 and c not in "\n\t" for c in value):
        raise ApiError(f"{label} must be {minimum} to {maximum} characters.")
    return value


def email(data):
    value = text(data, "email", "Email", 5, 120).lower()
    if not EMAIL_RE.match(value):
        raise ApiError("Enter a valid email address.")
    return value


def new_password(data):
    value = data.get("password")
    if (not isinstance(value, str) or not 8 <= len(value) <= 128
            or not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value)):
        raise ApiError("Password needs at least 8 characters with a letter and a number.")
    return value


def iso_date(data, key, label, required=True):
    value = text(data, key, label, 10, 10, required)
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ApiError(f"{label} must be a valid date (YYYY-MM-DD).")


def integer(data, key, label, low, high):
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ApiError(f"{label} must be a whole number from {low} to {high}.")
    return value

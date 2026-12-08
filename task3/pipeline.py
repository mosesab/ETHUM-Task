from datetime import datetime

CLEAN_FIELDS = ["full_name", "email", "domain", "company", "updated_at"]
REJECTED_FIELDS = ["id", "reason"]


def clean_text(value):
    """Trim the outside and collapse runs of spaces inside."""
    return " ".join(value.split())


def clean_name(value):
    return clean_text(value).title()


def clean_email(value):
    return value.strip().lower()


def email_problem(email):
    """Return a rejection reason, or None when the email looks usable."""
    if not email:
        return "missing_email"

    if email.count("@") != 1:
        return "invalid_email"

    local, domain = email.split("@")
    if not local or not domain:
        return "invalid_email"
    if " " in email:
        return "invalid_email"
    if "." not in domain:
        return "invalid_email"
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return "invalid_email"

    return None


def parse_date(value):
    """Return a date for a strict YYYY-MM-DD string, otherwise None."""
    text = value.strip()
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return None

    year, month, day = text[:4], text[5:7], text[8:]
    if not (year.isdigit() and month.isdigit() and day.isdigit()):
        return None

    try:
        return datetime(int(year), int(month), int(day)).date()
    except ValueError:
        return None

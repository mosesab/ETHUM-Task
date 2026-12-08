import csv
import sys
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
    if " " in email or ".." in email:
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


def process_row(row, row_number):
    """Return ("rejected", row) or ("valid", (date, row_number, record))."""
    row_id = (row.get("id") or "").strip()
    email = clean_email(row.get("email") or "")

    reason = email_problem(email)
    if reason:
        return "rejected", {"id": row_id, "reason": reason}

    updated_at = (row.get("updated_at") or "").strip()
    parsed_date = parse_date(updated_at)
    if parsed_date is None:
        return "rejected", {"id": row_id, "reason": "invalid_date"}

    record = {
        "full_name": clean_name(row.get("full_name") or ""),
        "email": email,
        "domain": email.split("@")[1],
        "company": clean_text(row.get("company") or ""),
        "updated_at": updated_at,
    }
    return "valid", (parsed_date, row_number, record)


def merge_group(rows):
    """Newest non-empty value wins; an empty newer field keeps the older value."""
    merged = {}
    for _, _, record in sorted(rows, key=lambda item: (item[0], item[1])):
        for field, value in record.items():
            if value:
                merged[field] = value
    return merged


def run_pipeline(input_path, clean_path="clean.csv", rejected_path="rejected.csv"):
    groups = {}
    rejected_rows = []

    with open(input_path, newline="", encoding="utf-8") as input_file:
        for row_number, row in enumerate(csv.DictReader(input_file)):
            # Extra columns arrive under the None key; ignore them.
            if None in row:
                del row[None]

            if not any((value or "").strip() for value in row.values()):
                continue

            try:
                kind, payload = process_row(row, row_number)
            except Exception:
                # A broken row must never stop the whole file.
                row_id = (row.get("id") or "").strip()
                rejected_rows.append({"id": row_id, "reason": "invalid_email"})
                continue

            if kind == "rejected":
                rejected_rows.append(payload)
            else:
                groups.setdefault(payload[2]["email"], []).append(payload)

    clean_rows = [merge_group(rows) for rows in groups.values()]

    with open(clean_path, "w", newline="", encoding="utf-8") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=CLEAN_FIELDS)
        writer.writeheader()
        writer.writerows(clean_rows)

    with open(rejected_path, "w", newline="", encoding="utf-8") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=REJECTED_FIELDS)
        writer.writeheader()
        writer.writerows(rejected_rows)

    return len(clean_rows), len(rejected_rows)


def main():
    if len(sys.argv) != 2:
        print("Usage: python pipeline.py <contacts.csv>")
        return

    clean_count, rejected_count = run_pipeline(sys.argv[1])
    print(f"{clean_count} clean contacts -> clean.csv")
    print(f"{rejected_count} rejected rows -> rejected.csv")


if __name__ == "__main__":
    main()

import csv
from datetime import date
from pathlib import Path

from pipeline import (
    clean_email,
    clean_name,
    clean_text,
    email_problem,
    merge_group,
    parse_date,
    run_pipeline,
)

SAMPLE = Path(__file__).parent / "contacts.csv"


def test_normalization():
    assert clean_name("  john   SMITH ") == "John Smith"
    assert clean_text("  Acme   Inc  ") == "Acme Inc"
    assert clean_email("  John.Smith@Acme.COM ") == "john.smith@acme.com"


def test_email_validation():
    assert email_problem("") == "missing_email"
    assert email_problem("sara@@globex.io") == "invalid_email"
    assert email_problem("tom.hardy@gmail") == "invalid_email"
    assert email_problem("a..b@gmail.com") == "invalid_email"
    assert email_problem("ali.raza@initech.co") is None


def test_date_validation():
    assert parse_date("2026-11-01") == date(2026, 11, 1)
    assert parse_date("not-a-date") is None
    assert parse_date("2026-02-30") is None
    assert parse_date("2026/11/01") is None


def test_merge_newer_wins_and_fills_empty_fields():
    older = (
        date(2026, 10, 1),
        1,
        {
            "full_name": "Maria Lopez",
            "email": "maria@umbrella.org",
            "domain": "umbrella.org",
            "company": "",
            "updated_at": "2026-10-01",
        },
    )
    newer = (
        date(2026, 11, 5),
        2,
        {
            "full_name": "",
            "email": "maria@umbrella.org",
            "domain": "umbrella.org",
            "company": "Umbrella Corp",
            "updated_at": "2026-11-05",
        },
    )

    merged = merge_group([newer, older])

    assert merged["full_name"] == "Maria Lopez"
    assert merged["company"] == "Umbrella Corp"
    assert merged["updated_at"] == "2026-11-05"


def test_three_rows_merge_in_date_order():
    rows = [
        (date(2026, 9, 1), 1, {"full_name": "A", "email": "x@y.com", "domain": "y.com", "company": "Old", "updated_at": "2026-09-01"}),
        (date(2026, 10, 1), 2, {"full_name": "B", "email": "x@y.com", "domain": "y.com", "company": "", "updated_at": "2026-10-01"}),
        (date(2026, 11, 1), 3, {"full_name": "", "email": "x@y.com", "domain": "y.com", "company": "", "updated_at": "2026-11-01"}),
    ]

    merged = merge_group(rows)

    assert merged["full_name"] == "B"
    assert merged["company"] == "Old"
    assert merged["updated_at"] == "2026-11-01"


def test_malformed_rows_are_rejected_not_fatal(tmp_path):
    input_path = tmp_path / "contacts.csv"
    clean_path = tmp_path / "clean.csv"
    rejected_path = tmp_path / "rejected.csv"
    input_path.write_text(
        "id,full_name,email,company,updated_at\n"
        "1,Short Row\n"
        "2,Extra,bob@example.com,Acme,Inc,2026-11-01\n"
        "3,Good User,good@example.com,GoodCo,2026-11-02\n",
        encoding="utf-8",
    )

    clean_count, rejected_count = run_pipeline(input_path, clean_path, rejected_path)

    assert clean_count == 1
    assert rejected_count == 2

    with open(rejected_path, newline="", encoding="utf-8") as file:
        rejected = list(csv.DictReader(file))

    assert rejected[0] == {"id": "1", "reason": "missing_email"}
    assert rejected[1] == {"id": "2", "reason": "invalid_date"}


def test_sample_dataset(tmp_path):
    clean_path = tmp_path / "clean.csv"
    rejected_path = tmp_path / "rejected.csv"

    clean_count, rejected_count = run_pipeline(SAMPLE, clean_path, rejected_path)

    assert clean_count == 3
    assert rejected_count == 4

    with open(clean_path, newline="", encoding="utf-8") as file:
        clean = {row["email"]: row for row in csv.DictReader(file)}

    assert clean["john.smith@acme.com"]["company"] == "Acme Inc"
    assert clean["ali.raza@initech.co"]["company"] == "Initech LLC"
    assert clean["maria@umbrella.org"]["full_name"] == "Maria Lopez"

    with open(rejected_path, newline="", encoding="utf-8") as file:
        reasons = {row["id"]: row["reason"] for row in csv.DictReader(file)}

    assert reasons == {
        "2": "invalid_email",
        "7": "invalid_email",
        "9": "invalid_date",
        "10": "missing_email",
    }

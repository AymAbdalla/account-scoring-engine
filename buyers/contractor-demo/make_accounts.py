"""Placeholder, so the tests in tests/test_contractor_demo.py can run and be seen failing.

The real script replaces this file in the next commit.
"""
import csv

HEADERS = [
    "Account ID", "Company", "Trade", "Employees", "HQ State", "Reviews", "Review growth %", "Job posting",
    "New location opened", "Franchise or location change", "Software in use", "Website", "Data", "Placeholder",
]


def write_accounts(path, name="Placeholder (script)"):
    with open(path, "w", newline="", encoding="utf-8") as out_file:
        writer = csv.writer(out_file, lineterminator="\n")
        writer.writerow(HEADERS)
        for number in range(1, 251):
            writer.writerow([
                "FAKE-CTR-{:04d}".format(number), name, "hvac", "30", "Texas", "1", "1", "2020-01-01",
                "2020-01-01", "2020-01-01", "general CRM", "placeholder@placeholder", "placeholder", "placeholder",
            ])

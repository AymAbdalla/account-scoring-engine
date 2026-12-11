"""Tests for scoring any CSV against any buyer's rules (docs/plans/any-market.md).

Expected scores are worked out by hand from buyers/northwind-demo/weights.yaml:
industry 25, funding 20, countries 15, new ops leader 15, hiring surge 15,
engaged within 30 days 10; tiers A 75, B 55, C 35, D 0.
"""
import csv
import hashlib
from pathlib import Path

import pytest

import score_csv
from scoring.csv_input import InputProblem, load_buyer, read_accounts, score_accounts

PROJECT = Path(__file__).resolve().parent.parent
DEMO = PROJECT / "buyers" / "northwind-demo"
HEADER = "Account ID,Company,Employees,HQ Country,Countries,Industry,Raised funding (last 6 months),New ops leader,Hiring surge,Days since last engaged\n"


def write_csv(tmp_path, body, header=HEADER, name="accounts.csv"):
    path = tmp_path / name
    path.write_text(header + body, encoding="utf-8")
    return path


def score_text(tmp_path, body, header=HEADER):
    rules = load_buyer(DEMO)
    return score_accounts(read_accounts(write_csv(tmp_path, body, header), rules), rules)


def test_full_match_scores_with_every_reason_highest_first(tmp_path):
    results = score_text(tmp_path, "X-1,Harbor,1200,United States,4,logistics,yes,yes,no,12\n")
    result = results[0]
    assert result["id"] == "X-1"
    assert result["name"] == "Harbor"
    assert result["score"] == 85
    assert result["tier"] == "A"
    assert result["segment"] == "Enterprise"
    assert result["region"] == "North America"
    # Equal points keep the order of the rules file: countries before new ops leader.
    assert result["reasons"] == [
        "Operations-heavy industry",
        "Raised funding in the last 6 months",
        "Operates in 2 or more countries",
        "New operations leader",
        "Engaged in the last 30 days",
    ]


def test_headers_are_read_through_the_column_map(tmp_path):
    # Same company under the field names themselves: no map line needed.
    header = "id,name,employees,hq_country,countries,industry,funded_recently,new_ops_leader,hiring_surge,days_since_engaged\n"
    results = score_text(tmp_path, "X-1,Harbor,1200,United States,4,logistics,yes,yes,no,12\n", header=header)
    assert results[0]["score"] == 85


def test_thousands_separators_and_yes_no_spellings_are_read(tmp_path):
    body = (
        'X-1,Big Co,"2,100",Mexico,2,manufacturing,TRUE,0,N,200\n'
        "X-2,Small Co,85,Canada,1,construction,No,Yes,y,30\n"
    )
    by_id = {r["id"]: r for r in score_text(tmp_path, body)}
    assert by_id["X-1"]["segment"] == "Enterprise"
    assert by_id["X-1"]["score"] == 25 + 20 + 15  # industry, funding, countries
    assert by_id["X-2"]["score"] == 25 + 15 + 15 + 10  # industry, ops leader, hiring, engaged


def test_blank_cell_is_unknown_not_no(tmp_path):
    results = score_text(tmp_path, "X-1,Copperleaf,340,Canada,1,construction,no,yes,yes,\n")
    assert results[0]["score"] == 55
    assert results[0]["tier"] == "B"
    assert results[0]["unknown"] == ["days_since_engaged"]


def test_account_that_fits_no_segment_is_flagged_and_the_run_carries_on(tmp_path):
    body = (
        "X-1,Tiny Co,30,United States,1,field services,yes,yes,yes,2\n"
        "X-2,No Count Co,,United States,2,logistics,yes,no,yes,10\n"
        "X-3,Fine Co,85,United Kingdom,1,software,no,no,no,90\n"
    )
    results = score_text(tmp_path, body)
    by_id = {r["id"]: r for r in results}
    assert by_id["X-3"]["score"] == 0
    assert by_id["X-3"]["reasons"] == ["No rules matched"]
    assert by_id["X-1"]["score"] is None and by_id["X-1"]["tier"] is None
    assert by_id["X-1"]["note"] == "Needs review: 30 employees is below the smallest segment, SMB (50 to 199)."
    assert by_id["X-2"]["note"] == "Needs review: no employee count."
    # Flagged accounts come after every scored account, by id.
    assert [r["id"] for r in results] == ["X-3", "X-1", "X-2"]


def test_bad_cell_names_row_column_and_value(tmp_path):
    path = write_csv(tmp_path, "X-1,Harbor,1200,United States,four,logistics,yes,yes,no,12\nX-2,Two,90,Canada,1,retail,maybe,no,no,1\n")
    with pytest.raises(InputProblem) as caught:
        read_accounts(path, load_buyer(DEMO))
    problems = caught.value.problems
    assert 'Row 2, column "Countries": "four" is not a whole number.' in problems
    assert 'Row 3, column "Raised funding (last 6 months)": "maybe" is not yes or no.' in problems


def test_repeated_or_missing_id_is_a_problem(tmp_path):
    path = write_csv(tmp_path, "X-1,A,90,Canada,1,retail,no,no,no,1\nX-1,B,90,Canada,1,retail,no,no,no,1\n,C,90,Canada,1,retail,no,no,no,1\n")
    with pytest.raises(InputProblem) as caught:
        read_accounts(path, load_buyer(DEMO))
    assert 'Row 3: id "X-1" is already used on row 2.' in caught.value.problems
    assert "Row 4: the id is empty." in caught.value.problems


def test_missing_id_column_is_a_problem(tmp_path):
    path = write_csv(tmp_path, "A,90\n", header="Company,Employees\n")
    with pytest.raises(InputProblem) as caught:
        read_accounts(path, load_buyer(DEMO))
    assert caught.value.problems == ['The CSV has no column for the id field "id" (looked for: Account ID, id).']


def test_rules_that_read_an_undeclared_field_are_refused(tmp_path):
    rules_text = (DEMO / "weights.yaml").read_text().replace("  hiring_surge: yes_no\n", "")
    buyer = tmp_path / "broken-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(rules_text)
    with pytest.raises(InputProblem) as caught:
        load_buyer(buyer)
    assert 'Rule "Hiring surge" reads field "hiring_surge", which has no type under fields.' in caught.value.problems


def test_command_scores_the_demo_and_writes_ranked_csv(tmp_path, capsys):
    out = PROJECT / "output" / "test-northwind-demo-scores.csv"
    try:
        code = score_csv.main(["--buyer", str(DEMO), "--csv", str(DEMO / "accounts.csv"), "--out", str(out)])
        assert code == 0
        with open(out, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 20
        # Ranking worked out by hand: 100, 85, 75, 70, 60, then the three 55s by id.
        assert [r["id"] for r in rows[:8]] == ["NW-008", "NW-001", "NW-004", "NW-015", "NW-018", "NW-002", "NW-011", "NW-020"]
        assert [r["id"] for r in rows[-2:]] == ["NW-009", "NW-013"]
        assert rows[0]["tier"] == "A" and rows[0]["score"] == "100"
        assert rows[1]["reasons"] == (
            "Operations-heavy industry; Raised funding in the last 6 months; Operates in 2 or more countries; "
            "New operations leader; Engaged in the last 30 days"
        )
        printed = capsys.readouterr().out
        assert "A 3, B 5, C 7, D 3, needs review 2" in printed
    finally:
        out.unlink(missing_ok=True)


def test_command_with_bad_input_exits_non_zero_and_writes_nothing(tmp_path, capsys):
    bad = write_csv(tmp_path, "X-1,Harbor,1200,United States,four,logistics,yes,yes,no,12\n")
    out = PROJECT / "output" / "test-bad-scores.csv"
    out.unlink(missing_ok=True)
    code = score_csv.main(["--buyer", str(DEMO), "--csv", str(bad), "--out", str(out)])
    assert code == 1
    assert not out.exists()
    assert 'Row 2, column "Countries": "four" is not a whole number.' in capsys.readouterr().out


def test_command_refuses_an_output_path_outside_the_output_folder(tmp_path, capsys):
    code = score_csv.main(["--buyer", str(DEMO), "--csv", str(DEMO / "accounts.csv"), "--out", str(tmp_path / "x.csv")])
    assert code == 1
    assert not (tmp_path / "x.csv").exists()
    assert "must be inside the output folder" in capsys.readouterr().out


def test_formula_like_cells_are_neutralised_in_the_output(tmp_path):
    src = write_csv(tmp_path, 'X-1,"=HYPERLINK(""http://x"")",90,Canada,1,retail,no,no,no,1\n')
    out = PROJECT / "output" / "test-formula-scores.csv"
    try:
        assert score_csv.main(["--buyer", str(DEMO), "--csv", str(src), "--out", str(out)]) == 0
        with open(out, newline="", encoding="utf-8") as f:
            row = next(csv.DictReader(f))
        assert row["name"] == "'=HYPERLINK(\"http://x\")"
    finally:
        out.unlink(missing_ok=True)


def test_a_check_on_the_wrong_kind_of_field_is_refused(tmp_path):
    # "at least 2" can't be run on text, and "is true" can't be run on a number.
    rules_text = (
        (DEMO / "weights.yaml").read_text()
        .replace("  countries: whole_number\n", "  countries: text\n")
        .replace("  hiring_surge: yes_no\n", "  hiring_surge: whole_number\n")
    )
    buyer = tmp_path / "mistyped-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(rules_text)
    with pytest.raises(InputProblem) as caught:
        load_buyer(buyer)
    assert caught.value.problems == [
        'Rule "Operates in 2 or more countries" uses check "at_least", which needs a whole_number field; "countries" is text.',
        'Rule "Hiring surge" uses check "is_true", which needs a yes_no field; "hiring_surge" is whole_number.',
    ]

"""Tests for scoring any CSV against any buyer's rules (docs/plans/any-market.md).

Expected scores are worked out by hand from buyers/northwind-demo/weights.yaml:
industry 25, funding 20, countries 15, new ops leader 15, hiring surge 15,
engaged within 30 days 10; tiers A 75, B 55, C 35, D 0.
"""
import csv
import hashlib
import os
import shutil
from pathlib import Path

import pytest
import yaml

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
    accounts, _ = read_accounts(write_csv(tmp_path, body, header), rules)
    return score_accounts(accounts, rules)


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
    # The CSV's own header is named, because "id" appears nowhere in this file.
    assert 'Row 3, column "Account ID": id "X-1" is already used on row 2.' in caught.value.problems
    assert 'Row 4, column "Account ID": the id is empty.' in caught.value.problems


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


# Fix round 1: the findings of the independent check of ca6b652.

GOOD_ROW = "X-1,Harbor,1200,United States,4,logistics,yes,yes,no,12\n"


@pytest.fixture
def out():
    """A results path inside output/ that is gone before and after the test."""
    path = PROJECT / "output" / "test-fix-round-1-scores.csv"
    path.unlink(missing_ok=True)
    yield path
    path.unlink(missing_ok=True)


def buyer_with(tmp_path, *changes):
    """A copy of the demo buyer with some lines of its rules file replaced."""
    text = (DEMO / "weights.yaml").read_text(encoding="utf-8")
    for old, new in changes:
        assert text.count(old) == 1, old  # a change that matches nothing would test nothing
        text = text.replace(old, new)
    buyer = tmp_path / "changed-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(text, encoding="utf-8")
    return buyer


def run_command(csv_path, out, buyer=DEMO):
    return score_csv.main(["--buyer", str(buyer), "--csv", str(csv_path), "--out", str(out)])


def problems_in_rules(buyer):
    with pytest.raises(InputProblem) as caught:
        load_buyer(buyer)
    return caught.value.problems


def problems_in_csv(path, buyer=DEMO):
    with pytest.raises(InputProblem) as caught:
        read_accounts(path, load_buyer(buyer))
    return caught.value.problems


def test_a_blank_line_still_counts_as_a_row(tmp_path):
    # Header row 1, X-1 row 2, blank row 3, so a spreadsheet shows the bad cell on row 4.
    path = write_csv(tmp_path, GOOD_ROW + "\n" + "X-2,Two,90,Canada,four,retail,no,no,no,1\n")
    assert problems_in_csv(path) == ['Row 4, column "Countries": "four" is not a whole number.']


def test_every_problem_is_printed_however_many_there_are(tmp_path, capsys, out):
    path = write_csv(tmp_path, "".join("X-{0},Co,90,Canada,four,retail,no,no,no,1\n".format(n) for n in range(25)))
    assert run_command(path, out) == 1
    printed = capsys.readouterr().out
    rows = [n for n in range(2, 27) if 'Row {}, column "Countries": "four" is not a whole number.'.format(n) in printed]
    assert rows == list(range(2, 27))
    assert not out.exists()


def test_two_columns_for_one_field_are_refused_and_both_named(tmp_path):
    header = HEADER.rstrip("\n") + ",name\n"
    path = write_csv(tmp_path, GOOD_ROW.rstrip("\n") + ",Wrong Name\n", header=header)
    assert problems_in_csv(path) == ['Two or more columns hold the field "name": "Company" (column 2), "name" (column 11). Keep one.']


def test_a_repeated_header_is_refused(tmp_path):
    header = HEADER.rstrip("\n") + ",Employees\n"
    path = write_csv(tmp_path, GOOD_ROW.rstrip("\n") + ",\n", header=header)
    assert problems_in_csv(path) == ['Two or more columns hold the field "employees": "Employees" (column 3), "Employees" (column 11). Keep one.']


def test_the_segment_field_must_be_a_whole_number(tmp_path):
    buyer = buyer_with(tmp_path, ("  employees: whole_number\n", "  employees: text\n"))
    assert problems_in_rules(buyer) == ['segment_field "employees" is text; it must be whole_number, because segments are size bands.']


def test_a_csv_that_is_not_utf_8_gets_a_plain_message(tmp_path, capsys, out):
    path = tmp_path / "windows.csv"
    path.write_bytes((HEADER + GOOD_ROW.replace("Harbor", "Caf\u00e9")).encode("cp1252"))
    assert run_command(path, out) == 1
    printed = capsys.readouterr().out
    assert "The CSV is not saved as UTF-8." in printed
    assert "CSV UTF-8" in printed  # the name of the choice in Excel's Save As list
    assert not out.exists()


# Guards that worked but had no test. Each is proven by breaking the guard.

@pytest.mark.parametrize("start", ["=", "+", "-", "@"])
def test_every_formula_character_is_neutralised(tmp_path, out, start):
    src = write_csv(tmp_path, GOOD_ROW.replace("Harbor", start + "1+1"))
    assert run_command(src, out) == 0
    with open(out, newline="", encoding="utf-8") as f:
        assert next(csv.DictReader(f))["name"] == "'" + start + "1+1"


def test_50_000_rows_are_read_and_one_more_is_refused(tmp_path):
    header = "Account ID\n"
    body = "".join("X-{}\n".format(n) for n in range(50_000))
    read_accounts(write_csv(tmp_path, body, header=header), load_buyer(DEMO))  # no InputProblem
    path = write_csv(tmp_path, body + "one-more\n", header=header)
    assert problems_in_csv(path) == ["The CSV has more than 50,000 rows; split it first."]


def test_a_bad_value_is_cut_to_40_characters(tmp_path):
    body = "X-1,A,{},Canada,1,retail,no,no,no,1\nX-2,B,{},Canada,1,retail,no,no,no,1\n".format("x" * 40, "x" * 41)
    assert problems_in_csv(write_csv(tmp_path, body)) == [
        'Row 2, column "Employees": "{}" is not a whole number.'.format("x" * 40),
        'Row 3, column "Employees": "{}..." is not a whole number.'.format("x" * 40),
    ]


def test_an_unknown_check_is_refused(tmp_path):
    buyer = buyer_with(tmp_path, ("    check: in_list\n", "    check: one_of\n"))
    assert problems_in_rules(buyer) == ['Rule "Operations-heavy industry" has an unknown check "one_of".']


# Mistakes in a rules file that used to end in a Python error.

@pytest.mark.parametrize("old, new, expected", [
    ("    value: 2\n", "", 'Rule "Operates in 2 or more countries" has no value.'),
    ("    points: 20\n", "", 'Rule "Raised funding in the last 6 months" has no points.'),
    ("    points: 20\n", "    points: twenty\n", 'Rule "Raised funding in the last 6 months" has points "twenty", which is not a number.'),
    ("    value: 30\n", "    value: a month\n", 'Rule "Engaged in the last 30 days" has value "a month"; at_most needs a number.'),
    ("    reason: Hiring surge\n", "", "Rule 5 has no reason."),
    ("    value: [logistics, construction, field services, manufacturing]\n", "    value: logistics\n",
     'Rule "Operations-heavy industry" has value "logistics"; in_list needs a list, such as [logistics].'),
    ("    min: 200\n", "    min: 250\n", 'Segments "SMB" and "Mid-Market" leave a gap: 200 to 249 fits neither.'),
    ("    min: 200\n", "    min: 150\n", 'Segments "SMB" and "Mid-Market" overlap: 150 to 199 fits both.'),
    ("    max: null\n", "    max: 9000\n", 'The largest segment, "Large Enterprise", stops at 9000; set its max to null so a bigger company still fits.'),
    ("    min: 700\n", "", 'Segment "Sub-Enterprise" needs a whole number for min.'),
    ("  - name: D\n    min_score: 0\n", "", 'The lowest tier, "C", starts at 35, but an account can score 0. Add a tier that starts there.'),
    ("  - name: D\n    min_score: 0\n", "  - name: D\n", 'Tier "D" needs a number for min_score.'),
    ("  - name: A\n    min_score: 75\n", "  - name: A\n    min_score: 5\n", "List the tiers from the highest min_score to the lowest; the first one reached wins."),
    ("max_reasons: 6\n", "max_reasons: all\n", 'max_reasons is "all"; it must be a whole number, 1 or more.'),
    ("no_match_reason: No rules matched\n", "no_match_reason:\n", "no_match_reason must be text."),
    ("    points: 20\n", "    points: -5\n", 'The lowest tier, "D", starts at 0, but an account can score -5. Add a tier that starts there.'),
    ("  hq_country: text\n", "  hq_country: words\n", 'Field "hq_country" has type "words"; use one of whole_number, yes_no, text.'),
    ("max_reasons: 6\n", "", 'weights.yaml is missing "max_reasons".'),
    ("  Countries: countries\n", "  Countries: nations\n", 'Column "Countries" points to field "nations", which has no type under fields.'),
    ("    max: 199\n", "    max: 20\n", 'Segment "SMB" has a max below its min.'),
    ("    max: 999\n", "    max: null\n", 'Segments "Sub-Enterprise" and "Enterprise" overlap: 1000 and up fits both.'),
    ("  LATAM:\n    - Brazil\n    - Mexico\n    - Argentina\n", "  LATAM: Brazil\n", 'countries_by_region "LATAM" must be a list of countries.'),
])
def test_a_mistake_in_the_rules_is_named(tmp_path, old, new, expected):
    assert problems_in_rules(buyer_with(tmp_path, (old, new))) == [expected]


@pytest.mark.parametrize("key, kind", [
    ("fields", "a list of name: value lines"), ("columns", "a list of name: value lines"),
    ("countries_by_region", "a list of name: value lines"), ("segments", "a list"), ("rules", "a list"), ("tiers", "a list"),
])
def test_a_section_of_the_wrong_shape_is_named(tmp_path, key, kind):
    rules = yaml.safe_load((DEMO / "weights.yaml").read_text(encoding="utf-8"))
    rules[key] = "oops"
    buyer = tmp_path / "wrong-shape-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")
    assert problems_in_rules(buyer) == ['"{}" in weights.yaml must be {}.'.format(key, kind)]


@pytest.mark.parametrize("key", ["segments", "tiers"])
def test_an_empty_list_the_engine_needs_is_named(tmp_path, key):
    rules = yaml.safe_load((DEMO / "weights.yaml").read_text(encoding="utf-8"))
    rules[key] = []
    buyer = tmp_path / "empty-section-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")
    assert problems_in_rules(buyer) == ['"{}" in weights.yaml is empty.'.format(key)]


def test_a_buyer_with_no_country_table_still_loads(tmp_path):
    # Regions earn no points, so a buyer may leave the table empty; every region is then unknown.
    rules = yaml.safe_load((DEMO / "weights.yaml").read_text(encoding="utf-8"))
    rules["countries_by_region"] = {}
    buyer = tmp_path / "no-regions-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text(yaml.safe_dump(rules), encoding="utf-8")
    accounts, _ = read_accounts(DEMO / "accounts.csv", load_buyer(buyer))
    assert {r["region"] for r in score_accounts(accounts, load_buyer(buyer))} == {None}


def test_broken_yaml_is_named_with_its_line(tmp_path, capsys, out):
    # The unclosed bracket is on line 1, so the reader trips on line 2.
    buyer = tmp_path / "broken-yaml-buyer"
    buyer.mkdir()
    (buyer / "weights.yaml").write_text("rules: [a, b\nversion: 1\n", encoding="utf-8")
    assert run_command(DEMO / "accounts.csv", out, buyer=buyer) == 1
    assert "weights.yaml can't be read: check line 2." in capsys.readouterr().out
    assert not out.exists()


def test_a_field_with_no_column_is_named_on_screen(tmp_path, capsys, out):
    # "Industy" is a typo, so every account would silently lose the 25 industry points.
    src = write_csv(tmp_path, GOOD_ROW, header=HEADER.replace("Industry", "Industy"))
    assert run_command(src, out) == 0
    printed = capsys.readouterr().out
    assert "No column in the CSV for these fields, so they are unknown for every account:" in printed
    assert "  industry (looked for: Industry, industry)" in printed


def test_nothing_is_said_about_columns_when_every_field_has_one(capsys, out):
    assert run_command(DEMO / "accounts.csv", out) == 0
    assert "No column in the CSV" not in capsys.readouterr().out


def test_a_negative_number_is_refused(tmp_path):
    # Minus 5 days since engaged used to earn the "engaged in the last 30 days" points.
    path = write_csv(tmp_path, GOOD_ROW.replace(",12\n", ",-5\n"))
    assert problems_in_csv(path) == ['Row 2, column "Days since last engaged": "-5" is below zero.']


def test_an_output_path_that_is_a_folder_is_refused_before_scoring(tmp_path, capsys):
    folder = PROJECT / "output" / "test-a-folder"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        assert run_command(DEMO / "accounts.csv", folder) == 1
        printed = capsys.readouterr().out
        assert "is a folder; give a file name" in printed
        assert "Scored" not in printed
    finally:
        folder.rmdir()


def test_a_new_nested_output_folder_is_made(capsys):
    nested = PROJECT / "output" / "test-new-folder" / "deeper" / "scores.csv"
    try:
        assert run_command(DEMO / "accounts.csv", nested) == 0
        with open(nested, newline="", encoding="utf-8") as f:
            assert len(list(csv.DictReader(f))) == 20
    finally:
        shutil.rmtree(PROJECT / "output" / "test-new-folder", ignore_errors=True)


def test_an_output_path_under_a_file_is_refused_before_scoring(capsys, out):
    out.parent.mkdir(exist_ok=True)
    out.write_text("a file, not a folder", encoding="utf-8")
    assert run_command(DEMO / "accounts.csv", out / "scores.csv") == 1
    printed = capsys.readouterr().out
    assert "is a file, so nothing can be saved inside it" in printed
    assert "Scored" not in printed


@pytest.mark.parametrize("name", ["scores.json", "Scores.JSON"])  # a Mac treats these as one file
def test_the_main_demos_results_file_is_never_overwritten(capsys, monkeypatch, tmp_path, name):
    # A stand-in output folder, so the real output/scores.json is never at risk.
    monkeypatch.setattr(score_csv, "PROJECT_FOLDER", tmp_path)
    monkeypatch.setattr(score_csv, "OUTPUT_FOLDER", tmp_path / "output")
    (tmp_path / "output").mkdir()
    main_demo = tmp_path / "output" / "scores.json"
    main_demo.write_text("the main demo's results", encoding="utf-8")
    assert run_command(DEMO / "accounts.csv", tmp_path / "output" / name) == 1
    assert "holds the main demo's results" in capsys.readouterr().out
    assert main_demo.read_text(encoding="utf-8") == "the main demo's results"


def test_a_repeated_whole_number_id_is_named(tmp_path):
    buyer = buyer_with(tmp_path, ("  id: text\n", "  id: whole_number\n"))
    path = write_csv(tmp_path, GOOD_ROW.replace("X-1", "7") * 2)
    assert problems_in_csv(path, buyer) == ['Row 3, column "Account ID": id "7" is already used on row 2.']


def test_a_huge_cell_is_a_normal_problem(tmp_path, capsys, out):
    # Python's csv reader stops at 131,072 characters in one cell.
    path = write_csv(tmp_path, GOOD_ROW + GOOD_ROW.replace("X-1,Harbor", "X-2," + "x" * 131_073))
    assert run_command(path, out) == 1
    assert "Row 3: can't be read (field larger than field limit (131072))." in capsys.readouterr().out
    assert not out.exists()


def test_a_number_with_thousands_of_digits_is_a_normal_problem(tmp_path):
    path = write_csv(tmp_path, GOOD_ROW.replace("1200", "9" * 5_000))
    assert problems_in_csv(path) == ['Row 2, column "Employees": "{}..." is too long to be a number.'.format("9" * 40)]


def test_terminal_control_codes_are_not_printed(tmp_path, capsys, out):
    # \x1b starts a terminal command; \x9b is its one-character form; \x07 rings the bell.
    body = GOOD_ROW.replace("Harbor", "Har\x1b[31mbor\x9b2J\x07") + "X-2,\x1b[2JTiny,5,Canada,1,retail,no,no,no,1\n"
    assert run_command(write_csv(tmp_path, body), out) == 0
    printed = capsys.readouterr().out
    assert "Har[31mbor2J" in printed
    assert not set("\x1b\x9b\x07") & set(printed)


def test_terminal_control_codes_in_a_bad_cell_are_not_printed(tmp_path, capsys, out):
    path = write_csv(tmp_path, GOOD_ROW.replace("1200", "\x1b[2Jmany"))
    assert run_command(path, out) == 1
    printed = capsys.readouterr().out
    assert '"[2Jmany" is not a whole number.' in printed
    assert "\x1b" not in printed


def test_a_line_break_in_a_name_cannot_start_a_new_printed_line(tmp_path, capsys, out):
    src = write_csv(tmp_path, GOOD_ROW.replace("Harbor", '"Harbor\nSaved 999 results"'))
    assert run_command(src, out) == 0
    assert "Harbor Saved 999 results" in capsys.readouterr().out


def test_a_csv_path_that_is_a_folder_gets_a_plain_message(tmp_path, capsys, out):
    assert run_command(tmp_path, out) == 1
    assert "Nothing was scored or written: {} can't be opened".format(tmp_path) in capsys.readouterr().out


def test_an_impossible_file_name_is_refused_before_scoring(capsys):
    # No system allows a 300-character file name.
    assert run_command(DEMO / "accounts.csv", PROJECT / "output" / ("x" * 300 + ".csv")) == 1
    assert "Nothing was scored or written" in capsys.readouterr().out


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="the root user can write to a locked file")
def test_a_results_file_that_cannot_be_saved_gets_a_plain_message(capsys, out):
    out.parent.mkdir(exist_ok=True)
    out.write_text("locked", encoding="utf-8")
    out.chmod(0o444)  # read only
    assert run_command(DEMO / "accounts.csv", out) == 1
    assert "The results could not be saved to" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == "locked"


def test_a_missing_csv_exits_non_zero(tmp_path, capsys, out):
    assert run_command(tmp_path / "missing.csv", out) == 1
    assert "Nothing was scored or written: {} was not found.".format(tmp_path / "missing.csv") in capsys.readouterr().out
    assert not out.exists()


# Fix round 2: the recheck of 584bde8.

def test_a_score_below_zero_is_saved_as_a_number(tmp_path, out):
    # Funding now takes 15 points away, and it is the only rule this account matches.
    buyer = buyer_with(tmp_path, ("    points: 20\n", "    points: -15\n"), ("    min_score: 0\n", "    min_score: -15\n"))
    src = write_csv(tmp_path, "X-1,-Dash Co,90,Canada,1,retail,yes,no,no,90\n")
    assert run_command(src, out, buyer=buyer) == 0
    with open(out, newline="", encoding="utf-8") as f:
        row = next(csv.DictReader(f))
    assert row["score"] == "-15"
    assert row["tier"] == "D"
    assert row["name"] == "'-Dash Co"  # text is still neutralised


@pytest.fixture
def stand_in_output(monkeypatch, tmp_path):
    """An output folder in a temporary place, so no real results file is at risk."""
    monkeypatch.setattr(score_csv, "PROJECT_FOLDER", tmp_path)
    monkeypatch.setattr(score_csv, "OUTPUT_FOLDER", tmp_path / "output")
    (tmp_path / "output").mkdir()
    return tmp_path / "output"


def test_the_csv_being_scored_is_never_overwritten(stand_in_output, capsys):
    source = stand_in_output / "my-list.csv"
    source.write_text(HEADER + GOOD_ROW, encoding="utf-8")
    assert run_command(source, source) == 1
    printed = capsys.readouterr().out
    assert "is the CSV being scored" in printed
    assert "Scored" not in printed
    assert source.read_text(encoding="utf-8") == HEADER + GOOD_ROW


def test_the_csv_being_scored_is_not_overwritten_through_a_link(stand_in_output, capsys):
    # Two names for one file: comparing the names alone would miss it.
    source = stand_in_output / "my-list.csv"
    source.write_text(HEADER + GOOD_ROW, encoding="utf-8")
    other_name = stand_in_output / "other-name.csv"
    os.link(source, other_name)
    assert run_command(source, other_name) == 1
    assert "is the CSV being scored" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == HEADER + GOOD_ROW


def test_the_default_results_name_does_not_overwrite_the_csv_being_scored(stand_in_output, capsys):
    # With no --out, the results go to output/<buyer>-scores.csv. Here that is the input list.
    source = stand_in_output / "northwind-demo-scores.csv"
    source.write_text(HEADER + GOOD_ROW, encoding="utf-8")
    assert score_csv.main(["--buyer", str(DEMO), "--csv", str(source)]) == 1
    assert "is the CSV being scored" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == HEADER + GOOD_ROW


# Fix round 3: the recheck of b8052de.

def test_the_default_results_name_cannot_lead_outside_the_output_folder(stand_in_output, tmp_path, capsys):
    # A link inside output/ with the default name, pointing at a file outside it.
    outside = tmp_path / "outside.csv"
    outside.write_text("not ours to replace", encoding="utf-8")
    (stand_in_output / "northwind-demo-scores.csv").symlink_to(outside)
    assert score_csv.main(["--buyer", str(DEMO), "--csv", str(DEMO / "accounts.csv")]) == 1
    assert "must be inside the output folder" in capsys.readouterr().out
    assert outside.read_text(encoding="utf-8") == "not ours to replace"


@pytest.mark.parametrize("extra", [[], ["--out", "{output}/named.csv"]])
def test_an_output_folder_that_is_itself_a_link_works(stand_in_output, tmp_path, capsys, extra):
    # Someone may keep output/ on another disk and link to it. That is their own choice of folder.
    stand_in_output.rmdir()
    real_folder = tmp_path.parent / (tmp_path.name + "-another-disk")
    real_folder.mkdir()
    stand_in_output.symlink_to(real_folder)
    extra = [part.format(output=stand_in_output) for part in extra]
    name = "named.csv" if extra else "northwind-demo-scores.csv"
    assert score_csv.main(["--buyer", str(DEMO), "--csv", str(DEMO / "accounts.csv")] + extra) == 0
    assert "Saved 20 results to output/{} ".format(name) in capsys.readouterr().out
    assert (real_folder / name).is_file()

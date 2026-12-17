"""Score any CSV of accounts against any buyer's rules, in one command.

Prints how many accounts landed in each tier, the top 10 with every reason
behind their score and why to reach out now, and the accounts that fit no
segment and need a person to look at them. Saves every result, in ranking
order, to a CSV in output/.

Run from the project folder:
    python score_csv.py --buyer buyers/northwind-demo --csv buyers/northwind-demo/accounts.csv --as-of 2026-12-17

Some rules count how long ago something happened. They count from today, or from
the day given with --as-of. The sample accounts have fixed dates, so they need
it: counted from a later day, their news would be too old to score.

If the rules or the CSV have a problem, every problem is listed by row,
column and value, the command exits with code 1, and nothing is written.
"""
import argparse
import sys
import unicodedata
from datetime import date
from pathlib import Path

from scoring.csv_input import InputProblem, load_buyer, read_accounts, read_date, score_accounts, write_scores_csv

PROJECT_FOLDER = Path(__file__).resolve().parent
OUTPUT_FOLDER = PROJECT_FOLDER / "output"
TOP_ACCOUNTS_SHOWN = 10
MAIN_DEMO_RESULTS = "scores.json"  # run_local.py saves the main demo's results under this name


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Score a CSV of accounts against a buyer's rules.")
    parser.add_argument("--buyer", required=True, help="the buyer's folder, holding its weights.yaml")
    parser.add_argument("--csv", required=True, help="the CSV of accounts to score")
    parser.add_argument("--out", help="where to save the results (inside output/); default output/<buyer>-scores.csv")
    parser.add_argument("--as-of", help="the day ages are counted from, written like 2026-12-05; default today")
    return parser.parse_args(argv)


def today():
    return date.today()


def as_of_date(args):
    """The day ages are counted from: the one the command names, or today."""
    if args.as_of is None:
        return today()
    day, problem = read_date(args.as_of)
    if problem:
        raise InputProblem(['--as-of "{}" {}.'.format(args.as_of, problem)])
    return day


def say(text=""):
    """Print text with its control characters taken out.

    Names and cells come from someone else's file, and a control character can
    recolour or wipe the terminal. A line break or tab becomes a space, so a
    name can't start a new printed line.
    """
    text = "".join(" " if char in "\t\r\n" else char for char in text)
    print("".join(char for char in text if unicodedata.category(char) != "Cc"))


def output_path(args):
    """Return where to write the results. Refuses a place that can't be used, before anything is scored."""
    if args.out:
        path = Path(args.out)
    else:
        path = OUTPUT_FOLDER / "{}-scores.csv".format(Path(args.buyer).resolve().name)
    path = path.resolve()  # follow any link first, so the checks below see where the file would really go
    if not path.is_relative_to(OUTPUT_FOLDER.resolve()):
        raise InputProblem(["The output file must be inside the output folder ({}).".format(OUTPUT_FOLDER)])
    if path.is_dir():
        raise InputProblem(["{} is a folder; give a file name inside it.".format(path)])
    for folder in path.parents:
        if folder.is_file():
            raise InputProblem(["{} is a file, so nothing can be saved inside it.".format(folder)])
    # casefold, because a Mac treats Scores.JSON and scores.json as the same file.
    if path.parent == OUTPUT_FOLDER.resolve() and path.name.casefold() == MAIN_DEMO_RESULTS:
        raise InputProblem(["{} holds the main demo's results; pick another name.".format(path)])
    # samefile compares the files themselves, so a link or different capitals can't hide a match.
    if path.exists() and Path(args.csv).exists() and path.samefile(args.csv):
        raise InputProblem(["{} is the CSV being scored, and saving there would overwrite it; pick another name with --out.".format(path)])
    return path


def print_summary(results, missing, rules):
    tier_names = [tier["name"] for tier in rules["tiers"]]
    counts = ", ".join("{} {}".format(name, sum(1 for r in results if r["tier"] == name)) for name in tier_names)
    needs_review = [r for r in results if r["score"] is None]
    say("Scored {} accounts: {}, needs review {}".format(len(results), counts, len(needs_review)))
    if missing:
        say()
        say("No column in the CSV for these fields, so they are unknown for every account:")
        for line in missing:
            say("  " + line)

    scored = [r for r in results if r["score"] is not None]
    say()
    say("Top {}".format(min(TOP_ACCOUNTS_SHOWN, len(scored))))
    for rank, result in enumerate(scored[:TOP_ACCOUNTS_SHOWN], start=1):
        say("  {:>2}. {}  {}  ({}, {})".format(rank, result["id"], result["name"], result["segment"], result["region"] or "region unknown"))
        say("      Score {}, Tier {}: {}".format(result["score"], result["tier"], "; ".join(result["reasons"])))
        say("      Why now: {}".format(result["why_now"]))

    if needs_review:
        say()
        say("Needs review: not scored ({})".format(len(needs_review)))
        for result in needs_review:
            say("  {}  {}".format(result["id"], result["name"]))
            say("    {}".format(result["note"]))


def main(argv=None):
    args = parse_args(argv)
    try:
        out_path = output_path(args)
        as_of = as_of_date(args)
        rules = load_buyer(args.buyer)
        accounts, missing = read_accounts(args.csv, rules, as_of)
    except InputProblem as problem:
        say("Nothing was scored or written. Fix these and run it again:")
        for line in problem.problems:
            say("  " + line)
        return 1
    except FileNotFoundError as error:
        say("Nothing was scored or written: {} was not found.".format(error.filename))
        return 1
    except OSError as error:  # for example a folder, or a file this user may not read
        say("Nothing was scored or written: {} can't be opened ({}).".format(error.filename, error.strerror))
        return 1

    results = score_accounts(accounts, rules, as_of)
    print_summary(results, missing, rules)
    say()
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_scores_csv(results, out_path)
    except OSError as error:  # for example a read-only file or a full disk
        say("The results could not be saved to {} ({}).".format(out_path, error.strerror))
        return 1
    shown = Path(OUTPUT_FOLDER.name) / out_path.relative_to(OUTPUT_FOLDER.resolve())
    say("Saved {} results to {} (rules version {}, as of {})".format(len(results), shown, rules["version"], as_of))
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Score any CSV of accounts against any buyer's rules, in one command.

Prints how many accounts landed in each tier, the top 10 with every reason
behind their score, and the accounts that fit no segment and need a person to
look at them. Saves every result, in ranking order, to a CSV in output/.

Run from the project folder:
    python score_csv.py --buyer buyers/northwind-demo --csv buyers/northwind-demo/accounts.csv

If the rules or the CSV have a problem, every problem is listed by row,
column and value, the command exits with code 1, and nothing is written.
"""
import argparse
import sys
from pathlib import Path

from scoring.csv_input import InputProblem, load_buyer, read_accounts, score_accounts, write_scores_csv

PROJECT_FOLDER = Path(__file__).resolve().parent
OUTPUT_FOLDER = PROJECT_FOLDER / "output"
TOP_ACCOUNTS_SHOWN = 10
PROBLEMS_SHOWN = 20


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Score a CSV of accounts against a buyer's rules.")
    parser.add_argument("--buyer", required=True, help="the buyer's folder, holding its weights.yaml")
    parser.add_argument("--csv", required=True, help="the CSV of accounts to score")
    parser.add_argument("--out", help="where to save the results (inside output/); default output/<buyer>-scores.csv")
    return parser.parse_args(argv)


def output_path(args):
    """Return where to write the results. Refuses any place outside output/."""
    if args.out:
        path = Path(args.out).resolve()
    else:
        path = OUTPUT_FOLDER / "{}-scores.csv".format(Path(args.buyer).resolve().name)
    if not path.is_relative_to(OUTPUT_FOLDER.resolve()):
        raise InputProblem(["The output file must be inside the output folder ({}).".format(OUTPUT_FOLDER)])
    return path


def print_summary(results, rules):
    tier_names = [tier["name"] for tier in rules["tiers"]]
    counts = ", ".join("{} {}".format(name, sum(1 for r in results if r["tier"] == name)) for name in tier_names)
    needs_review = [r for r in results if r["score"] is None]
    print("Scored {} accounts: {}, needs review {}".format(len(results), counts, len(needs_review)))

    scored = [r for r in results if r["score"] is not None]
    print()
    print("Top {}".format(min(TOP_ACCOUNTS_SHOWN, len(scored))))
    for rank, result in enumerate(scored[:TOP_ACCOUNTS_SHOWN], start=1):
        print("  {:>2}. {}  {}  ({}, {})".format(rank, result["id"], result["name"], result["segment"], result["region"] or "region unknown"))
        print("      Score {}, Tier {}: {}".format(result["score"], result["tier"], "; ".join(result["reasons"])))

    if needs_review:
        print()
        print("Needs review: not scored ({})".format(len(needs_review)))
        for result in needs_review:
            print("  {}  {}".format(result["id"], result["name"]))
            print("    {}".format(result["note"]))


def main(argv=None):
    args = parse_args(argv)
    try:
        out_path = output_path(args)
        rules = load_buyer(args.buyer)
        accounts = read_accounts(args.csv, rules)
    except InputProblem as problem:
        print("Nothing was scored or written. Fix these and run it again:")
        for line in problem.problems[:PROBLEMS_SHOWN]:
            print("  " + line)
        if len(problem.problems) > PROBLEMS_SHOWN:
            print("  ...and {} more.".format(len(problem.problems) - PROBLEMS_SHOWN))
        return 1
    except FileNotFoundError as missing:
        print("Nothing was scored or written: {} was not found.".format(missing.filename))
        return 1

    results = score_accounts(accounts, rules)
    print_summary(results, rules)
    out_path.parent.mkdir(exist_ok=True)
    write_scores_csv(results, out_path)
    print()
    print("Saved {} results to {} (rules version {})".format(len(results), out_path.relative_to(PROJECT_FOLDER), rules["version"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

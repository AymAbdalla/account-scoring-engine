# Benchmark plan: the engine against a plain sorted list

Status: approved by the owner on 2026-12-16 ("go"), with the defaults as written. Source of agreement: the owner's answers in chat on 2026-12-16: "build a benchmark against a plain sorted list", then question 1 "1" (measure how the lists differ in order, not meetings booked), question 2 "biggest first and most recently engaged", question 3 "script plus a short README section", question 4 "yes, in v0.1.0".

This plan adds one item to SPEC.md ("In scope for v0.1", "Done when" and the Decisions table). Approving the plan approves that addition; slice 2 writes it.

## Goal

Answer the question a hiring manager or a sales leader asks first: "compared to what?" A BDR without the engine works their book in some plain order. The benchmark takes each BDR's 30 accounts, orders them three ways (the engine's score, biggest company first, most recently engaged first) and counts what each order puts in the first 10, the accounts that BDR would work first. One command, `python benchmark.py`, prints the comparison for all 60 sample books. A short README section shows the table and says plainly what it does and does not prove.

What it proves: how differently the lists order a BDR's work under these rules. What it does not prove: that the engine books more meetings. The sample has no wins, losses or meetings, and the engine is partly graded by its own rules, so part of the gap comes from how the comparison is built. The README says both.

## Terms used in this plan

| Term | Meaning |
| --- | --- |
| Book | The 30 accounts one sample BDR holds, as in `data/accounts.json`. |
| Worked first | The first 10 accounts of a book in a given order. 10 is a third of the book. |
| Plain sort | Ordering a book by one field, with no scoring: biggest first (employee count, highest first) or most recently engaged first (days since engaged, lowest first). |
| Timing signal | One of the three rules that say "now": hiring surge, new HR leader, engaged in the last 14 days. Tier A needs at least two. |

## Defaults chosen (cheap to change, not asked)

- **Engine order** is the ranking order `run_local.py` already uses: highest score first, ties by account id, accounts that need review last.
- **Biggest first:** employee count, highest first. An account with no employee count goes last. Ties by account id.
- **Most recently engaged first:** days since engaged, lowest first. An account with no engagement date (about one in five) goes last. Ties by account id.
- **What is counted** in each order's first 10, added up across the 60 books (600 places in all):
  - Tier A or B accounts (of 387 in the sample)
  - Tier A accounts (of 87)
  - accounts with no timing signal at all
  - accounts outside their BDR's territory, printed as a fact, not scored as a win: the engine flags these accounts but does not move them down the list.
- **README table:** three rows (engine, biggest first, most recently engaged first) and the first three counts above. The territory count is printed by the script only.
- **Prints only.** The script writes no file, sends nothing to Salesforce, needs no `.env` and reads only `data/accounts.json`, `data/bdrs.json` and `weights.yaml`.
- **README place:** a new section, "How it compares with a plain sorted list", after "What the score means".

A first look on 2026-12-16 (a scratch script outside the repo, not this build) counted Tier A or B accounts worked first as 386 for the engine, 226 for most recently engaged first and 128 for biggest first. The build recomputes every number; the README uses only the script's output.

## Slices

| # | Slice | Surfaces | Change | Acceptance check | Blocked by |
| --- | --- | --- | --- | --- | --- |
| 1 | The benchmark command | `benchmark.py` (new), `tests/test_benchmark.py` (new) | A script that scores the sample with the existing engine, orders each book three ways, counts the first 10 of each, and prints a table plus two lines on what it does not prove. Reuses `score_all`, `load_rules` and `load_roster`; no engine code changes | Tests, each seen failing before the code that passes it: biggest first and most recently engaged first order a hand-built book as expected, with blanks last and ties by id; the engine order equals `score_all`'s order; the counts on a hand-built two-book file match a hand count; importing `benchmark` loads nothing from `salesforce/`. Then `python benchmark.py` runs with no `.env`, exits 0 and prints the table for 60 books | nothing |
| 2 | README section and records | `README.md`, `CHANGELOG.md`, `SPEC.md`, `tests/test_benchmark.py` | The README section: a two-sentence lead, the three-row table, what it does and does not prove, and `python benchmark.py`. CHANGELOG gets an "Added" line under Unreleased and the new test count. SPEC.md gets the in-scope line, a "Done when" item and a Decisions row citing the four answers. A test reads the README table and fails if any number differs from the script's output on the sample | The README test passes, and fails when one number in the table is changed by hand (negative control, recorded in the build log). Full `pytest` passes. Every count in the README section and CHANGELOG matches a fresh `python benchmark.py` run | 1 |

The builder keeps the agent records in `docs/agents/` (a row in `build.md` for each slice, its own line in `status.md`), as on earlier plans.

## Dependencies

| Dependency | Needed by | Exists now? | Provider | If missing |
| --- | --- | --- | --- | --- |
| `data/accounts.json`, `data/bdrs.json`, `weights.yaml` | both slices | yes, in the repo | already committed | none |
| Python 3.13 virtual environment with the locked libraries | both slices | yes, `.venv/` | already installed | `pip install --require-hashes -r requirements.lock` |
| Salesforce, GitHub secrets, network | nothing | not needed | none | none: the benchmark never uses them |

## Verification

| Requirement | Check | Runs now? |
| --- | --- | --- |
| Compares the engine with biggest first and most recently engaged first, book by book | slice 1 order tests and the printed table | yes |
| Measures order under the rules, not meetings | README text read against this plan's Goal; the script prints the same caveat | yes, by reading |
| One command prints it, offline and read-only | `python benchmark.py` with no `.env`; the import test for `salesforce/`; reading the script shows no file writes | yes |
| README numbers match the code | the README table test, plus its negative control | yes |
| Nothing else moved | full `pytest` still passes; `git diff main` touches only the files listed in the slices and `docs/agents/` | yes |
| Ships in v0.1.0 | CHANGELOG "Added" line under Unreleased | yes |

## Security

None: the benchmark reads three files already in the repo, all generated sample data, and prints counts. It takes no outside input, needs no credentials, makes no network call (the existing test safety net in `tests/conftest.py` fails any test that tries) and writes no file. The import test keeps the Salesforce code out of it.

## Risks, open decisions and fog

- **Risk: the gap is partly built in.** The engine is counted with its own tiers and signals, so it is close to perfect on the first column by construction. Limit: the README says so in plain words next to the table, and the most recently engaged row (which shares one rule with the engine) shows that a fair plain sort closes part of the gap.
- **Risk: the README and the code drift apart** after a rules or sample change. Limit: the README table test fails the build until the numbers are updated.
- **Risk: the test count goes stale in two places.** The CHANGELOG and the GitHub repository description both say "448 tests". Slice 2 updates the CHANGELOG. The GitHub description is changed in the release phase, with its own yes.
- **Risk: the README grows.** It is already long. Limit: the section stays at about 15 lines and the territory count stays in the script output.
- **Fog:** whether a real team's plain sort is one of these two. Revisit when real accounts are scored (roadmap: "Score what is already in Salesforce").

## Flow

```mermaid
flowchart TD
  S1[1 Benchmark command and tests]
  S2[2 README section, CHANGELOG, SPEC, README table test]
  C[Check in a fresh chat]
  P[Push and PR on owner's yes]
  R[v0.1.0 release phase]
  S1 --> S2 --> C --> P --> R
  style P fill:#ffe9b3
```

## Approval

Approving this plan authorizes slices 1 and 2 on the branch `benchmark`, the SPEC.md addition named at the top, and commits of each slice and its agent records on that branch. Outside this plan: pushing, opening a pull request, merging, changing the GitHub repository description, tagging and releasing, which each still need the owner's yes.

## Decisions during build

### Interpretations

- 2026-12-16: "Outside territory" counts only the status Outside territory, not Not checked or Needs review; the plan says "outside their BDR's territory", and the scratch first look, which counted all three, is not used.
- 2026-12-16: A timing signal is read from the account's own data, so an account that needs review still counts as having one; it is not scored, but its signals are real.
- 2026-12-16: The agent records name the slices bm-1 and bm-2, following this project's habit of a prefix per plan, because slice numbers 1 and 2 are already used by an earlier plan in docs/agents/build.md.
- 2026-12-16: "Needs no .env" is guarded by the import test, which also fails if the benchmark loads `write_back`, `check_salesforce` or `dotenv` (the library that reads `.env`), not only `salesforce/`.
- 2026-12-16: The CHANGELOG says to list an item only once it is built and checked. The benchmark lines go in now, ahead of the independent check, because the plan puts them in slice 2; the check reads them before anything merges.
- 2026-12-16: The new SPEC "Done when" item stays unticked until the independent check passes; it is ticked in the release phase, with the rest of "SPEC.md matches what was built".

### Deviations

- 2026-12-16: The README section's lead is three sentences, not the planned two; the third defines "timing signal", which the table's last column needs, and the independent check of d2f0775 flagged the difference.
- 2026-12-16: An exception to "seen failing first", approved by the owner on 2026-12-16 ("yes, approve the exception for the import test"). Slice 1's acceptance check says each test is seen failing before the code that passes it. `test_the_benchmark_loads_none_of_the_salesforce_code` started green on the stub, because it guards something that was already true: the stub imported nothing. The owner approved keeping it as a guard without a failing run of its own, because it failed every time it was broken on purpose: the builder added `import salesforce.client`, and the independent check of d2f0775 made the script load `dotenv` and then `write_back`. No red run was faked. The rule still applies to every other test in this plan.

### Tradeoffs

- 2026-12-16: The first line names the book size ("60 books of 30 accounts") only when every book has the same size, and says "of different sizes" otherwise, so the line can't be wrong on other data.
- 2026-12-16: The README keeps the planned "No timing signal" column even though most recently engaged first beats the engine there (90 against 142 on the sample): the rules let full fit (50 points) outrank one timing signal (15 or 20), and hiding that would overstate the result.

### Open questions

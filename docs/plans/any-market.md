# Score any market plan

Status: approved by the owner on 2026-12-11 ("Start slice 1"), as slice 1 of the product plan v3 (the Claude Doc "Account scoring and AI SDR: product plan, v3"). Its done-when line: a new buyer's rules plus a list of accounts are scored with reasons in one command.

## Goal

Today the engine scores its own 1,800 sample accounts with one rules file written for one kind of buyer. This plan lets it score any list of accounts, exported as a CSV from a CRM, a spreadsheet or a public source, against the rules of any buyer, with one command and no code change. It is the base for the Signal Brief and the outbound agent in later slices.

The existing demo (sample accounts, `weights.yaml`, Salesforce write-back, dashboards, the GitHub schedule) keeps working exactly as it does now.

## Terms used in this plan

| Term | Meaning |
| --- | --- |
| Buyer | A company that sells something and wants to know which accounts to work first. |
| Buyer folder | `buyers/<name>/`, holding that buyer's `weights.yaml` and, for the demo, a sample `accounts.csv`. |
| Field type | What a CSV column holds: `whole_number`, `yes_no` or `text`. CSV cells are all text, so the engine needs this to read them. |
| Column map | An optional list in the buyer's `weights.yaml` that says which CSV header holds which field, for example `"Company": name`. |

## Design

- **One new command:** `python score_csv.py --buyer buyers/northwind-demo --csv <file>`. It prints tier counts, the top 10 accounts with every reason, and the accounts that need review, then writes `output/<buyer folder name>-scores.csv`.
- **Same engine:** each row is scored by the existing `score_account`, so segments, every reason, tiers and Needs review behave exactly as they do for the sample data.
- **No territory check in this command:** a bought or exported list has no BDR roster. The territory check stays in the Salesforce demo.
- **The buyer's `weights.yaml`** has the same shape as the main one, plus `id_field`, `name_field`, `fields` (the type of each field) and an optional `columns` map.
- **A neutral demo buyer, Northwind Ops (made up):** it sells workflow software to operations teams. Its rules: operations-heavy industry 25, 2 or more countries 15, raised funding in the last 6 months 20, new operations leader 15, hiring surge 15, engaged in the last 30 days 10. Same tier cutoffs as the main demo, so fit alone tops out at 40.
- **Bad input stops the run before anything is written,** with every problem listed by row, column and value: a cell that can't be read as its type, a missing or repeated id, a missing id column, a rules field with no declared type, or an unknown check. An account that only fits no segment is still flagged Needs review and the run carries on, as in the main engine.

## Slice

| # | Slice | Surfaces | Acceptance check |
| --- | --- | --- | --- |
| am-1 | Score any CSV for any buyer | new `scoring/csv_input.py`, new `score_csv.py`, new `buyers/northwind-demo/` (rules and a 20-row sample CSV), new `tests/test_score_csv.py`, README, CHANGELOG | 1. `python score_csv.py --buyer buyers/northwind-demo --csv buyers/northwind-demo/accounts.csv` exits 0 and writes 20 rows in ranking order, each with tier, score and every reason. 2. Headers named differently from the fields are read through the column map. 3. A bad cell, a repeated id or a missing id column exits non-zero, names the row, column and value, and writes no file. 4. The existing suite still passes and `python run_local.py` gives the same 1,800 results as before (checksum, ignoring the run time). 5. An output path outside `output/` is refused, and a cell starting with `=`, `+`, `-` or `@` is written so a spreadsheet won't run it as a formula. Each new test is seen failing before the code that passes it. |

## Security

- The command reads two local files the user names. It never runs anything from them.
- Input is hostile until checked: every cell is checked against its declared type, row count is capped at 50,000, and errors quote the cell value cut to 40 characters.
- Output goes only inside `output/`, and spreadsheet formula characters at the start of a cell are neutralised with a leading apostrophe.
- No new dependency: the CSV reader is Python's own `csv` module.

## Not in this plan

HubSpot or Salesforce as a source (slice 4 of the product plan), real signals from public sources, the Signal Brief itself, and changes to the Salesforce write-back.

## Decisions during build

### Interpretations

- 2026-12-11: "Any CSV or public list" is read as any CSV; a public list is used by saving it as a CSV. Reading a CRM directly is slice 4.
- 2026-12-11: Row numbers in problem messages count the header as row 1, so they match the row number a spreadsheet shows.
- 2026-12-17 (fix round 1): "Every problem listed" means all of them are printed. The earlier cut at 20 is gone.
- 2026-12-17 (fix round 1): "No bottom tier" means the lowest tier starts above the lowest score an account can get. That score is 0, or lower when a rule takes points away.
- 2026-12-17 (fix round 2): The apostrophe in acceptance check 5 goes on text only. A number can't be a formula, so a score of -15 is saved as -15.

### Deviations

- 2026-12-11: Added one check the plan did not list: a rule's check must suit its field's type (at_least and at_most need whole_number, is_true needs yes_no). Without it a mistyped rules file crashes mid-run instead of naming the rule. Test: test_a_check_on_the_wrong_kind_of_field_is_refused.
- 2026-12-17 (fix round 1): The rules file check goes a little past the findings. It also refuses overlapping segments, tiers listed out of order, a top segment with a size limit, a section of the wrong shape, and a bad max_reasons or no_match_reason. Each one ended in a Python error or silently picked a segment or tier.
- 2026-12-17 (fix round 1): Three crashes next to the findings were fixed too: a repeated id when the id's type is whole_number, a CSV path that can't be opened (a folder, for example), and a results file that can't be saved.
- 2026-12-17 (fix round 1, corrected in round 2): Seven test cases share commit 584bde8 with their code, so no commit before it shows them failing: a blank no_match_reason, a rule that takes points away with no tier below zero, an empty segments list, an empty tiers list, an empty country table, a file name too long to save, and a results file that can't be saved. The builder saw the first, fifth and seventh fail; the other four passed when written, because their code was already in place. The recheck ran all seven against the code at 400a263 and saw them fail. The first version of this line named only three.
- 2026-12-17 (fix round 3): Next to the finding about the default results path, one more crash was fixed: when `output/` is itself a link to another folder, `--out` saved the file and then ended in a Python error. The results now go to the linked folder, with or without `--out`.

### Tradeoffs

- 2026-12-11: A bad cell stops the whole run rather than flagging that one row, because a type mistake usually means the column map or the export is wrong for every row. An account that only fits no segment is still flagged and the run carries on, as in the main engine.
- 2026-12-11: The output CSV drops the territory columns, because this command runs no territory check.
- 2026-12-17 (fix round 1): Two columns for one field stop the run instead of preferring one, because either choice would be a guess.
- 2026-12-17 (fix round 1): A field with no column is a warning, not a stop, because a real list often lacks a field. Only the id column is required.
- 2026-12-17 (fix round 1): A number below zero is refused in every whole_number field. A buyer whose rules need negative numbers, such as headcount growth, would need a new field type.
- 2026-12-17 (fix round 1): `--out` with a new folder inside `output/` makes that folder instead of refusing it.

### Open questions

- 2026-12-11: in_list matches text exactly, so an export that writes "Logistics" won't match the rule's "logistics". Lower-casing both sides is a small engine change that would also touch the sample demo; left for the owner to decide.
- 2026-12-11: `tests/test_sample_data.py` could not run in the build environment because the Faker library isn't installed there; the other 450 tests passed. Not affected by this slice, but not run. Closed 2026-12-17: the full suite, those tests included, passes on the owner's Mac.

# Contractor demo plan

Status: approved by the owner on 2026-12-19 ("go"). Source of agreement: the owner's request and three answers in the planning chat on 2026-12-19 (where it lives, how a record is marked as made up, no real brands).

## Goal

Show that the same engine scores a very different market by swapping one rules file. A second made-up seller, Gablewright, sells a CRM to roofing, window and siding contractors. Its folder holds its own rules and 250 made-up contractor accounts with trade signals: review volume, review growth, hiring, new locations, franchise or location changes, and competitor software. One existing command scores them end to end. No engine file changes.

## Terms used in this plan

| Term | Meaning |
| --- | --- |
| Buyer folder | `buyers/contractor-demo/`: the seller's `weights.yaml`, the script that makes the accounts, and the saved `accounts.csv`. |
| Trade | The contractor's main line of work. Roofing, windows and siding are the seller's market; HVAC, plumbing and landscaping are in the sample as poor fits. |
| Trigger | A dated signal. When it is recent enough it earns points and is named in the account's why-now line. |
| Franchise or location change | The most recent time the contractor joined a franchise network, changed owner, or moved or merged a location. Opening an extra location is the separate new-location signal. |
| Edge pair | Two accounts with fixed ids: one exactly on a rule's limit, one just past it. |
| As-of day | The day ages are counted from. This sample uses 2026-12-19. |

## Design

**Where it lives.** A new buyer folder, scored by the existing command:

```
python score_csv.py --buyer buyers/contractor-demo --csv buyers/contractor-demo/accounts.csv --as-of 2026-12-19
```

**The sample follows the method of `data/generate_sample.py`.** A script with a fixed seed writes `accounts.csv`, the file is saved in git, and a test proves the saved file is exactly what the script makes. The script uses Python's own library only. It does not use Faker.

**Columns.**

| CSV header | Field | Type | Holds |
| --- | --- | --- | --- |
| Account ID | id | text | `FAKE-CTR-0001` to `FAKE-CTR-0250` |
| Company | name | text | an invented name, such as "Brindlewick Roofing" |
| Trade | trade | text | roofing, windows, siding, hvac, plumbing or landscaping |
| Employees | employees | whole_number | decides the segment |
| HQ State | hq_state | text | decides the region |
| Reviews | review_count | whole_number | total online reviews |
| Review growth % | review_growth_pct | whole_number | growth in the review count over the last 12 months |
| Job posting | hiring_post | date | the most recent job posting |
| New location opened | new_location | date | the most recent new location |
| Franchise or location change | franchise_change | date | see Terms |
| Software in use | software | text | contractor CRM, field service app, general CRM or spreadsheets; empty when not known |
| Website | none | not read | the name as a web address ending in `.example` |
| Data | none | not read | always "Made up" |

**Rules: seven, adding up to 100.** Trade and review volume are fit and top out at 35, so an account needs growth or a trigger to reach Tier A.

| Signal | Check | Points | Reason shown | Why-now text |
| --- | --- | --- | --- | --- |
| Trade | trade is roofing, windows or siding | 25 | Core trade: roofing, windows or siding | |
| Review growth | 25 or more | 15 | Reviews grew 25% or more in 12 months | |
| Hiring | job posting 90 days old or newer | 15 | Job posting in the last 90 days | Job posting, reported {date} |
| New location | 365 days old or newer | 15 | Opened a new location in the last 12 months | Opened a new location, reported {date} |
| Review volume | 150 or more | 10 | 150 or more online reviews | |
| Franchise or location change | 365 days old or newer | 10 | Franchise or location change in the last 12 months | Franchise or location change, reported {date} |
| Competitor software | software is contractor CRM or field service app | 10 | Uses competitor software | |

Tiers are A 75, B 55, C 35, D 0, the same cutoffs as the other two demos. Rules version 1. Up to 7 reasons shown.

**Segments by employees:** Small crew 10 to 24, Growing 25 to 74, Established 75 to 199, Large 200 or more. Fewer than 10, or no count, is flagged Needs review and not scored.

**Regions by state:** Northeast (New York, Pennsylvania, Massachusetts, New Jersey), Midwest (Ohio, Illinois, Michigan, Minnesota), South (Texas, Florida, Georgia, North Carolina, Tennessee), West (Colorado, Arizona, Washington, California). The engine's table is named `countries_by_region`; here it holds states, and a comment in the rules file says so.

**The 250 accounts.** Most are drawn with the fixed seed, at made-up rates chosen so all four tiers appear. These are placed by hand so every case can be checked:

| Ids | What they are |
| --- | --- |
| 0001, 0002 | Review volume edge pair: 150 reviews, then 149 |
| 0003, 0004 | Review growth edge pair: 25%, then 24% |
| 0005, 0006 | Hiring edge pair: job posting 90 days before the as-of day, then 91 |
| 0007, 0008 | New location edge pair: 365 days, then 366 |
| 0009, 0010 | Franchise or location change edge pair: 365 days, then 366 |
| 0011 | Everything matches: score 100, Tier A, all 7 reasons, three triggers in the why-now line |
| 0012 | Nothing matches: landscaping, 40 reviews, 5% growth, three dates 500 days old, spreadsheets. Score 0, Tier D, "No rules matched", "No trigger yet." |
| 0013 | A roofer with every signal cell empty: score 25, Tier D, six fields listed as unknown |
| 0050, 0100, 0150, 0200, 0250 | HQ State is Alaska, which is not in the table: scored, region unknown |
| 0025, 0125, 0225 | Fewer than 10 employees: Needs review |
| 0075, 0175 | No employee count: Needs review |

**Every record is marked as made up.** The id starts with `FAKE-CTR-`, the Website ends in `.example` (a web ending reserved for examples, so it can never be a real site), and the Data column says "Made up". Names are built from a fixed list of invented word parts in the script. There is no column for a person, a phone number, an email or a street address.

**No real brands.** The seller is made up and competitor software is a category, never a product name.

## Slices

| # | Slice | Surfaces | Change | Acceptance check | Blocked by |
| --- | --- | --- | --- | --- | --- |
| ct-1 | The contractor rules score a contractor list | new `buyers/contractor-demo/weights.yaml`, new `tests/test_contractor_demo.py` | The rules file above. Tests score small lists written inside each test. | Tests show: each of the seven rules earns exactly its points on its limit and nothing just past it; an account matching all seven scores 100, Tier A, with the reasons in the order of the table above and a why-now line naming three triggers, newest of the two 15-point ones first; an empty cell is listed as unknown and earns nothing; 9 employees is Needs review; a state outside the table is scored with no region. Each test is seen failing before the rules that pass it. | nothing |
| ct-2 | 250 made-up contractors, scored end to end | new `buyers/contractor-demo/make_accounts.py`, new `buyers/contractor-demo/accounts.csv`, more tests in `tests/test_contractor_demo.py` | The script and the saved file. | 1. Running the script twice gives the same file, byte for byte, equal to the saved one. 2. The command under Design exits 0, prints "Scored 250 accounts" with all four tiers above zero and "needs review 5", and saves 250 rows. 3. Tests show: 250 ids in order with 250 different names; every row carries the three made-up marks and the header row is exactly the 13 headers above; the Software column holds only the four categories or nothing; each account in the placed-by-hand table gives the result written there; every tier, every trade and each of the three why-now texts appears. 4. A test works out every account's score, tier and reasons again from the raw cells, using the points in this plan written into the test, and all 250 agree with the engine. | ct-1 |
| ct-3 | The README shows the second market | `README.md`, `CHANGELOG.md`, one more test | A short part under "Score any CSV for any buyer": the command, what the seller is, the signals, the tier counts of a real run, and that the dates are fixed. One Changelog entry under Unreleased. | A test finds the tier counts of a real run in the README. The whole suite passes. `git diff --stat origin/main -- scoring/ score_csv.py run_local.py weights.yaml data/ buyers/northwind-demo/ hubspot/ salesforce/` prints nothing. | ct-2 |

## Dependencies

| Dependency | Needed by | Exists now? | Provider | If missing |
| --- | --- | --- | --- | --- |
| The project's Python environment (PyYAML, pytest) | all slices | Yes: the suite passes at 690b2ac, 864 tests | the main folder's `.venv` | Stop and say so |
| `score_csv.py` and `scoring/csv_input.py` as they are on main | all slices | Yes | already merged | Not applicable |
| New packages, network, accounts, secrets | none | None needed | | |

## Verification

| Requirement | Check | Runs now? |
| --- | --- | --- |
| The engine scores it end to end with its own weights | ct-2 checks 2 and 4 | After ct-2 |
| Every record is clearly made up | ct-2 check 3, on all 250 rows | After ct-2 |
| Tests cover the new signals | ct-1 tests, and the edge pairs in ct-2 | After ct-1 |
| The sample is made the way `data/` is | ct-2 check 1 | After ct-2 |
| One engine, only the rules swapped | the `git diff --stat` line in ct-3 | After ct-3 |
| No real brands | ct-2's Software test; the checker also searches the branch for a list of real names it keeps outside the repo | After ct-2 |
| The other demos still work | the whole suite: 864 tests before, the same 864 plus the new ones after | Yes |

## Security

None beyond what a public repository shows. The script and the tests read no outside input, use no network and no secret, and write one CSV inside the buyer folder. What needs protecting is the repo's promise that all data is made up: the marks on every row, the category-only software column and the fixed header list are tested in ct-2.

## Risks, open decisions and fog

- Open decision: the weights, the reason wording and the seller name Gablewright (needs the owner; approving this plan settles them).
- Risk: an invented name matches a real business or product by chance -> every row is marked as made up, the word parts are few and visible in the script for the owner to read, and one web search on 2026-12-19 found no company or product called Gablewright. A search is not proof.
- Risk: the dates are fixed, so scored without `--as-of` on a later day the triggers age and scores fall -> the README says so, as it does for Northwind's 20 accounts, and the tests always use 2026-12-19.
- Risk: two other branches are open and will also edit `README.md` and `CHANGELOG.md` -> this plan adds its own block in each; whoever merges second resolves the overlap.
- Risk: `countries_by_region` holds states here, which reads oddly -> a comment in the rules file; renaming the key would be an engine change and is not in this plan.
- Fog: writing contractor scores to HubSpot or Salesforce, and a version with dates that stay fresh; revisit if this demo is shown live after March 2027.

## Not in this plan

Any change under `scoring/`, to `score_csv.py`, `run_local.py`, the root `weights.yaml`, `data/` or `buyers/northwind-demo/`. `SPEC.md`. The architecture picture. A territory check or a BDR roster for contractors. A CRM write. Real company or product names.

## Flow

```mermaid
flowchart TD
    A[ct-1 contractor rules and signal tests] --> B[ct-2 script, saved accounts, end to end run]
    B --> C[ct-3 README and Changelog]
    C --> D[Check in a fresh chat]
    D --> E[Owner decides on push, pull request and merge]
```

## Approval

Approving this plan authorizes building ct-1 to ct-3 on the branch `contractor-sample-dataset`, in its own worktree folder, and committing each slice and its build records there. It does not authorize a push, a pull request, a merge, or any change listed under "Not in this plan".

## Decisions during build

### Interpretations

- 2026-12-19: An edge pair is built as twins. The second account copies every cell the engine reads from the first and differs only in the cell on the limit, so the two scores differ by exactly that rule's points. The plan says only "one exactly on a rule's limit, one just past it"; twins make the pair easier to explain.
- 2026-12-19: "Every trade appears" is tested together with "more than half of the 250 are roofing, windows or siding", because the plan calls the other three trades poor fits, not the bulk of the list.
- 2026-12-19 (after a helper review): "All 250 agree with the engine" in ct-2 check 4 is read as: the 245 scored accounts agree on score, tier and reasons, and the 5 that need review are checked to have no score. The README says 245.

### Deviations

- 2026-12-19: The plan says the script uses Python's own library only. It also reads the size bands, the states and every limit from `weights.yaml` through the engine's own loader, so it needs PyYAML, which the project already installs. It does not use Faker.

- 2026-12-19: ct-2 has two tests the plan did not list: the Website is the company name as a web address (small letters, a hyphen between words, "and" for "&"), and no cell holds an "@" or something shaped like a phone number. They back the plan's lines that every row is marked as made up and that no column holds contact details.
- 2026-12-19: ct-3 changes one README sentence outside the new part. "Names come from a fake-data library" now adds "or for the contractor demo from a list of invented words", because the sentence would otherwise be wrong for this sample.
- 2026-12-19: ct-3 has one more README test than the plan lists: the README's table must give the plan's points for all seven rules, and the README's command must be the one the end-to-end test runs.
- 2026-12-19 (after a helper review): Each of the 250 invented words was looked up on the web. One, Wobblesprout, is the name of a small computer game written as two words. The script now swaps it for Quagglebobbin, which was looked up too. One row of the saved file changed, FAKE-CTR-0209. A test keeps the word out.
- 2026-12-19 (after a helper review): More tests than the plan lists. The README's table must give each rule's limit as well as its points, the README's quoted why-now line must be account 11's real one, the README must say the dates are fixed and give the real Tier A count for June 10, 2027, the Changelog must name the demo, ten digits in a row count as a phone number, and the 10-point trigger stays last in the why-now line even when it is the newest. Each one closes a change the review made that no test noticed.
- 2026-12-19 (after a helper review): Four README sentences were corrected. The tier counts are the first line printed, not the last. A new market needs a new rules file, not "nothing else". The sample is like the main one in its fixed seed and saved file, not in every way. And the note on fixed dates now says what happens with no `--as-of` and with an earlier day.
- 2026-12-19 (the owner's decision): The check in a fresh chat has not run. After the build the owner said: "we will skip all checks for now till after the final steps". The builder reads "the final steps" as the push, the pull request and the merge; that reading is the builder's, not the owner's words. Each of those steps still needs the owner's own yes, and the merge needs the word "merge". Until the check runs, `docs/agents/checks.md` has no rows for ct-1 to ct-3, the three slices stay at `built`, and the merge gate refuses with four problems: no pass by another chat for ct-1, ct-2 or ct-3, and a security pass that was made for an earlier piece of work (it checked c77fd13), so it covers none of this branch's commits.
- 2026-12-19 (the owner's decision): Asked whether to push the branch and open a draft pull request into `main`, leaving the merge until after the check, the owner said yes. So the check in a fresh chat comes after the pull request is opened and before any merge. This replaces the builder's reading in the line above.
- 2026-12-19 (after a second helper review, before the push): The README said each of the 250 words was looked up on the web "so that none is the name of something real". A search cannot show that. The README now says the words were looked up, the one found in real use was swapped, and a web search is not proof.

### Tradeoffs

- 2026-12-19 (after a helper review): The word found in real use is swapped after the draw, not taken out of the word-part lists, so the other 249 names stay exactly as they were when they were looked up.

- 2026-12-19: The saved CSV ends each line with a plain line break, not the two-character one Python's CSV writer uses by default, so the file is the same bytes on every computer and git never rewrites it.
- 2026-12-19: Names come from 25 first parts and 20 second parts (500 invented words for 250 accounts), a little silly on purpose: a word such as "Fizzlepickle" is harder to take for a real business than a plain one.

### Open questions

- 2026-12-19: The web search also met "Fuddle-Moss", a made-up plant on a hobby world-building site, which is close to the invented word Fuddlemoss (FAKE-CTR-0190). It is not a business or a product, so the word stays. The owner can ask for a swap.
- 2026-12-19: One web search per word can miss a business that is not on the web, and Gablewright was not looked up in a trademark register. A search is not proof.
- 2026-12-19 (after a second helper review, before the push): The swapped word is written in the script, in one test and in this plan, although the plan says no real product names. It is there only so that the script and the test can keep it out of the sample, and no account carries it. The owner can ask for another way to keep it out.

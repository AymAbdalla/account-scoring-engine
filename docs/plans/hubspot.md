# HubSpot connector and why-now plan

Status: approved by the owner on 2026-12-17 ("I approve docs/plans/hubspot.md"), to build hs-1 to hs-3 first. Source of agreement: the owner's answers in chat on 2026-12-17, listed under Agreed decisions, and the HubSpot part of the Claude Doc "Scoring engine upgrades: warehouse, HubSpot, cloud" (2026-11-23), except where this plan says it departs from it.

## Goal

One command scores the made-up Northwind Ops accounts and writes each account's score, tier, reasons and a why-now line to HubSpot companies. The why-now line says what happened at the account and on which date, so a rep knows why to reach out today. It serves a rep who works in HubSpot, and a reader of this repo who wants to see the engine work with a second CRM. Salesforce keeps working exactly as it does now.

Three example lines:

```
Raised funding, reported 2026-11-20.
Raised funding, reported 2026-11-20. Also: new operations leader, reported 2026-12-05; last engaged on 2026-12-10.
No trigger yet.
```

## Agreed decisions

| Decision | Source |
| --- | --- |
| Made-up accounts first, then the real companies in a second release | chat, 2026-12-17: "both, sample accounts first then the real companies" |
| Every scored account gets a why-now line written by rule. An AI-written line is for Tier A and B only, in the second release | chat, 2026-12-17: "every scored account, keep the AI one for tier A and B" |
| HubSpot gets the made-up seller Northwind Ops. Salesforce stays as it is, with no new field | chat, 2026-12-17: "northwind ops for hubspot, keep salesforce as is" |
| Triggers are set in the seller's rules file, so another seller can use others. Northwind Ops uses new operations leader, funding, hiring surge and recent engagement, each with a date | chat, 2026-12-17, in answer to "is this system only for hr sales?" |
| The line shows the date itself, never "12 days ago". The trigger worth the most points comes first. It says only what happened, with no guess about what the account needs | stated as defaults in chat on 2026-12-17, with no objection |
| The owner can create a service key in a HubSpot developer test account | chat, 2026-12-17 |

## Terms used in this plan

| Term | Meaning |
| --- | --- |
| Trigger | Something dated that happened at an account and is a reason to reach out now, such as new funding. Being in the right industry is a good fit, but not a trigger. |
| Property | HubSpot's word for a field on a record. |
| Developer test account | A free practice HubSpot account, separate from any real one. It closes after 90 days with no API calls. |
| Service key | The code a program uses to log in to one HubSpot account. It works like a password, and it can be limited to named permissions. |
| Scope | One permission on a service key, such as "read companies". |
| Sample ID | The made-up account's own id, such as NW-001. Not the same as the HubSpot account number, which identifies the owner's HubSpot account and is never shown. |
| Upsert | Update the record if it exists, create it if it does not. This is what stops a second run from making duplicates. |
| Batch | One request that carries up to 100 companies. |
| Read back | Asking HubSpot for the saved records after writing, to prove they hold what was sent. |
| Stand-in | A small fake HubSpot used by the tests, so no test touches the real one. |
| As-of date | The day the ages of triggers are counted from. Today, unless the command names another day. |

## Design

### Dates and the why-now line

- **A new field type, `date`.** A date column holds the most recent time something happened, written exactly like 2026-12-05. A date in another shape, or after the as-of date, is a named problem that stops the run. An empty cell means unknown.
- **The date is the only record of a trigger.** Northwind's yes/no columns for funding, new operations leader and hiring surge become date columns, and "days since last engaged" becomes a last-engaged date. The CSV reader turns each date into a number of days before the as-of date, and the existing `at_most` check compares it with the age limit. Only `scoring/csv_input.py` learns about dates. `scoring/engine.py` does not change. `at_most` is the only check allowed on a date.
- **Age limits live in the rules file:** funding 183 days, hiring surge 183, new operations leader 365, engagement 30. Points and tiers stay as they are.
- **A rule becomes a trigger when it has a `why_now` text.** It must read a date field and contain `{date}` exactly once and no other braces; anything else is a named problem. Northwind's four: `Raised funding, reported {date}`, `New operations leader, reported {date}`, `Hiring surge, reported {date}`, `Last engaged on {date}`.
- **How the line is put together.** The first trigger as written, then "Also:" and the others, separated by semicolons, each with its first letter made small. Most points first; with equal points, the newest first; with equal dates too, the order of the rules file. The line uses the engine's own matching, so it can never name a trigger that earned no points.
- **When there is no trigger.** A scored account whose dates are all empty or past their limits says "No trigger yet." An account that needs review is not scored, so its line is empty and its review note says why.
- **`score_csv.py` gains `--as-of`,** prints the line under each of the top 10, and adds a `why_now` column to its results file.
- **Capitals stop mattering in lists, if the owner approves it below.** The CSV reader changes a cell to the rules file's own spelling, so "LOGISTICS" becomes "logistics". It does this only for a field that an `in_list` rule or the country table reads. Names and ids are never changed.

### The accounts

- **250 made-up accounts from a script.** `buyers/northwind-demo/make_accounts.py` writes them to `output/`, dated back from the as-of date. The same seed gives the same companies, scores and tiers on any day, so the demo never goes stale. No date sits within two days of an age limit, so a run that crosses midnight gives the same result. The file is not committed.
- **250 and not 1,800,** because it fills three batches (100, 100, 50), which is enough to show and test a run that fails partway, and a person can still scroll through it.
- **The 20 hand-checked accounts stay** as the small example, with fixed dates counted back from 2026-12-17. A yes becomes a date inside the age limit, a no becomes one past it, and a blank stays blank. Fixed dates age: 200 days later the same file would have no Tier A account left. So every test, and the README command, scores this file with `--as-of 2026-12-17`, and the README says why.

### The HubSpot fields

One property group, "Account Scoring", and nine properties, defined in `hubspot/properties.json`. The internal names start with `engine_`, so they can't clash with HubSpot's own.

| # | Label | Kind | Written |
| --- | --- | --- | --- |
| | Company name (HubSpot's own) | Text | First load only |
| 1 | Sample ID | Text, unique | First load only; finds the company on later runs |
| 2 | Score | Number | Every run; emptied for an account that needs review |
| 3 | Tier | Dropdown: A, B, C, D | Every run; emptied for an account that needs review |
| 4 | Segment | Dropdown: the five segments | Every run; emptied for an account that needs review |
| 5 | Region | Dropdown: the four regions | Every run; left as it is when the country is unknown |
| 6 | Top Reasons | Long text | Every run; emptied for an account that needs review |
| 7 | Why Now | Long text | Every run; emptied for an account that needs review |
| 8 | Review Note | Text | Every run; empty unless the account needs review |
| 9 | Last Scored | Date and time | Every run |

### The three commands

Every request goes through one client. Before its first other request, the client asks HubSpot what kind of account this is. It stops unless the answer is a developer test account, and also when HubSpot won't say. No command can skip this.

1. **`setup_hubspot.py`** reads what exists, creates the group, then any missing property. It is safe to repeat. It never changes or deletes a property that exists. If one has the wrong type or choices, or Sample ID is not unique, it stops and says what the owner must fix in HubSpot. HubSpot sets "unique" only when a property is created, so a wrong one has to be deleted by hand.
2. **`check_hubspot.py`** only reads. It confirms that the key works, the account is a developer test account, and every property exists with the right type and choices, with Sample ID unique.
3. **`write_hubspot.py --buyer <folder> --csv <file> [--as-of <date>]`** does the run:
   1. Score the list and check every record: text lengths, number types, allowed choices, and no sample id repeated, even with different capitals. One bad record means nothing is sent.
   2. Run the same checks as `check_hubspot.py`.
   3. Look up the sample ids, 100 at a time. An id HubSpot does not return is new. Only new companies are sent a name.
   4. Upsert in ranking order, 100 at a time.
   5. Read back each batch by sample id and compare every field with what was sent: numbers as numbers, times as the same moment, an empty field as empty however HubSpot writes it. If a company is missing or differs, wait and read it again, at most 3 times, before calling it a failure.
   6. Stop at the first batch with a failure. Print the counts and exit with an error if anything failed.

The counts mean: **written**, read back and matching; **failed**, in a batch that was sent but not matching; **not sent**, in batches after the one that failed.

It never deletes a company, never changes a name that exists, and sets no owner, because Northwind Ops has no reps.

When HubSpot answers "too many requests" or "locked", has a server error or does not answer, the program waits and tries again, at most 4 times, and then fails. Sending the same batch twice is safe, because companies are matched on their sample id. A full run makes roughly 25 requests; the lowest limit HubSpot lists is 100 in 10 seconds.

### Where this departs from the November plan

| November 23 | This plan | Why |
| --- | --- | --- |
| Split `write_back.py` so Salesforce and HubSpot share one writer, chosen by a `CRM` setting | HubSpot gets its own files. No Salesforce file changes | "Keep Salesforce as is". The two now have different accounts, rules and fields, so they would share little, and the split would put working, tested code at risk |
| Log in with a private app token, `HUBSPOT_TOKEN` | Log in with a service key, `HUBSPOT_SERVICE_KEY` | Service keys are HubSpot's newer login for a program that works in one account |
| Fields for BDR, owner and territory | Left out | Northwind Ops has no reps or territories |
| A CRM choice on the existing GitHub workflow | A separate workflow with a Run button | The Salesforce workflow stays untouched |

## Slices

| # | Slice | Surfaces | Change | Acceptance check | Blocked by |
| --- | --- | --- | --- | --- | --- |
| hs-1 | Connect to HubSpot, create its fields, and learn how it really answers | new `hubspot/properties.json`, `hubspot/client.py`, `setup_hubspot.py`, `check_hubspot.py`, their tests, `.env.example` | Login, the test-account guard, setup and the read-only check. A throwaway script, kept outside the repo, answers the Fog questions with three made-up companies. Its replies, cleaned as described under Security, become the stand-in's answers | 1. On the real test account, setup creates the group and nine properties; a second run creates none. 2. The check exits 0. It exits 1 and names the cause for a wrong key, a missing property, a wrong type, a wrong choice, or a Sample ID that is not unique. 3. With the stand-in reporting any other kind of account, or refusing to say, setup and the check exit 1 and nothing is created. 4. Every Fog question has a dated answer under Decisions during build. 5. No output shows the key, the HubSpot account number or HubSpot's own wording. 6. After the owner removes the setup scope, the check still exits 0 | The owner's service key in `.env` |
| hs-2 | Why-now line from dated triggers | `scoring/csv_input.py`, `score_csv.py`, `buyers/northwind-demo/` (rules version 2 and the 20 accounts), `tests/test_score_csv.py`, a second made-up seller under `tests/fixtures/` | The `date` type, `why_now`, `--as-of`, the line on screen and in the results file, and the capitals fix if approved | 1. As of 2026-12-17, the 20 accounts give the same scores, tiers, reasons, unknown fields and order as today (A 3, B 5, C 7, D 3, needs review 2). 2. Lines worked out by hand match for: one trigger, three triggers, equal points, equal points and dates, only expired triggers, no dates, and needs review. 3. On the last day inside a limit a trigger earns its points and its place in the line; one day later it has neither. 4. Each bad date, bad `why_now`, and check other than `at_most` on a date is named, exits 1 and writes nothing. 5. A second seller with other triggers and limits gets its own lines with no change to any Python file. 6. "LOGISTICS" and "united states" score like the rules' spelling, and names and ids keep their capitals. 7. The yes/no type still works, proven with a small test seller. Any existing test that changes is listed under Decisions during build with the reason | none |
| hs-3 | 250 made-up accounts with fresh dates | new `buyers/northwind-demo/make_accounts.py`, its tests | The script and its fixed seed | 1. Two runs for the same day give the same file. 2. Runs for days 200 apart give the same scores and tiers, with only the dates moved. 3. All four tiers, every trigger, "No trigger yet." and needs review each appear | hs-2 |
| hs-4 | Write the scores to HubSpot and prove it | new `hubspot/records.py`, `write_hubspot.py`, their tests; `hubspot/client.py` | The run described under The three commands | On the real test account: 1. A first run creates 250 companies with a Sample ID; a second creates none, and 250 still have one. 2. Every field of every company matches the scored list, by a separate check that does not use the program's own comparison, and the empty Why Now fields equal the accounts that need review. 3. In a changed copy of the list, one scored account loses its employee count and one its country. After a run, the first has a Review Note and its Score, Tier, Segment, Top Reasons and Why Now are empty; the second keeps its Region. 4. The owner changes one company's name by hand, and a run leaves it. With the stand-in: 5. A repeated id, ids that differ only in capitals, text that is too long, or a choice that is not allowed sends nothing. 6. When the second batch is refused: written 100, failed 100, not sent 50, exit 1, and a rerun completes. When only 40 of that batch are refused: written 160, failed 40, not sent 50, exit 1. 7. In an account that is not a test account, nothing is written. 8. A reply that holds the key, the account number and a person's name puts none of them on screen | hs-1, hs-2, hs-3 and their check |
| hs-5 | Run button, docs and a picture | new `.github/workflows/score-hubspot.yml`, `tests/test_workflows.py`, README, SPEC.md, CHANGELOG, `docs/architecture.svg`, `docs/hubspot-companies.png` | A Run button, with no schedule, that makes the 250 accounts, checks the connection and writes. The README section, a HubSpot section in the spec, and a picture of the companies list | 1. The new workflow passes every safety rule the others do, and starts only from the Run button. 2. A test fails if the key is given to any step but the two that need it, in each way of writing a secret. The Salesforce workflow tests keep passing unchanged. 3. The picture shows companies sorted by score with the why-now line, cropped so no address bar, account name or email shows. 4. Every number in the docs matches a run. 5. After the merge: a real run on GitHub is green, and the 250 companies carry its time | hs-4. Check 5 needs the merge first, because GitHub shows a Run button only for a workflow that is on `main` |

Every slice also keeps Salesforce as it is: no change to `salesforce/`, `write_back.py`, `check_salesforce.py`, `run_local.py`, `scoring/engine.py`, `weights.yaml`, `data/`, `force-app/` or `score-accounts.yml`; the same 1,800 results from `run_local.py` as on `main`, compared without the run time; and the full test suite passing.

The builder stops twice for an independent check in a fresh chat: after hs-1 to hs-3, and after hs-4 and hs-5. It also stops at any Fog answer that breaks the design.

## Dependencies

| Dependency | Needed by | Exists now? | Provider | If missing |
| --- | --- | --- | --- | --- |
| HubSpot account with a developer test account | hs-1 | Yes. The owner can create service keys there | Owner | hs-2 and hs-3 can go first |
| Service key with the scopes below, in `.env` as `HUBSPOT_SERVICE_KEY` | hs-1 | No. Made after approval | Owner | The check says which setting is missing |
| The same key as a GitHub secret | hs-5 check 5 | No | Owner | The workflow stops at its check step, before any write |
| Owner's hands | hs-1, hs-4, hs-5 | Yes | Owner | Remove the setup scope after hs-1, rename one company in hs-4, take the picture in hs-5 |
| Python libraries | all | Yes: requests, python-dotenv, PyYAML, Faker, pytest | `requirements.lock` | Nothing new is installed |

Scopes: `crm.objects.companies.read`, `crm.objects.companies.write`, `crm.schemas.companies.read` and, for setup only, `crm.schemas.companies.write`. If asking for the account type turns out to need another scope, the builder asks the owner first.

## Verification

| Requirement | Check | Runs now? |
| --- | --- | --- |
| Score, tier, reasons and why-now reach HubSpot | hs-4 checks 1 and 2 | After hs-1 |
| Every scored account has a line | hs-2 check 2, hs-4 check 2 | hs-2 now |
| Each trigger shows its date, most points first | hs-2 checks 2 and 3 | Yes |
| Triggers are set per seller | hs-2 check 5 | Yes |
| A rerun makes no duplicates, keeps names and clears old scores | hs-4 checks 1, 3 and 4 | After hs-1 |
| A failure is loud and the counts are true | hs-4 checks 5 and 6 | With the stand-in |
| Only a developer test account can be written to | hs-1 check 3, hs-4 check 7 | With the stand-in |
| Nothing private is shown | hs-1 check 5, hs-4 check 8, hs-5 checks 2 and 3 | With the stand-in |
| Salesforce is unchanged | The rule under the slice table | Yes |

A check against the stand-in does not prove the real connection. Only the real runs in hs-1, hs-4 and hs-5 do.

Already tried, in memory only, on 2026-12-17: with dates in place of yes/no and the engine untouched, all 20 accounts kept the same score, tier, reasons, unknown fields and order.

## Security

1. **What is worth protecting?** The service key, which can read and change companies in one HubSpot account. The data is made up. The bigger risk is a key for a real HubSpot account being used by mistake.
2. **Who can reach it, and how?** Anyone who can read `.env` on this Mac, a step in the GitHub workflow, or a public run log. The account list is a file, so its text is treated as hostile.
3. **What stops misuse?**
   - The key lives in `.env`, which git ignores, and in one GitHub secret given to two steps only. It is never printed, never in a command, and never pasted into chat.
   - The client refuses any account that is not a developer test account, as described under The three commands.
   - The key has four scopes for setup and three afterwards. It has no access to contacts, deals, email or owners.
   - Messages show only HubSpot's status code and error category, the sample id and the field name.
   - The throwaway script saves HubSpot's raw replies outside the repo. Before a reply becomes a stand-in answer, every id, address, name and message in it is replaced with a made-up one, and a test scans the saved answers for anything left over.
   - Values are checked before they are sent, and `{date}` is swapped in as plain text, so a rules file can't run anything.
   - No file in the repo can delete a company. The throwaway script deletes only the three it made, by the ids HubSpot gave it. Their sample ids start with `probe-`, which the 250 accounts never use.

## Risks, open decisions and fog

Open decisions. Approving the plan accepts the recommendation on each:

- **Capitals.** "Logistics" in a CSV misses the rule for "logistics" today and loses 25 points with no warning. Recommended: ignore capitals in lists, in the CSV reader only. The shared engine and the Salesforce demo do not change.
- **No schedule.** Recommended: a Run button only. The accounts are made up, so a daily run would change only the dates. The cost: the test account closes after 90 days unless someone runs it.
- **Test accounts only.** Recommended: keep the refusal for this release. Using the connector on a real HubSpot account would be its own decision later.

Risks:

- The key could belong to a different test account of the owner's -> the guard would not notice. The harm is made-up companies in a practice account, so the plan accepts it.
- Service keys are in public beta and could change -> login sits in one function, and every path uses one dated API version, 2026-09, held in one place.
- HubSpot could fill in or change company details by itself -> hs-4 compares the records again after the second run.
- HubSpot's docs give no property limit for test accounts; an unofficial source says 10 -> this plan uses nine, and setup names any property HubSpot refuses.
- The unique flag cannot be added later -> setup creates Sample ID first and checks it before creating the rest.

Fog. HubSpot's docs do not answer these, so hs-1 tests them on the real account:

- Can a service key ask for the account type? If not, the build stops and the owner decides.
- Does an empty value clear a text, number, dropdown and long-text field through an upsert? If not, try a batch update, then single updates for the few accounts that need review.
- Does an upsert leave a field alone when it is left out?
- Is a whole batch refused when one company is bad, or only that company?
- What comes back for a sample id HubSpot does not have?
- Can a company be read back straight after it is written?
- Are two sample ids that differ only in capitals the same to HubSpot? If not, the refusal stays anyway, because such a pair is almost always a mistake.
- Can a sample id be used again after its company is deleted? If not, the run names the id and stops.

## Not in this plan

The real companies, sourced triggers and AI-written lines (second release). Contacts, deals, tasks and emails. Reading accounts out of HubSpot to score them. Owners and territories. Acquisitions and expansion as triggers. Any change to Salesforce. A release tag.

## Flow

```mermaid
flowchart TD
    KEY[Owner: service key in .env]:::outside --> HS1[hs-1 Connect and create fields]
    HS2[hs-2 Why-now line] --> HS3[hs-3 250 accounts with fresh dates]
    HS1 --> C1{Check in a fresh chat}
    HS3 --> C1
    C1 --> HS4[hs-4 Write to HubSpot and read back]
    TEST[HubSpot developer test account]:::outside --> HS1
    TEST --> HS4
    HS4 --> HS5[hs-5 Run button, docs, picture]
    HS5 --> C2{Check in a fresh chat}
    C2 --> PR[Owner: push, pull request, merge]:::outside
    PR --> SECRET[Owner: GitHub secret]:::outside
    SECRET --> RUN[hs-5 check 5: real run on GitHub]
    classDef outside fill:#fff3cd,stroke:#b58900,color:#333
```

## Approval

Approving this plan authorizes:

- building hs-1 to hs-5 on a new branch, `hubspot-connector`, with a commit for each finished slice;
- in the developer test account only: creating the property group and nine properties, creating and updating the made-up companies, and deleting the three `probe-` companies the throwaway script makes.

These still need their own yes: pushing, opening a pull request, merging, adding the GitHub secret, running the GitHub workflow, and anything in a HubSpot account that is not a developer test account.

## Decisions during build

The builder adds one dated line per call, when the call is made.

### Fog answers

Tested on the owner's developer test account on 2026-12-17 (hs-1), with made-up companies that were deleted afterwards. None of them breaks the design.

- 2026-12-17: Can a service key ask for the account type? Yes, with the four scopes it has. HubSpot answers `DEVELOPER_TEST`.
- 2026-12-17: Does an empty value clear a field through an upsert? Yes, for a text, a number, a dropdown and a long-text field. A cleared field reads back as empty text, and a field that was never set reads back as `null`.
- 2026-12-17: Does an upsert leave a field alone when it is left out? Yes. The name, the region and the last-scored time stayed as they were.
- 2026-12-17: Is a whole batch refused when one company is bad? Yes: HTTP 400, and the good company in the batch was not changed. If each company carries HubSpot's optional `objectWriteTraceId`, only the bad one is refused: HTTP 207, and the good one is saved.
- 2026-12-17: What comes back for a sample id HubSpot does not have? HTTP 207, with the companies it found and one `OBJECT_NOT_FOUND` error that lists the missing ids.
- 2026-12-17: Can a company be read back straight after it is written? Yes. The first read matched, 0.2 seconds later, after a create and after an update.
- 2026-12-17: Are two sample ids that differ only in capitals the same to HubSpot? No. `probe-one` and `probe-ONE` became two companies, so the refusal in `write_hubspot.py` is needed.
- 2026-12-17: Can a sample id be used again after its company is deleted? Yes. HubSpot makes a new company with a new record id.

### Interpretations

- 2026-12-17 (hs-1): "Every property exists with the right choices" means exactly the plan's choices. A choice HubSpot has and the engine doesn't know is a problem too, and the message does not repeat it, because someone else wrote it.
- 2026-12-17 (hs-1): "Tries again, at most 4 times" means 5 tries in all, after waits of 2, 4, 8 and 16 seconds. Together that is longer than the 10 seconds HubSpot counts its limit over.
- 2026-12-17 (hs-1): The waiting and trying again is built now, in the one client, because setup and the check use it too.
- 2026-12-17 (hs-2): The four date fields keep their old names in the rules file (`funded_recently`, `new_ops_leader`, `hiring_surge`, `days_since_engaged`), so the `unknown` column says the same as today, as check 1 asks. Only the column headers in the CSV changed.
- 2026-12-17 (hs-2): "Anything else is a named problem" for `why_now` also covers a rule that earns no points or takes points away, because the line may never name a trigger that earned none. The id, name and region fields can't be dates.
- 2026-12-17 (hs-2): If the rules spell one word two ways for the same field, such as "Logistics" and "logistics", the rules file is refused. A cell can be changed to only one of them, so the other rule would silently stop matching.
- 2026-12-17 (hs-2): A bad `--as-of` is a named problem and exits 1, like a bad cell.
- 2026-12-17 (hs-3): The 250 accounts are NW-1001 to NW-1250. The 20 hand-checked accounts are NW-001 to NW-020, so if both lists were ever written to one HubSpot account, no two companies would share a record.
- 2026-12-17 (hs-3): "No date within two days of an age limit" means at least 3 days away from it. The newest date is also 3 days old, so a computer in a time zone that is still on the day before doesn't see a date in the future.
- 2026-12-17 (hs-2, fix round 1): A `why_now` text that ends in a full stop is a named problem too. The line adds its own, so it would print two. Refused rather than quietly stripped, because the rules file is then always what gets printed.
- 2026-12-17 (fix round 1, for hs-5): The README needs three changes: `--as-of 2026-12-17` in the command, the reason for it, and `date` in the list of field types.
- 2026-12-17 (hs-4): "Text lengths" means 65,536 characters for every text field, HubSpot's documented limit. Its docs don't give a separate limit for the company name or for a unique property, so the same one is used.
- 2026-12-17 (hs-4): Only reading back decides the counts. A write that got no answer but was saved counts as written, and one that HubSpot accepted but changed counts as failed. Because Last Scored is different on every run, old values can't pass for new ones.
- 2026-12-17 (hs-4): "Wait and read it again, at most 3 times" uses waits of 1, 2 and 4 seconds, and asks again only for the companies that are missing or different.
- 2026-12-17 (hs-4): A lookup answer that neither returns a sample id nor lists it as missing stops the run before any write. Guessing "new" would send a name, which could overwrite one a person has changed.
- 2026-12-17 (hs-5): The credential test takes two more arguments, the steps that may have a key and the key they get, so the HubSpot workflow is held to the same test as the Salesforce one. No existing workflow test changed.
- 2026-12-17 (hs-5): The HubSpot section in SPEC.md is marked "added after v0.1" and has its own "Done when" list, because the rest of that file describes v0.1.

### Deviations

- 2026-12-17 (hs-1): When HubSpot says the key lacks a scope, the message also names the scope to add. The name comes from this project, not from HubSpot's reply.
- 2026-12-17 (hs-1): The throwaway script made four records, not three, all with ids that start with `probe-`. Testing whether an id can be used again meant making one of the three a second time. All four were deleted, and the account had no companies left.
- 2026-12-17 (hs-2): "Each with its first letter made small" skips a first word that is all capitals, so "CIO hired on" does not become "cIO hired on".
- 2026-12-17 (hs-2): The last line the command prints also says which day ages were counted from, because the scores now depend on it.
- 2026-12-17 (hs-2): Existing tests that changed, all in `tests/test_score_csv.py`. (1) The tests that score yes/no columns now use `tests/fixtures/yes-no-seller`, a frozen copy of Northwind's version 1 rules and accounts, because version 2 has no yes/no columns. Their expected scores and messages are the same, and the default results name follows the folder name. (2) Every call to `read_accounts` and `score_accounts` passes the as-of date, which is now required so that the two can't count from different days. (3) The demo command test passes `--as-of 2026-12-17`. (4) The message that lists the field types now ends with "date".
- 2026-12-17 (hs-5): Three small tests outside this slice's files tie the README to the code: the tier counts of the 250 accounts, the example why-now line, and the day the 20 sample accounts run out of Tier A (June 10, 2027). Without them, check 4 would hold only on the day it was read.

### Tradeoffs

- 2026-12-17 (hs-4): Each company is sent with HubSpot's `objectWriteTraceId`, so one bad company fails alone and the other 99 in its batch are saved. Without it HubSpot refuses all 100. The run still stops after that batch. The cost: a batch can be partly saved, which is why every company is read back.

### Open questions

- 2026-12-17 (hs-1): HubSpot's page on account types says a developer test account is renewed by hand, or by an API call that uses an OAuth token from an app in the same developer account. It does not mention service keys. So a run with this key may not keep the account open past 90 days, which the No schedule decision assumes. To be safe, renew it by hand: Development > Testing > Test Accounts > Actions.
- 2026-12-17 (hs-5): After the first real run on GitHub, the README's status line and the last box in the spec's HubSpot list need updating. Until then both say it has not happened. Settled the same day: the first run was green, and both are updated.

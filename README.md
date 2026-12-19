# Account Scoring Engine

**Scores every account on rules you can read, then writes the score, tier and every reason behind the score into Salesforce on a schedule, so each BDR knows where to look first.**

▶ Demo video: _comes with a later release that shows real companies_ · Latest release: [v0.1.0](https://github.com/AymAbdalla/account-scoring-engine/releases/tag/v0.1.0) · [Changelog](CHANGELOG.md) · [Spec](SPEC.md) · [All rights reserved](LICENSE)

**Built with:** Python, PyYAML and pytest; the Salesforce REST API with SOQL; the HubSpot CRM API; Salesforce metadata (fields, permission sets, reports, dashboards and an app) deployed from source with the Salesforce CLI; GitHub Actions for tests, on-demand runs and the weekday schedule.

**Status:** the scoring engine, the territory check and the Salesforce write-back are built and tested, and the write-back is proven in a Salesforce Developer org with 1,800 sample accounts, including a write that Salesforce refused halfway. The Run button on GitHub is proven with real runs at 300 and at 1,800 accounts, each including a forced failure. The weekday schedule has run by itself on GitHub, on November 16 and 17, each time writing all 1,800 accounts with none failed. GitHub started both runs hours after 7:00 AM. The two Salesforce dashboards are built and seen working in the Developer org, one of them as two real BDR users. Two newer changes are proven in the org by a real run on November 18: every account lists every reason behind its score, and an account that fits no segment is flagged for review instead of stopping the run. That run ended `Scored 1794, needs review 6, written 1800, failed 0.`, and its counts match direct queries in the org. The scheduled run for Tuesday, December 15, which GitHub started at 12:41 AM Eastern the next day, ended the same way. The engine also writes to a second CRM: 250 sample accounts for another made-up seller are proven in a HubSpot developer test account. Each scored account has a line that says why to reach out now, or that there is no trigger yet. The HubSpot Run button on GitHub is proven too: its first real run, on December 17, ended `Written 250, failed 0, not sent 0.` See [The same engine, writing to HubSpot](#the-same-engine-writing-to-hubspot). A benchmark compares the engine's order with two plain sorted lists: see [How it compares with a plain sorted list](#how-it-compares-with-a-plain-sorted-list).

![The team dashboard: 1,794 accounts scored, 90 outside their BDR's territory, accounts by tier as columns, and stacked bars by segment and by region, each split by tier.](docs/dashboard-team.png)

_The team dashboard, for a manager: every scored account by tier, segment and region. Pictures taken after the November 18 run. More under [Dashboards](#dashboards)._

## Architecture at a glance

![Architecture: GitHub Actions starts the Python scoring engine on a schedule or on demand. It reads sample accounts and signals plus weights.yaml, sorts each account into a segment, scores it, lists every reason and upserts the results to Salesforce. The sample has 60 BDRs; two are real Salesforce users who see their own ranked accounts. From a Run button only, the same engine writes 250 companies for a second made-up seller to a HubSpot test account.](docs/architecture.svg)

GitHub starts the engine, so nothing in a run needs a person, a laptop or a chat window. A Run button starts it on demand, and a schedule starts the Salesforce run on weekdays from 7:00 AM Eastern.

## How it works

- **Each territory has its own reps.** A territory is a company-size segment in a headquarters region, for example "Enterprise, EMEA". The engine works out both from the account: the segment from employee count and the region from headquarters country. A score ranks an account inside its own segment, so a small company isn't marked down for being small.
- **Accounts in the wrong book get flagged.** The engine compares each account's territory with the territory of the BDR who holds it. A mismatch is flagged with the evidence, such as "205 employees is Mid-Market; BDR covers SMB". It only flags. It never moves an account.
- **Rules live in one file.** `weights.yaml` holds the segment bands, the regions and their countries, five rules worth 100 points and the tier cutoffs. Changing a weight changes no code, and every score records which rules version made it.
- **Every score explains itself.** Each account gets a score, a tier (A to D) and every rule that earned it points, highest first, in plain English, so the reasons add up to the score. An account that matched no rule says "No rules matched".
- **A bad account is flagged, not fatal.** An account that fits no segment (fewer than 50 employees, or no employee count) isn't scored. The run carries on with every other account, and that account lands in Salesforce as "Needs review" with the reason, for a person to check. A broken file, such as a duplicate id, still stops the run before anything is written.
- **Built to run unattended.** One command scores all accounts and writes the results into Salesforce. It only updates the fields it owns, it's safe to run twice, and it fails loudly if anything goes wrong. A GitHub workflow runs that command on a schedule and on demand, and a failed run shows red.
- **Each BDR sees their own accounts first.** One shared dashboard, My Accounts, loads as whoever is looking and shows only the accounts that person owns. A second dashboard shows a manager the whole team.
- **Each BDR owns their accounts.** When the engine first creates an account, a Salesforce user with the same name as the account's BDR becomes its owner. After that the engine never touches the owner.

## Quickstart

1. Set up Python 3.13 (the version named in `.python-version`): `python3.13 -m venv .venv && source .venv/bin/activate && pip install --require-hashes -r requirements.lock`. The lock file lists every library with a checksum, and pip refuses any file that doesn't match.
2. Make the sample data: `python data/generate_sample.py`
3. Score it locally: `python run_local.py` (prints tier counts, the top 3 accounts for each segment, the accounts outside their BDR's territory and the accounts that need review, and saves `output/scores.json`)

To write the scores into a Salesforce Developer org as well:

4. Deploy the Salesforce setup: `sf project deploy start --source-dir force-app --target-org <your org>`. That is the ten fields, two permission sets, ten reports, the two dashboards, and the Account Scoring app with its Home page.
5. In Salesforce Setup, create a user for the engine on the Salesforce Integration licence, give it the Salesforce API Integration permission set licence, and assign it the `Scoring_Engine` permission set. The engine logs in as this user, which can read, create and edit accounts but not delete them.
6. In Setup, create an External Client App with the client credentials flow switched on, running as that user.
7. Copy `.env.example` to `.env` and fill in the org address and the app's key and secret. Git ignores `.env`.
8. Check the connection: `python check_salesforce.py` (reads only; it also confirms the engine can set an owner on a new account, and that the org holds every picklist value in `force-app/`, such as "Needs review")
9. Write and read back: `python write_back.py` (creates the 1,800 accounts the first time, then updates the same 1,800 on every later run)
10. Give each person who should see the dashboards the `Scoring_Viewer` permission set. It lets them read the ten scoring fields and open the Account Scoring app, and nothing else.
11. In Salesforce, open the App Launcher and pick **Account Scoring**. Home shows My Accounts; the team dashboard is under Dashboards. Press **Refresh** after a run: a dashboard shows the numbers from its last refresh.

## Score any CSV for any buyer

The sample demo above is one buyer's rules on one generated list. `score_csv.py` scores any list of accounts (a CRM export, a spreadsheet, a public list saved as CSV) against any buyer's rules, with no code change:

```
python score_csv.py --buyer buyers/northwind-demo --csv buyers/northwind-demo/accounts.csv --as-of 2026-12-17
```

It prints the tier counts, the top 10 accounts with every reason and why to reach out now, and the accounts that need review, then saves every result in ranking order to `output/northwind-demo-scores.csv`. Northwind Ops is a made-up buyer that sells workflow software to operations teams; its rules and 20 sample accounts are in `buyers/northwind-demo/`.

`--as-of` is the day ages are counted from. Leave it out and they are counted from today, which is right for a live list. The 20 sample accounts have fixed dates, so they need it: counted from June 10, 2027 or later, their news is too old and none of them reaches Tier A.

- **A new buyer is a new folder.** Copy `buyers/northwind-demo/`, change the rules in its `weights.yaml`, and list the type of every field the rules read under `fields` (`whole_number`, `yes_no`, `text` or `date`). If the CSV's headers differ from the field names, say which header holds which field under `columns`.
- **Why now, with the date.** A `date` column holds the most recent time something happened, written like 2026-12-05. A rule on it has an age limit in days, and a `why_now` text turns it into a trigger. The result is a line such as "Raised funding, reported 2026-11-20. Also: new operations leader, reported 2026-12-02; last engaged on 2026-12-05." It puts the trigger worth the most points first and says only what happened. An account with nothing recent says "No trigger yet." The triggers, limits and wording all live in the buyer's `weights.yaml`.
- **Same engine, same meaning.** Segments, every reason, tiers and Needs review work exactly as in the sample demo. There is no territory check here, because an exported list has no BDR roster.
- **Bad input stops it before anything is written.** A cell that isn't its type ("four" for a number, "maybe" for yes or no, "12/05/2026" for a date), a date after the as-of day, a number below zero, a missing or repeated id, or two columns for the same field ends the run with every problem listed by row, column and value. So does a mistake in the rules file, such as a rule with no points or a gap between two segments. Save the CSV as UTF-8.
- **Capitals don't matter in a list.** "LOGISTICS" in the CSV matches "logistics" in the rules. Names and ids are never changed.
- **Missing data is shown, not guessed.** An empty cell means unknown, never no. If a field has no column at all, for example because its header is misspelled, the run carries on and names the field and the headers it looked for.
- **Safe to open in a spreadsheet.** Text that starts with `=`, `+`, `-` or `@` is written with a leading apostrophe, so Excel or Google Sheets won't run it as a formula. Output only goes inside `output/`, and never over the CSV being scored or `output/scores.json`, the sample demo's results.

### A second market: contractors

A new market needs a new rules file, not new engine code. To show it, a second made-up seller has its own folder. Gablewright sells a CRM to roofing, window and siding contractors, and `buyers/contractor-demo/` holds its rules and 250 made-up contractors. No file of the engine changed to add it.

```
python score_csv.py --buyer buyers/contractor-demo --csv buyers/contractor-demo/accounts.csv --as-of 2026-12-19
```

The first line it prints is "Scored 250 accounts: A 23, B 60, C 113, D 49, needs review 5". The rules read the signals a seller in this market would watch:

| Signal | What earns the points | Points |
| --- | --- | --- |
| Trade | roofing, windows or siding | 25 |
| Review growth | the number of online reviews grew 25% or more in 12 months | 15 |
| Hiring | a job posting in the last 90 days | 15 |
| New location | opened in the last 12 months | 15 |
| Review volume | 150 or more online reviews | 10 |
| Franchise or location change | joined a franchise network, changed owner, or moved or merged a location, in the last 12 months | 10 |
| Competitor software | uses a contractor CRM or a field service app | 10 |

- **Fit alone is not enough.** Trade and review volume top out at 35, which is Tier C. A contractor needs growth or a dated trigger to reach Tier A.
- **Three signals are triggers.** A job posting, a new location and a franchise or location change each carry a date, so they appear in the why-now line. The top account reads "Job posting, reported 2026-12-09. Also: opened a new location, reported 2026-11-09; franchise or location change, reported 2026-09-10."
- **Segments and regions fit the market.** Segments are crew sizes (Small crew 10 to 24, Growing 25 to 74, Established 75 to 199, Large 200 or more) and regions are groups of US states. A contractor with fewer than 10 employees is flagged Needs review.
- **Every record is marked as made up.** Each id starts with `FAKE-CTR-`, each website ends in `.example` (a web ending the internet standard RFC 2606 keeps for examples, so it can never be a real site), and a Data column says "Made up". The names are invented words, such as "Fizzlepickle Window & Door". Each of the 250 words was looked up on the web, and the one found in real use was swapped. A web search is not proof, so any match with something real is a coincidence. No column holds a person, a phone number, an email or a street address, and competitor software is a category, never a product name.
- **Like the main sample, it is made by a script with a fixed seed, and the file is saved in git.** `python buyers/contractor-demo/make_accounts.py` writes the same file every time, and a test proves the saved file is exactly what the script makes. 23 accounts are placed by hand so every case can be checked: a pair on and just past each limit (150 reviews, then 149), one account that matches every rule, one that matches none, one with every signal unknown, five in a state outside the table and five that need review. Another test works out the score, tier and reasons of all 245 scored accounts again from the raw cells and compares them with the engine; the other 5 need review and have no score.
- **The dates are fixed.** Every date is counted back from December 19, 2026, so score the sample with `--as-of 2026-12-19`, as the command above does. Leave `--as-of` out and ages are counted from today: the triggers age and the scores fall (counted from June 10, 2027, 6 accounts reach Tier A, not 23). Give a day before December 18, 2026 and the run stops and lists every date that would be in the future.

## The same engine, writing to HubSpot

One command scores a list and writes the results to HubSpot companies. The sample is 250 made-up accounts for Northwind Ops, made by a script that counts every date back from today, so the demo never goes stale: the companies, scores and tiers are the same on any day (A 31, B 83, C 76, D 55, needs review 5).

![The HubSpot companies list sorted by score: 21 Tier A companies, from Wilson-Jones at 100 down to 75, each with its segment and a why-now line such as "Raised funding, reported 2026-08-30. Also: hiring surge, reported 2026-11-23; new operations leader, reported 2026-05-01; last engaged on 2026-11-20."](docs/hubspot-companies.png)

_The 250 sample companies in a HubSpot developer test account, highest score first. Picture taken on December 17, 2026._

1. In HubSpot, make a free developer test account and open it. The program refuses any other kind of account.
2. There, make a service key (Development > Keys > Service keys) with four scopes: `crm.objects.companies.read`, `crm.objects.companies.write`, `crm.schemas.companies.read` and `crm.schemas.companies.write`.
3. Put the key in `.env` as `HUBSPOT_SERVICE_KEY` (see `.env.example`).
4. Create the property group and nine properties: `python setup_hubspot.py`. It creates only what is missing and never changes or deletes one that exists. After this, take `crm.schemas.companies.write` off the key; nothing else uses it.
5. Check the connection, reading only: `python check_hubspot.py`
6. Make the accounts: `python buyers/northwind-demo/make_accounts.py`
7. Write them and read them back: `python write_hubspot.py --buyer buyers/northwind-demo --csv output/northwind-demo-accounts.csv`

| Property | Written |
|---|---|
| Company name, Sample ID | once, when the company is first created |
| Score, Tier, Segment, Top Reasons, Why Now | on every run; emptied when the account needs review, so an old score can't stay behind |
| Region | on every run; left as it is when the country is unknown |
| Review Note | on every run; empty unless the account needs review |
| Last Scored | on every run |

Things worth knowing:

- **Nothing is sent until every record passes.** Text that is too long, a choice HubSpot doesn't have, or two ids that differ only in capitals stops the run first.
- **"Written" means proven.** Companies go 100 at a time. After each 100 the engine reads them back and compares every field with what it sent. It stops at the first 100 with a failure and prints the counts, for example `Written 160, failed 40, not sent 50.` Running it again is safe, because a company is found by its Sample ID.
- **One bad company fails alone.** If HubSpot refuses one, the rest of its 100 are still saved. This differs from the Salesforce run, where a request is saved whole or not at all.
- **A name changed by hand stays.** The engine never renames a company that exists, never deletes one and sets no owner.
- **Messages repeat nothing HubSpot wrote.** They show the status code, HubSpot's error category, the sample id and the property's name, never the key or the account number.
- **The test account expires.** HubSpot closes a developer test account after 90 days without API calls, and its docs don't say that a service key's calls count. Renew it by hand under Development > Testing > Test Accounts.

## Running it on GitHub

Three workflow files in `.github/workflows/` tell GitHub what to run:

| Workflow | Starts | What it does |
|---|---|---|
| `tests` | on every pull request and every push to `main` | installs the libraries from the lock file and runs the tests. It is given no credentials |
| `score-accounts` | on weekdays from 7:00 AM Eastern, and from the Run button | checks the connection to Salesforce (reads only), then runs `python write_back.py` |
| `score-hubspot` | from the Run button only | makes the 250 accounts, checks the connection to HubSpot (reads only), then runs `python write_hubspot.py`. The accounts are made up, so a daily run would change nothing but the dates |

To set it up in your own copy:

1. Store the three settings as GitHub Actions secrets. Run each command and paste the value when asked, so the value never appears in the command itself:
   `gh secret set SF_INSTANCE_URL`, `gh secret set SF_CLIENT_ID`, `gh secret set SF_CLIENT_SECRET`
2. Start a run: on GitHub, open **Actions**, choose **score-accounts** and press **Run workflow**. Or from a terminal: `gh workflow run score-accounts.yml`
3. To see a failure on purpose, tick **Force a failure** on `score-accounts`. The run feeds the engine a file with a duplicate id. The engine's own check refuses it, nothing is sent to Salesforce, and the run ends red.
4. For HubSpot, store its key the same way, `gh secret set HUBSPOT_SERVICE_KEY`, then run **score-hubspot**. Run `python setup_hubspot.py` once from your own computer first.

Things worth knowing:

- **A red run means look.** Nothing retries by itself. A failure before the write changes nothing. The 1,800 accounts go as two requests, and each one is saved whole or not at all: if Salesforce refuses the first, nothing changes; if it refuses the second, the first 1,000 stay saved and the engine says how many accounts were written and how many were not. If a write is sent and Salesforce never answers, the engine says so. In every case running it again is safe.
- **The schedule can start late**, because GitHub queues scheduled runs. The first two scheduled runs started about eight and nine hours after 7:00 AM. The Run button is the way to catch up.
- **Only two steps in each workflow get its credentials**: the connection check and the write. The step that installs libraries does not, and neither workflow is given the other's.
- **Run logs are written to be safe to read in public.** The engine never prints the Salesforce org's address, and a message built from a Salesforce reply shows only Salesforce's error code, the account's Sample Id and the field. Salesforce's own wording is never repeated, because it can hold a person's name.
- **To switch the schedule off:** `gh workflow disable score-accounts.yml`. To switch it back on: `gh workflow enable score-accounts.yml`.

All data in this repo is generated sample data. Names come from a fake-data library, or for the contractor demo from a list of invented words, so any match with a real company or person is a coincidence.

## Why 1,800 accounts, and how it scales

The sample is 60 BDRs with 30 accounts each. Two limits belong to the free demo org, not to the design:

- **Storage.** A Developer org stores about 2,500 account records, so 1,800 is close to what fits.
- **Logins.** The org has a handful of spare user licences, so two of the 60 BDRs are real Salesforce users who own their accounts and can open their own dashboard. The other 58 are names on accounts. In a real org every BDR would be a user and nothing else would change.

One limit belongs to the way the engine writes. Salesforce saves a request whole or not at all for up to 1,000 records, so the engine sends 1,800 accounts as two requests, in ranking order, and counts what was saved after each one. A run stops at the first request that fails and reports how many accounts were written.

Above about 2,000 records Salesforce recommends its Bulk API 2.0, which saves each record by itself and reports the ones that failed. That is on the roadmap.

## Dashboards

Both dashboards, their reports, the Home page and the app are files in `force-app/`, deployed with the same command as the fields. Both count every account that has a tier, whoever created it.

**My Accounts, for a BDR.** One dashboard shared by every BDR. Salesforce loads it as whoever is looking, and its reports are limited to accounts that person owns. So adding a BDR means adding a user; the dashboard doesn't change. It has three tiles: my accounts by tier, my Tier A and B accounts (highest score first, with when each was last scored), and my accounts outside my territory with the engine's note. It is the Home page of the Account Scoring app.

![My Accounts as one BDR: a ring of 30 accounts by tier, a table of eight Tier B accounts sorted by score with the time each was last scored, and one account outside the BDR's territory with the engine's note.](docs/dashboard-my-accounts.png)

**Team Account Scoring, for a manager.** Eight tiles: accounts scored, accounts outside their BDR's territory, accounts by tier, by segment and by region (each split by tier), Tier A and B accounts for each BDR, every Tier A account with its BDR, segment, region, score and the time it was last scored, and, along the bottom, every account that needs review with its BDR, region and the reason.

![The third row of the team dashboard: one bar for each BDR showing their Tier A and Tier B accounts, most first, beside a table of Tier A accounts with BDR, segment, region, score and last scored time.](docs/dashboard-team-bdr.png)

![The Needs review table along the bottom of the team dashboard: the six accounts with fewer than 50 employees, each with its BDR, region, the reason and when it was last scored.](docs/dashboard-needs-review.png)

Every BDR in the sample holds exactly 30 accounts, so a count of accounts per BDR would be 60 equal bars. The "by BDR" tile counts Tier A and B accounts instead: whose book is richest right now.

What was proven in the Developer org:

- Logged in as each of the two real BDR users, My Accounts showed that user's own 30 accounts and none of the other's. Every name, tier, score and note on screen matched a direct query of the accounts.
- Both of those users are on the cheaper Salesforce Platform licence. It can open the dashboard and the app.
- Every number on the team dashboard equals a direct count of the accounts.

Things worth knowing:

- **"Only their accounts" is about the dashboard.** It doesn't stop a BDR from opening another BDR's account elsewhere in Salesforce. Account sharing in the org is left as it is, and everyone inside the org can open both dashboards.
- **Landing on it.** Salesforce has no setting that forces a page at every login. It returns each user to the app they used last, so a BDR picks Account Scoring from the App Launcher once and lands on My Accounts from then on.
- **Someone who owns no accounts sees empty tiles** on My Accounts. That is correct: a manager's numbers are on the team dashboard.
- **Neither demo BDR holds a Tier A account,** so their "Tier A and B" table shows Tier B only. About 5 in 100 sample accounts are Tier A.
- **Times are shown in the viewer's own time zone.** The engine writes them in UTC.
- **Two things only a person's eyes caught.** Salesforce accepted a number tile that pointed at a plain list report, then showed an error in its place on screen. And a chart's limit on "groups" counts every coloured part of a bar, not every bar, so the first version of the BDR tile quietly showed 32 of 60 BDRs. Tests now guard both, and a check reads what each tile holds after a refresh.
- **Not tested:** deploying `force-app/` to a brand-new org. A check-only deploy of the whole folder passes against the Developer org, which already holds the fields.

## What the score means

The score tells a BDR **where to look first**. It is not a win probability, and it doesn't clear an account for outreach. Ownership, customer status and opt-outs belong to a separate eligibility check (see the roadmap).

Company size decides **who works the account**, not how good it is. The engine puts each account in a segment, and the score ranks it inside that segment:

| Segment | Employees |
|---|---|
| SMB | 50 to 199 |
| Mid-Market | 200 to 699 |
| Sub-Enterprise | 700 to 999 |
| Enterprise | 1,000 to 5,000 |
| Large Enterprise | 5,001 and up |

An account with fewer than 50 employees, or no employee count, fits no segment. It isn't scored; it is flagged "Needs review" so a person can check it.

Fit rules (countries and industry) add up to 50 points at most, so **an account can't reach Tier A on fit alone**. It needs at least two of the three timing signals: a hiring surge, a new HR leader or recent engagement. Full fit plus one timing signal tops out at 70, which is Tier B.

Missing data scores zero but is reported as unknown, never as a negative signal.

## How it compares with a plain sorted list

Without the engine, a BDR works their book in some plain order. `python benchmark.py` takes each of the 60 sample books of 30 accounts, orders it three ways and counts what lands in the first 10, the accounts a BDR works first (600 places in all). A timing signal is a hiring surge, a new HR leader or engagement in the last 14 days.

| Order | Tier A or B in the first 10 (of 387) | Tier A in the first 10 (of 87) | First 10 with no timing signal |
|---|---|---|---|
| Engine score | 386 | 87 | 142 |
| Biggest first | 128 | 29 | 254 |
| Most recently engaged first | 226 | 65 | 90 |

- **Sorting by size buries most of the best accounts.** Size decides who works an account, not how good it is, so biggest first puts only 128 of the 387 Tier A and B accounts in front of a BDR.
- **Most recently engaged first is the fair comparison, and it wins one column.** It puts more "now" accounts first (90 with no timing signal, against the engine's 142) because it ignores fit. The engine ranks a good fit with no timing signal (50 points) above an account whose only reason is a timing signal (15 or 20 points). That is a choice in `weights.yaml`, and this column shows what it costs.
- **What this does not prove.** The sample has no wins, losses or meetings, so the table shows how differently the lists order a BDR's work under these rules, not that the engine books more meetings. The engine is also counted with its own tiers and signals, which is why its first two columns are close to perfect: part of the gap is built in.

The script also prints how many accounts outside their BDR's territory land in the first 10. That is a fact, not a win: the engine flags those accounts but doesn't move them down.

## What the territory check means

Every account gets one of four statuses:

| Status | Meaning |
|---|---|
| In territory | The account's segment and region match its BDR's territory |
| Outside territory | The size, the region or both don't match; the note says which and shows the number or country |
| Not checked | The engine couldn't tell, for example the headquarters country isn't in its country table. It says so and doesn't guess |
| Needs review | The account fits no segment (fewer than 50 employees, or no employee count), so it isn't scored. It keeps its region, BDR and Last Scored time; its score, tier, segment and reasons are empty, and the note says why, for example "Needs review: 30 employees is below the smallest segment, SMB (50 to 199)." |

The check doesn't change the score. An account that has outgrown its BDR's size band keeps its score and is ranked in the segment it now belongs to.

Three limits worth knowing. The check compares against the BDR in the sample data, so it doesn't see a BDR changed by hand in Salesforce. An account one employee over a band edge is flagged the same as one far over, which is why the note shows the number. And real territories can also use named accounts and state or postcode carve-outs; this project uses size plus headquarters region to keep the rule readable.

## Who owns which field

| Field | Owner | The engine… |
|---|---|---|
| Score, Tier, Top Reasons, Last Scored | Engine | writes on every run |
| Segment, Region, Territory Status, Territory Note | Engine | works out and writes on every run, so a change made by hand is overwritten |
| Name, BDR | Salesforce (in this demo, loaded once from sample data) | never overwrites |
| Account Owner | Salesforce | sets once, when it first creates an account and a Salesforce user has the BDR's name; never changes it afterwards |

## Roadmap

Each step ships as its own release with a changelog entry, and gets a new demo video when there's something worth showing. All of it runs on sample data.

**v0.2: Signal buckets, closed-lost re-engage and work queues**

- **Buckets:** each account gets one dated signal type (M&A, new leadership hire, hiring surge, funding, expansion). Rules score timing from it.
- **Closed-lost re-engage:** a lost account keeps its loss reason and gets a re-engage date set by that reason. Budget waits for the next fiscal year, bad timing waits about 6 months, losing to a competitor waits until before their renewal, and no decision maker waits for a new-leader signal.
- **Back with history:** until that date the account stays out of the queue, then it comes back with its history attached.
- **Eligibility and work queues:** customers, opt-outs and disqualified accounts leave the queue with a recorded reason. Accounts sort into Act now, Develop (good fit, no timing yet) and Monitor.

**v0.3: Learn from wins and losses**

- **Closed-won lookalikes:** save what each won account looked like when it was evaluated (size, segment, bucket, signals), then score open accounts on how closely they match that snapshot today.
- **Closed-lost patterns:** count loss reasons by segment and bucket, and lower the weight of patterns that keep losing.
- **A person decides:** weight changes are proposed for a person to approve, saved with a new rules version, and never applied automatically.

**v0.4: AI research, outreach and call prep for Tier A only**

- **Tier A only, to control token spend:** a scheduled job drafts a research brief, a short account plan, a personalized email, a call script, and a call book entry with an outreach task.
- **Built on what the engine knows:** each draft uses the account's bucket, its closest won lookalike and any loss history.
- **Call prep cards:** a daily brief for each contact on today's call list, with the verified signal, an opening question and gaps marked as gaps.
- **A person approves every draft:** nothing is saved until then, every claim keeps its source and date, and thin research becomes a review card instead of a made-up script.

**Later, in no fixed order**

- **Territory reassignment:** when an account sits outside its rep's territory, propose a rep who covers it and let a person approve the move. The engine never moves an account that already has a rep by itself.
- **Score what is already in Salesforce, in three steps:**
  1. Read the accounts BDRs own from Salesforce and score them, including ones a BDR or RevOps adds. Today the engine scores sample accounts from its own file.
  2. Score unassigned accounts (UAR) and every other account too, to watch which ones reach Tier A or B.
  3. Assign those to a BDR automatically. The tier that triggers assignment is a setting: it starts at A and B, and tightens to A only if too many accounts qualify.
- **Real signals:** a signal listener watches public sources for hiring and leadership changes and feeds the engine, replacing the sample flags.
- **Overrides and history:** a person can change a tier with a reason and an end date, with the original score kept, and tier changes are tracked over time.
- **Measurement:** first a shadow run next to the current process, then meetings held and accepted pipeline per account worked, with coverage shown beside results.
- **Rules per segment:** each segment gets its own weights in `weights.yaml`, for example more points for multi-country operations in Enterprise than in SMB.
- **Scale:** write with Salesforce's Bulk API 2.0, which Salesforce recommends above 2,000 records and which saves each account by itself and reports the ones that failed. Rescore only the accounts that changed, plus a 50,000-account test.

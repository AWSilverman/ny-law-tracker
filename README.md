# Hear Ye! The Weekly New York Appellate Digest

**Hear Ye! The Weekly New York Appellate Digest**: a personal weekly digest of:

- **Appellate decisions.** Every new decision from the Court of Appeals and all four Appellate Division departments: civil, criminal, Family Court, Court of Claims, attorney discipline and agency appeals. Pages are organized by court, then by case type. Decisions that announce or change a legal standard, Court of Appeals rulings, full opinions, reversals, modifications, dissents and Election Law cases get a full write-up: the takeaway, the standard, background, holding, any dissent, and a sentence quoted from the decision. The rest get one line each.
- **Legislation.** Every bill the Governor signs, plus every newly introduced bill that would affect the court system, sorted by topic.

Every entry links to the official text: the Law Reporting Bureau's slip opinion, or the bill on nysenate.gov.

## How it works

GitHub runs the program on its own servers. Nothing runs on your computer.

| When | What happens |
|---|---|
| Every day, about 5:15 a.m. | Checks the Law Reporting Bureau's RSS feeds and decision lists and saves anything new. No AI is used and nothing is charged. |
| Saturday, about 6:40 a.m. | Reads each saved decision, sorts it, and writes the summaries with Claude. Checks the State Senate's Open Legislation service for the week's bills. Rebuilds the two pages. |

Your pages: `https://YOUR-GITHUB-NAME.github.io/ny-law-tracker/` (Decisions), plus `legislation.html` and `archive.html`. Earlier weeks stay in the Archive.

**Accuracy safeguards.** The quoted sentence on each case is checked word for word against the decision text, and dropped if it doesn't match. Effective-date clauses on signed bills are checked the same way. The summaries are still AI-written, so read the decision before relying on one.

## Setup (about 20 minutes, easier on a computer)

### 1. Get two keys

1. **Anthropic API key** (pays for the summaries). Sign in at **platform.claude.com**, add a payment method or credits, and create a key under **API keys**. This is separate from a Claude.ai subscription. In the Console's limits settings, set a monthly spend limit (for example $25).
2. **Open Legislation API key** (free). Sign up at **legislation.nysenate.gov**. The key arrives by email.

### 2. Make the repository

1. Sign in at **github.com** (a free account is fine) and tap **+ → New repository**.
2. Name it `ny-law-tracker` and choose **Public**. Free GitHub Pages sites need a public repository. See "Privacy" below.
3. Upload every file and folder from this package, keeping the folders as they are. On a Mac, press **Cmd + Shift + .** in Finder to show the hidden `.github` folder before dragging. Without it, nothing runs on a schedule.
   - If the `.github` folder won't upload: tap **Add file → Create new file**, type `.github/workflows/tracker.yml` as the name, and paste in that file's contents.

### 3. Add the keys as secrets

**Settings → Secrets and variables → Actions → New repository secret**, twice:

- Name `ANTHROPIC_API_KEY`, with your Anthropic key as the value
- Name `OPENLEG_API_KEY`, with your Senate key as the value

Secrets can't be read by anyone, including you, once they're saved.

### 4. Turn on the website

**Settings → Pages → Build and deployment → Source: Deploy from a branch → Branch: `main`, folder: `/docs` → Save.** The address appears at the top of that page within a minute or two.

### 5. Test it

1. Open the **Actions** tab. If GitHub asks, tap **I understand my workflows, go ahead and enable them**.
2. Choose **NY Law Tracker → Run workflow**, leave the task on **check**, and run it.
3. Open the run and read the **Run** step. Each court should show a feed address and a count of items. Open Legislation should say **OK**.
4. Run the workflow again with the task set to **digest** to build your first pages now instead of waiting for Saturday.

On a phone, open the site and choose **Share → Add to Home Screen**. It then opens like an app.

## Changing what it tracks

Open `config.toml` on GitHub, tap the pencil, edit, and commit. Everything is in plain English:

- `exclude`: categories left off the decisions page. Remove `"family_court"` to bring Family Court back, for example.
- `case_types`: the headings on the decisions page, in display order.
- `always_full_case_types`: case types that always get a full write-up.
- `[legislation.areas]`: the definitions the AI uses to decide whether a bill is relevant. Rewrite them to widen or narrow the scope.
- `events`: add `"vetoed"` or `"delivered_to_governor"` to the legislation page.
- `[models]`: which Claude models do the work, and caps on how much is processed each week.

## Cost and the weekly cap

The tracker will not spend more than **$2.00 a week**, which you set as `weekly_usd` in `config.toml`. Before each AI call it prices the worst case, and it skips the call if that worst case would pass the cap. Weeks run Monday to Sunday, Eastern time, and every run in the same week shares the same $2 (spending is kept in `data/spend.json`).

When money is tight, it spends in this order:

1. It sorts every decision, which is cheap.
2. It writes full write-ups, Court of Appeals first, then Election Law, opinions, dissents, reversals and modifications.
3. It handles legislation, with signed laws first. $0.40 is held back for legislation.

Write-ups switch to the lower-cost model before they stop. Anything not yet sorted carries over to next week, and each page shows that week's cost.

A typical week is an estimate: about **$1.50** while the Legislature is in session, or about **$1.15** out of session. To cut cost roughly sixfold, set `summary = "claude-haiku-5-5"`, at the price of plainer write-ups.

The court site, the Senate service, GitHub and GitHub Pages are free.

## Privacy

The repository and the pages are public but unlisted. Anyone with the address can read the summaries and the code. The pages tell search engines not to index them. Your API keys are stored as secrets and are never visible. If you upgrade to GitHub Pro, you can make the repository private, but the published site itself stays public.

## If something breaks

- **A court shows "NOT FOUND" in the check run.** The court changed its RSS page. Open nycourts.gov/reporter/RSS.shtml, copy that feed's address, and add it to `feed_overrides` in `config.toml`.
- **The digest run fails.** Open the run, copy the red error text, and paste it to Claude.
- **No run happened on Saturday.** GitHub sometimes delays scheduled runs by up to an hour. You can always start one from **Actions → Run workflow**.

## Files

- `run.py`: the entry point (`collect`, `digest`, `render`, `check`)
- `tracker/`: the code for courts, legislation, AI prompts, and page building. Standard-library Python only.
- `config.toml`: your settings
- `data/`: what the tracker remembers between runs, plus every weekly digest
- `docs/`: the published website
- `tests/`: offline tests (`python -m unittest discover -s tests`)

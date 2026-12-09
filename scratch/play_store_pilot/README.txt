PLAY STORE PILOT — run commands from the project root

Scope
  10 free apps per category: PRODUCTIVITY, HEALTH_AND_FITNESS, EDUCATION.
  Country us, language en. These settings do not identify a review author's country.
  Up to 2 pages of 200 newest reviews per app per run: at most 12,000 returned
  review rows before deduplication in the initial 30-app pilot. This pilot does
  NOT collect all reviews. Re-running resumes for another two pages per app.

Current access result
  Network access was enabled on 2026-10-21 and the two-app live test succeeded.
  output_two_apps contains Google Tasks and Tasks: To Do List & Reminders,
  45 metadata fields per app plus permissions, and 800 unique reviews per app.
  The first run collected 400 reviews per app; a resumed run added 400 per app.
  The U.S. Top Free Productivity chart returned 200 distinct apps. Google Tasks
  appeared at rank 39; Tasks was outside that observed chart.
  A Node ES-module loading error was found and fixed during the live test.
  Tested dependencies: Python google-play-scraper 1.2.7 and Node package 10.1.4.
  Versions are pinned; npm dependencies are recorded in package-lock.json.
  This validates a small collection, not completeness or 64,000-app scalability.
  The original output/ folder documents the earlier blocked attempt.
  browser_preview.csv contains only three manually transcribed public listing
  previews retrieved through the web lookup tool. It is separate from collection.sqlite.
  The preview has neither a controlled locale nor verified chart membership.

Install in a network-enabled terminal
  python -m venv .venv-playstore
  .venv-playstore\Scripts\python.exe -m pip install -r collection/play_store/requirements.txt
  npm ci --prefix collection/play_store/chart --ignore-scripts
  .venv-playstore\Scripts\python.exe scratch/play_store_pilot/collect.py

Two-app test (re-running downloads another two review pages per app)
  .venv-playstore\Scripts\python.exe scratch/play_store_pilot/collect.py --config scratch/play_store_pilot/two_apps.json --output scratch/play_store_pilot/output_two_apps
  .venv-playstore\Scripts\python.exe scratch/play_store_pilot/report.py

The small Node adapter is needed because the Python package exposes app search
and reviews but does not expose category chart pagination. Python drives the
collection, storage, and export. The existing .venv-playstore environment is ready
for local runs. Additional categories and broad sampling still need validation.

Outputs (scratch/play_store_pilot/output)
  index.html / status.json: actual collection counts, errors, chart depths.
  config.json: immutable run settings; a new config needs a new output directory.
  chart_CATEGORY.json: original ranked chart adapter output and timestamp.
  search/: candidate lists and search queries; preserve discovery provenance.
  http/: original Python HTTP response bodies and retrieval receipts.
  collection.sqlite: every metadata field returned by the scraper; permissions;
                     all review fields returned; deduplicated IDs and page cursors.
  apps.csv: all returned app fields, nested values encoded as JSON.
  reviews.jsonl: deduplicated review records and collection timestamps.

Limits that remain to be tested
  Chart scraping was live-tested for Productivity only. An unavailable or partial chart is
  not treated as evidence that an app is non-charted. Category landing-page
  recommendation order is never treated as chart rank.
  The pilot tries one chart app plus search-discovered apps outside that chart.
  This is a convenience sample for testing access, not the final sampling design.
  Search may not yield ten eligible apps: inspect actual category counts.
  A review cursor ending is labelled end_reported_unverified, because the upstream
  parser may swallow errors. No status means "all reviews worldwide collected."
  Permissions are a separate best-effort request; errors are retained.
  Images/videos remain URLs; the pilot does not download their binary media.
  Requests are paced, original bodies retained, and TLS certificates verified.
  SQLite commits each review page and its cursor together. Restarting deduplicates
  reviews. A page or parsing failure cannot be treated as zero reviews.

Before the eventual 32 x 2000 study
  Validate current chart extraction against the visible store, audit a few app
  records, and test review pagination/volume. Design a defensible non-charted
  sampling frame; merely increasing search queries does not produce a random
  sample. Freeze chart date/country/type, dependency versions, category definitions,
  and sampling rules. Then extend the pilot into a separate production collector.
  A 64,000-app metadata target does not imply all their reviews are feasible to
  collect; measure request volume and storage in a live pilot first.

Sources inspected
  https://github.com/JoMingyu/google-play-scraper
  https://github.com/facundoolano/google-play-scraper
  https://play.google.com/store/apps/category/PRODUCTIVITY
  https://play.google.com/store/apps/category/HEALTH_AND_FITNESS
  https://play.google.com/store/apps/category/EDUCATION

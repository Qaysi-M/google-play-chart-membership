GOOGLE PLAY CATEGORY COLLECTION

From the project root, install the Python dependencies with
  .venv-playstore\Scripts\python.exe -m pip install -r collection/play_store/requirements.txt
and the chart adapter with
  npm ci --prefix collection/play_store/chart --ignore-scripts

SCRAPING RECOVERY (October 23, 2026)
  Source-provided missing values, zero-star review scores, and short chart
  responses are preserved. Validation now records collection_passed and
  collection_checks separately from source_and_coverage_notes. The original
  checks and passed fields remain for comparison with earlier validations.
  Failed identity, export, database, or unfinished-review checks still fail.

  Incomplete listing responses now trigger retries instead of an ineligible
  category/price decision. --recover-app APP_ID retries a specific existing
  candidate even when the original app target is reached; no existing app
  is removed to make room. --reviews-only finishes saved apps' reviews
  without conducting further discovery. New responses and policy events
  are appended; original responses and frozen chart snapshots are retained.

  Recovery records: scratch/outputs/scraping_recovery/.
  source_score_trace.json links example zero-star records in each previously
  flagged category to the exact original HTTP body and its verified hash.

POLICY UPDATE (October 22, 2026)
  New/restarted queue collectors use up to 5,000 newest accessible reviews
  per app. Existing surplus and all original responses remain untouched.
  Each run's raw/app_review_policy_history.jsonl is append-only: it records
  the app ID, timestamp, policy, saved review counts, and completion status
  when resuming and when saving each new review page. Already-ended apps are
  explicitly identified on resume; a new category setting does not mean
  their existing reviews were fetched under that setting. New raw review
  pages also embed the policy. Earlier pages remain unchanged; their policy
  context is available in the timestamped category policy_history.jsonl.
  cap_reached means the configured stopping rule was reached; end_reported
  still means the endpoint returned no continuation cursor. At a new cap,
  the input cursor is retained so increasing the cap can replay/deduplicate
  the last page without skipping unretained rows.

  Discovery stops after a 15-minute active window yielding fewer than 50 new
  verified apps (with searches attempted), or 60 active minutes overall.
  Already discovered candidates are processed before evaluating the search
  cutoff. Checks occur at batch boundaries, so active work may run past a
  threshold. Time includes discovery-phase network waits and interleaved
  reviews, excludes pauses and the final review-only phase, and persists on
  resume. Budgets begin when this policy is first installed for a run; older
  discovery time was not tracked. Review collection still finishes under the
  cap for all accepted apps. A shortfall is shown as discovery_exhausted, and
  the queue moves to the next category without extending that search budget.

  Every 30 successful responses after at least two quiet minutes reduces the
  shared request interval by 25%, down to 0.5 seconds. Searches remain at least
  1.5 seconds apart. Retry-After is honored; another 429/503 resets recovery and
  increases the delay. pacing_events in the shared SQLite schedule records
  recoveries/backoffs. Standalone collectors use the same recovery algorithm.

  Frozen raw/config.json files retain their original values. Effective settings
  are in data/interim/.../collection_policy.json and recorded append-only in
  data/raw/.../policy_history.jsonl. Queue settings are stored in
  scratch/outputs/play_store/remaining_2026-10-21/collection_policy.json.
  The exploratory R report is scratch/outputs/review_coverage/index.html.

REMAINING CATEGORY QUEUE (authorized October 21, 2026)
  Updated October 22: after Books & Reference finishes, run up to THREE
  categories concurrently, as requested. The current Books collector is
  adopted without restarting it. All later collectors share a SQLite request
  schedule: at least 0.5 seconds between request starts overall, 1.5 seconds
  between searches. HTTP 429/503 cooldowns and slowdowns apply across workers.
  The three slots refill automatically as categories finish. Progress checks
  still run every minute for each active category; queue STOP stops all slots.

  Resume after ALL collectors have stopped and STOP files have been removed:
  .venv-playstore\Scripts\python.exe collection/play_store/parallel_batch.py --queue-name remaining_2026-10-21 --concurrency 3
  Do not launch the original sequential batch.py while this supervisor runs.
  The live handoff configuration is recorded in parallel_configuration.json.

  Attempts all 29 categories from Books & Reference through Weather, at
  1,000 apps each and uncapped accessible review pages. Existing
  Art & Design, Auto & Vehicles, Beauty, and the Productivity pilot are retained.
  New category folders use CATEGORY_us_remaining_2026-10-21 (lowercase IDs).
  That suffix identifies this batch; each chart records its actual capture time.

  Progress dashboard: scratch/outputs/play_store/remaining_2026-10-21/index.html
  status.json records all categories. checks.jsonl records one progress check
  each minute, starts, finishes, extensions, retries, and stops. The supervisor
  runs in the background while this computer remains awake and connected.
  It attempts one title/developer search extension when initial queries run out,
  and one additional recovery attempt for unfinished reviews or a failed run.
  Exhausted categories remain visibly incomplete; later categories still run.
  Short chart snapshots and returned score anomalies are flagged. Integrity
  failures stop the queue. No chart negatives are inferred from short charts.

  STOP THE ENTIRE QUEUE: create scratch/outputs/play_store/remaining_2026-10-21/STOP.
  The supervisor forwards a checkpointed stop to all active collectors. It also
  stops on 30 minutes without measurable progress or less than 20 GB free space.
  Raw data and checkpoints remain intact. Wait for processes to exit before
  restarting. To resume intentionally, remove both the queue STOP and the
  active categories' data/raw/.../STOP files, then repeat the queue command.
  The supervisor lock prevents duplicate supervisors for the same queue.
  Never run a standalone collector while this queue is running.

  Checks: .venv-playstore\Scripts\python.exe -m unittest discover -s collection/play_store -p "test_*.py"

Beauty (1,000 apps; all accessible review pages):
  .venv-playstore\Scripts\python.exe collection/play_store/run.py --category BEAUTY --target-apps 1000 --run-name beauty_us_2026-10-21 --allow-partial-chart
  Data and progress are saved separately under beauty_us_2026-10-21.
  Use the same arguments to resume. Google returned 121 chart entries on
  the initial request and repeat requests for 200 and 500 entries. All three
  responses are saved. Apps outside this snapshot retain UNKNOWN top-200
  membership; they must not be treated as non-charted until completeness is
  resolved. Final validation deliberately flags the short chart for review.

Auto & Vehicles (1,000 apps, including 200 charted; all accessible review pages):
  .venv-playstore\Scripts\python.exe collection/play_store/run.py --category AUTO_AND_VEHICLES --target-apps 1000 --run-name auto_vehicles_us_2026-10-21
  Data and progress use auto_vehicles_us_2026-10-21 in the same directory layout
  described below. The charted share is 20% for this run, not 10%.
  Use the same arguments to resume. Category-specific query plans are frozen
  when the run starts. The final validator reads the run's saved configuration.

Original Art & Design run (stopped with data preserved):

Run from the project root:
  .venv-playstore\Scripts\python.exe collection/play_store/run.py

Scope
  2,000 distinct free apps in ART_AND_DESIGN.
  U.S. storefront, English requests. Reviewer residence is not known.
  Frozen Top Free chart: 200 entries retrieved on October 21, 2026 (U.S. date).
  All eligible chart apps are processed first. Remaining apps are discovered
  with recorded art/design search queries; this is not a random sample.
  Search results are screened by category and price, then the full listing
  is checked again before acceptance. Collection stops at 2,000 eligible apps.

Reviews
  There is no per-app review cap. The collector requests pages of up to 4,500
  reviews, newest first, continuing while Google returns a continuation token.
  Pages are processed across apps so one large app does not monopolize the run.
  end_reported means the endpoint returned no next cursor. It is NOT a claim
  that every review worldwide was accessible or downloaded. English requests
  are not a guarantee of review language or reviewer location.
  Request/parser errors are recorded separately and preserve the prior cursor.
  Each page and its cursor commit in a single transaction. Duplicate review IDs
  within an app are removed. Raw review pages are retained before normalization.

Locations
  data/raw/play_store/art_design_us_2026-10-21/
    config.json, versions.json, queries.json: collection settings and provenance
    chart_ART_AND_DESIGN.json: frozen chart with ranks represented by list order
    app_records.jsonl: original returned app metadata and permissions
    search_results.jsonl: query results, including rejected candidate categories
    review_pages.jsonl: original returned review pages and page cursors
    http/: compressed original response bodies, request bodies, and receipts
  data/interim/play_store/art_design_us_2026-10-21/collection.sqlite
    Deduplicated records, discovery queue, checkpoints, and errors
  data/processed/play_store/art_design_us_2026-10-21/
    apps.csv: every returned app field, permissions, discovery and chart metadata
    reviews.jsonl: every collected unique review and collection timestamp
  scratch/outputs/play_store/art_design_us_2026-10-21/
    index.html and status.json: collection progress, refreshed every 15 seconds

Resume
  Repeat the run command to resume unfinished work.
  Add --retry-errors to retry failed app metadata and review pages.
  To request a checkpointed stop, create an empty file named STOP in the run's
  raw directory. Remove that file before resuming. Stop checks occur at batch
  boundaries, so active requests may finish first.
  Never run two collectors against the same run directory simultaneously.

Validation
  .venv-playstore\Scripts\python.exe -m unittest discover -s collection/play_store -p test_run.py

Dependencies
  Uses the tested Python 1.2.7 and Node 10.1.4 google-play-scraper packages.
  Shared storage and export functions live in collection/play_store/storage.py.
  HTTP requests use verified TLS, six workers, and a global minimum interval of
  0.5 seconds overall and 1.5 seconds for searches after the initial rate-limit
  response. HTTP 429/503 responses trigger a cooldown of at least 120 seconds
  (honoring Retry-After) and slower subsequent requests. Runtime changes are
  recorded in runtime_adjustments.jsonl. Original data from
  other runs are never modified.
  extra_queries.json extends the original query plan without changing it.
  The completed run automatically validates the exports and builds the final HTML.

Interpretation
  The 10% charted share is a sample-design target, not population prevalence.
  Missing metadata is kept missing. Media are saved as links, not image/video files.
  The collector reports a shortfall if the discovery queries cannot find 2,000
  eligible apps, rather than filling the sample with other categories.

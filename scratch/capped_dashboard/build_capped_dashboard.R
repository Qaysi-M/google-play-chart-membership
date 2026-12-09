# Run from the project root after package_capped.py completes.
# Prepare descriptive counts in R; leave all exported source fields unchanged.
library(data.table)
library(jsonlite)

release <- "data/processed/play_store_capped_5000/v1"
dashboard <- release
collection_dashboard <- "scratch/outputs/play_store/remaining_2026-10-21"
template <- "collection/play_store/dashboard"
manifest <- fromJSON(file.path(release, "manifest.json"), simplifyVector = FALSE)
stopifnot(isTRUE(manifest$validation$passed))
# Base R's CSV parser decodes doubled quotes inside JSON-valued CSV fields.
apps <- as.data.table(read.csv(file.path(release, "apps.csv"), colClasses = "character",
                              encoding = "UTF-8", na.strings = NULL, check.names = FALSE,
                              stringsAsFactors = FALSE, comment.char = ""))
stopifnot(nrow(apps) == manifest$validation$apps, !anyDuplicated(apps$app_id))

numbers <- function(x) suppressWarnings(as.numeric(x))
write_js <- function(path, prefix, value) {
  json <- toJSON(value, auto_unbox = TRUE, na = "null", null = "null", digits = NA,
                 dataframe = "rows", pretty = FALSE, force = TRUE)
  writeLines(paste0(prefix, json, ";"), path, useBytes = TRUE)
}

stats <- apps[, .(app_id, category, genre, source_run,
                 collected = numbers(collected_review_count),
                 retained = numbers(retained_review_count),
                 archived = numbers(archived_review_count),
                 chart = fifelse(charted_top_200 %chin% "True", "charted",
                         fifelse(charted_top_200 %chin% "False", "outside", "unknown")))]
stopifnot(all(stats$retained <= 5000), all(stats$collected == stats$retained + stats$archived),
          sum(stats$retained) == manifest$validation$retained_reviews,
          sum(stats$archived) == manifest$validation$archived_reviews)
categories <- stats[, .(name = genre[1], apps = .N, collected = sum(collected),
                        retained = sum(retained), archived = sum(archived),
                        trimmed_apps = sum(archived > 0), charted_apps = sum(chart == "charted"),
                        outside_apps = sum(chart == "outside"), unknown_apps = sum(chart == "unknown"),
                        source_run = source_run[1]), by = .(id = category)]
categories[, `:=`(chart_entries = 0L, chart_captured_at = "")]
for (i in seq_len(nrow(categories))) {
  chart <- fromJSON(file.path("data/raw/play_store", categories$source_run[i],
                             paste0("chart_", categories$id[i], ".json")), simplifyVector = FALSE)
  categories$chart_entries[i] <- length(chart$apps)
  categories$chart_captured_at[i] <- chart$collected_at
}
setorder(categories, name)
fwrite(categories, file.path(release, "category_summary.csv"), bom = FALSE)
bins <- cut(stats$retained, breaks = c(-1, 0, 99, 999, 4999, 5000),
            labels = c("0", "1\u201399", "100\u2013999", "1k\u20134,999", "5,000"))
distribution <- data.frame(label = levels(bins), apps = as.integer(table(bins)))

app_index <- apps[, .(id = app_id, title, category, developer, score = numbers(score),
                     installs, min_installs = numbers(minInstalls),
                     retained = numbers(retained_review_count),
                     collected = numbers(collected_review_count),
                     archived = numbers(archived_review_count),
                     chart = stats$chart, rank = numbers(observed_chart_rank),
                     ratings = numbers(ratings), summary, url)]
meta <- list(version = 1, created_at = manifest$created_at, verified_at = manifest$validation$checked_at,
             apps = nrow(apps), categories = nrow(categories),
             collected_reviews = sum(stats$collected), retained_reviews = sum(stats$retained),
             archived_reviews = sum(stats$archived), app_fields = ncol(apps),
             original_app_fields = ncol(apps) - 6L, review_cap = 5000,
             apps_trimmed = sum(stats$archived > 0), files = manifest$files,
             download_base = "./")
dir.create(file.path(dashboard, "records"), recursive = TRUE, showWarnings = FALSE)
write_js(file.path(dashboard, "dataset.js"), "window.DATASET=",
         list(meta = meta, categories = categories, distribution = distribution, apps = app_index))
# Keep full records byte-faithful: R's CSV parser normalizes embedded CRLFs.
# Python only serializes the records; the descriptive summaries above use R.
stopifnot(system2(".venv-playstore/Scripts/python.exe",
                  "scratch/capped_dashboard/build_capped_dashboard_records.py") == 0)

original_html <- file.path(collection_dashboard, "index_collection_before_capped_release.html")
if (!file.exists(original_html)) file.copy(file.path(collection_dashboard, "index.html"), original_html)
for (name in c("dashboard.css", "dashboard.js", "index.html")) {
  stopifnot(file.copy(file.path(template, name), file.path(dashboard, name), overwrite = TRUE))
}
writeLines(c('<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<meta http-equiv="refresh" content="0;url=../../../../data/processed/play_store_capped_5000/v1/index.html">',
             '<title>Open the complete dataset dashboard</title>',
             '<body style="font:16px/1.6 system-ui;padding:40px;background:#f5f6f3;color:#172925">',
             '<h1>The complete dataset dashboard is ready.</h1>',
             '<p><a href="../../../../data/processed/play_store_capped_5000/v1/index.html">Open all 32 categories and the capped exports \u2192</a></p>',
             '<p><a href="index_collection_before_capped_release.html">Original collection progress snapshot</a></p></body></html>'),
           file.path(collection_dashboard, "index.html"), useBytes = TRUE)

guide <- c(
  "GOOGLE PLAY COLLECTION \u2014 CAPPED RELEASE V1", "",
  sprintf("%s unique apps across 32 categories; at most 5,000 collected reviews per app.", format(nrow(apps), big.mark = ",")),
  "",
  "MAIN FILES",
  "apps.csv \u2014 one row per app; all 51 original app fields plus 6 join/provenance/count fields.",
  "reviews.jsonl \u2014 one retained review per line, using the original review object and collection timestamp.",
  "Join reviews.app_id to apps.app_id (also identical to the original appId field).",
  "The apps.csv reviews field is the STORE-REPORTED review count, not the number in the review export.",
  "Use retained_review_count for this release, collected_review_count for our original saved count,",
  "and archived_review_count for the excess reviews stored separately.",
  "",
  "EXCESS REVIEWS AND ORIGINALS",
  "archive/excess_reviews.jsonl.gz contains the excess records in the same JSONL structure.",
  "It is standard gzip with concatenated members; gzip.open and R gzfile read the full archive.",
  "Retained reviews plus archived reviews reconstruct the original collected review records.",
  "The original data/raw/play_store and per-category data/processed/play_store exports were not changed.",
  "",
  "SELECTION POLICY",
  "Keep the newest 5,000 COLLECTED reviews per app, based on each stored review.at timestamp.",
  "Apps with 5,000 or fewer collected reviews retain all of them, including apps with zero reviews.",
  "Missing or unparseable review dates sort last. Equal dates are ordered by review ID ascending.",
  "Selection order does not imply that the JSONL file itself is sorted by date.",
  "No new reviews were scraped for this release and no source values were cleaned or imputed.",
  "",
  "CHART MEMBERSHIP",
  "charted_top_200 is True for observed chart apps, False outside a complete 200-entry snapshot,",
  "and blank for unobserved apps when the chart snapshot contained fewer than 200 entries.",
  "observed_chart_rank and chart_collected_at retain their original values.",
  "",
  "REVIEW RECORD SHAPE",
  '{"app_id":"...","review_id":"...","collected_at":"...","review":{...all original review fields...}}',
  "The review object includes text, rating, review date, developer reply, version information,",
  "and all other fields provided by the original collector, including nulls and zero-star scores.",
  "",
  "READING IN R (from the project root)",
  'apps <- read.csv("data/processed/play_store_capped_5000/v1/apps.csv",',
  '                 colClasses = "character", check.names = FALSE, na.strings = NULL, encoding = "UTF-8")',
  'con <- file("data/processed/play_store_capped_5000/v1/reviews.jsonl", open = "r")',
  'jsonlite::stream_in(con, pagesize = 1000, verbose = FALSE, handler = function(batch) {',
  '  # Process one batch here; batch$app_id links to apps$app_id.',
  '})',
  'close(con)',
  "Use gzfile instead of file to stream the excess archive. Stream large files in batches.",
  "",
  "VERIFICATION AND PROVENANCE",
  "manifest.json records file sizes, SHA-256 checksums, source snapshots, and selection policy.",
  "validation.json confirms every app's cap, count reconciliation, preserved app fields,",
  "unchanged source files, and the combined retained/archive record digest.",
  "provenance/ contains per-app collected/retained/archived counts for each original category run.",
  "category_summary.csv contains descriptive category counts prepared in R.",
  "",
  "LOCAL DASHBOARD",
  "Open index.html in this release folder in a browser. The previous collection dashboard also redirects here.",
  "The dashboard works offline. Keep its dataset.js, dashboard.js, dashboard.css, and records/ together.",
  "The original collection dashboard was saved in scratch/outputs/play_store/remaining_2026-10-21/",
  "as index_collection_before_capped_release.html. This release folder is self-contained."
)
writeLines(guide, file.path(release, "README.txt"), useBytes = TRUE)
write_json(list(created_at = format(Sys.time(), tz = "UTC", usetz = TRUE),
                dashboard = paste0(dashboard, "/index.html"), categories = nrow(categories),
                apps = nrow(apps), original_fields = 51, exported_fields = ncol(apps),
                retained_reviews = sum(stats$retained), archived_reviews = sum(stats$archived)),
           file.path(release, "dashboard_build.json"), pretty = TRUE, auto_unbox = TRUE)
cat("Dashboard ready:", file.path(dashboard, "index.html"), "\n")

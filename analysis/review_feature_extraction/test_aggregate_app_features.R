suppressPackageStartupMessages({
  library(DBI)
  library(RSQLite)
})

file_arg <- grep("^--file=", commandArgs(), value = TRUE)
test_file <- sub("^--file=", "", file_arg[[1]])
repo_root <- normalizePath(file.path(dirname(test_file), "..", ".."))
script <- file.path(repo_root, "analysis", "review_feature_extraction", "aggregate_app_features.R")
temp_root <- tempfile("aggregate-fixture-")
dir.create(temp_root)
db_path <- file.path(temp_root, "fixture.sqlite")
out_dir <- file.path(temp_root, "out")
con <- dbConnect(SQLite(), db_path)
dbExecute(con, "CREATE TABLE apps (app_id TEXT PRIMARY KEY, title TEXT, category TEXT, retained_reviews INTEGER, source_run TEXT)")
dbExecute(con, "CREATE TABLE selections (app_id TEXT, review_id TEXT, text_hash TEXT, review_date TEXT, sample_rank INTEGER, PRIMARY KEY(app_id, review_id))")
dbExecute(con, "CREATE TABLE texts (text_hash TEXT PRIMARY KEY, text TEXT)")
dbExecute(con, "CREATE TABLE annotations (text_hash TEXT PRIMARY KEY, labels TEXT, model TEXT, prompt_sha TEXT, created_at TEXT, run_id TEXT)")

dbWriteTable(con, "apps", data.frame(
  app_id = c("app_a", "app_b", "app_empty"), title = c("A", "B", "Empty"),
  category = "fixture", retained_reviews = c(4L, 1L, 0L), source_run = "fixture"
), append = TRUE)
dbWriteTable(con, "texts", data.frame(
  text_hash = c("same", "neg", "neutral"), text = c("reused text", "negative", "neutral")
), append = TRUE)
dbWriteTable(con, "selections", data.frame(
  app_id = c("app_a", "app_a", "app_a", "app_a", "app_b"),
  review_id = c("a1", "a2", "a3", "a4", "b1"),
  text_hash = c("same", "same", "neg", "neutral", "same"),
  review_date = c("2026-01-01", "2026-02-01", "2026-03-01", "2026-04-01", "2026-05-01"),
  sample_rank = c(1L, 2L, 3L, 4L, 1L)
), append = TRUE)

make_labels <- function(core, overall, ui = "X") {
  values <- rep("X", 14)
  values[[1]] <- core
  values[[12]] <- ui
  values[[14]] <- overall
  paste(values, collapse = "")
}
labels <- c(make_labels("P", "P", "U"), make_labels("M", "M"), make_labels("Z", "Z"))
dbWriteTable(con, "annotations", data.frame(
  text_hash = c("same", "neg", "neutral"), labels = labels,
  model = "fixture", prompt_sha = "fixture", created_at = "2026-01-01", run_id = "fixture"
), append = TRUE)
dbDisconnect(con)

run_expect_fail <- function(db_path, out_dir, script, rscript, cap = 200L) {
  status <- system2(rscript, c(shQuote(script), "--input-db", shQuote(db_path),
                               "--output-dir", shQuote(out_dir), "--max-per-app", as.character(cap)),
                    stdout = FALSE, stderr = FALSE)
  stopifnot(status != 0L)
  failure <- jsonlite::fromJSON(file.path(out_dir, "aggregation_validation.json"))
  stopifnot(failure$status == "failed", !file.exists(file.path(out_dir, "app_review_features.csv")))
}

rscript <- file.path(R.home("bin"), "Rscript.exe")
if (!file.exists(rscript)) rscript <- file.path(R.home("bin"), "Rscript")
status <- system2(rscript, c(shQuote(script), "--input-db", shQuote(db_path),
                            "--output-dir", shQuote(out_dir), "--max-per-app", "200"))
stopifnot(status == 0L)
features <- read.csv(file.path(out_dir, "app_review_features.csv"), check.names = FALSE)
support <- read.csv(file.path(out_dir, "app_review_feature_support.csv"), check.names = FALSE)
stopifnot(nrow(features) == 3L, identical(names(features), c("app_id", "core_task_quality", "usability", "reliability", "performance", "pricing_paywalls", "advertising", "notifications_engagement", "account_access", "support", "billing_trust", "content_relevance", "ui_design", "interface_motion", "overall_sentiment")))
stopifnot(abs(features$core_task_quality[features$app_id == "app_a"] - 0.25) < 1e-12)
stopifnot(features$core_task_quality[features$app_id == "app_b"] == 1)
stopifnot(is.na(features$core_task_quality[features$app_id == "app_empty"]))
stopifnot(support$selected_review_count[support$app_id == "app_a"] == 4L)
stopifnot(support$core_task_quality_P[support$app_id == "app_a"] == 2L)
stopifnot(support$core_task_quality_M[support$app_id == "app_a"] == 1L)
stopifnot(support$core_task_quality_Z[support$app_id == "app_a"] == 1L)
stopifnot(support$core_task_quality_assessable_count[support$app_id == "app_a"] == 4L)
stopifnot(support$core_task_quality_X[support$app_id == "app_a"] == 0L)
stopifnot(support$ui_design_U[support$app_id == "app_a"] == 2L)
stopifnot(support$ui_design_U[support$app_id == "app_b"] == 1L)
stopifnot(jsonlite::fromJSON(file.path(out_dir, "aggregation_validation.json"))$status == "passed")

con <- dbConnect(SQLite(), db_path)
dbExecute(con, "DELETE FROM annotations WHERE text_hash = 'neutral'")
dbDisconnect(con)
run_expect_fail(db_path, file.path(temp_root, "missing-label-out"), script, rscript)

con <- dbConnect(SQLite(), db_path)
dbExecute(con, "INSERT INTO annotations VALUES ('neutral', ?, 'fixture', 'fixture', '2026-01-01', 'fixture')",
          params = list(make_labels("Z", "Z")))
dbExecute(con, "UPDATE selections SET sample_rank = 5 WHERE app_id = 'app_a' AND review_id = 'a4'")
dbDisconnect(con)
run_expect_fail(db_path, file.path(temp_root, "rank-gap-out"), script, rscript, cap = 4L)

con <- dbConnect(SQLite(), db_path)
dbExecute(con, "DELETE FROM selections WHERE app_id = 'app_a' AND review_id = 'a4'")
dbDisconnect(con)
run_expect_fail(db_path, file.path(temp_root, "underselected-out"), script, rscript)
unlink(temp_root, recursive = TRUE)
cat("Aggregation fixture passed.\n")

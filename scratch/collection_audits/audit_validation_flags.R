# Read-only summary of saved validations; does not rerun or change collection.
output <- "scratch/outputs/validation_flags"
dir.create(output, recursive = TRUE, showWarnings = FALSE)
read_json <- function(path) jsonlite::fromJSON(path, simplifyVector = FALSE)
value_or <- function(x, fallback) if (is.null(x)) fallback else x

read_run <- function(raw_dir) {
  run <- basename(raw_dir)
  config <- read_json(file.path(raw_dir, "config.json"))
  out <- file.path("scratch/outputs/play_store", run)
  status <- read_json(file.path(out, "status.json"))
  validation_path <- file.path(out, "validation.json")
  v <- if (file.exists(validation_path)) read_json(validation_path) else list()
  flags <- names(Filter(function(x) identical(x, FALSE), v$checks))
  finished <- value_or(status$review_statuses$end_reported, 0) +
    value_or(status$review_statuses$cap_reached, 0)
  data.frame(category = config$category, apps = status$apps, target = status$target,
    chart_entries = status$chart_entries, chart_apps_saved = status$chart_apps_saved,
    apps_with_unfinished_reviews = status$apps - finished,
    validation_available = file.exists(validation_path),
    validation_passed = value_or(v$passed, NA),
    validation_date = value_or(v$checked_at, ""),
    invalid_review_identifiers = value_or(v$invalid_review_identifiers, NA),
    review_scores_out_of_range = value_or(v$review_scores_out_of_range, NA),
    flags = paste(flags, collapse = "; "))
}

dirs <- list.dirs("data/raw/play_store", recursive = FALSE)
dirs <- dirs[file.exists(file.path(dirs, "config.json"))]
summary <- do.call(rbind, lapply(dirs, read_run))
write.csv(summary, file.path(output, "category_validation_summary.csv"), row.names = FALSE)
print(summary[!is.na(summary$review_scores_out_of_range) & summary$review_scores_out_of_range > 0,
              c("category", "review_scores_out_of_range")], row.names = FALSE)
cat("Missing full validation:", sum(!summary$validation_available), "categories\n")

# The oldest Auto & Vehicles validation combines score and identifier checks.
db <- DBI::dbConnect(RSQLite::SQLite(),
  "data/interim/play_store/auto_vehicles_us_2026-10-21/collection.sqlite",
  flags = RSQLite::SQLITE_RO)
bad_scores <- DBI::dbGetQuery(db, paste(
  "SELECT json_extract(payload,'$.score') AS score, COUNT(*) AS records",
  "FROM reviews WHERE json_extract(payload,'$.score') IS NULL",
  "OR json_extract(payload,'$.score') NOT IN (1,2,3,4,5)",
  "GROUP BY json_extract(payload,'$.score')"))
DBI::dbDisconnect(db)
write.csv(bad_scores, file.path(output, "auto_vehicles_invalid_scores.csv"), row.names = FALSE)
cat("Auto & Vehicles score anomalies:\n")
print(bad_scores, row.names = FALSE)

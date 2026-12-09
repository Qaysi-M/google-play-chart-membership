# Run from the project root. Original data and databases are read-only.
output <- "scratch/outputs/chart_depth"
dir.create(output, recursive = TRUE, showWarnings = FALSE)
read_json <- function(path) jsonlite::fromJSON(path, simplifyVector = FALSE)
scalar_or <- function(x, fallback = "") if (is.null(x) || !length(x)) fallback else x

audit_run <- function(raw_dir) {
  run <- basename(raw_dir)
  config <- read_json(file.path(raw_dir, "config.json"))
  chart <- read_json(file.path(raw_dir, paste0("chart_", config$category, ".json")))
  ids <- vapply(chart$apps, function(x) x$appId, character(1))
  db <- DBI::dbConnect(RSQLite::SQLite(),
                      file.path("data/interim/play_store", run, "collection.sqlite"),
                      flags = RSQLite::SQLITE_RO)
  on.exit(DBI::dbDisconnect(db))
  saved_ids <- DBI::dbGetQuery(db, "SELECT app_id FROM apps")$app_id
  missing <- setdiff(ids, saved_ids)
  missing_details <- lapply(missing, function(id) {
    candidate <- DBI::dbGetQuery(db, "SELECT status,error FROM candidates WHERE app_id=?", params = list(id))
    records <- readLines(file.path(raw_dir, "app_records.jsonl"), warn = FALSE)
    matching <- records[grepl(id, records, fixed = TRUE)]
    details <- lapply(matching, jsonlite::fromJSON)
    details <- Filter(function(x) identical(x$app_id, id), details)
    metadata <- if (length(details)) tail(details, 1)[[1]]$details else NULL
    data.frame(category = config$category, app_id = id,
               title = chart$apps[[match(id, ids)]]$title,
               chart_rank = match(id, ids), candidate_status = candidate$status,
               error = ifelse(is.na(candidate$error), "", candidate$error),
               listing_category = scalar_or(metadata$genreId),
               listing_free = scalar_or(metadata$free, NA))
  })
  list(summary = data.frame(category = config$category, captured_at = chart$collected_at,
                            chart_entries = length(ids), unique_ids = length(unique(ids)),
                            chart_apps_saved = sum(ids %in% saved_ids)),
       missing = if (length(missing_details)) do.call(rbind, missing_details) else NULL)
}

dirs <- list.dirs("data/raw/play_store", recursive = FALSE)
dirs <- dirs[file.exists(file.path(dirs, "config.json"))]
results <- lapply(dirs, audit_run)
summary <- do.call(rbind, lapply(results, `[[`, "summary"))
missing <- do.call(rbind, lapply(results, `[[`, "missing"))
write.csv(summary, file.path(output, "original_chart_summary.csv"), row.names = FALSE)
write.csv(missing, file.path(output, "missing_chart_apps.csv"), row.names = FALSE)
print(summary[summary$chart_entries < 200 | summary$chart_apps_saved < 200, ], row.names = FALSE)
print(missing, row.names = FALSE)

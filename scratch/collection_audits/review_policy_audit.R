# Run from the project root. Inspect policies and read databases without writes.
output_dir <- "scratch/outputs/review_policy_audit"
dir.create(output_dir, recursive = TRUE, showWarnings = FALSE)

read_json <- function(path) jsonlite::fromJSON(path, simplifyVector = FALSE)
cap_label <- function(value) if (is.null(value)) "uncapped" else as.character(value)

audit_category <- function(raw_dir) {
  run <- basename(raw_dir)
  config <- read_json(file.path(raw_dir, "config.json"))
  history_path <- file.path(raw_dir, "policy_history.jsonl")
  history <- if (file.exists(history_path)) {
    lapply(readLines(history_path, warn = FALSE), jsonlite::fromJSON)
  } else list()
  history_caps <- vapply(history, function(x) cap_label(x$policy$review_limit), character(1))
  policy_path <- file.path("data/interim/play_store", run, "collection_policy.json")
  final_cap <- if (file.exists(policy_path)) {
    cap_label(read_json(policy_path)$review_limit)
  } else cap_label(config$review_limit)
  status <- read_json(file.path("scratch/outputs/play_store", run, "status.json"))
  capped <- status$review_statuses$cap_reached
  data.frame(run_name = run, category = config$category,
             initial_cap = cap_label(config$review_limit),
             subsequent_caps = paste(history_caps, collapse = " -> "),
             final_cap = final_cap, apps = status$apps,
             cap_reached_apps = if (is.null(capped)) 0 else capped,
             ever_below_5000 = any(c(cap_label(config$review_limit), history_caps) %in% as.character(1:4999)))
}

read_capped_apps <- function(run, category, cap) {
  path <- file.path("data/interim/play_store", run, "collection.sqlite")
  db <- DBI::dbConnect(RSQLite::SQLite(), path, flags = RSQLite::SQLITE_RO)
  on.exit(DBI::dbDisconnect(db))
  x <- DBI::dbGetQuery(db, paste(
    "SELECT a.app_id, a.metadata, p.status AS review_status,",
    "(SELECT COUNT(*) FROM reviews r WHERE r.app_id=a.app_id) AS saved_reviews",
    "FROM apps a JOIN progress p ON a.app_id=p.app_id WHERE p.status='cap_reached'"))
  x$title <- vapply(x$metadata, function(s) jsonlite::fromJSON(s)$title, character(1))
  x$metadata <- NULL
  x$category <- category
  x$final_review_cap <- as.integer(cap)
  x[, c("category", "app_id", "title", "final_review_cap", "saved_reviews", "review_status")]
}

raw_dirs <- list.dirs("data/raw/play_store", recursive = FALSE)
raw_dirs <- raw_dirs[file.exists(file.path(raw_dirs, "config.json"))]
categories <- do.call(rbind, lapply(raw_dirs, audit_category))
write.csv(categories, file.path(output_dir, "category_policies.csv"), row.names = FALSE)
below <- categories[categories$final_cap %in% as.character(1:4999), ]
apps <- do.call(rbind, lapply(seq_len(nrow(below)), function(i) {
  read_capped_apps(below$run_name[i], below$category[i], below$final_cap[i])
}))
write.csv(apps, file.path(output_dir, "apps_stopped_under_below_5000_policy.csv"), row.names = FALSE)
write.csv(apps[apps$saved_reviews < 5000, ],
          file.path(output_dir, "apps_capped_below_5000.csv"), row.names = FALSE)
print(categories[, c("category", "final_cap", "apps", "cap_reached_apps", "ever_below_5000")], row.names = FALSE)
cat("\nPolicy histories for categories ever below 5,000:\n")
print(categories[categories$ever_below_5000, c("category", "subsequent_caps")], row.names = FALSE)
cat("\nFinal-cap category counts:\n")
print(table(categories$final_cap))
cat("\nApps stopped under a final cap below 5,000, by saved count:\n")
print(with(apps, table(category, saved_reviews < 5000)))
print(apps[order(apps$category, -apps$saved_reviews), ], row.names = FALSE, max = 120)

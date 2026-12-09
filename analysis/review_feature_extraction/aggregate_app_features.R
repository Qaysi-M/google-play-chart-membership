#!/usr/bin/env Rscript

suppressPackageStartupMessages({
  library(DBI)
  library(RSQLite)
  library(jsonlite)
})

FEATURES <- c(
  "core_task_quality", "usability", "reliability", "performance",
  "pricing_paywalls", "advertising", "notifications_engagement",
  "account_access", "support", "billing_trust", "content_relevance",
  "ui_design", "interface_motion", "overall_sentiment"
)
VALID_CODES <- c("P", "M", "Z", "X", "U")
DEFAULT_DB <- "data/interim/review_feature_extraction/v1/labels.sqlite"
DEFAULT_OUT <- "data/processed/play_store_review_features/v1"

parse_args <- function(args) {
  result <- list(max_per_app = 200L, db = DEFAULT_DB, out_dir = DEFAULT_OUT)
  i <- 1L
  while (i <= length(args)) {
    flag <- args[[i]]
    if (flag == "--max-per-app") {
      i <- i + 1L
      if (i > length(args)) stop("--max-per-app requires an integer")
      result$max_per_app <- suppressWarnings(as.integer(args[[i]]))
      if (is.na(result$max_per_app) || result$max_per_app < 1L) {
        stop("--max-per-app must be a positive integer")
      }
    } else if (flag == "--input-db") {
      i <- i + 1L
      if (i > length(args)) stop("--input-db requires a path")
      result$db <- args[[i]]
    } else if (flag == "--output-dir") {
      i <- i + 1L
      if (i > length(args)) stop("--output-dir requires a path")
      result$out_dir <- args[[i]]
    } else {
      stop("Unknown argument: ", flag)
    }
    i <- i + 1L
  }
  result
}

read_features <- function(contract_path = "analysis/review_feature_extraction/contract.json") {
  contract <- fromJSON(contract_path, simplifyVector = TRUE)
  features <- contract$features
  if (length(features) != 14L || anyDuplicated(features)) {
    stop("Contract must define exactly 14 unique features")
  }
  if (!identical(unname(features), FEATURES)) stop("Contract feature order differs from the expected 14-feature schema")
  features
}

check_schema <- function(con) {
  required <- list(
    apps = c("app_id", "title", "category", "retained_reviews", "source_run"),
    selections = c("app_id", "review_id", "text_hash", "review_date", "sample_rank"),
    texts = c("text_hash", "text"),
    annotations = c("text_hash", "labels", "model", "prompt_sha", "created_at", "run_id")
  )
  tables <- dbListTables(con)
  for (table in names(required)) {
    if (!table %in% tables) stop("Missing table: ", table)
    missing <- setdiff(required[[table]], dbListFields(con, table))
    if (length(missing)) stop("Missing columns in ", table, ": ", paste(missing, collapse = ", "))
  }
}

make_validation <- function(max_per_app, status, errors, app_count = NA_integer_,
                             selected_count = NA_integer_, labeled_count = NA_integer_) {
  list(
    schema_version = "review-aspects-14-v1",
    status = status,
    max_per_app = max_per_app,
    app_count = app_count,
    selected_review_count = selected_count,
    labeled_review_count = labeled_count,
    errors = errors
  )
}

write_validation <- function(path, result) {
  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  writeLines(toJSON(result, auto_unbox = TRUE, pretty = TRUE, null = "null"), path,
             useBytes = TRUE)
}

aggregate_data <- function(db_path, max_per_app, features) {
  con <- dbConnect(SQLite(), db_path, flags = SQLITE_RO)
  on.exit(dbDisconnect(con), add = TRUE)
  check_schema(con)

  apps <- dbGetQuery(con, "SELECT app_id, title, category, retained_reviews, source_run FROM apps")
  rank_checks <- dbGetQuery(con, paste(
    "SELECT app_id, COUNT(*) AS pool_count,",
    "SUM(CASE WHEN sample_rank IS NULL OR sample_rank <= 0 OR sample_rank != CAST(sample_rank AS INTEGER) THEN 1 ELSE 0 END) AS invalid_rank_count,",
    "COUNT(DISTINCT sample_rank) AS distinct_rank_count, COUNT(review_id) AS review_id_count,",
    "COUNT(DISTINCT review_id) AS distinct_review_id_count",
    "FROM selections GROUP BY app_id"
  ))
  selected <- dbGetQuery(con, paste(
    "SELECT s.app_id, s.review_id, s.text_hash, s.review_date, s.sample_rank,",
    "CASE WHEN t.text_hash IS NULL THEN 0 ELSE 1 END AS has_text, a.labels",
    "FROM selections s",
    "LEFT JOIN texts t ON t.text_hash = s.text_hash",
    "LEFT JOIN annotations a ON a.text_hash = s.text_hash",
    "WHERE s.sample_rank <= ?",
    "ORDER BY s.app_id, s.sample_rank, s.review_id"
  ), params = list(max_per_app))

  errors <- character()
  if (anyNA(apps$app_id) || any(!nzchar(trimws(apps$app_id)))) errors <- c(errors, "apps contains an empty app_id")
  if (anyDuplicated(apps$app_id)) errors <- c(errors, "apps contains duplicate app_id values")
  if (anyNA(apps$retained_reviews) || any(apps$retained_reviews < 0)) errors <- c(errors, "apps contains invalid retained_reviews")
  if (anyNA(selected$app_id) || any(!nzchar(trimws(selected$app_id)))) errors <- c(errors, "selections contains an empty app_id")
  if (anyNA(selected$review_id) || any(!nzchar(trimws(selected$review_id)))) errors <- c(errors, "selections contains an empty review_id")
  if (nrow(selected) && anyDuplicated(paste(selected$app_id, selected$review_id, sep = "\r"))) {
    errors <- c(errors, "selections contains duplicate (app_id, review_id) rows")
  }
  if (nrow(selected) && any(!selected$app_id %in% apps$app_id)) errors <- c(errors, "selections references an app absent from apps")
  if (nrow(selected) && anyNA(selected$sample_rank)) errors <- c(errors, "selections contains a missing sample_rank")
  if (nrow(selected) && any(selected$has_text != 1L)) errors <- c(errors, "a selected review has no matching text row")
  if (nrow(rank_checks)) {
    if (any(rank_checks$invalid_rank_count > 0)) errors <- c(errors, "selections contains non-positive, non-integer, or missing sample_rank values")
    if (any(rank_checks$distinct_rank_count != rank_checks$pool_count)) errors <- c(errors, "sample_rank values must be unique within each app")
    if (any(rank_checks$review_id_count != rank_checks$distinct_review_id_count)) errors <- c(errors, "review_id values must be unique within each app")
  }
  if (nrow(apps)) {
    pool_counts <- setNames(rank_checks$pool_count, rank_checks$app_id)
    pool_n <- unname(pool_counts[apps$app_id])
    pool_n[is.na(pool_n)] <- 0L
    expected_n <- pmin(apps$retained_reviews, max_per_app)
    bad <- which(pool_n < expected_n)
    if (length(bad)) {
      errors <- c(errors, paste0("selection pool underselected for app_id ", apps$app_id[bad],
                                 ": expected at least ", expected_n[bad], ", found ", pool_n[bad]))
    }
    selected_counts <- table(factor(selected$app_id, levels = apps$app_id))
    expected_counts <- pmin(apps$retained_reviews, max_per_app)
    if (any(as.integer(selected_counts) != expected_counts)) {
      errors <- c(errors, "selected review count per app does not equal min(retained_reviews, max_per_app); check missing or gapped sample_rank values")
    }
  }

  if (nrow(selected)) {
    selected <- selected[order(selected$app_id, selected$sample_rank, selected$review_id), , drop = FALSE]
  }

  if (nrow(selected)) {
    if (anyNA(selected$labels)) errors <- c(errors, "at least one selected review lacks an annotation")
    malformed <- !is.na(selected$labels) & !grepl("^[PMZXU]{14}$", selected$labels)
    if (any(malformed)) errors <- c(errors, "selected annotations contain malformed label strings or codes")
    if (any(!is.na(selected$labels) & substr(selected$labels, 14L, 14L) == "X")) {
      errors <- c(errors, "overall_sentiment cannot be marked X")
    }
  }

  if (length(errors)) {
    return(list(errors = unique(errors), apps = apps, selected = selected))
  }

  labels <- if (nrow(selected)) do.call(rbind, strsplit(selected$labels, "", fixed = TRUE)) else matrix(character(), nrow = 0, ncol = 14)
  colnames(labels) <- features
  scores <- matrix(NA_real_, nrow = nrow(apps), ncol = length(features),
                   dimnames = list(NULL, features))
  support <- data.frame(
    app_id = apps$app_id,
    retained_review_count = apps$retained_reviews,
    selected_review_count = integer(nrow(apps)),
    labeled_review_count = integer(nrow(apps)),
    date_coverage_start = rep(NA_character_, nrow(apps)),
    date_coverage_end = rep(NA_character_, nrow(apps)),
    stringsAsFactors = FALSE
  )
  for (feature in FEATURES) {
    for (code in VALID_CODES) {
      support[[paste0(feature, "_", code)]] <- integer(nrow(apps))
    }
    support[[paste0(feature, "_assessable_count")]] <- integer(nrow(apps))
  }

  row_groups <- split(seq_len(nrow(selected)), factor(selected$app_id, levels = apps$app_id))
  for (i in seq_len(nrow(apps))) {
    rows <- row_groups[[i]]
    if (is.null(rows)) rows <- integer()
    support$selected_review_count[[i]] <- length(rows)
    support$labeled_review_count[[i]] <- length(rows)
    dates <- as.character(selected$review_date[rows])
    dates <- dates[!is.na(dates) & nzchar(dates)]
    if (length(dates)) {
      support$date_coverage_start[[i]] <- min(dates)
      support$date_coverage_end[[i]] <- max(dates)
    }
    for (j in seq_along(features)) {
      codes <- labels[rows, j]
      p <- sum(codes == "P")
      m <- sum(codes == "M")
      z <- sum(codes == "Z")
      denominator <- p + m + z
      if (denominator > 0L) scores[i, j] <- (p - m) / denominator
      support[[paste0(features[[j]], "_P")]][[i]] <- p
      for (code in c("M", "Z", "X", "U")) {
        column <- paste0(features[[j]], "_", code)
        support[[column]][[i]] <- sum(codes == code)
      }
      assessable <- p + m + z
      column <- paste0(features[[j]], "_assessable_count")
      support[[column]][[i]] <- assessable
    }
  }

  feature_output <- data.frame(app_id = apps$app_id, scores, check.names = FALSE)
  list(errors = character(), apps = apps, selected = selected,
       features = feature_output, support = support)
}

main <- function() {
  args <- parse_args(commandArgs(trailingOnly = TRUE))
  validation_path <- file.path(args$out_dir, "aggregation_validation.json")
  features <- tryCatch(read_features(), error = function(e) e)
  if (inherits(features, "error")) {
    result <- make_validation(args$max_per_app, "failed", conditionMessage(features))
    write_validation(validation_path, result)
    stop(conditionMessage(features))
  }
  if (!file.exists(args$db)) {
    result <- make_validation(args$max_per_app, "failed", paste0("Input database does not exist: ", args$db))
    write_validation(validation_path, result)
    stop(result$errors[[1]])
  }

  result <- tryCatch(
    aggregate_data(args$db, args$max_per_app, features),
    error = function(e) list(errors = conditionMessage(e), apps = data.frame(), selected = data.frame())
  )
  if (length(result$errors)) {
    validation <- make_validation(args$max_per_app, "failed", result$errors,
                                  nrow(result$apps), nrow(result$selected), NA_integer_)
    write_validation(validation_path, validation)
    stop(paste(result$errors, collapse = "; "))
  }

  dir.create(args$out_dir, recursive = TRUE, showWarnings = FALSE)
  feature_path <- file.path(args$out_dir, "app_review_features.csv")
  support_path <- file.path(args$out_dir, "app_review_feature_support.csv")
  tmp_feature <- tempfile("features-", tmpdir = args$out_dir, fileext = ".csv")
  tmp_support <- tempfile("support-", tmpdir = args$out_dir, fileext = ".csv")
  write.csv(result$features, tmp_feature, row.names = FALSE, na = "", fileEncoding = "UTF-8")
  write.csv(result$support, tmp_support, row.names = FALSE, na = "", fileEncoding = "UTF-8")
  if (!file.rename(tmp_feature, feature_path) || !file.rename(tmp_support, support_path)) {
    unlink(c(tmp_feature, tmp_support))
    stop("Could not publish aggregate CSV files")
  }
  validation <- make_validation(args$max_per_app, "passed", character(),
                                nrow(result$apps), nrow(result$selected), nrow(result$selected))
  validation$feature_order <- features
  validation$label_codes <- VALID_CODES
  write_validation(validation_path, validation)
  message("Wrote aggregate outputs to ", args$out_dir)
}

main()

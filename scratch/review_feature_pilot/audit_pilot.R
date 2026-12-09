#!/usr/bin/env Rscript

suppressPackageStartupMessages(library(jsonlite))

BENCHMARK_DIR <- "scratch/outputs/review_feature_extraction/benchmark"
PILOT_DIR <- "scratch/review_feature_pilot"
FEATURES <- c(
  "core_task_quality", "usability", "reliability", "performance",
  "pricing_paywalls", "advertising", "notifications_engagement",
  "account_access", "support", "billing_trust", "content_relevance",
  "ui_design", "interface_motion", "overall_sentiment"
)

sentiment_code <- function(x) {
  mapping <- c(positive = "P", negative = "M", mixed = "Z", neutral = "Z",
              unclear = "U", uninterpretable = "U")
  result <- unname(mapping[tolower(x)])
  if (anyNA(result)) stop("Unknown reference sentiment: ", paste(x[is.na(result)], collapse = ", "))
  result
}

combine_codes <- function(codes) {
  if (!length(codes)) return("X")
  if (any(!codes %in% c("P", "M", "Z", "U"))) {
    stop("Prediction has invalid topic code: ", paste(codes, collapse = ","))
  }
  if (any(codes == "U")) return("U")
  unique_codes <- unique(codes)
  if (length(unique_codes) == 1L) return(unique_codes[[1]])
  if (any(unique_codes == "Z") || all(c("P", "M") %in% unique_codes)) return("Z")
  stop("Unhandled duplicate-topic combination: ", paste(codes, collapse = ","))
}

parse_sparse_results <- function(path) {
  payload <- fromJSON(path, simplifyVector = FALSE)$results
  parsed <- list()
  for (line in payload) {
    parts <- regmatches(line, regexec("^([^|]+)\\|([^|]*)\\|(.*)$", line))[[1]][-1]
    if (length(parts) != 3L) stop("Malformed sparse result: ", line)
    idx <- as.integer(parts[[1]])
    if (is.na(idx)) stop("Malformed sparse result index: ", parts[[1]])
    topic_map <- list()
    if (nzchar(parts[[3]])) {
      entries <- strsplit(parts[[3]], ";", fixed = TRUE)[[1]]
      for (entry in entries) {
        pair <- strsplit(entry, ":", fixed = TRUE)[[1]]
        if (length(pair) != 2L) stop("Malformed sparse topic entry: ", entry)
        topic_map[[pair[[1]]]] <- c(topic_map[[pair[[1]]]], pair[[2]])
      }
    }
    parsed[[as.character(idx)]] <- list(overall = parts[[2]], topics = lapply(topic_map, combine_codes))
  }
  parsed
}

parse_named_results <- function(path) {
  payload <- fromJSON(path, simplifyVector = FALSE)$results
  parsed <- list()
  for (row in payload) {
    idx <- as.integer(row$i)
    if (is.na(idx)) stop("Malformed named result index")
    topic_map <- list()
    for (aspect in row$a) {
      topic_map[[aspect$t]] <- c(topic_map[[aspect$t]], aspect$s)
    }
    parsed[[as.character(idx)]] <- list(overall = row$o, topics = lapply(topic_map, combine_codes))
  }
  parsed
}

add_reference <- function(refs, set_name, index, sample_id, field, expected, text = "") {
  refs[[length(refs) + 1L]] <- data.frame(
    set = set_name, input_index = as.integer(index), sample_id = sample_id,
    field = field, expected = expected, text = text, stringsAsFactors = FALSE
  )
  refs
}

build_first_references <- function() {
  samples <- lapply(readLines(file.path(PILOT_DIR, "../outputs/review_feature_pilot/sample_reviews.jsonl"),
                              warn = FALSE, encoding = "UTF-8"), fromJSON)
  sample_ids <- vapply(samples, `[[`, character(1), "sample_id")
  sample_text <- vapply(samples, `[[`, character(1), "text")
  illustrative <- fromJSON(file.path(PILOT_DIR, "illustrative_labels.json"), simplifyVector = FALSE)
  refs <- list()
  for (row in illustrative) {
    index <- match(row$sample_id, sample_ids) - 1L
    if (is.na(index)) stop("Reference sample_id missing from source: ", row$sample_id)
    txt <- sample_text[[index + 1L]]
    refs <- add_reference(refs, "pilot_12", index, row$sample_id, "overall_sentiment",
                          sentiment_code(row$overall_sentiment), txt)
    for (aspect in row$aspects) {
      refs <- add_reference(refs, "pilot_12", index, row$sample_id, aspect$id,
                            sentiment_code(aspect$sentiment), txt)
    }
    refs <- add_reference(refs, "pilot_12", index, row$sample_id, "ui_design", "X", txt)
    refs <- add_reference(refs, "pilot_12", index, row$sample_id, "interface_motion", "X", txt)
  }
  do.call(rbind, refs)
}

build_holdout_references <- function() {
  expected <- fromJSON(file.path(PILOT_DIR, "holdout_expected.json"), simplifyVector = FALSE)
  input <- fromJSON(file.path(BENCHMARK_DIR, "holdout_18_named_medium_input.json"), simplifyVector = FALSE)
  refs <- list()
  for (row in expected) {
    idx <- as.integer(row$i)
    input_row <- which(vapply(input, function(x) as.integer(x$i) == idx, logical(1)))
    if (length(input_row) != 1L) stop("Holdout input index missing or duplicated: ", idx)
    text <- input[[input_row]]$text
    for (field in names(row$expected)) {
      refs <- add_reference(refs, "holdout_18", idx, NA_character_, field,
                            row$expected[[field]], text)
    }
  }
  do.call(rbind, refs)
}

prediction_for <- function(predictions, index, field) {
  prediction <- predictions[[as.character(index)]]
  if (is.null(prediction)) stop("No prediction for input index ", index)
  if (field == "overall_sentiment") return(prediction$overall)
  topic <- prediction$topics[[field]]
  if (is.null(topic)) "X" else topic
}

compare_references <- function(refs, predictions, model_name) {
  refs$predicted <- vapply(seq_len(nrow(refs)), function(i) {
    prediction_for(predictions, refs$input_index[[i]], refs$field[[i]])
  }, character(1))
  refs$model <- model_name
  refs$agree <- refs$expected == refs$predicted
  refs
}

summarize_comparisons <- function(comparisons) {
  groups <- split(comparisons, interaction(comparisons$set, comparisons$model, drop = TRUE))
  lapply(groups, function(x) {
    by_field <- split(x, x$field)
    list(
      set = x$set[[1]],
      model = x$model[[1]],
      selected_judgments_compared = nrow(x),
      agreements = sum(x$agree),
      disagreements = sum(!x$agree),
      agreement_share_on_selected_judgments = sum(x$agree) / nrow(x),
      by_field = lapply(by_field, function(y) list(
        comparisons = nrow(y), agreements = sum(y$agree), disagreements = sum(!y$agree)
      ))
    )
  })
}

main <- function() {
  first_refs <- build_first_references()
  holdout_refs <- build_holdout_references()
  sparse <- parse_sparse_results(file.path(BENCHMARK_DIR, "sparse_150_sparse_medium_response.json"))
  revised <- parse_named_results(file.path(BENCHMARK_DIR, "revised_150_named_medium_response.json"))
  holdout <- parse_named_results(file.path(BENCHMARK_DIR, "holdout_18_named_medium_response.json"))
  comparisons <- rbind(
    compare_references(first_refs, sparse, "sparse_150_sparse_medium"),
    compare_references(first_refs, revised, "revised_150_named_medium"),
    compare_references(holdout_refs, holdout, "holdout_18_named_medium")
  )
  disagreements <- comparisons[!comparisons$agree, c(
    "set", "model", "input_index", "sample_id", "field", "expected", "predicted", "text"
  ), drop = FALSE]
  csv_path <- file.path(BENCHMARK_DIR, "pilot_reference_disagreements.csv")
  json_path <- file.path(BENCHMARK_DIR, "pilot_reference_summary.json")
  write.csv(disagreements, csv_path, row.names = FALSE, na = "", fileEncoding = "UTF-8")
  summary <- list(
    note = paste(
      "Agreement is measured only on explicitly selected reference judgments.",
      "It is not independently validated model accuracy and does not generalize to all apps or categories."
    ),
    comparison_count = nrow(comparisons),
    disagreement_count = nrow(disagreements),
    summaries = summarize_comparisons(comparisons),
    disagreements_csv = csv_path
  )
  writeLines(toJSON(summary, auto_unbox = TRUE, pretty = TRUE, null = "null"),
             json_path, useBytes = TRUE)
  cat("Compared ", nrow(comparisons), " selected judgments; found ",
      nrow(disagreements), " disagreements.\n", sep = "")
  cat(csv_path, "\n", json_path, "\n", sep = "")
}

main()

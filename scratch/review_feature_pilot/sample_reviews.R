# Exploratory review-feature design. Run from the project root.
# Read only the existing collection; reproduce the capped release's date rule.
library(DBI)
library(RSQLite)
library(jsonlite)

output <- "scratch/outputs/review_feature_pilot"
dir.create(output, recursive = TRUE, showWarnings = FALSE)
apps <- data.frame(
  app_id = c("jp.ne.ibis.ibispaintx.app", "com.duolingo", "com.ibotta.android"),
  title = c("ibis Paint X", "Duolingo: Learn Languages", "Ibotta: Save & Earn Cash Back"),
  run = c("art_design_us_2026-10-21", "education_us_remaining_2026-10-21",
          "shopping_us_remaining_2026-10-21"),
  prefix = c("IBIS", "DUO", "IBOTTA"), stringsAsFactors = FALSE)

read_capped_reviews <- function(app_id, run) {
  connection <- dbConnect(SQLite(), file.path("data/interim/play_store", run, "collection.sqlite"),
                          flags = SQLITE_RO)
  on.exit(dbDisconnect(connection))
  rows <- dbGetQuery(connection, paste(
    "SELECT review_id, collected_at, payload FROM reviews WHERE app_id = ?",
    "ORDER BY julianday(json_extract(payload,'$.at')) IS NULL,",
    "julianday(json_extract(payload,'$.at')) DESC, review_id COLLATE BINARY ASC LIMIT 5000"),
    params = list(app_id))
  details <- lapply(rows$payload, fromJSON, simplifyVector = FALSE)
  field <- function(key, fallback) vapply(details, function(x) {
    if (is.null(x[[key]])) fallback else x[[key]]
  }, fallback)
  data.frame(review_id = rows$review_id, collected_at = rows$collected_at,
             score = field("score", NA_real_), review_date = field("at", NA_character_),
             text = field("content", NA_character_), stringsAsFactors = FALSE)
}

sample_by_score <- function(rows, per_score = 10L) {
  eligible <- !is.na(rows$text) & nzchar(trimws(rows$text))
  strata <- ifelse(is.na(rows$score), "missing", as.character(rows$score))
  selected <- unlist(lapply(sort(unique(strata[eligible])), function(score) {
    indices <- which(eligible & strata == score)
    indices[sample.int(length(indices), min(per_score, length(indices)))]
  }), use.names = FALSE)
  list(sample = rows[selected, , drop = FALSE], strata = strata,
       eligible = eligible, selected = selected)
}

set.seed(5168)
samples <- list()
counts <- list()
coverage <- list()
for (i in seq_len(nrow(apps))) {
  source <- read_capped_reviews(apps$app_id[i], apps$run[i])
  stopifnot(nrow(source) == 5000)
  picked <- sample_by_score(source)
  dated <- source$review_date[!is.na(source$review_date)]
  coverage[[i]] <- data.frame(app_id = apps$app_id[i], app_title = apps$title[i],
                              retained_reviews = nrow(source),
                              nonempty_reviews = sum(picked$eligible),
                              earliest_retained_review = min(dated),
                              latest_retained_review = max(dated))
  sampled <- picked$sample
  sampled$sample_id <- sprintf("%s_%03d", apps$prefix[i], seq_len(nrow(sampled)))
  sampled$app_id <- apps$app_id[i]
  sampled$app_title <- apps$title[i]
  samples[[i]] <- sampled[, c("sample_id", "app_id", "app_title", "review_id", "score",
                              "review_date", "collected_at", "text")]
  counts[[i]] <- do.call(rbind, lapply(sort(unique(picked$strata)), function(score) {
    data.frame(app_id = apps$app_id[i], score_stratum = score,
               retained_reviews = sum(picked$strata == score),
               nonempty_reviews = sum(picked$strata == score & picked$eligible),
               sampled_reviews = sum(picked$strata[picked$selected] == score))
  }))
}
reviews <- do.call(rbind, samples)
write.csv(do.call(rbind, counts), file.path(output, "sampling_counts.csv"), row.names = FALSE)
write.csv(do.call(rbind, coverage), file.path(output, "app_review_coverage.csv"), row.names = FALSE)
json_lines <- vapply(seq_len(nrow(reviews)), function(i) {
  toJSON(as.list(reviews[i, ]), auto_unbox = TRUE, na = "null", null = "null")
}, character(1))
writeLines(json_lines, file.path(output, "sample_reviews.jsonl"), useBytes = TRUE)
for (title in apps$title) {
  selected <- reviews[reviews$app_title == title, ]
  app_id <- selected$app_id[1]
  text <- unlist(lapply(seq_len(nrow(selected)), function(i) {
    c(sprintf("[%s] score=%s date=%s review_id=%s", selected$sample_id[i],
              selected$score[i], selected$review_date[i], selected$review_id[i]), selected$text[i], "")
  }))
  writeLines(text, file.path(output, paste0(app_id, ".txt")), useBytes = TRUE)
}
write_json(list(seed = 5168, per_score_target = 10, apps = apps, reviews_sampled = nrow(reviews),
                selection = "Up to 10 random nonempty reviews per observed rating stratum, within each app's newest 5000 collected reviews.",
                limitation = "Balanced by rating for discovering themes; unweighted theme frequencies are not app-level prevalence estimates.",
                sources_modified = FALSE), file.path(output, "sampling_method.json"),
           pretty = TRUE, auto_unbox = TRUE)
cat("Sampled", nrow(reviews), "reviews across", nrow(apps), "apps.\n")

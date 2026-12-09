# Uniform random review positions within each app; nested samples are possible.
library(data.table)
library(jsonlite)
output <- "data/interim/review_feature_extraction/v1"
dir.create(output, recursive = TRUE, showWarnings = FALSE)
apps <- fread("data/processed/play_store_capped_5000/v1/apps.csv",
              select = c("app_id", "title", "category", "source_run", "retained_review_count"),
              colClasses = "character", na.strings = NULL, encoding = "UTF-8", showProgress = FALSE)
apps[, retained_reviews := as.integer(retained_review_count)]
apps[, retained_review_count := NULL]
setorder(apps, app_id)
stopifnot(nrow(apps) == 28856, !anyDuplicated(apps$app_id), sum(apps$retained_reviews) == 30375544)
set.seed(51682026)
pool_cap <- 200L
samples <- lapply(seq_len(nrow(apps)), function(i) {
  n <- apps$retained_reviews[i]
  if (n == 0) return(NULL)
  positions <- sample.int(n, min(n, pool_cap), replace = FALSE)
  data.table(app_id = apps$app_id[i], position = positions, sample_rank = seq_along(positions))
})
positions <- rbindlist(samples)
stopifnot(nrow(positions) == sum(pmin(apps$retained_reviews, pool_cap)))
fwrite(positions, file.path(output, "sample_positions.csv"))
fwrite(apps, file.path(output, "apps.csv"))
sizes <- data.frame(max_per_app = c(10L, 25L, 50L, 100L, 200L, 500L, 5000L))
sizes$reviews <- vapply(sizes$max_per_app, function(cap) sum(pmin(cap, apps$retained_reviews)), numeric(1))
fwrite(sizes, file.path(output, "coverage_options.csv"))
write_json(list(seed = 51682026, rng = RNGkind(), apps = nrow(apps),
                retained_reviews = sum(apps$retained_reviews), pool_cap = pool_cap,
                pool_reviews = nrow(positions), selection = "Simple random sample without replacement of positions within each app's retained reviews; independent of stars/text.",
                nested_selection = "A final max-per-app cap uses sample_rank <= cap; rank is random selection order.",
                source = "data/processed/play_store_capped_5000/v1/reviews.jsonl"),
           file.path(output, "sampling.json"), pretty = TRUE, auto_unbox = TRUE)
cat("Prepared", nrow(positions), "random review positions for", nrow(apps), "apps.\n")

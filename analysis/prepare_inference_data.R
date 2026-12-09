# Read selected columns from the multiline UTF-8 app listing export.
read_listing_fields <- function(path, numeric_fields, text_fields = "app_id") {
  fields <- names(read.csv(path, nrows = 0, check.names = FALSE, encoding = "UTF-8"))
  fields <- sub("^\ufeff", "", fields, useBytes = TRUE)
  stopifnot(all(c(text_fields, numeric_fields) %in% fields))
  classes <- setNames(rep("NULL", length(fields)), fields)
  classes[text_fields] <- "character"
  classes[numeric_fields] <- "numeric"
  selected <- read.csv(path, colClasses = unname(classes), encoding = "UTF-8",
                       check.names = FALSE)
  names(selected) <- fields[classes != "NULL"]
  selected
}

# Match the complete releases before selecting apps with collected reviews.
read_reviewed_apps <- function(numeric_fields, text_fields = "app_id",
                               bundle = "data/processed/app_analysis_bundle/v1") {
  apps <- read_listing_fields(file.path(bundle, "apps_metadata.csv"),
                             unique(c("retained_review_count", numeric_fields)), text_fields)
  reviews <- read.csv(file.path(bundle, "apps_review_features.csv"),
                      colClasses = c(app_id = "character"))
  stopifnot(!anyNA(apps$app_id), !anyNA(reviews$app_id), !anyDuplicated(apps$app_id),
            !anyDuplicated(reviews$app_id), setequal(apps$app_id, reviews$app_id))
  apps <- subset(apps, retained_review_count > 0)
  topics <- setdiff(names(reviews), "app_id")
  scores <- reviews[match(apps$app_id, reviews$app_id), topics, drop = FALSE]
  stopifnot(length(topics) == 14, all(vapply(scores, is.numeric, logical(1))))
  list(listings = apps, scores = scores)
}

valid_stars <- function(stars) {
  !is.na(stars) & stars >= 1 & stars <= 5
}

fill_stars <- function(stars) {
  available <- valid_stars(stars)
  stopifnot(any(available))
  stars[!available] <- mean(stars[available])
  stars
}

fill_review_scores <- function(scores) {
  observed <- as.data.frame(lapply(scores, function(x) as.integer(!is.na(x))))
  names(observed) <- paste0(names(scores), "_observed")
  scores[is.na(scores)] <- 0
  cbind(scores, observed)
}

prepare_inference_data <- function() {
  cohort <- read_reviewed_apps(c("realInstalls", "score"),
                               c("app_id", "charted_top_200", "genre", "contentRating"))
  apps <- cohort$listings
  stopifnot(all(apps$charted_top_200 %in% c("True", "False")))
  listing <- data.frame(app_id = apps$app_id,
                        charted_top_200 = as.integer(apps$charted_top_200 == "True"),
                        genre = apps$genre, content_rating = apps$contentRating,
                        log_installs = log1p(apps$realInstalls), star_score = apps$score)
  listing$rating_unavailable <- as.integer(!valid_stars(apps$score))
  listing$star_score <- fill_stars(apps$score)

  inference <- cbind(listing, fill_review_scores(cohort$scores))

  out <- "data/processed/app_inference"
  dir.create(out, recursive = TRUE, showWarnings = FALSE)
  write.csv(inference, file.path(out, "apps.csv"), row.names = FALSE, na = "")
  message(nrow(inference), " apps, ", sum(is.na(cohort$scores)), " review scores filled with zero.")
}

if (sys.nframe() == 0L) prepare_inference_data()

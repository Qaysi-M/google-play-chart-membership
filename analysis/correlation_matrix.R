library(ggplot2)
source("analysis/prepare_inference_data.R")

listing_review_features <- function(cohort) {
  apps <- cohort$listings
  topics <- cohort$scores

  # A listing without a valid 1-to-5 star average has no observed star score.
  apps$score[!valid_stars(apps$score)] <- NA_real_
  listing <- data.frame(log_installs = log1p(apps$realInstalls),
                        log_ratings = log1p(apps$ratings),
                        log_reviews = log1p(apps$reviews),
                        star_score = apps$score)
  cbind(listing, topics)
}

feature_correlations <- function(features, out, matrix_file, counts_file) {
  correlations <- cor(features, use = "pairwise.complete.obs")
  counts <- crossprod(!is.na(as.matrix(features)))
  stopifnot(all(is.finite(correlations)), isSymmetric(correlations),
            all(diag(counts) == colSums(!is.na(features))))
  write.csv(correlations, file.path(out, matrix_file))
  write.csv(counts, file.path(out, counts_file))
  correlations
}

plot_correlations <- function(correlations, features, topics, out) {
  labels <- c("Installs (log)", "Rating count (log)", "Review count (log)", "Star rating",
              tools::toTitleCase(gsub("_", " ", topics)))
  cells <- as.data.frame(as.table(correlations), responseName = "r")
  names(cells)[1:2] <- c("row", "column")
  cells <- subset(cells, as.integer(row) >= as.integer(column))
  cells$row <- factor(cells$row, levels = rev(names(features)))
  heatmap <- ggplot(cells, aes(column, row, fill = r)) +
    geom_tile(color = "white", linewidth = 0.35) +
    geom_text(aes(label = sprintf("%.2f", r), color = abs(r) >= 0.70), size = 2.7) +
    scale_color_manual(values = c("FALSE" = "#202020", "TRUE" = "white"), guide = "none") +
    scale_fill_gradient2(low = "#a33b19", mid = "#fafafa", high = "#225c83",
                         limits = c(-1, 1), name = "Pearson r") +
    scale_x_discrete(labels = setNames(labels, names(features))) +
    scale_y_discrete(labels = setNames(labels, names(features))) +
    coord_fixed() +
    labs(title = "Correlations among Google Play listing and review features",
         subtitle = sprintf("%s apps with retained reviews. Each cell uses apps observed on both features.",
                            format(nrow(features), big.mark = ",")),
         x = NULL, y = NULL,
         caption = "Counts use log(1 + count). Review features use the app's mean assessed opinion.") +
    theme_minimal(base_size = 10) +
    theme(panel.grid = element_blank(), axis.text.x = element_text(angle = 50, hjust = 1),
          legend.position = "top", legend.justification = "left",
          plot.title = element_text(face = "bold"), plot.caption = element_text(hjust = 0))
  ggsave(file.path(out, "correlation_matrix.pdf"), heatmap, width = 11, height = 10)
}

pooled_r <- function(s) {
  (s["xy"] - s["x"]*s["y"]/s["n"]) /
    sqrt((s["xx"] - s["x"]^2/s["n"]) * (s["yy"] - s["y"]^2/s["n"]))
}

summarize_sentiment <- function(apps, cluster) {
  x <- apps$star_score
  y <- apps$overall_sentiment
  stopifnot(!anyNA(cluster), all(nzchar(cluster)),
            all(complete.cases(x, y)))
  print(cor.test(x, y, method = "pearson"))

  # Resample whole developers; pooled moments give the app-level correlation.
  totals <- rowsum(cbind(n = 1, x, y, xx = x^2, yy = y^2, xy = x*y), cluster)
  stopifnot(abs(pooled_r(colSums(totals)) - cor(x, y)) < 1e-10)
  set.seed(5168)
  boot <- replicate(4000, {
    ids <- sample.int(nrow(totals), replace = TRUE)
    pooled_r(colSums(totals[ids, , drop = FALSE]))
  })
  cat(nrow(apps), "apps and", nrow(totals), "developers\n")
  print(quantile(boot, c(.025, .975)))
  print(aggregate(cbind(star_score, overall_sentiment) ~ charted_top_200, apps, mean))
}

run_eda <- function() {
  out <- "analysis/correlations"
  cohort <- read_reviewed_apps(c("realInstalls", "ratings", "reviews", "score"),
                               c("app_id", "developerId", "charted_top_200"))
  features <- listing_review_features(cohort)
  topics <- names(cohort$scores)
  dir.create(out, recursive = TRUE, showWarnings = FALSE)

  correlations <- feature_correlations(features, out, "correlation_matrix.csv", "pairwise_app_counts.csv")
  filled <- features
  filled$star_score <- fill_stars(features$star_score)
  filled[topics] <- fill_review_scores(cohort$scores)[topics]
  feature_correlations(filled, out, "correlation_matrix_after_fill.csv", "pairwise_counts_after_fill.csv")
  retained <- c("log_installs", "star_score", topics)
  write.csv(correlations[retained, retained], file.path(out, "retained_predictor_matrix.csv"))

  plot_correlations(correlations, features, topics, out)

  observed <- complete.cases(features[c("star_score", "overall_sentiment")])
  apps <- features[observed, c("star_score", "overall_sentiment")]
  apps$charted_top_200 <- as.integer(cohort$listings$charted_top_200[observed] == "True")
  summarize_sentiment(apps, cohort$listings$developerId[observed])
}

if (sys.nframe() == 0L) run_eda()

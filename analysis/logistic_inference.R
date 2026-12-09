# Run from the project root after analysis/prepare_inference_data.R.
source("analysis/prepare_inference_data.R")
library(splines)

fit_model <- function(data, predictors, rating_knots) {
  model <- glm(reformulate(predictors, response = "charted_top_200"),
               data = data, family = binomial(), na.action = na.fail)
  stopifnot(model$converged, !model$boundary, model$rank == length(coef(model)),
            all(is.finite(coef(model))))
  covariance <- sandwich::vcovCL(model, cluster = data$developer, type = "HC1")
  stopifnot(all(is.finite(covariance)), all(diag(covariance) > 0))
  list(model = model, covariance = covariance)
}

estimate_table <- function(fit) {
  beta <- coef(fit$model)
  se <- sqrt(diag(fit$covariance))
  data.frame(term = names(beta), log_odds = unname(beta), robust_se = unname(se),
             odds_ratio = unname(exp(beta)), lower_95 = unname(exp(beta - qnorm(.975) * se)),
             upper_95 = unname(exp(beta + qnorm(.975) * se)),
             p_value = unname(2 * pnorm(-abs(beta / se))))
}

joint_test <- function(fit, terms) {
  beta <- coef(fit$model)[terms]
  covariance <- fit$covariance[terms, terms, drop = FALSE]
  statistic <- drop(crossprod(beta, solve(covariance, beta)))
  data.frame(chisq = statistic, df = length(terms),
             p_value = pchisq(statistic, length(terms), lower.tail = FALSE))
}

# Compare two predictor values with all other fields held fixed.
model_contrast <- function(fit, reference_app, label, field, values) {
  pair <- reference_app[c(1, 1), , drop = FALSE]
  pair$rating_unavailable <- 0L
  pair$overall_sentiment_observed <- 1L
  pair[[field]] <- values
  design <- model.matrix(delete.response(terms(fit$model)), pair,
                         contrasts.arg = fit$model$contrasts)
  delta <- design[2, ] - design[1, ]
  effect <- sum(delta * coef(fit$model))
  se <- sqrt(drop(crossprod(delta, fit$covariance %*% delta)))
  data.frame(comparison = label, odds_ratio = exp(effect),
             lower_95 = exp(effect - qnorm(.975) * se), upper_95 = exp(effect + qnorm(.975) * se))
}

read_inference_apps <- function() {
  apps <- read.csv("data/processed/app_inference/apps.csv", na.strings = c("", "NA"))
  developers <- read_listing_fields("data/processed/app_analysis_bundle/v1/apps_metadata.csv",
                                    numeric_fields = character(), text_fields = c("app_id", "developerId"))
  stopifnot(!anyDuplicated(apps$app_id), !anyDuplicated(developers$app_id))
  apps$developer <- developers$developerId[match(apps$app_id, developers$app_id)]
  stopifnot(all(complete.cases(apps)), all(nzchar(apps$developer)),
            all(apps$charted_top_200 %in% 0:1))
  apps$genre <- relevel(factor(apps$genre), ref = "Art & Design")
  apps$content_rating <- relevel(factor(apps$content_rating), ref = "Everyone")
  apps
}

review_estimates <- function(full, rated_fit, topics) {
  review <- full[match(topics, full$term), ]
  review$p_holm <- p.adjust(review$p_value, method = "holm")

  rated_estimates <- estimate_table(rated_fit)
  review$rated_only_or <- rated_estimates$odds_ratio[match(topics, rated_estimates$term)]
  review[order(review$p_value), ]
}

test_listing_terms <- function(fit, controls) {
  design <- model.matrix(fit$model)
  do.call(rbind, lapply(controls, function(term) {
    term_id <- match(term, attr(terms(fit$model), "term.labels"))
    coefficients <- colnames(design)[attr(design, "assign") == term_id]
    stopifnot(length(coefficients) > 0)
    data.frame(term = term, joint_test(fit, coefficients))
  }))
}

plot_review_effects <- function(review, out) {
  plot_data <- review[order(review$odds_ratio), ]
  y <- seq_len(nrow(plot_data))
  tick_marks <- c(0.5, 0.6, 0.8, 1, 1.2, 1.3)
  pdf(file.path(out, "review_odds_ratios.pdf"), width = 8, height = 6)
  par(mar = c(4.8, 12.2, 3, 1))
  plot(plot_data$odds_ratio, y, type = "n", log = "x", axes = FALSE, xlim = range(tick_marks),
       xlab = "Adjusted odds ratio for a 0.5-point higher review score", ylab = "",
       main = "Review scores and Google Play chart membership")
  axis(1, at = tick_marks, labels = tick_marks)
  axis(2, at = y, labels = tools::toTitleCase(gsub("_", " ", plot_data$term)),
       las = 2, tick = FALSE, cex.axis = .85)
  abline(v = 1, col = "grey55", lty = 2)
  segments(plot_data$lower_95, y, plot_data$upper_95, y, lwd = 2, col = "#3b6079")
  points(plot_data$odds_ratio, y, pch = 19, col = "#1e4058")
  mtext("Bars show pointwise 95% confidence intervals clustered by developer.", 1,
        line = 3.5, cex = .78)
  invisible(dev.off())
}

run_inference <- function(apps, out) {
  indicators <- grep("_observed$", names(apps), value = TRUE)
  topics <- sub("_observed$", "", indicators)
  stopifnot(length(topics) == 14, all(topics %in% names(apps)))

  # A unit change in a rescaled score corresponds to +0.5 on the original scale.
  apps[topics] <- lapply(apps[topics], function(x) x / 0.5)
  rating_knots <- quantile(apps$star_score[apps$rating_unavailable == 0], c(1/3, 2/3))
  controls <- c("genre", "content_rating", "ns(log_installs, df = 3)",
                "ns(star_score, knots = rating_knots)", "rating_unavailable")

  fit <- fit_model(apps, c(controls, topics, indicators), rating_knots)
  full <- estimate_table(fit)
  # Check the review associations when only apps with an observed rating contribute.
  rated <- subset(apps, rating_unavailable == 0)
  rated_fit <- fit_model(rated, c(setdiff(controls, "rating_unavailable"), topics, indicators), rating_knots)
  review <- review_estimates(full, rated_fit, topics)
  joint <- joint_test(fit, topics)
  listing_tests <- test_listing_terms(fit, controls)

  reference_app <- apps[1, , drop = FALSE]
  star_contrast <- function(fit) {
    model_contrast(fit, reference_app, "4.5 vs 4.0 observed stars", "star_score", c(4, 4.5))
  }
  sentiment_contrast <- function(fit) {
    model_contrast(fit, reference_app, "+0.5 observed sentiment", "overall_sentiment", c(0, 1))
  }
  listing_effects <- rbind(model_contrast(fit, reference_app, "200,000 vs 100,000 installs", "log_installs",
                                          log1p(c(100000, 200000))), star_contrast(fit))

  # Primary omissions drop the feature and its indicator. Score-only omissions
  # distinguish the contribution of the measured value from its availability.
  predictors <- c(controls, topics, indicators)
  star_term <- "ns(star_score, knots = rating_knots)"
  omission_model <- function(omit) fit_model(apps, setdiff(predictors, omit), rating_knots)
  omissions <- rbind(
    data.frame(model = "Full", rbind(sentiment_contrast(fit), star_contrast(fit))),
    data.frame(model = "Without rating and its indicator",
               sentiment_contrast(omission_model(c(star_term, "rating_unavailable")))),
    data.frame(model = "Without sentiment and its indicator",
               star_contrast(omission_model(c("overall_sentiment", "overall_sentiment_observed")))),
    data.frame(model = "Without rating, retaining its indicator",
               sentiment_contrast(omission_model(star_term))),
    data.frame(model = "Without sentiment, retaining its indicator",
               star_contrast(omission_model("overall_sentiment")))
  )

  dir.create(out, showWarnings = FALSE, recursive = TRUE)
  write.csv(full, file.path(out, "all_coefficients.csv"), row.names = FALSE)
  write.csv(review, file.path(out, "review_effects.csv"), row.names = FALSE)
  write.csv(joint, file.path(out, "joint_review_score_test.csv"), row.names = FALSE)
  write.csv(listing_tests, file.path(out, "listing_feature_tests.csv"), row.names = FALSE)
  write.csv(listing_effects, file.path(out, "listing_contrasts.csv"), row.names = FALSE)
  write.csv(omissions, file.path(out, "rating_sentiment_refits.csv"), row.names = FALSE)
  
  plot_review_effects(review, out)
  cat(nobs(fit$model), "apps;", sum(apps$charted_top_200), "charted;",
      length(unique(apps$developer)), "developer clusters;", nobs(rated_fit$model),
      "apps in rated-only sensitivity analysis.\n")
  print(joint)
  print(listing_effects)
  print(review[c("term", "odds_ratio", "lower_95", "upper_95", "p_holm", "rated_only_or")],
        digits = 4, row.names = FALSE)
}

if (sys.nframe() == 0L) run_inference(read_inference_apps(), "analysis/logistic_inference")

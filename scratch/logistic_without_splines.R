# Compare ordinary slopes for log installs and stars with the published spline model.
source("analysis/compare_prediction_models.R")
out <- "analysis/prediction"
apps <- read.csv("data/processed/app_inference/apps.csv", na.strings = c("", "NA"))
inputs <- prediction_inputs(apps, read.csv(file.path(out, "split_assignments.csv")))
x <- inputs$x
y <- inputs$y
train <- inputs$train
fold <- inputs$fold
train_x <- x[train, ]
train_y <- y[train]

fit_linear_terms <- function(inputs, outcome) {
  star_mean <- mean(inputs$star_score, na.rm = TRUE)
  inputs$star_score[is.na(inputs$star_score)] <- star_mean
  model <- glm(outcome ~ ., data = inputs, family = binomial(), na.action = na.fail)
  stopifnot(model$converged, !anyNA(coef(model)))
  list(model = model, star_mean = star_mean)
}

score_apps <- function(fit, inputs) {
  inputs$star_score[is.na(inputs$star_score)] <- fit$star_mean
  predict(fit$model, newdata = inputs, type = "response")
}

cv_scores <- numeric(length(train_y))
for (k in sort(unique(fold))) {
  valid <- fold == k
  fit <- fit_linear_terms(train_x[!valid, ], train_y[!valid])
  cv_scores[valid] <- score_apps(fit, train_x[valid, ])
}
tuning <- summarize_validation(train_y, data.frame(linear = cv_scores), fold)
test_scores <- score_apps(fit_linear_terms(train_x, train_y), x[!train, ])
metrics <- test_metrics(y[!train], test_scores, tuning$threshold)
reported <- subset(read.csv(file.path(out, "test_performance.csv")), model == "Logistic")
print(rbind(splines = unlist(reported[c("validation_f1","threshold","precision","recall","f1")], use.names = TRUE),
            ordinary_slopes = c(unlist(tuning[c("validation_f1","threshold")]), metrics[c("precision","recall","f1")])))

beta <- coef(fit_linear_terms(x, y)$model)
print(c(stars_4_to_4.5 = unname(exp(.5 * beta["star_score"])),
        installs_100k_to_200k = unname(exp(diff(log1p(c(100000, 200000))) * beta["log_installs"])),
        sentiment_half_point = unname(exp(.5 * beta["overall_sentiment"]))))

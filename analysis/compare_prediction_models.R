source("analysis/lib/prediction_models.R")
source("analysis/lib/prediction_metrics.R")

split_apps <- function(apps) {
  apps <- apps[order(apps$app_id, method = "radix"), ]
  stopifnot(!anyDuplicated(apps$app_id), all(apps$charted_top_200 %in% 0:1))
  set.seed(5168)
  assignments <- data.frame(app_id = apps$app_id, split = "train", cv_fold = NA_integer_)
  for (ids in split(seq_len(nrow(apps)), apps$charted_top_200)) {
    shuffled <- ids[sample.int(length(ids))]
    test <- seq_along(shuffled) <= round(0.20 * length(ids))
    assignments$split[shuffled[test]] <- "test"
    assignments$cv_fold[shuffled[!test]] <- rep_len(sample.int(5), sum(!test))
  }
  stopifnot(all(is.na(assignments$cv_fold) == (assignments$split == "test")),
            all(table(assignments$cv_fold, apps$charted_top_200) > 0))
  assignments
}

prediction_inputs <- function(apps, assignments) {
  stopifnot(!anyDuplicated(apps$app_id), !anyDuplicated(assignments$app_id),
            setequal(apps$app_id, assignments$app_id), all(complete.cases(apps)))
  assignments <- assignments[match(apps$app_id, assignments$app_id), ]
  train <- assignments$split == "train"
  stopifnot(all(!is.na(assignments$cv_fold) == train))
  # Discard the inference-stage fill before partitioning.
  apps$star_score[apps$rating_unavailable == 1] <- NA_real_
  x <- apps[setdiff(names(apps), c("app_id", "charted_top_200"))]
  y <- apps$charted_top_200
  list(x = x, y = y, train = train, fold = assignments$cv_fold[train])
}

prediction_grid <- function() {
  linear_costs <- c(0.001, 0.01, 0.1, 0.5, 2, 10)
  linear_settings <- data.frame(model = "SVM", value = linear_costs,
                                id = paste0("linear_svm_", linear_costs))
  mtry_grid <- seq(8L, 64L, by = 8L)
  rbind(data.frame(model = "Logistic", value = NA_real_, id = "logistic"),
        data.frame(model = "Forest", value = mtry_grid, id = paste0("forest_", mtry_grid)),
        linear_settings)
}

fit_fold <- function(k, train_x, train_y, fold, settings) {
  valid <- fold == k
  scores <- predict_models(train_x[!valid, ], train_y[!valid], train_x[valid, ],
                           settings, seed = 5168 + k)
  data.frame(row = which(valid), scores, check.names = FALSE)
}

cross_validate <- function(train_x, train_y, fold, settings) {
  workers <- parallel::makeCluster(3)
  on.exit(parallel::stopCluster(workers))
  parallel::clusterEvalQ(workers, source("analysis/lib/prediction_models.R"))
  do.call(rbind, parallel::parLapplyLB(workers, sort(unique(fold)), fit_fold,
                                      train_x = train_x, train_y = train_y, fold = fold,
                                      settings = settings))
}

compare_models <- function(apps, out, settings = prediction_grid()) {
  dir.create(out, recursive = TRUE, showWarnings = FALSE)
  assignments <- split_apps(apps)
  write.csv(assignments, file.path(out, "split_assignments.csv"), row.names = FALSE, na = "")
  inputs <- prediction_inputs(apps, assignments)
  train <- inputs$train
  train_x <- inputs$x[train, ]
  train_y <- inputs$y[train]
  fold <- inputs$fold
  cv <- cross_validate(train_x, train_y, fold, settings)
  cv <- cv[order(cv$row), ]
  stopifnot(identical(cv$row, seq_along(train_y)))
  settings <- cbind(settings, summarize_validation(train_y, cv[settings$id], fold))
  best <- do.call(rbind, lapply(split(settings, settings$model), function(s) {
    s[which.max(s$validation_f1), ]
  }))

  score <- predict_models(train_x, train_y, inputs$x[!train, ], best, seed = 6168)
  test_y <- inputs$y[!train]
  performance <- cbind(best, t(mapply(function(id, threshold) test_metrics(test_y, score[[id]], threshold),
                                      best$id, best$threshold)))
  write.csv(performance, file.path(out, "test_performance.csv"), row.names = FALSE, na = "")
  write.csv(settings, file.path(out, "cv_tuning.csv"), row.names = FALSE, na = "")
  write.csv(data.frame(app_id = apps$app_id[!train], charted = test_y, score),
            file.path(out, "test_scores.csv"), row.names = FALSE)
  print(performance)
  summarize_test_scores(out)
}

if (sys.nframe() == 0L) {
  apps <- read.csv("data/processed/app_inference/apps.csv", na.strings = c("", "NA"))
  compare_models(apps, "analysis/prediction")
}

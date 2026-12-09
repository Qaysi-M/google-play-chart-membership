# All preprocessing estimates come from the fitting partition.
prepare_partition <- function(training, assessment, categories) {
  stars <- training$star_score
  observed <- stars[!is.na(stars)]
  star_mean <- mean(observed)
  training$star_score[is.na(stars)] <- star_mean
  assessment$star_score[is.na(assessment$star_score)] <- star_mean
  for (field in categories) {
    training[[field]] <- factor(training[[field]])
    assessment[[field]] <- factor(assessment[[field]], levels = levels(training[[field]]))
    stopifnot(!anyNA(assessment[[field]]))
  }
  list(training = training, assessment = assessment,
       rating_knots = quantile(observed, c(1/3, 2/3)))
}

logistic_scores <- function(training, outcome, assessment, rating_knots) {
  predictors <- c(setdiff(names(training), c("log_installs", "star_score")),
                  "splines::ns(log_installs, df = 3)",
                  "splines::ns(star_score, knots = rating_knots)")
  model <- glm(reformulate(predictors, response = "outcome"), data = training,
               family = binomial(), na.action = na.fail)
  stopifnot(model$converged, !model$boundary, !anyNA(coef(model)))
  unname(predict(model, assessment, type = "response"))
}

forest_scores <- function(training, classes, assessment, mtry, seed) {
  set.seed(seed)
  forest <- randomForest::randomForest(training, classes, ntree = 300, mtry = mtry, nodesize = 5)
  predict(forest, assessment, type = "prob")[, "charted"]
}

svm_scores <- function(training, classes, assessment, cost) {
  model <- e1071::svm(training, classes, kernel = "linear", scale = FALSE,
                      cost = cost, cachesize = 192, fitted = FALSE)
  result <- predict(model, assessment, decision.values = TRUE)
  margin <- attr(result, "decision.values")[, 1]
  if (model$levels[model$labels[1]] != "charted") margin <- -margin
  stopifnot(all((margin > 0) == (result == "charted") | margin == 0))
  margin
}

predict_models <- function(training, outcome, assessment, grid, seed) {
  categories <- c("genre", "content_rating")
  topics <- sub("_observed$", "", grep("_observed$", names(training), value = TRUE))
  continuous <- c("log_installs", "star_score", topics)
  partition <- prepare_partition(training, assessment, categories)
  training <- partition$training
  assessment <- partition$assessment
  scores <- list()
  if ("Logistic" %in% grid$model) {
    scores$logistic <- logistic_scores(training, outcome, assessment, partition$rating_knots)
  }
  encoding <- lapply(training[categories], function(v) contrasts(v, contrasts = FALSE))
  train_matrix <- model.matrix(~ . - 1, training, contrasts.arg = encoding)
  test_matrix <- model.matrix(~ . - 1, assessment, contrasts.arg = encoding)
  stopifnot(identical(colnames(train_matrix), colnames(test_matrix)))
  classes <- factor(outcome, levels = 0:1, labels = c("uncharted", "charted"))

  for (i in which(grid$model == "Forest")) {
    scores[[grid$id[i]]] <- forest_scores(train_matrix, classes, test_matrix, grid$value[i], seed)
  }
  if ("SVM" %in% grid$model) {
    center <- colMeans(train_matrix[, continuous])
    spread <- apply(train_matrix[, continuous], 2, sd)
    train_matrix[, continuous] <- scale(train_matrix[, continuous], center, spread)
    test_matrix[, continuous] <- scale(test_matrix[, continuous], center, spread)
    for (i in which(grid$model == "SVM")) {
      scores[[grid$id[i]]] <- svm_scores(train_matrix, classes, test_matrix, grid$value[i])
    }
  }
  scores <- as.data.frame(scores, check.names = FALSE)
  stopifnot(nrow(scores) == nrow(assessment), all(is.finite(as.matrix(scores))))
  scores
}

# Average precision integrates the stepwise precision-recall curve at distinct scores.
rank_curve <- function(y, score) {
  ord <- order(score, decreasing = TRUE)
  last <- !duplicated(score[ord], fromLast = TRUE)
  tp <- cumsum(y[ord])[last]
  positive <- which(last)
  precision <- tp / positive
  recall <- tp / sum(y)
  data.frame(threshold = score[ord][last], precision, recall,
             f1 = 2 * tp / (sum(y) + positive))
}
average_precision <- function(y, score) {
  curve <- rank_curve(y, score)
  sum(diff(c(0, curve$recall)) * curve$precision)
}

summarize_validation <- function(y, scores, fold) {
  by_fold <- split(seq_along(y), fold)
  do.call(rbind, lapply(scores, function(s) {
    ap <- vapply(by_fold, function(i) average_precision(y[i], s[i]), numeric(1))
    curve <- rank_curve(y, s)
    best <- which.max(curve$f1)
    data.frame(mean_fold_ap = mean(ap), validation_f1 = curve$f1[best],
               threshold = curve$threshold[best])
  }))
}

test_metrics <- function(truth, score, threshold) {
  pos <- score >= threshold
  tp <- sum(pos & truth == 1)
  n1 <- sum(truth)
  n0 <- length(truth) - n1
  roc_auc <- (sum(rank(score)[truth == 1]) - n1*(n1+1)/2) / (n0*n1)
  c(average_precision = average_precision(truth, score), roc_auc = roc_auc,
    precision = tp/sum(pos), recall = tp/n1, f1 = 2*tp/(sum(pos) + n1),
    accuracy = mean(pos == truth), tp = tp, fp = sum(pos)-tp, fn = n1-tp, tn = n0-sum(pos)+tp)
}

plot_test_curves <- function(y, scores, results, out) {
  model_names <- c(Forest = "Random forest", Logistic = "Logistic regression", SVM = "Linear SVM")
  colors <- c(Forest = "#16765d", Logistic = "#9a402f", SVM = "#324e95")
  pdf(file.path(out, "precision_recall.pdf"), width = 8, height = 5.6)
  par(mar = c(4.7, 4.5, 3, 1))
  plot(NA, xlim = c(0, 1), ylim = c(0, 1), xaxs = "i", yaxs = "i",
       xlab = "Recall (share of charted apps identified)",
       ylab = "Precision (charted share of flagged apps)", main = "Predicting Google Play chart membership")
  abline(h = mean(y), col = "grey45", lty = 2)
  for (i in seq_len(nrow(results))) {
    curve <- rank_curve(y, scores[[results$id[i]]])
    lines(c(0, curve$recall), c(curve$precision[1], curve$precision),
          col = colors[results$model[i]], type = "S", lwd = 1.5)
  }
  legend("bottomleft", inset = 0.025,
         legend = c(sprintf("%s   AP %.3f", model_names[results$model], results$average_precision),
                    sprintf("Charted share   %.3f", mean(y))),
         col = c(colors[results$model], "grey45"), lty = c(rep(1, nrow(results)), 2),
         lwd = 1.5, cex = .88, bg = "white")
  invisible(dev.off())
}

paired_ap_intervals <- function(y, scores, results) {
  # Paired app-level bootstrap, preserving the test set's class counts.
  set.seed(5169)
  positive <- which(y == 1)
  negative <- which(y == 0)
  samples <- replicate(1500, {
    idx <- c(sample(positive, replace = TRUE), sample(negative, replace = TRUE))
    vapply(results$id, function(id) average_precision(y[idx], scores[[id]][idx]), numeric(1))
  })
  names_by_id <- setNames(results$model, results$id)
  comparisons <- combn(results$id, 2, simplify = FALSE)
  do.call(rbind, lapply(comparisons, function(ids) {
    diff <- samples[ids[1], ] - samples[ids[2], ]
    interval <- unname(quantile(diff, c(0.025, 0.975)))
    point <- results$average_precision[match(ids, results$id)]
    data.frame(model_1 = names_by_id[[ids[1]]], model_2 = names_by_id[[ids[2]]],
               ap_difference = point[1] - point[2], lower_95 = interval[1], upper_95 = interval[2])
  }))
}

summarize_test_scores <- function(out) {
  scores <- read.csv(file.path(out, "test_scores.csv"), check.names = FALSE)
  results <- read.csv(file.path(out, "test_performance.csv"))
  y <- scores$charted

  plot_test_curves(y, scores, results, out)
  intervals <- paired_ap_intervals(y, scores, results)
  write.csv(intervals, file.path(out, "paired_ap_differences.csv"), row.names = FALSE)
  print(intervals)
}

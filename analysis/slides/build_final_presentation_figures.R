# Run from the project root. All figures use saved app-level data and fitted results.
library(ggplot2)
out <- "analysis/final_figures"
dir.create(out, showWarnings = FALSE, recursive = TRUE)
apps <- read.csv("data/processed/app_inference/apps.csv")
effects <- read.csv("analysis/logistic_inference/review_effects.csv")
teal <- "#13796F"
orange <- "#A44932"
ink <- "#24343E"
grey <- "#65747C"
light <- "#E2E8E8"
topic <- c(core_task_quality = "Core task quality", usability = "Usability",
           reliability = "Reliability", performance = "Performance",
           pricing_paywalls = "Pricing / paywalls", advertising = "Advertising",
           notifications_engagement = "Notifications / engagement", account_access = "Account access",
           support = "Support", billing_trust = "Billing trust", content_relevance = "Content relevance",
           ui_design = "Interface design", interface_motion = "Interface motion",
           overall_sentiment = "Overall sentiment")
style <- theme_minimal(base_size = 14, base_family = "Helvetica") +
  theme(panel.grid = element_blank(), axis.title = element_text(color = ink),
        axis.text = element_text(color = ink), plot.margin = margin(6, 8, 4, 4),
        legend.title = element_blank())
save_plot <- function(p, name, w, h) {
  ggsave(file.path(out, paste0(name, ".pdf")), p, width = w, height = h,
         device = "pdf", useDingbats = FALSE, bg = "white")
}

coverage <- colSums(apps[paste0(names(topic), "_observed")]) / nrow(apps)
coverage <- data.frame(label = unname(topic), share = unname(coverage))
coverage <- coverage[order(-coverage$share), ]
coverage$panel <- rep(c("1", "2"), each = 7)
coverage$row <- rep(7:1, 2)
p <- ggplot(coverage, aes(y = row)) +
  geom_segment(aes(x = 0, xend = 1, yend = row), linewidth = 2.6, color = light) +
  geom_segment(aes(x = 0, xend = share, yend = row), linewidth = 2.6, color = teal) +
  geom_text(aes(x = 0, y = row + .29, label = label), hjust = 0, size = 5.1, color = ink) +
  geom_text(aes(x = 1.17, label = sprintf("%.1f%%", 100*share)), hjust = 1,
            size = 4.9, color = ink) +
  facet_wrap(~panel, nrow = 1) + scale_x_continuous(limits = c(0, 1.18)) +
  scale_y_continuous(limits = c(.75, 7.6)) + theme_void() +
  theme(strip.text = element_blank(), panel.spacing = grid::unit(11, "mm"),
        plot.margin = margin(6, 4, 3, 4))
save_plot(p, "coverage", 10, 3.6)

plot_effects <- function(data, name) {
  data <- data[order(data$odds_ratio), ]
  data$label <- factor(unname(topic[data$term]), levels = unname(topic[data$term]))
  data$color <- ifelse(data$p_holm >= .05, grey, ifelse(data$odds_ratio > 1, teal, orange))
  p <- ggplot(data, aes(odds_ratio, label)) +
    geom_vline(xintercept = 1, linetype = "dashed", color = grey) +
    geom_segment(aes(x = lower_95, xend = upper_95, yend = label, color = color), linewidth = 1.2) +
    geom_point(aes(color = color), size = 3.5) + scale_color_identity() +
    geom_text(aes(label = sprintf("%.2f", odds_ratio), x = 1.34), hjust = 1,
              size = 4.0, color = ink) +
    scale_x_log10(limits = c(.50, 1.36), breaks = c(.55,.70,.85,1,1.2),
                  labels = c("0.55","0.70","0.85","1.00","1.20")) +
    labs(x = "Adjusted odds ratio", y = NULL) + style +
    theme(panel.grid.major.x = element_line(color = light), axis.text.y = element_text(size = 13))
  save_plot(p, name, 7.1, if (nrow(data) == 8) 3.65 else 3.25)
}
plot_effects(subset(effects, p_holm < .05), "review_associations")
plot_effects(subset(effects, p_holm >= .05), "other_reviews")

matrix_r <- as.matrix(read.csv("analysis/correlations/correlation_matrix_after_fill.csv",
                               row.names = 1, check.names = FALSE))
labels <- c(log_installs = "Installs (log)", log_ratings = "Ratings count (log)",
            log_reviews = "Review count (log)", star_score = "Average stars", topic)
cells <- as.data.frame(as.table(matrix_r), responseName = "r")
cells$row <- as.integer(cells$Var1)
cells$column <- as.integer(cells$Var2)
cells <- subset(cells, row >= column)
indices <- seq_len(nrow(matrix_r))
p <- ggplot(cells, aes(column, row)) +
  geom_tile(aes(fill = r), color = "white", linewidth = .25) +
  geom_text(aes(label = sprintf("%.2f", r), color = abs(r) >= .67), size = 3.35) +
  scale_fill_gradient2(low = orange, mid = "#F2F4F4", high = teal, limits = c(-1,1)) +
  scale_color_manual(values = c("FALSE" = ink, "TRUE" = "white")) +
  scale_y_reverse(breaks = indices, labels = unname(labels[rownames(matrix_r)]),
                  expand = c(0,0)) +
  scale_x_continuous(breaks = indices, labels = unname(labels[colnames(matrix_r)]),
                     expand = c(0,0)) +
  labs(x = NULL, y = NULL) + style +
  theme(legend.position = "none", axis.text = element_text(size = 10.5),
        axis.text.x = element_text(angle = 50, hjust = 1, vjust = 1))
save_plot(p, "full_correlations_after_fill", 10.4, 4.95)

count_names <- c(log_installs = "Installs", log_ratings = "Rating count", log_reviews = "Review count")
count_cells <- as.data.frame(as.table(matrix_r[names(count_names), names(count_names)]),
                             responseName = "r")
p <- ggplot(count_cells, aes(Var2, Var1)) +
  geom_tile(aes(fill = r), color = "white", linewidth = 1.4) +
  geom_text(aes(label = sprintf("%.2f", r)), color = "white", fontface = "bold", size = 6.1) +
  scale_fill_gradient(low = "#46887D", high = "#0D665E", limits = c(.7, 1)) +
  scale_x_discrete(position = "top", labels = count_names, expand = c(0,0)) +
  scale_y_discrete(limits = rev(names(count_names)), labels = count_names, expand = c(0,0)) +
  labs(x = NULL, y = NULL) + style + theme(legend.position = "none")
save_plot(p, "count_correlations_after_fill", 5.25, 3.1)

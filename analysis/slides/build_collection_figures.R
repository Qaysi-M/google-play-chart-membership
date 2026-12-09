# Rebuild the presentation figures from the project root.
# These summarize collection coverage and processing, not model results or EDA.
suppressPackageStartupMessages({library(ggplot2); library(jsonlite)})

inset_coordinates <- function(points) {
  if (mean(points[, 2]) > 50) {
    # Alaska is scaled down and positioned below the western mainland.
    points[, 1] <- -125 + (points[, 1] + 180) * .30
    points[, 2] <- 24 + (points[, 2] - 51) * .34
  } else if (mean(points[, 1]) < -140) {
    # Hawaii is moved beside Alaska, without changing its island shapes.
    points[, 1] <- points[, 1] + 53
    points[, 2] <- points[, 2] + 5.2
  }
  points
}

save_storefront_map <- function(boundary, out) {
  feature <- fromJSON(boundary, simplifyVector = FALSE)
  rings <- lapply(feature$geometry$coordinates, function(polygon) {
    do.call(rbind, lapply(polygon[[1]], unlist))
  })
  cairo_pdf(file.path(out, "us_storefront_map.pdf"), width = 6.2, height = 2.8, bg = "white")
  on.exit(dev.off())
  par(mar = rep(0, 4), xaxs = "i", yaxs = "i")
  plot.new()
  plot.window(xlim = c(-127, -65), ylim = c(23, 51), asp = 1)
  for (ring in rings) {
    points <- inset_coordinates(ring)
    polygon(points[, 1], points[, 2], col = "#F3F4F6", border = "#374151", lwd = 1.2)
  }
}

source("analysis/prepare_inference_data.R")
out <- "analysis/slides/figures"
dir.create(out, recursive = TRUE, showWarnings = FALSE)
categories <- read.csv("data/processed/play_store_capped_5000/v1/category_summary.csv",
                       check.names = FALSE, stringsAsFactors = FALSE)
raw <- fromJSON("data/processed/play_store_capped_5000/v1/manifest.json")
reviews <- fromJSON("data/processed/play_store_review_features/v1/manifest.json")
stopifnot(isTRUE(raw$validation$passed), isTRUE(reviews$complete),
          sum(categories$apps) == raw$validation$apps,
          sum(categories$retained) == reviews$retained_reviews_available,
          nrow(categories) == 32)

# Read the delivered analysis labels, while retaining the original chart lengths.
metadata_path <- "data/processed/app_analysis_bundle/v1/apps_metadata.csv"
apps <- read_listing_fields(metadata_path, character(), c("app_id", "category", "charted_top_200"))
stopifnot(nrow(apps) == raw$validation$apps, !anyDuplicated(apps$app_id),
          all(apps$category %in% categories$id),
          all(apps$charted_top_200 %in% c("True", "False")))
chart_counts <- table(factor(apps$category, levels = categories$id),
                      factor(apps$charted_top_200, levels = c("True", "False")))
stopifnot(all(rowSums(chart_counts) == categories$apps),
          all(chart_counts[, "True"] == categories$charted_apps),
          all(chart_counts[, "False"] == categories$outside_apps + categories$unknown_apps))
recoded_n <- sum(categories$unknown_apps)
categories$charted_apps <- as.integer(chart_counts[, "True"])
categories$outside_apps <- as.integer(chart_counts[, "False"])

success <- "#16804C"
ink <- "#18181B"
muted <- "#6B7280"
pale <- "#E5E7EB"
states <- c("Charted", "Outside")
state_colors <- c(Charted = success, Outside = pale)
commas <- function(x) format(x, big.mark = ",", scientific = FALSE, trim = TRUE)

slide_theme <- function(size = 17) {
  theme_minimal(base_size = size, base_family = "Arial") +
    theme(text = element_text(color = ink),
          axis.title = element_blank(), axis.text = element_text(color = ink),
          panel.grid.major.y = element_blank(), panel.grid.minor = element_blank(),
          panel.grid.major.x = element_line(color = "#E9EAED", linewidth = .4),
          plot.background = element_rect(fill = "white", color = NA),
          panel.background = element_rect(fill = "white", color = NA),
          legend.position = "top", legend.title = element_blank(),
          plot.margin = margin(10, 15, 10, 5))
}

save_figure <- function(plot, name, width, height) {
  ggsave(file.path(out, paste0(name, ".pdf")), plot = plot, device = cairo_pdf,
         width = width, height = height, units = "in", bg = "white")
}

# The chart labels are collection outcomes, not population success rates.
status <- data.frame(state = factor(states, levels = rev(states)),
                     n = c(sum(categories$charted_apps), sum(categories$outside_apps)))
status$label <- paste0(commas(status$n), "  (", sprintf("%.1f", 100*status$n/sum(status$n)), "%)")
p <- ggplot(status, aes(n, state, fill = state)) +
  geom_col(width = .5, show.legend = FALSE) +
  geom_text(aes(label = label), hjust = -.07, family = "Arial", size = 6.2, color = ink) +
  scale_fill_manual(values = state_colors) +
  scale_y_discrete(labels = c(Charted = "Charted", Outside = "Not charted")) +
  scale_x_continuous(limits = c(0, 42000), breaks = c(0, 10000, 20000),
                     labels = c("0", "10k", "20k"), expand = expansion(mult = c(0, 0))) +
  slide_theme(19) + theme(axis.text.y = element_text(face = "bold"))
save_figure(p, "chart_labels", 6, 3.1)

# All 32 categories, arranged alphabetically in two panels.
categories <- categories[order(categories$name), ]
categories$panel <- rep(c("Categories 1-16", "Categories 17-32"), each = 16)
long <- do.call(rbind, lapply(seq_len(nrow(categories)), function(i) {
  data.frame(name = categories$name[i], panel = categories$panel[i],
             state = factor(states, levels = states),
             n = as.numeric(unlist(categories[i, c("charted_apps", "outside_apps")], use.names = FALSE)))
}))
long$name <- factor(long$name, levels = rev(categories$name))
categories$name <- factor(categories$name, levels = levels(long$name))
p <- ggplot(long, aes(n, name, fill = state)) +
  geom_col(width = .65, position = position_stack(reverse = TRUE)) +
  geom_text(data = categories, aes(x = apps + 30, y = name, label = commas(apps)),
            inherit.aes = FALSE, hjust = 0, family = "Arial", size = 4.6, color = ink) +
  facet_wrap(~panel, ncol = 2, scales = "free_y") +
  scale_fill_manual(values = state_colors,
                    labels = c("Charted", "Not charted")) +
  scale_x_continuous(limits = c(0, 2200), breaks = c(0, 500, 1000, 1500),
                     labels = c("0", "500", "1,000", "1,500"), expand = expansion(mult = c(0, 0))) +
  slide_theme(16) + theme(strip.text = element_blank(),
    axis.text.y = element_text(size = 15), axis.text.x = element_text(size = 13),
    legend.text = element_text(size = 14), legend.key.width = grid::unit(.4, "cm"),
    panel.spacing.x = grid::unit(.65, "cm"), plot.margin = margin(0, 10, 0, 2))
save_figure(p, "category_coverage", 10, 4.6)

numbers <- c(AppN = raw$validation$apps, CategoryN = nrow(categories),
             ChartedN = status$n[1], OutsideN = status$n[2], UnknownN = 0,
             RecodedN = recoded_n, KnownN = sum(status$n),
             CompleteChartsN = sum(categories$chart_entries == 200),
             ShortChartsN = sum(categories$chart_entries < 200),
             RetainedN = reviews$retained_reviews_available, AnalyzedN = reviews$reviews_analyzed,
             ArchivedN = raw$validation$archived_reviews, NoReviewsN = reviews$apps_without_retained_reviews,
             WithReviewsN = raw$validation$apps - reviews$apps_without_retained_reviews)
writeLines(sprintf("\\newcommand{\\%s}{%s}", names(numbers), commas(numbers)),
           file.path(out, "slide_numbers.tex"))
write_json(as.list(numbers), file.path(out, "collection_metrics.json"), pretty = TRUE, auto_unbox = TRUE)
save_storefront_map("analysis/slides/assets/us_boundary.geojson", out)

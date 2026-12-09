# Assemble auditable examples for discussion, not a bulk extraction pipeline.
library(jsonlite)
output <- "scratch/outputs/review_feature_pilot"
samples <- lapply(readLines(file.path(output, "sample_reviews.jsonl"), encoding = "UTF-8"),
                  fromJSON, simplifyVector = FALSE)
sample_ids <- vapply(samples, function(x) x$sample_id, character(1))
stopifnot(length(samples) == 150, !anyDuplicated(sample_ids))
names(samples) <- sample_ids
proposal <- fromJSON("scratch/review_feature_pilot/feature_proposal.json", simplifyVector = FALSE)
labels <- fromJSON("scratch/review_feature_pilot/illustrative_labels.json", simplifyVector = FALSE)
aspect_ids <- vapply(proposal$shared_aspects, function(x) x$id, character(1))

check_evidence <- function(value, review_text) {
  if (!is.list(value)) return(0L)
  count <- 0L
  if (!is.null(value$evidence)) {
    stopifnot(is.character(value$evidence), length(value$evidence) == 1,
              nzchar(value$evidence), grepl(value$evidence, review_text, fixed = TRUE))
    count <- 1L
  }
  count + sum(vapply(value, check_evidence, integer(1), review_text = review_text))
}

evidence_count <- 0L
examples <- lapply(labels, function(label) {
  stopifnot(label$sample_id %in% sample_ids)
  source <- samples[[label$sample_id]]
  for (aspect in label$aspects) stopifnot(aspect$id %in% aspect_ids)
  c(source, list(annotation = label))
})
for (example in examples) evidence_count <- evidence_count + check_evidence(example$annotation, example$text)
for (aspect in proposal$shared_aspects) stopifnot(all(unlist(aspect$evidence_ids) %in% sample_ids))
writeLines(vapply(examples, toJSON, character(1), auto_unbox = TRUE, null = "null", na = "null"),
           file.path(output, "illustrative_annotated_reviews.jsonl"), useBytes = TRUE)
dictionary <- do.call(rbind, lapply(proposal$shared_aspects, function(x) {
  data.frame(feature = x$id, label = x$label, definition = x$definition,
             example_review_ids = paste(unlist(x$evidence_ids), collapse = "; "))
}))
write.csv(dictionary, file.path(output, "proposed_features.csv"), row.names = FALSE)
write_json(list(passed = TRUE, reviews_read = length(samples), apps = 3,
                illustrative_examples = length(examples), exact_evidence_excerpts_checked = evidence_count,
                status = "Draft labels by the primary assistant, not independently validated ground truth.",
                bulk_model_calls = 0, source_data_modified = FALSE),
           file.path(output, "pilot_validation.json"), pretty = TRUE, auto_unbox = TRUE)
cat("Prepared", nrow(dictionary), "candidate aspects and", length(examples), "illustrative labels;",
    evidence_count, "evidence excerpts match their source reviews exactly.\n")

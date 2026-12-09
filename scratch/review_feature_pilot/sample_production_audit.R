#!/usr/bin/env Rscript
suppressPackageStartupMessages({library(DBI); library(RSQLite); library(jsonlite)})
con <- dbConnect(SQLite(), "data/interim/review_feature_extraction/v1/labels.sqlite", flags = SQLITE_RO)
available <- dbGetQuery(con, "SELECT text_hash FROM annotations WHERE model='gpt-6-luna' ORDER BY text_hash")
set.seed(51682027)
chosen <- sample(available$text_hash, min(50L, nrow(available)))
records <- lapply(chosen, function(hash) {
  row <- dbGetQuery(con, paste(
    "SELECT t.text,a.labels,a.run_id FROM texts t JOIN annotations a USING(text_hash)",
    "WHERE t.text_hash=?"), params=list(hash))
  list(text_hash=hash, text=fromJSON(row$text[[1]]), labels=row$labels[[1]], run_id=row$run_id[[1]])
})
dbDisconnect(con)
out <- "scratch/outputs/review_feature_extraction/benchmark/production_audit_50.jsonl"
writeLines(vapply(records, function(x) toJSON(x,auto_unbox=TRUE), character(1)), out, useBytes=TRUE)
cat("Saved", length(records), "random distinct completed texts from", nrow(available), "available.\n")

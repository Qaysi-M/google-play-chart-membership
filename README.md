# Google Play chart membership

This project studies which U.S. Google Play apps appeared on their category's Top Free chart. The collection contains 28,856 free apps across 32 categories. The analysis uses the 25,000 apps with at least one retained review.

Run commands from the project root. The repository includes the prepared 25,000-app table for prediction, the review scores, and the field dictionaries. To rerun data preparation, EDA, or inference, copy `apps_metadata.csv` from the original analysis bundle into `data/processed/app_analysis_bundle/v1/`. The raw collection and checkpoints stay local.

## Statistical analysis

| Stage | Run from the project root |
| --- | --- |
| Build the modeling table and flag missing scores | `Rscript analysis/prepare_inference_data.R` |
| Measure correlations, including stars versus written sentiment | `Rscript analysis/correlation_matrix.R` |
| Fit the logistic regression and sensitivity analyses | `Rscript analysis/logistic_inference.R` |
| Split apps, tune three models in five folds, and evaluate on the test set | `Rscript analysis/compare_prediction_models.R` |

The spline models use continuous installs and stars. Prediction learns preprocessing within each training fit. R packages: `ggplot2`, `sandwich`, `randomForest`, and `e1071`.

## Presentations

| Editable source | Figures |
| --- | --- |
| [First presentation](analysis/first_presentation.tex) — collection, EDA, and preliminary regression | [First-deck figures](analysis/slides/figures/). The 12 original EDA and regression PNGs are pending. |
| [Final presentation](analysis/final_presentation.tex) — missing data, inference, and model comparison | [Final-deck figures](analysis/final_figures/) |

Run `Rscript analysis/slides/build_collection_figures.R` for the collection graphs and `Rscript analysis/slides/build_final_presentation_figures.R` for the final graphs after the analysis. The collection graphs also require `jsonlite`.

## Collection and review features

- [Collection commands and recovery notes](collection/play_store/README.txt) cover chart snapshots, category searches, review pagination, checkpoints, and validation. `collection/play_store/package_capped.py` builds the capped release from completed category runs.
- [Review feature extraction](analysis/review_feature_extraction/) contains the review sampler, ingestion, labeling, per-app aggregation, and release checks. [build_app_analysis_bundle.py](analysis/build_app_analysis_bundle.py) packages the metadata and review scores and verifies that their app IDs match.
- `data/raw/` holds the original responses. `data/interim/` holds resumable checkpoints. `scratch/` holds one-off investigations, pilots, and historical collection and audit logs.

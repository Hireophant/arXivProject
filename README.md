# arXiv Project

This repository contains the three milestones of the HCMUS Introduction to Data Science arXiv project. The pipeline crawls assigned arXiv publications, parses and standardizes their LaTeX across versions, and ranks crawled references for each BibTeX entry.

| Milestone | Working output | Group submission on Moodle |
| --- | --- | --- |
| [M1 — Data Crawling](#milestone-1--data-crawling) | Versioned TeX/BibTeX, paper and reference metadata, coverage and resource measurements | Public code repository and the first section of a public Jupyter Book |
| [M2 — Hierarchical Parsing and Standardization](#milestone-2--hierarchical-parsing-and-standardization) | Parsed hierarchies, unified BibTeX, quality and resource measurements, and verified Parquet inputs for M3 | Same public code repository and a new section in the same Jupyter Book |
| [M3 — Reference Matching](#milestone-3--reference-matching) | Training, ranking, evaluation and a six-table Parquet release | Public code repository, public Hugging Face dataset, and a single-page portrait A2 PowerPoint poster |

The [official project statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/) gives the grading and submission requirements. M1 and M2 retain their working corpora for downstream use. The public Jupyter Book is hosted on GitHub Pages from a separate repository, with figures and tables generated at build time. Each milestone uses the program's official language.

## Setup

Use Python 3.11. From the repository root:

```bash
conda env create -f environment.yml
conda activate arxiv-project
python -m jupyterlab
```

For a Python 3.11 virtual environment, install [src/requirements.txt](src/requirements.txt) with `python -m pip install -r src/requirements.txt`. Colab notebooks install their dependencies during setup. Use a CPU-only Colab instance for the final M1 and M2 benchmarks. Keep credentials in Colab Secrets or environment variables. Keep corpus archives, generated output and credentials outside the public code submission.

## Milestone 1 — Data Crawling

The [M1 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/crawling/) requires every assigned arXiv ID and every available version. The crawler uses OAI-PMH `arXivRaw` for version history and downloads each source separately from the versioned `/src/` endpoint. It extracts byte-for-byte `.tex` and `.bib`, retaining figure commands and leaving figure binaries out of the corpus. A verified version without TeX has an empty `no_tex` record. Failed downloads remain visible in coverage and audit reports.

Open [milestone1.ipynb](src/notebooks/milestone1.ipynb). Set `SELECTED_MEMBER` to the account assigned in [assignments.py](src/crawling/assignments.py) and `NEW_PAPERS_PER_SESSION` to the number of new IDs to process. A one-paper check uses `1`. Keep the automatic planner and Drive backup enabled for ordinary Colab runs. Use `RUN_MODE='resume'` with the original corpus and scope to resume an existing run, or `RUN_MODE='analyze'` to regenerate reports from stored data. Keep at least three seconds between arXiv requests and preserve each account's Drive queue and verified backups.

Semantic Scholar references are fetched with pagination. `references_all.json` retains all returned references, while `references.json` holds the arXiv candidate pool. The reference-date resolver uses verified v1 cache, the Cornell metadata index and OAI fallback. The final `papers` and `references` tables originate here. The final references table is limited to arXiv-keyed references.

For the Book, report collection coverage and success, average source sizes before and after extraction, reference counts and metadata coverage, plus discovery time, per-paper and total wall time, and RAM/disk usage. Use verified source backups for M2 and preserve the report/benchmark receipts for the Book. [Notebook and Drive guide](docs/milestone1/HUONG_DAN_SU_DUNG_NOTEBOOK.md) · [Reference-date setup](docs/milestone1/TOI_UU_REFERENCE_DATES.md) · [Methods and citations](docs/milestone1/KE_HOACH_MILESTONE_1.md).

## Milestone 2 — Hierarchical Parsing and Standardization

The [M2 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/) requires parsing all M1 publications and versions along the LaTeX compilation path, recording empty versions, and preserving per-version hierarchy. Normalize content and math, convert `\bibitem` to BibTeX, deduplicate exact cleaned elements across versions, and merge duplicate reference fields under a canonical citation key. Citations use that canonical key. M2 defines `elements`, `hierarchy` and `bibtex`.

1. Open [milestone2_prepare.ipynb](src/notebooks/milestone2_prepare.ipynb) and set `SOURCE_PATH`, `PREPARATION_DIR` and `DATASET_NAME`. Use a verified M1 backup as input. By default, Colab prepares raw files locally and publishes a verified ZIP plus receipt to Drive under `preparationM2/transport/` with `PUBLISH_TRANSPORT=True`. Legacy bounded Drive runs use `preparationM2/raw_m1/<DATASET_NAME>/` and retain `batch_checkpoint.json` across batches. Check `input_validation.json` and the inventory for pending or blocked versions before parsing. [Input preparation guide](docs/milestone2/HUONG_DAN_CHUAN_BI_INPUT.md).
2. Open [milestone2.ipynb](src/notebooks/milestone2.ipynb) with the same `DATASET_NAME`. Set `PAPERS_THIS_RUN=None` for the full prepared snapshot, or a number for a pilot. Set `PREPARED_ARCHIVE` when several matching ZIPs are available. The notebook stages the prepared ZIP locally and runs the parser in [src/m2](src/m2/), adapted from Group 8’s engine for this project’s prepared corpus and recovery workflow. Set `ENABLE_BBL_SALVAGE=False` for offline runs or provide a verified recovery bundle via `BIBLIOGRAPHY_RECOVERY_PATH`. [Bibliography recovery guide](docs/milestone2/HUONG_DAN_RECOVERY_BIBLIOGRAPHY.md).
3. Review `m2_stats.json`, `paper_stats.jsonl`, the TXT report and `tables/manifest.json`. With handoff export, the five Parquet tables contain verified export-ready publications. Use the audit to account for empty, blocked and failed versions. Keep the prepared snapshot, manifest and checksums with the handoff. `BACKUP_ENABLED=True` saves a verified output archive to Drive. The older [sequential notebook](src/notebooks/milestone2_legacy.ipynb) is available for replaying its own runs.

To parse locally from the repository root:

```bash
python -m src.m2.run_m2 --input path/to/prepared-corpus --output data/m2_processed --workers 4 --parquet --archive
```

Add `--inventory` for an input-only check. The Book's M2 section covers multi-file gathering, tree construction, normalization and deduplication, parsing success, version coverage, before/after element and entry counts, end-to-end and average per-paper wall time, peak RAM and final disk size. Record the measured boundary, especially staging, network recovery and Drive transfer.

## Milestone 3 — Reference Matching

The [M3 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/) requires cleaning, manual and automatic labelling, feature engineering, supervised modelling and test evaluation. Candidate pairs are formed within each publication between unified BibTeX entries and arXiv-keyed M1 references.

### Run the locked release

Open [milestone3.ipynb](src/notebooks/milestone3.ipynb) in Colab with a CPU runtime. Keep `RUN_LOCKED_CORPUS=True` and `LOCKED_DATASET="ready"`. Add a read-only `GITHUB_TOKEN` with notebook access in Colab Secrets, run all cells and authorize Drive. The notebook uses the verified input archive from Drive or Git LFS, together with the [locked split and manual labels](data-M3/handoff/m3-submission-20261130/README.md). Set `READY_INPUT` for an already extracted copy. Outputs go under `MyDrive/arXivProject/Milestone3`. Keep `EXPORT_DATASET=True` to export the six tables. For a small pilot, set `RUN_LOCKED_CORPUS=False`. To reproduce the previous split, set `LOCKED_DATASET="historical"`.

### Labels and features

The internal label key is `(arxiv_id, citation_key)`. `MATCH` carries one `groundtruth_arxiv_id` from the same publication's pool. `NO_MATCH` carries a null target and supplies all-negative pairs. `PENDING` is unresolved. Label records keep the source and evidence. [Label format and cleaning](docs/milestone3/task-1311/KHANH_CLEANING_LABELLING.md) · [Record contracts](src/matching/contracts.py).

For four members, the minimum is 20 manual publications, at least 20 labelled entries per manual publication and at least 400 manual labels total. The automatic rule covers every entry in at least 10% of the remaining publications. Validation and test each use four manual and four automatic publications. The rest form train. The locked 30 November run used 20 manual publications with 1,299 labels and 1,998 automatic publications with 90,000 labels.

| Feature | Why it is used |
| --- | --- |
| `title_jaccard` | Token overlap picks up the same title words across word-order differences. |
| `title_char_3gram` | Character overlap captures spelling and tokenization variations. |
| `author_jaccard` | Shared normalized author keys help distinguish similarly titled records. |
| `author_coverage` | Coverage detects when the shorter author list is contained in a longer one. |
| `arxiv_id_signal` | A unique cited ID scores +1 for an exact match and −1 for a different candidate. Missing or conflicting IDs score 0. |
| `title_missing` | Flags missing title metadata so zero overlap can be interpreted correctly. |
| `authors_missing` | Flags missing author metadata independently of author agreement. |

[Feature formulas and checks](docs/milestone3/task-1311/NGUYEN_FEATURES.md) · [Worked example from the release corpus](docs/poster/Nguyen-task.md).

### Evaluation and submission

Fit on train, choose the configuration on validation and evaluate on test using MRR@5 over all labelled test entries. An entry with no correct candidate in the top five contributes zero. The 30 November READY run used logistic regression `lr-1-plain` and tied the heuristic baseline at **291/428 = 0.679907**. All 291 test entries with a known match ranked it first. [Result breakdown](docs/poster/README.md).

The final dataset requires six explicitly typed sharded Parquet tables: `papers`, `references`, `elements`, `hierarchy`, `bibtex` and `predictions`. The `predictions` table covers every BibTeX entry in train, validation and test, with the publication partition, citation key, nullable ground truth and five nullable ranked arXiv IDs. Verify entry coverage, schemas and shard counts before publishing. The Hugging Face dataset card maps the six tables to their shards. The locked source registry contains 91,299 BibTeX entries across the selected publications. Moodle takes the public dataset and code links plus one portrait A2 `.pptx` poster. READY records local staging status. [Poster requirements and results](docs/poster/README.md).

## Offline checks

```bash
python -m unittest discover -s tests -v
python tests/validate_m2_notebook.py --raw path/to/prepared-corpus --output data/m2_notebook_check
```

The unit tests use local fixtures. The notebook validator uses a prepared snapshot. The final grading benchmarks are measured separately on Colab CPU.

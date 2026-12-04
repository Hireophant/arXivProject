# arXiv Project

This repository contains the three milestones of the HCMUS Introduction to Data Science arXiv project. The pipeline crawls assigned arXiv publications, parses and standardizes their LaTeX across versions, and ranks crawled references for each BibTeX entry.

| Milestone | Working output | Group submission on Moodle |
| --- | --- | --- |
| [M1 — Data Crawling](#milestone-1--data-crawling) | Versioned TeX/BibTeX, paper and reference metadata, coverage and resource measurements | Public code repository and the first section of a public Jupyter Book |
| [M2 — Hierarchical Parsing and Standardization](#milestone-2--hierarchical-parsing-and-standardization) | Parsed hierarchies, unified BibTeX, quality and resource measurements, and verified Parquet inputs for M3 | Same public code repository and a new section in the same Jupyter Book |
| [M3 — Reference Matching](#milestone-3--reference-matching) | Training, ranking, evaluation and a six-table Parquet release | Public code repository, public Hugging Face dataset, and a single-page portrait A2 PowerPoint poster |

The [project statement](ARXIV_PROJECT_FULL.md#project-overview) gives the grading and submission requirements. All three milestones use the same cumulative code repository. M1 and M2 keep their working corpora for downstream use and submit report links through Moodle. The [separate Jupyter Book repository](https://github.com/Dangkhanh01/arXiv-report) builds the M1 and M2 reports for [GitHub Pages](https://dangkhanh01.github.io/arXiv-report/), with figures and tables generated during the build. Use the program's official language for submissions.

## Setup

Use Python 3.11. From the repository root:

```bash
conda env create -f environment.yml
conda activate arxiv-project
python -m jupyterlab
```

For a Python 3.11 virtual environment, install [src/requirements.txt](src/requirements.txt) with `python -m pip install -r src/requirements.txt`, then start JupyterLab with `python -m jupyterlab` from the repository root. In Colab, the notebooks install their dependencies during setup. If the notebook clones a private GitHub repository, add a read-only `GITHUB_TOKEN` in Colab Secrets and enable notebook access. Use a CPU-only Colab runtime for the final M1 and M2 benchmarks. Keep credentials in Colab Secrets or environment variables and keep corpus archives and generated outputs outside the public code submission.

## Milestone 1 — Data Crawling

The [M1 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/crawling/) requires every assigned arXiv ID and every available version. The crawler uses OAI-PMH `arXivRaw` for version history and downloads each source separately from the versioned `/src/` endpoint. It extracts byte-for-byte `.tex` and `.bib`, retaining figure commands and leaving figure binaries out of the corpus. A verified version without TeX has an empty `no_tex` record. Failed downloads remain visible in coverage and audit reports.

Open [milestone1.ipynb](src/notebooks/milestone1.ipynb). Set `SELECTED_MEMBER` to the assignment key for your range from [assignments.py](src/crawling/assignments.py) and `NEW_PAPERS_PER_SESSION` to the number of new IDs to process (`1` for a one-paper check). For a normal Colab run, keep `RUN_MODE='cold'`, run all cells and authorize Drive when prompted. `S2_API_KEY` is optional. For resume or report-only configurations, use the [notebook and Drive guide](docs/milestone1/HUONG_DAN_SU_DUNG_NOTEBOOK.md).

Semantic Scholar references are fetched with pagination. `references_all.json` retains all returned references, while `references.json` holds the arXiv candidate pool. The reference-date resolver uses verified v1 cache, the Cornell metadata index and OAI fallback. The final `papers` and `references` tables originate here. The final references table is limited to arXiv-keyed references.

Use the verified source backup as input to M2. The [M1 report requirements](ARXIV_PROJECT_FULL.md#milestone-crawling) specify the corpus statistics and CPU-only Colab benchmark measurements for the Jupyter Book. [Reference-date setup](docs/milestone1/TOI_UU_REFERENCE_DATES.md) · [Methods and citations](docs/milestone1/KE_HOACH_MILESTONE_1.md).

## Milestone 2 — Hierarchical Parsing and Standardization

The [M2 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/) requires parsing all M1 publications and versions along the LaTeX compilation path, recording empty versions, and preserving per-version hierarchy. Normalize content and math, convert `\bibitem` to BibTeX, deduplicate exact cleaned elements across versions, and merge duplicate reference fields under a canonical citation key. Citations use that canonical key. M2 defines `elements`, `hierarchy` and `bibtex`.

1. Open [milestone2_prepare.ipynb](src/notebooks/milestone2_prepare.ipynb). Set `SOURCE_PATH` to the verified M1 input, choose `PREPARATION_DIR` and `DATASET_NAME`, and run all cells. With `PUBLISH_TRANSPORT=True`, Colab writes the prepared ZIP and receipt under `preparationM2/transport/` in Drive. [Input preparation guide](docs/milestone2/HUONG_DAN_CHUAN_BI_INPUT.md).
2. Open [milestone2.ipynb](src/notebooks/milestone2.ipynb) with the same `PREPARATION_DIR` and `DATASET_NAME`. Set `PAPERS_THIS_RUN=None` for the full prepared snapshot, or a number for a pilot. Set `PREPARED_ARCHIVE` when several ZIPs match, then run all cells. The notebook runs the parser in [src/m2](src/m2/), adapted from Group 8’s engine. [Bibliography recovery guide](docs/milestone2/HUONG_DAN_RECOVERY_BIBLIOGRAPHY.md).
3. Check `m2_stats.json` for coverage and `tables/manifest.json` for the five Parquet tables passed to M3. `BACKUP_ENABLED=True` saves the verified output archive to Drive.

To parse locally from the repository root:

```bash
python -m src.m2.run_m2 --input path/to/prepared-corpus --output data/m2_processed --workers 4 --parquet --archive
```

Add `--inventory` for an input-only check. The [M2 report requirements](ARXIV_PROJECT_FULL.md#milestone-parsing) specify the parsing and deduplication analysis, version coverage and CPU-only Colab benchmark measurements for the Jupyter Book.

## Milestone 3 — Reference Matching

The [M3 statement](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/) requires cleaning, manual and automatic labelling, feature engineering, supervised modelling and test evaluation. Candidate pairs are formed within each publication between unified BibTeX entries and arXiv-keyed M1 references.

### Run the locked release

Obtain two files from the group’s local archive, under `data-M3/handoff/m3-submission-20261130/`, before opening [milestone3.ipynb](src/notebooks/milestone3.ipynb) in a fresh CPU Colab runtime:

| File | Contents |
| --- | --- |
| `m3-ready-source-20261130.zip` | Verified corpus, inventory, automatic labels and combined labels |
| `m3-ready-split-20261130.zip` | Locked publication split, reviewed manual labels and checksum manifest |

1. Upload both ZIPs to `/content/` using the Colab Files panel. Run the configuration cell with `RUN_LOCKED_CORPUS=True`, `LOCKED_DATASET="ready"` and `EXPORT_DATASET=True`. Run the next code cell to clone `master` and install the notebook’s dependencies. Authorize Drive when prompted so the notebook can save results there.
2. After that code cell completes, run the following in a temporary Colab cell before running the cell that imports `compute_content_sha256`. This restores the inputs into the layout expected by the existing notebook.

   ```python
   from src.matching.inputs import safe_extract_archive

   CORPUS_ZIP = Path("/content/m3-ready-source-20261130.zip")
   safe_extract_archive(Path("/content/m3-ready-split-20261130.zip"), REPO)
   ```

3. Continue with the remaining cells in order. The notebook verifies the input checksums, trains the models, evaluates on test and exports the six tables. Outputs go under `MyDrive/arXivProject/Milestone3/<run_id>/`. The two input ZIPs can stay on your computer between Colab sessions.

### Labels and features

The internal label key is `(arxiv_id, citation_key)`. `MATCH` carries one `groundtruth_arxiv_id` from the same publication's pool. `NO_MATCH` carries a null target and supplies all-negative pairs. `PENDING` is unresolved. Label records keep the source and evidence. [Label format and cleaning](docs/milestone3/task-1311/KHANH_CLEANING_LABELLING.md) · [Record contracts](src/matching/contracts.py).

For four members, the minimum is 20 manual publications, at least 20 labelled entries per manual publication and at least 400 manual labels total. The automatic rule covers every entry in at least 10% of publications outside the manual pool, with a minimum of eight automatically labelled publications. Validation and test each use four manual and four automatic publications. The remaining labelled publications form train. The locked 30 November run used 20 manual publications with 1,299 labels and 1,998 automatic publications with 90,000 labels (10% of 19,980 publications outside the manual pool).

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

The model treats each BibTeX entry and candidate reference as a binary classification pair and uses its positive-class score to rank candidates for that entry. Fit on train, choose the configuration on validation and evaluate on test using MRR@5 over all labelled test entries. An entry with no correct candidate in the top five contributes zero. The 30 November READY run used logistic regression `lr-1-plain` and tied the heuristic baseline at **291/428 = 0.679907**. All 291 test entries with a known match ranked it first. [Result breakdown](docs/poster/README.md).

The final dataset uses six explicitly typed sharded Parquet tables: `papers`, `references`, `elements`, `hierarchy`, `bibtex` and `predictions`. The Hugging Face dataset card maps the six tables to their shards. The `predictions` table contains 91,299 rows in the locked run, one per BibTeX entry in the selected publications, with `arxiv_id`, `partition` (`train`, `valid` or `test`), `citation_key`, nullable `groundtruth_arxiv_id` and five nullable ranked IDs (`cand_1` through `cand_5`). READY records local staging status.

For Moodle, submit the public [code repository](https://github.com/Hireophant/arXivProject), the public [Hugging Face dataset](https://huggingface.co/datasets/Hierophant2506/arXivProject) and the single-page portrait A2 PowerPoint `05.pptx` from the group’s local archive. The poster presents the label format, feature justification with data analysis, and selected results. Print and present it after approval. [Poster requirements and results](docs/poster/README.md).

## Offline checks

```bash
python -m pytest tests/test_account_progress.py tests/test_m2_official_notebook.py -q
python tests/validate_m2_notebook.py --raw path/to/prepared-corpus --output data/m2_notebook_check
```

The M2 notebook validator needs a prepared snapshot. For the M3 tests, copy `data-M3/` from the group’s local archive back into the repository root temporarily, then run `python -m pytest tests -k m3`. The restored files are ignored by Git. The final M1 and M2 grading benchmarks use Colab CPU.

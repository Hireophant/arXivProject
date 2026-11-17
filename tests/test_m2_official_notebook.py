"""Exercise the official M2 notebook against a prepared, signed fixture."""

import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from m2_support.integration import prepared_input


NOTEBOOK = Path(__file__).resolve().parents[1] / "src/notebooks/milestone2.ipynb"


class OfficialNotebookTests(unittest.TestCase):
    def test_configuration_and_cells_are_clean(self):
        notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        self.assertEqual(len(cells), 6)
        self.assertTrue(all(not cell.get("outputs") and cell.get("execution_count") is None for cell in cells))
        for index, cell in enumerate(cells):
            compile("".join(cell["source"]), f"<milestone2-cell-{index}>", "exec")
        config = "".join(cells[0]["source"])
        self.assertIn("REPOSITORY_BRANCH = 'master'", config)
        self.assertIn("EXPORT_PARQUET = True", config)
        self.assertIn("ENABLE_BBL_SALVAGE = True", config)
        self.assertIn("from src.m2 import run_m2", "".join(cells[3]["source"]))

    def test_verified_transport_stages_into_local_snapshot(self):
        from src.preparation.transport import pack_prepared_corpus
        from src.preparation.validation import validate_prepared_corpus

        repo = NOTEBOOK.parents[2]
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = prepared_input(root)
            archive = root / "input.zip"
            receipt = pack_prepared_corpus(raw, archive)
            cells = ["".join(cell["source"]) for cell in json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
                     if cell["cell_type"] == "code"]
            scope = {}
            old_path = sys.path[:]
            try:
                exec(compile(cells[0], "<config>", "exec"), scope)
                scope.update(PROJECT_DIR=repo, DATASET_NAME="Fixture", PREPARED_ARCHIVE=archive,
                             LOCAL_WORK_DIR=root / "local", RAW_CORPUS_ROOT=root / "local/raw/Fixture",
                             BACKUP_ENABLED=False, RUN_PARSER=False)
                exec(compile(cells[1], "<setup>", "exec"), scope)
                exec(compile(cells[2], "<stage>", "exec"), scope)
            finally:
                sys.path[:] = old_path
            checked = validate_prepared_corpus(scope["RAW_CORPUS_ROOT"])
            self.assertTrue(checked["valid"], checked["issues"])
            self.assertEqual(checked["snapshot_id"], receipt["snapshot_id"])
            self.assertEqual(scope["OUTPUT_ROOT"].parts[-2:], (receipt["snapshot_id"], "full"))

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"), "pyarrow required")
    def test_prepared_input_runs_and_exports_verified_five_table_handoff(self):
        repo = NOTEBOOK.parents[2]
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw = prepared_input(root)
            output = root / "output"
            cells = ["".join(cell["source"]) for cell in json.loads(NOTEBOOK.read_text(encoding="utf-8"))["cells"]
                     if cell["cell_type"] == "code"]
            scope = {"display": lambda _: None}
            old_path = sys.path[:]
            try:
                exec(compile(cells[0], "<config>", "exec"), scope)
                scope.update(PROJECT_DIR=repo, DATASET_NAME="Fixture", RAW_CORPUS_ROOT=raw,
                             OUTPUT_ROOT=output, STAGE_INPUT=False, BACKUP_ENABLED=False,
                             ENABLE_BBL_SALVAGE=False, WORKERS=1, PAPERS_THIS_RUN=None)
                for index, code in enumerate(cells[1:], 1):
                    exec(compile(code, f"<cell-{index}>", "exec"), scope)
            finally:
                sys.path[:] = old_path

            self.assertEqual(scope["exit_code"], 0)
            stats = json.loads((output / "m2_stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["papers_processed"], 1)
            manifest = json.loads((output / "tables/manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["kind"], "m2-handoff-tables-1.0")
            self.assertEqual(set(manifest["rows"]), {"papers", "references", "elements", "hierarchy", "bibtex"})
            self.assertEqual(manifest["rows"]["papers"], 1)
            immutable = output / manifest["run_manifest_path"]
            self.assertEqual(hashlib.sha256(immutable.read_bytes()).hexdigest(), manifest["run_manifest_sha256"])
            for item in manifest["files"]:
                part = output / "tables" / item["path"]
                self.assertEqual(hashlib.sha256(part.read_bytes()).hexdigest(), item["sha256"])
            self.assertTrue((output / "Fixture_m2_report.txt").is_file())


if __name__ == "__main__":
    unittest.main()

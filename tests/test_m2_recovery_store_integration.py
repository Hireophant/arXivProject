"""Unit tests for M2 verified recovery store integration and 5-table handoff.

Tests:
1. bib_module.extract integrates memory-based recovery .bbl without disk mutation.
2. export_parquet_tables exports all 5 handoff tables (papers, references, elements, hierarchy, bibtex).
3. salvage_missing_sources enforces bounds, safety, and input snapshot immutability.
4. process_paper consumes recovery store manifest to resolve missing bibliography.
"""
from __future__ import annotations

import json
import hashlib
import tempfile
import unittest
from pathlib import Path

try:
    import pyarrow as pa
    import pyarrow.parquet as pq
    HAS_PYARROW = True
except ImportError:
    HAS_PYARROW = False

from src.m2 import bib as bib_module
from src.m2.run_m2 import (
    PARSER_SCHEMA_VERSION,
    export_parquet_tables,
    process_paper,
)
from src.m2.salvage_missing_sources import (
    find_missing_bib_papers,
    run_salvage,
)
from src.parsing.recovery import (
    archive_members,
    build_recovery_manifest,
    load_recovery,
)


class M2RecoveryStoreIntegrationTests(unittest.TestCase):
    def test_bib_extract_with_recovery_bbl_in_memory(self) -> None:
        """Verify bib extraction uses recovery .bbl text without mutating version directory."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            version_dir = root / "2602.99999" / "v1"
            version_dir.mkdir(parents=True)

            text = r"""
            \documentclass{article}
            \begin{document}
            As shown by \cite{Einstein1905} and discussed in \cite{Bohr1913}.
            \end{document}
            """
            bbl_content = r"""
            \begin{thebibliography}{2}
            \bibitem{Einstein1905} A.~Einstein, Zur Elektrodynamik bewegter K{\"o}rper, Ann. Phys. 17 (1905) 891.
            \bibitem{Bohr1913} N.~Bohr, On the Constitution of Atoms and Molecules, Phil. Mag. 26 (1913) 1.
            \end{thebibliography}
            """

            entries = bib_module.extract(
                version_dir,
                text,
                recovery_bbls=[("main.bbl", bbl_content)],
            )

            keys = {e.citation_key for e in entries}
            self.assertEqual(keys, {"Einstein1905", "Bohr1913"})

            # Immutability check: version directory must remain pristine
            disk_files = list(version_dir.iterdir())
            self.assertEqual(disk_files, [], "extract must never write .bbl to disk")

    @unittest.skipUnless(HAS_PYARROW, "pyarrow required for parquet export test")
    def test_export_parquet_tables_all_five_tables(self) -> None:
        """Verify export_parquet_tables emits all 5 Parquet tables required for M3 handoff."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_root = root / "raw"
            processed_root = root / "processed"

            cid = "2602-00001"
            raw_pub = raw_root / cid
            raw_pub.mkdir(parents=True)
            (raw_root / "preparation.json").write_text(json.dumps({
                "run_id": "m1-fixture", "snapshot_id": "snapshot-fixture",
            }), encoding="utf-8")
            (raw_root / "manifest.json").write_text(json.dumps({
                "run_id": "m1-fixture",
                "papers": {"2602.00001": {
                    "record": {"metadata": {"arxiv_id": "2602.00001"}},
                    "references": {"status": "success"},
                }},
            }), encoding="utf-8")

            (raw_pub / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2602.00001",
                    "title": "Quantum Foundations",
                    "authors": ["Alice Smith", "Bob Jones"],
                    "submission_date": "2026-02-01",
                    "revised_dates": ["2026-02-10"],
                    "venue": "Phys. Rev. D",
                }),
                encoding="utf-8",
            )
            (raw_pub / "reference_result.json").write_text(
                json.dumps({
                    "arxiv_id": "2602.00001",
                    "status": "success",
                    "references": {
                        "2501-00002": {
                            "title": "Prior Study",
                            "authors": ["Carol White"],
                            "submission_date": "2025-01-15",
                            "semantic_scholar_id": "s2_abc123",
                        }
                    }
                }),
                encoding="utf-8",
            )

            proc_pub = processed_root / cid
            proc_pub.mkdir(parents=True)
            (proc_pub / "_SUCCESS").touch()
            (proc_pub / "_EXPORT_READY").touch()
            (proc_pub / "elements.jsonl").write_text(
                json.dumps({
                    "element_id": "elem_001",
                    "arxiv_id": "2602.00001",
                    "kind": "paragraph",
                    "content": "Intro text.",
                }) + "\n",
                encoding="utf-8",
            )
            (proc_pub / "hierarchy.jsonl").write_text(
                json.dumps({
                    "arxiv_id": "2602.00001",
                    "version": 1,
                    "element_id": "elem_001",
                    "parent_id": "2602.00001#root-v1",
                }) + "\n",
                encoding="utf-8",
            )
            (proc_pub / "bibtex.jsonl").write_text(
                json.dumps({
                    "arxiv_id": "2602.00001",
                    "citation_key": "PriorStudy",
                    "entry_type": "article",
                    "title": "Prior Study",
                    "authors": ["Carol White"],
                    "year": 2025,
                    "doi": None,
                    "journal": "Nature",
                    "url": None,
                }) + "\n",
                encoding="utf-8",
            )
            artifacts = {
                name: {"bytes": (proc_pub / f"{name}.jsonl").stat().st_size,
                       "sha256": hashlib.sha256((proc_pub / f"{name}.jsonl").read_bytes()).hexdigest()}
                for name in ("elements", "hierarchy", "bibtex")
            }
            (proc_pub / "stats.json").write_text(json.dumps({
                "export_ready": True,
                "parser_schema_version": PARSER_SCHEMA_VERSION,
                "version_status": {"1": "parsed"},
                "elements_after_dedup": 1,
                "hierarchy_edges": 1,
                "artifacts": artifacts,
            }), encoding="utf-8")

            dest = export_parquet_tables(
                output_root=processed_root,
                input_root=raw_root,
                destination=processed_root / "tables",
                export_mode="handoff",
            )

            manifest_file = dest / "manifest.json"
            self.assertTrue(manifest_file.is_file())
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

            self.assertEqual(manifest.get("kind"), "m2-handoff-tables-1.0")
            self.assertIn("run_id", manifest)
            self.assertIn("snapshot_id", manifest)
            self.assertIn("code_revision", manifest)
            self.assertIn("run_status", manifest)
            self.assertEqual(manifest["snapshot_id"], "snapshot-fixture")
            run_manifest = processed_root / manifest["run_manifest_path"]
            first_bytes = run_manifest.read_bytes()
            self.assertEqual(manifest["run_manifest_sha256"], hashlib.sha256(first_bytes).hexdigest())
            self.assertEqual(json.loads(first_bytes)["run_id"], manifest["run_id"])
            self.assertIn("rows", manifest)
            self.assertIn("files", manifest)
            self.assertEqual(len(manifest["files"]), 5)
            for f_info in manifest["files"]:
                self.assertIn("path", f_info)
                self.assertIn("rows", f_info)
                self.assertIn("bytes", f_info)
                self.assertIn("sha256", f_info)
                self.assertEqual(len(f_info["sha256"]), 64)

            expected_tables = {"papers", "references", "elements", "hierarchy", "bibtex"}
            self.assertEqual(set(manifest["tables"].keys()), expected_tables)
            self.assertEqual(set(manifest["rows"].keys()), expected_tables)

            for table_name in expected_tables:
                table_dir = dest / table_name
                self.assertTrue(table_dir.is_dir(), f"Missing table directory: {table_name}")
                parquets = list(table_dir.glob("*.parquet"))
                self.assertGreater(len(parquets), 0, f"No parquet file in {table_name}")
                read_table = pq.read_table(parquets[0])
                self.assertGreater(read_table.num_rows, 0, f"Table {table_name} is unexpectedly empty")

            self.assertEqual(manifest["tables"]["papers"]["rows"], 1)
            self.assertEqual(manifest["tables"]["references"]["rows"], 1)
            self.assertEqual(manifest["tables"]["elements"]["rows"], 1)
            self.assertEqual(manifest["tables"]["hierarchy"]["rows"], 1)
            self.assertEqual(manifest["tables"]["bibtex"]["rows"], 1)
            export_parquet_tables(processed_root, input_root=raw_root, run_id="second-run")
            self.assertEqual(run_manifest.read_bytes(), first_bytes)

            ref_file = raw_pub / "reference_result.json"
            wrong = json.loads(ref_file.read_text(encoding="utf-8"))
            wrong["arxiv_id"] = "2602.99999"
            ref_file.write_text(json.dumps(wrong), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "reference receipt disagrees"):
                export_parquet_tables(processed_root, input_root=raw_root)

    @unittest.skipUnless(HAS_PYARROW, "pyarrow required for parquet export test")
    def test_handoff_requires_paired_prepared_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            raw.mkdir()
            (raw / "preparation.json").write_text(json.dumps({
                "schema_version": "m2-input-1.0", "run_id": "m1", "snapshot_id": "snapshot",
            }), encoding="utf-8")
            out = root / "out"
            out.mkdir()
            with self.assertRaisesRegex(ValueError, "requires both"):
                export_parquet_tables(out, input_root=raw)

    def test_archive_safety_bounds_and_rejection(self) -> None:
        """Verify archive_members rejects path traversal, symlinks, and oversized files."""
        import io
        import tarfile

        # 1. Unsafe path traversal
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            info = tarfile.TarInfo(name="../escape.tex")
            info.size = 5
            tf.addfile(info, io.BytesIO(b"hello"))
        with self.assertRaises(ValueError):
            archive_members(buf.getvalue())

        # 2. Backslash in path
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            info = tarfile.TarInfo(name=r"subdir\file.tex")
            info.size = 5
            tf.addfile(info, io.BytesIO(b"hello"))
        with self.assertRaises(ValueError):
            archive_members(buf.getvalue())

        # 3. Symlink rejection
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            info = tarfile.TarInfo(name="link.tex")
            info.type = tarfile.SYMTYPE
            info.linkname = "target.tex"
            tf.addfile(info)
        with self.assertRaises(ValueError):
            archive_members(buf.getvalue())

        # 4. Oversized member (>32MB)
        info = tarfile.TarInfo(name="large.tex")
        info.size = 34 * 1024 * 1024
        header = info.tobuf()
        with self.assertRaises(ValueError):
            archive_members(header)

    def test_salvage_missing_sources_dry_run_immutability(self) -> None:
        """Verify salvage in dry run mode scans candidates without writing or altering inputs."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            bundle = root / "bundle"
            cache = root / "cache"

            paper = raw / "2602.00100"
            v1 = paper / "v1"
            v1.mkdir(parents=True)
            (paper / "metadata.json").write_text(json.dumps({"arxiv_id": "2602.00100"}), encoding="utf-8")
            (v1 / "main.tex").write_text(r"\documentclass{article}\begin{document}text\end{document}", encoding="utf-8")

            summary = run_salvage(
                raw_root=raw,
                output_bundle=bundle,
                cache_dir=cache,
                dry_run=True,
            )

            self.assertEqual(summary["versions_verified"], 0)
            self.assertFalse(bundle.exists(), "Dry run must not create output bundle")

    def test_process_paper_with_recovery_manifest_end_to_end(self) -> None:
        """Verify process_paper resolves citations via recovery store without modifying raw input."""
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            bundle = root / "recovery_bundle"

            aid = "2602.09999"
            paper = raw / aid
            v1 = paper / "sources" / "v1"
            v1.mkdir(parents=True)

            tex_content = (
                r"\documentclass{article}\begin{document}"
                r"Cited text \cite{RecoveredKey}.\bibliography{refs}"
                r"\end{document}"
            )
            tex_file = v1 / "main.tex"
            tex_file.write_text(tex_content, encoding="utf-8")
            tex_sha = hashlib.sha256(tex_content.encode("utf-8")).hexdigest()

            # Prepare M1 receipt
            receipt_data = {
                "arxiv_id": aid,
                "version": 1,
                "files_sha256": {"main.tex": tex_sha},
                "result": {"source_paths": {}},
            }
            (paper / "sources" / ".v1.receipt.json").write_text(
                json.dumps(receipt_data), encoding="utf-8"
            )
            (paper / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": aid,
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )

            # Create recovery bundle
            bundle.mkdir(parents=True)
            bbl_dir = bundle / "bibliographies"
            bbl_dir.mkdir(parents=True)
            bbl_content = (
                r"\begin{thebibliography}{1}"
                r"\bibitem{RecoveredKey} Recovered Author, Title, 2026."
                r"\end{thebibliography}"
            )
            bbl_file = bbl_dir / f"{aid}v1.bbl"
            bbl_file.write_text(bbl_content, encoding="utf-8")
            bbl_sha = hashlib.sha256(bbl_content.encode("utf-8")).hexdigest()

            # Archive source (contains both main.tex and main.bbl as in real arXiv tarball)
            arch_dir = bundle / "archives"
            arch_dir.mkdir(parents=True)
            import io, tarfile
            arch_buf = io.BytesIO()
            with tarfile.open(fileobj=arch_buf, mode="w") as tf:
                info_tex = tarfile.TarInfo(name="main.tex")
                info_tex.size = len(tex_content.encode("utf-8"))
                tf.addfile(info_tex, io.BytesIO(tex_content.encode("utf-8")))

                info_bbl = tarfile.TarInfo(name="main.bbl")
                info_bbl.size = len(bbl_content.encode("utf-8"))
                tf.addfile(info_bbl, io.BytesIO(bbl_content.encode("utf-8")))
            arch_bytes = arch_buf.getvalue()
            arch_file = arch_dir / f"{aid}v1.source"
            arch_file.write_bytes(arch_bytes)
            arch_sha = hashlib.sha256(arch_bytes).hexdigest()

            expected_fp = hashlib.sha256(
                json.dumps(dict(status="success", files={"main.tex": tex_sha}),
                           ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
            ).hexdigest()

            manifest_content = {
                "kind": "m2-bibliography-recovery-1.0",
                "entries": {
                    f"{aid}v1": {
                        "source_url": f"https://export.arxiv.org/src/{aid}v1",
                        "source_fingerprint": expected_fp,
                        "source_hashes": {"main.tex": tex_sha},
                        "archive": f"archives/{aid}v1.source",
                        "archive_sha256": arch_sha,
                        "known_files": ["main.bbl", "main.tex"],
                        "artifacts": [
                            {
                                "path": f"bibliographies/{aid}v1.bbl",
                                "member": "main.bbl",
                                "sha256": bbl_sha,
                                "role": "bibliography",
                            }
                        ],
                    }
                },
            }
            manifest_path = bundle / "manifest.json"
            manifest_path.write_bytes(
                json.dumps(manifest_content, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode("utf-8")
            )

            # 1. Run WITHOUT recovery -> not export-ready (unresolved citation)
            res_without = process_paper(str(paper), str(out), force=True)
            self.assertFalse(res_without["export_ready"])
            self.assertEqual(res_without["unresolved_citation_keys"], 1)

            # 2. Run WITH recovery -> export-ready!
            res_with = process_paper(str(paper), str(out), force=True, recovery_manifest=str(manifest_path))
            self.assertTrue(res_with["export_ready"])
            self.assertEqual(res_with["unresolved_citation_keys"], 0)
            self.assertEqual(res_with["bibtex_entries_after_dedup"], 1)

            # 3. Check raw disk immutability: no .bbl was written into raw directory
            raw_v1_files = {p.name for p in v1.iterdir()}
            self.assertEqual(raw_v1_files, {"main.tex"}, "Raw sources must NEVER be mutated")

    def test_supplement_bbl_is_not_used_for_main_compilation_root(self) -> None:
        """Verify RecoveryStore.bibliographies strictly matches the main root .bbl and rejects supplement .bbl."""
        import io, tarfile, hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            bundle = root / "recovery_bundle"

            aid = "2602.08888"
            paper = raw / aid
            v1 = paper / "sources" / "v1"
            v1.mkdir(parents=True)

            # main.tex has root and cites both MainRef and SuppRef
            tex_content = (
                r"\documentclass{article}\begin{document}"
                r"Main citation \cite{MainKey}, supplement citation \cite{SuppKey}."
                r"\end{document}"
            )
            (v1 / "main.tex").write_text(tex_content, encoding="utf-8")
            tex_sha = hashlib.sha256(tex_content.encode("utf-8")).hexdigest()

            # M1 receipt
            receipt_data = {
                "arxiv_id": aid,
                "version": 1,
                "files_sha256": {"main.tex": tex_sha},
                "result": {"source_paths": {}},
            }
            (paper / "sources" / ".v1.receipt.json").write_text(
                json.dumps(receipt_data), encoding="utf-8"
            )
            (paper / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": aid,
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )

            # Recovery bundle with BOTH main.bbl (has MainKey) and supp.bbl (has SuppKey)
            bundle.mkdir(parents=True)
            bbl_dir = bundle / "bibliographies"
            bbl_dir.mkdir(parents=True)

            main_bbl_content = (
                r"\begin{thebibliography}{1}"
                r"\bibitem{MainKey} Main Author, Main Paper, 2026."
                r"\end{thebibliography}"
            )
            supp_bbl_content = (
                r"\begin{thebibliography}{1}"
                r"\bibitem{SuppKey} Supp Author, Supp Info, 2026."
                r"\end{thebibliography}"
            )
            main_bbl_file = bbl_dir / f"{aid}v1_main.bbl"
            main_bbl_file.write_bytes(main_bbl_content.encode("utf-8"))
            main_bbl_sha = hashlib.sha256(main_bbl_content.encode("utf-8")).hexdigest()

            supp_bbl_file = bbl_dir / f"{aid}v1_supp.bbl"
            supp_bbl_file.write_bytes(supp_bbl_content.encode("utf-8"))
            supp_bbl_sha = hashlib.sha256(supp_bbl_content.encode("utf-8")).hexdigest()

            arch_dir = bundle / "archives"
            arch_dir.mkdir(parents=True)
            arch_buf = io.BytesIO()
            with tarfile.open(fileobj=arch_buf, mode="w") as tf:
                info_tex = tarfile.TarInfo(name="main.tex")
                info_tex.size = len(tex_content.encode("utf-8"))
                tf.addfile(info_tex, io.BytesIO(tex_content.encode("utf-8")))

                info_mbbl = tarfile.TarInfo(name="main.bbl")
                info_mbbl.size = len(main_bbl_content.encode("utf-8"))
                tf.addfile(info_mbbl, io.BytesIO(main_bbl_content.encode("utf-8")))

                info_sbbl = tarfile.TarInfo(name="supp.bbl")
                info_sbbl.size = len(supp_bbl_content.encode("utf-8"))
                tf.addfile(info_sbbl, io.BytesIO(supp_bbl_content.encode("utf-8")))

            arch_bytes = arch_buf.getvalue()
            arch_file = arch_dir / f"{aid}v1.source"
            arch_file.write_bytes(arch_bytes)
            arch_sha = hashlib.sha256(arch_bytes).hexdigest()

            expected_fp = hashlib.sha256(
                json.dumps(dict(status="success", files={"main.tex": tex_sha}),
                           ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
            ).hexdigest()

            manifest_content = {
                "kind": "m2-bibliography-recovery-1.0",
                "entries": {
                    f"{aid}v1": {
                        "source_url": f"https://export.arxiv.org/src/{aid}v1",
                        "source_fingerprint": expected_fp,
                        "source_hashes": {"main.tex": tex_sha},
                        "archive": f"archives/{aid}v1.source",
                        "archive_sha256": arch_sha,
                        "known_files": ["main.bbl", "main.tex", "supp.bbl"],
                        "artifacts": [
                            {
                                "path": f"bibliographies/{aid}v1_main.bbl",
                                "member": "main.bbl",
                                "sha256": main_bbl_sha,
                                "role": "bibliography",
                            },
                            {
                                "path": f"bibliographies/{aid}v1_supp.bbl",
                                "member": "supp.bbl",
                                "sha256": supp_bbl_sha,
                                "role": "bibliography",
                            },
                        ],
                    }
                },
            }
            manifest_path = bundle / "manifest.json"
            manifest_path.write_bytes(
                json.dumps(manifest_content, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode("utf-8")
            )

            res = process_paper(str(paper), str(out), force=True, recovery_manifest=str(manifest_path))

            # MainKey was resolved via main.bbl, but SuppKey from supp.bbl was NOT loaded
            self.assertEqual(res["bibtex_entries_after_dedup"], 1)
            self.assertEqual(res["unresolved_citation_keys"], 1)
            # Therefore export_ready must be False because SuppKey remains unresolved!
            self.assertFalse(res["export_ready"], "SuppKey must not be resolved by supplement .bbl")

    def test_cache_invalidation_when_recovery_manifest_changes(self) -> None:
        """Verify cache is invalidated and paper is reprocessed if recovery manifest digest changes."""
        import io, tarfile, hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            bundle1 = root / "bundle1"
            bundle2 = root / "bundle2"

            aid = "2602.07777"
            paper = raw / aid
            v1 = paper / "sources" / "v1"
            v1.mkdir(parents=True)

            tex_content = r"\documentclass{article}\begin{document}Ref \cite{K1}.\end{document}"
            (v1 / "main.tex").write_text(tex_content, encoding="utf-8")
            tex_sha = hashlib.sha256(tex_content.encode("utf-8")).hexdigest()

            (paper / "sources" / ".v1.receipt.json").write_text(
                json.dumps({"arxiv_id": aid, "version": 1, "files_sha256": {"main.tex": tex_sha}, "result": {"source_paths": {}}}),
                encoding="utf-8",
            )
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )

            def make_bundle(bdir: Path, comment: str) -> Path:
                bdir.mkdir(parents=True)
                bbl_dir = bdir / "bibliographies"
                bbl_dir.mkdir(parents=True)
                bbl_c = f"% {comment}\n\\begin{{thebibliography}}{{1}}\n\\bibitem{{K1}} Auth, 2026.\n\\end{{thebibliography}}"
                bbl_bytes = bbl_c.encode("utf-8")
                (bbl_dir / f"{aid}v1.bbl").write_bytes(bbl_bytes)
                bbl_sha = hashlib.sha256(bbl_bytes).hexdigest()

                arch_dir = bdir / "archives"
                arch_dir.mkdir(parents=True)
                arch_buf = io.BytesIO()
                with tarfile.open(fileobj=arch_buf, mode="w") as tf:
                    info_tex = tarfile.TarInfo(name="main.tex")
                    info_tex.size = len(tex_content.encode("utf-8"))
                    tf.addfile(info_tex, io.BytesIO(tex_content.encode("utf-8")))
                    info_bbl = tarfile.TarInfo(name="main.bbl")
                    info_bbl.size = len(bbl_bytes)
                    tf.addfile(info_bbl, io.BytesIO(bbl_bytes))
                ab = arch_buf.getvalue()
                (arch_dir / f"{aid}v1.source").write_bytes(ab)
                arch_sha = hashlib.sha256(ab).hexdigest()
                fp = hashlib.sha256(
                    json.dumps(dict(status="success", files={"main.tex": tex_sha}), ensure_ascii=False, sort_keys=True).encode("utf-8")
                ).hexdigest()

                m_data = {
                    "kind": "m2-bibliography-recovery-1.0",
                    "comment": comment,
                    "entries": {
                        f"{aid}v1": {
                            "source_url": f"https://export.arxiv.org/src/{aid}v1",
                            "source_fingerprint": fp,
                            "source_hashes": {"main.tex": tex_sha},
                            "archive": f"archives/{aid}v1.source",
                            "archive_sha256": arch_sha,
                            "known_files": ["main.bbl", "main.tex"],
                            "artifacts": [{"path": f"bibliographies/{aid}v1.bbl", "member": "main.bbl", "sha256": bbl_sha, "role": "bibliography"}],
                        }
                    },
                }
                m_path = bdir / "manifest.json"
                m_path.write_bytes(json.dumps(m_data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode("utf-8"))
                return m_path

            m1 = make_bundle(bundle1, "bundle_v1")
            m2 = make_bundle(bundle2, "bundle_v2")

            # 1. Run with bundle 1
            r1 = process_paper(str(paper), str(out), recovery_manifest=str(m1))
            self.assertEqual(r1["status"], "ok")
            self.assertTrue(r1["export_ready"])

            # 2. Re-run untouched with same bundle 1 -> skipped
            r2 = process_paper(str(paper), str(out), recovery_manifest=str(m1))
            self.assertEqual(r2["status"], "skipped")

            # 3. Re-run with changed bundle 2 -> NOT skipped (reprocessed!)
            r3 = process_paper(str(paper), str(out), recovery_manifest=str(m2))
            self.assertEqual(r3["status"], "ok")

            # 4. Re-run with NO recovery manifest -> NOT skipped (reprocessed!)
            r4 = process_paper(str(paper), str(out), recovery_manifest=None)
            self.assertEqual(r4["status"], "ok")
            self.assertFalse(r4["export_ready"])

    def test_recovery_manifest_failure_raises_visibly(self) -> None:
        """Verify missing or invalid recovery manifest raises visibly instead of silently falling back."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            aid = "2602.05555"
            paper = raw / aid
            (paper / "v1").mkdir(parents=True)
            (paper / "v1" / "main.tex").write_text(r"\documentclass{article}\begin{document}test\end{document}", encoding="utf-8")
            (paper / "metadata.json").write_text(json.dumps({"arxiv_id": aid}), encoding="utf-8")

            # Missing manifest file
            with self.assertRaises(FileNotFoundError):
                process_paper(str(paper), str(out), recovery_manifest=str(root / "nonexistent_manifest.json"))

            # Malformed manifest file
            corrupt = root / "corrupt_manifest.json"
            corrupt.write_text("not json", encoding="utf-8")
            with self.assertRaises(Exception):
                process_paper(str(paper), str(out), recovery_manifest=str(corrupt))

    def test_cache_invalidation_when_recovery_bbl_tampered_or_deleted(self) -> None:
        """Verify cache refuses to skip if underlying recovery .bbl was tampered or deleted."""
        import io, tarfile, hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            bundle = root / "bundle"

            aid = "2602.06666"
            paper = raw / aid
            v1 = paper / "sources" / "v1"
            v1.mkdir(parents=True)

            tex_content = r"\documentclass{article}\begin{document}Ref \cite{K1}.\end{document}"
            (v1 / "main.tex").write_text(tex_content, encoding="utf-8")
            tex_sha = hashlib.sha256(tex_content.encode("utf-8")).hexdigest()

            (paper / "sources" / ".v1.receipt.json").write_text(
                json.dumps({"arxiv_id": aid, "version": 1, "files_sha256": {"main.tex": tex_sha}, "result": {"source_paths": {}}}),
                encoding="utf-8",
            )
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )

            bundle.mkdir(parents=True)
            bbl_dir = bundle / "bibliographies"
            bbl_dir.mkdir(parents=True)
            bbl_content = r"\begin{thebibliography}{1}\bibitem{K1} Auth, 2026.\end{thebibliography}"
            bbl_file = bbl_dir / f"{aid}v1.bbl"
            bbl_file.write_bytes(bbl_content.encode("utf-8"))
            bbl_sha = hashlib.sha256(bbl_content.encode("utf-8")).hexdigest()

            arch_dir = bundle / "archives"
            arch_dir.mkdir(parents=True)
            arch_buf = io.BytesIO()
            with tarfile.open(fileobj=arch_buf, mode="w") as tf:
                info_tex = tarfile.TarInfo(name="main.tex")
                info_tex.size = len(tex_content.encode("utf-8"))
                tf.addfile(info_tex, io.BytesIO(tex_content.encode("utf-8")))
                info_bbl = tarfile.TarInfo(name="main.bbl")
                info_bbl.size = len(bbl_content.encode("utf-8"))
                tf.addfile(info_bbl, io.BytesIO(bbl_content.encode("utf-8")))
            ab = arch_buf.getvalue()
            (arch_dir / f"{aid}v1.source").write_bytes(ab)
            arch_sha = hashlib.sha256(ab).hexdigest()
            fp = hashlib.sha256(
                json.dumps(dict(status="success", files={"main.tex": tex_sha}), ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()

            m_data = {
                "kind": "m2-bibliography-recovery-1.0",
                "entries": {
                    f"{aid}v1": {
                        "source_url": f"https://export.arxiv.org/src/{aid}v1",
                        "source_fingerprint": fp,
                        "source_hashes": {"main.tex": tex_sha},
                        "archive": f"archives/{aid}v1.source",
                        "archive_sha256": arch_sha,
                        "known_files": ["main.bbl", "main.tex"],
                        "artifacts": [{"path": f"bibliographies/{aid}v1.bbl", "member": "main.bbl", "sha256": bbl_sha, "role": "bibliography"}],
                    }
                },
            }
            m_path = bundle / "manifest.json"
            m_path.write_bytes(json.dumps(m_data, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode("utf-8"))

            # 1. Run with valid recovery bundle -> ok, export_ready
            r1 = process_paper(str(paper), str(out), recovery_manifest=str(m_path))
            self.assertEqual(r1["status"], "ok")
            self.assertTrue(r1["export_ready"])

            # 2. Re-run untouched -> skipped
            r2 = process_paper(str(paper), str(out), recovery_manifest=str(m_path))
            self.assertEqual(r2["status"], "skipped")

            # 3. Deliberately tamper with the .bbl file on disk (manifest.json remains UNCHANGED!)
            bbl_file.write_bytes(b"% tampered content\n")

            # 4. Re-run -> cache MUST be invalidated (recovery_files_ok fails), runner does NOT skip!
            # Since .bbl checksum no longer matches manifest artifact sha256, recovery query raises!
            with self.assertRaises(ValueError):
                process_paper(str(paper), str(out), recovery_manifest=str(m_path))

            # 5. Delete the .bbl file entirely -> cache invalidated, raises!
            bbl_file.unlink()
            with self.assertRaises(Exception):
                process_paper(str(paper), str(out), recovery_manifest=str(m_path))

    def test_v2_without_recovery_bbl_does_not_alias_v1_bbl_dedup_rename(self) -> None:
        """2606.16395/v2 regression: v1.bbl dedup rename does not fabricate a v2 alias without v2 recovery."""
        import io, tarfile, hashlib
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            bundle = root / "bundle"
            aid = "2606.16395"
            paper = raw / "2606-16395"
            v1 = paper / "sources" / "v1"
            v2 = paper / "sources" / "v2"
            v1.mkdir(parents=True)
            v2.mkdir(parents=True)

            v1_tex = r"\documentclass{article}\begin{document}See \cite{CBM:2025voh} and \cite{cbmSTS2025}.\end{document}"
            v2_tex = r"\documentclass{article}\begin{document}See \cite{CBM:2025voh} and \cite{cbmSTS2025} and \cite{Du:2024wjm}.\end{document}"
            (v1 / "CBM-overview.tex").write_text(v1_tex, encoding="utf-8")
            (v2 / "CBM-overview.tex").write_text(v2_tex, encoding="utf-8")
            v1_sha = hashlib.sha256(v1_tex.encode("utf-8")).hexdigest()
            v2_sha = hashlib.sha256(v2_tex.encode("utf-8")).hexdigest()
            (paper / "sources" / ".v1.receipt.json").write_text(
                json.dumps({"arxiv_id": aid, "version": 1, "files_sha256": {"CBM-overview.tex": v1_sha}, "result": {"source_paths": {}}}),
                encoding="utf-8",
            )
            (paper / "sources" / ".v2.receipt.json").write_text(
                json.dumps({"arxiv_id": aid, "version": 2, "files_sha256": {"CBM-overview.tex": v2_sha}, "result": {"source_paths": {}}}),
                encoding="utf-8",
            )
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}, {"version": "v2", "source_status": "ok"}]}),
                encoding="utf-8",
            )

            bbl_content = (
                "\\begin{thebibliography}{2}\n"
                "\\bibitem{CBM:2025voh} A. Agarwal et al.: Performance of the prototype Silicon Tracking System of the CBM experiment tested with heavy-ion beams at SIS18. (2026) arXiv:2505.20517\n"
                "\\bibitem{cbmSTS2025} T.C. Collaboration: Performance of the prototype Silicon Tracking System of the CBM experiment tested with heavy-ion beams at SIS18 (2025). \\url{https://arxiv.org/abs/2505.20517}\n"
                "\\end{thebibliography}\n"
            )
            bundle.mkdir(parents=True)
            (bundle / "bibliographies").mkdir()
            (bundle / "archives").mkdir()
            bbl_bytes = bbl_content.encode("utf-8")
            (bundle / "bibliographies" / f"{aid}v1.bbl").write_bytes(bbl_bytes)
            bbl_sha = hashlib.sha256(bbl_bytes).hexdigest()

            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tf:
                for name, data in (("CBM-overview.tex", v1_tex.encode("utf-8")), ("CBM-overview.bbl", bbl_bytes)):
                    info = tarfile.TarInfo(name=name)
                    info.size = len(data)
                    tf.addfile(info, io.BytesIO(data))
            ab = buf.getvalue()
            (bundle / "archives" / f"{aid}v1.source").write_bytes(ab)
            fp = hashlib.sha256(
                json.dumps(dict(status="success", files={"CBM-overview.tex": v1_sha}), ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            m_path = bundle / "manifest.json"
            m_path.write_bytes(json.dumps({
                "kind": "m2-bibliography-recovery-1.0",
                "entries": {
                    f"{aid}v1": {
                        "source_url": f"https://export.arxiv.org/src/{aid}v1",
                        "source_fingerprint": fp,
                        "source_hashes": {"CBM-overview.tex": v1_sha},
                        "archive": f"archives/{aid}v1.source",
                        "archive_sha256": hashlib.sha256(ab).hexdigest(),
                        "known_files": ["CBM-overview.bbl", "CBM-overview.tex"],
                        "artifacts": [{"path": f"bibliographies/{aid}v1.bbl", "member": "CBM-overview.bbl", "sha256": bbl_sha, "role": "bibliography"}],
                    }
                },
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))

            res = process_paper(str(paper), str(out), recovery_manifest=str(m_path))
            stats = json.loads((out / "2606-16395" / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(res["bibtex_entries_after_dedup"], 1)
            self.assertEqual(stats["version_status"], {"1": "parsed", "2": "partial"})
            self.assertFalse(stats["export_ready"])
            self.assertEqual(stats["unresolved_citation_keys"]["v2"], ["Du:2024wjm", "cbmSTS2025"])


if __name__ == "__main__":
    unittest.main()

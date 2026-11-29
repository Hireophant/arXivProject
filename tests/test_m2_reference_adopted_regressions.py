"""Regression tests for M2-1 through M2-11 upgrades adopted from reference repo."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import logging
import os
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.m2 import bib, gather, normalize, run_m2, salvage_missing_sources
from src.m2.store import ElementRecord, HierarchyRecord, PublicationStore
from src.parsing.recovery import build_recovery_manifest


def _write(base: Path, rel: str, content: str, encoding: str = "utf-8") -> Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding=encoding)
    return path


def _make_targz_bytes(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _receipt_for(files: dict[str, bytes]) -> dict:
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return {
        "status": "success",
        "files_sha256": hashes,
        "result": {},
    }


# ---------------------------------------------------------------------------
# M2-1: \href{url}{title} and $ math handling in latex_to_text
# ---------------------------------------------------------------------------


def test_m2_1_href_and_math_preservation() -> None:
    assert bib.latex_to_text(r"\href{https://example.org}{A {Linked} Title}") == "A Linked Title"
    assert bib.latex_to_text(r"\href{https://example.org}{}") == "https://example.org"
    assert bib.latex_to_text(r"\href{https://example.org}") == "https://example.org"
    assert bib._clean_field(r"\href") is None
    assert (
        bib.latex_to_text(r'\href[pdfnewwindow]{https://example.org}{\emph{Styled} M\"uller}')
        == "Styled Müller"
    )
    assert (
        bib.latex_to_text(r"{\sl A study of $\tilde{A}$, light, and matter\/}")
        == r"A study of $\tilde{A}$, light, and matter"
    )
    assert bib._clean_field("Rates in $3.2$, and beyond.") == "Rates in $3.2$, and beyond"
    assert bib.latex_to_text(r"Cost is \$5 and $\alpha+\beta$") == r"Cost is $5 and $\alpha+\beta$"
    assert bib.latex_to_text(r"Inline \(\frac{1}{2}\) and $5") == r"Inline $\frac{1}{2}$ and 5"


# ---------------------------------------------------------------------------
# M2-2: BibLaTeX/Biber .bbl parser & recovery integration
# ---------------------------------------------------------------------------


_SAMPLE_BIBLATEX_BBL = (
    "% $ biblatex auxiliary file $\r\n"
    "\\begingroup\r\n"
    "\\refsection{0}\r\n"
    "  \\datalist[entry]{none/global//global/global}\r\n"
    "    \\entry{vaswani2017}{inproceedings}{}\r\n"
    "      \\name{author}{2}{}{\r\n"
    "        {{hash=abc}{family={Vaswani}, familyi={V\\bibinitperiod}, given={Ashish}, giveni={A\\bibinitperiod}}}{}%\r\n"
    "        {{hash=def}{family={Waals}, familyi={W\\bibinitperiod}, prefix={van der}, given={Johannes}, suffix={Jr}}}{}%\r\n"
    "      }\r\n"
    "      \\field{title}{Attention Is {All} You Need}\r\n"
    "      \\field{booktitle}{Advances in Neural Information Processing Systems}\r\n"
    "      \\field{year}{2017}\r\n"
    "      \\verb{doi}\r\n"
    "      \\verb 10.5555/3295222.3295349\r\n"
    "      \\endverb\r\n"
    "      \\verb{eprint}\r\n"
    "      \\verb 1706.03762\r\n"
    "      \\endverb\r\n"
    "      \\verb{url}\r\n"
    "      \\verb https://arxiv.org/abs/1706.03762\r\n"
    "      \\endverb\r\n"
    "    \\endentry\r\n"
    "    \\entry{org2024}{misc}{}\r\n"
    "      \\name{author}{1}{}{\r\n"
    "        {{literal={Open Research Group}}}{}%\r\n"
    "      }\r\n"
    "      \\field{title}{Shared Benchmarks}\r\n"
    "      \\field{journaltitle}{Journal of Benchmarks}\r\n"
    "      \\field{year}{2024}\r\n"
    "    \\endentry\r\n"
    "  \\enddatalist\r\n"
    "\\endgroup\r\n"
    "\\endinput\r\n"
)


def test_m2_2_biblatex_entries_and_extract_bbl(tmp_path: Path) -> None:
    bib_text = bib._biblatex_entries(_SAMPLE_BIBLATEX_BBL)
    assert "@inproceedings{vaswani2017," in bib_text
    assert "@misc{org2024," in bib_text

    vdir = tmp_path / "2605-00001" / "v1"
    _write(vdir, "main.tex", r"\documentclass{article}\begin{document}\cite{vaswani2017}\cite{org2024}\end{document}")
    _write(vdir, "main.bbl", _SAMPLE_BIBLATEX_BBL)

    entries = bib.extract(vdir, r"\documentclass{article}\begin{document}\cite{vaswani2017}\cite{org2024}\end{document}")
    by_key = {e.citation_key: e for e in entries}
    assert set(by_key) == {"vaswani2017", "org2024"}
    e1 = by_key["vaswani2017"]
    assert e1.source == "bbl"
    assert e1.title == "Attention Is All You Need"
    assert e1.authors == ["Ashish Vaswani", "Johannes van der Waals Jr"]
    assert e1.year == 2017
    assert e1.doi == "10.5555/3295222.3295349"
    assert e1.eprint == "1706.03762"
    assert e1.journal == "Advances in Neural Information Processing Systems"

    e2 = by_key["org2024"]
    assert e2.authors == ["Open Research Group"]
    assert e2.journal == "Journal of Benchmarks"


def test_m2_2_biblatex_recovery_roundtrip_process_paper(tmp_path: Path) -> None:
    raw_root = tmp_path / "raw"
    bundle_dir = tmp_path / "bundle"
    out_root = tmp_path / "out"

    aid = "2605.00010"
    main_tex = b"\\documentclass{article}\n\\begin{document}\nSee \\cite{vaswani2017}.\n\\end{document}\n"
    tex_sha = hashlib.sha256(main_tex).hexdigest()
    paper_dir = raw_root / aid
    vdir = paper_dir / "sources" / "v1"
    vdir.mkdir(parents=True)
    (vdir / "main.tex").write_bytes(main_tex)
    _write(paper_dir, "metadata.json", json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}))
    (paper_dir / "sources" / ".v1.receipt.json").write_text(
        json.dumps({"arxiv_id": aid, "version": 1, "files_sha256": {"main.tex": tex_sha}, "result": {"source_paths": {}}}),
        encoding="utf-8",
    )

    bbl_bytes = _SAMPLE_BIBLATEX_BBL.encode("utf-8")
    bbl_sha = hashlib.sha256(bbl_bytes).hexdigest()
    (bundle_dir / "bibliographies").mkdir(parents=True)
    (bundle_dir / "bibliographies" / f"{aid}v1.bbl").write_bytes(bbl_bytes)
    arch_bytes = _make_targz_bytes({"main.tex": main_tex, "main.bbl": bbl_bytes})
    (bundle_dir / "archives").mkdir(parents=True)
    (bundle_dir / "archives" / f"{aid}v1.source").write_bytes(arch_bytes)
    arch_sha = hashlib.sha256(arch_bytes).hexdigest()
    fp = hashlib.sha256(
        json.dumps(dict(status="success", files={"main.tex": tex_sha}), ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    manifest_data = {
        "kind": "m2-bibliography-recovery-1.0",
        "entries": {
            f"{aid}v1": {
                "source_url": f"https://export.arxiv.org/src/{aid}v1",
                "source_fingerprint": fp,
                "source_hashes": {"main.tex": tex_sha},
                "archive": f"archives/{aid}v1.source",
                "archive_sha256": arch_sha,
                "known_files": ["main.bbl", "main.tex"],
                "artifacts": [
                    {"path": f"bibliographies/{aid}v1.bbl", "member": "main.bbl", "sha256": bbl_sha, "role": "bibliography"}
                ],
            }
        },
    }
    manifest_path = bundle_dir / "manifest.json"
    manifest_path.write_bytes(json.dumps(manifest_data, ensure_ascii=False, sort_keys=True).encode("utf-8"))

    res = run_m2.process_paper(str(paper_dir), str(out_root), recovery_manifest=str(manifest_path))
    assert res["export_ready"] is True
    assert res["bibtex_entries_after_dedup"] == 2
    assert res["unresolved_citation_keys"] == 0


# ---------------------------------------------------------------------------
# M2-3: crossref identity isolation vs xdata full inheritance
# ---------------------------------------------------------------------------


def test_m2_3_crossref_isolation_vs_xdata_and_dedup() -> None:
    bib_raw = """
    @proceedings{proc2024,
      title = {Proceedings of Conf 2024},
      booktitle = {Proc. Conf. 2024},
      editor = {Editor One},
      author = {Program Chair},
      year = {2024},
      doi = {10.1000/proc2024},
      url = {https://conf.example/2024},
      eprint = {2401.00001}
    }
    @inproceedings{paperA,
      author = {Alice Author},
      title = {Paper A Title},
      crossref = {proc2024}
    }
    @inproceedings{paperB,
      author = {Bob Author},
      title = {Paper B Title},
      crossref = {proc2024}
    }
    @inproceedings{bareChild,
      crossref = {proc2024}
    }
    @xdata{xparent,
      author = {Xdata Author},
      journal = {Xdata Journal},
      year = {2023},
      publisher = {Xdata Press}
    }
    @article{xchild,
      title = {From Xdata},
      xdata = {xparent}
    }
    """
    records = bib.parse_bib_text(bib_raw, is_bibtex=True)
    by_id = {r["ID"]: r for r in records}

    # Container venue/date inherited
    assert by_id["paperA"]["booktitle"] == "Proc. Conf. 2024"
    assert by_id["paperA"]["year"] == "2024"

    # Identity fields MUST NOT leak through crossref
    for forbidden in ("title", "author", "editor", "doi", "url", "eprint"):
        assert forbidden not in by_id["bareChild"]
    assert "doi" not in by_id["paperA"]
    assert "url" not in by_id["paperA"]
    assert "eprint" not in by_id["paperA"]

    # xdata keeps full inheritance
    assert by_id["xchild"]["author"] == "Xdata Author"
    assert by_id["xchild"]["journal"] == "Xdata Journal"
    assert by_id["xchild"]["publisher"] == "Xdata Press"

    # Dedup must keep paperA and paperB distinct (no leaked DOI/title)
    e_a = bib._bib_record_to_entry(by_id["paperA"], "2605-00001")
    e_b = bib._bib_record_to_entry(by_id["paperB"], "2605-00001")
    unified, _, _ = bib.dedup({1: [e_a, e_b]}, return_conflicts=True)
    assert len(unified) == 2


# ---------------------------------------------------------------------------
# M2-4: Leading \newblock 2-block fix
# ---------------------------------------------------------------------------


def test_m2_4_leading_newblock_two_and_three_blocks() -> None:
    bbl_two = (
        "\\begin{thebibliography}{9}\n"
        "\\bibitem{st}\n"
        "\\newblock Stefano Serra-Capizzano and Eugene Tyrtyshnikov. Any circulant-like preconditioner is not superlinear.\n"
        "\\newblock {\\em SIAM J. Matrix Anal. Appl.}, 21: 431--439, 1999.\n"
        "\\bibitem{three}\n"
        "\\newblock A. Author and B. Writer.\n"
        "\\newblock Three Block Title.\n"
        "\\newblock {\\em J. Three}, 2020.\n"
        "\\bibitem{cmd}\n"
        "\\newblockx A. Author, Normal Title, {\\em J. Norm}, 2021.\n"
        "\\end{thebibliography}\n"
    )
    entries = {e.citation_key: e for e in bib.parse_bibitems(bbl_two, "2409-20363", "bibitem")}
    st = entries["st"]
    assert st.authors == ["Stefano Serra-Capizzano", "Eugene Tyrtyshnikov"]
    assert st.title == "Any circulant-like preconditioner is not superlinear"
    assert st.journal == "SIAM J. Matrix Anal. Appl"
    assert st.year == 1999

    three = entries["three"]
    assert three.title == "Three Block Title"
    assert three.journal == "J. Three"
    assert three.year == 2020

    assert entries["cmd"].citation_key == "cmd"


# ---------------------------------------------------------------------------
# M2-5: alignat{n} preservation & _is_empty_formula
# ---------------------------------------------------------------------------


def test_m2_5_alignat_preservation_and_empty_formula() -> None:
    out1 = normalize.normalize_math(r"\begin{alignat}{2}a&=b&\quad c&=d\end{alignat}")
    assert out1 == r"\begin{equation}\begin{alignedat}{2}a&=b&\quad c&=d\end{alignedat}\end{equation}"
    assert normalize.normalize_math(out1) == out1

    out2 = normalize.normalize_math(r"\begin{alignat*} {3} a&=b\end{alignat*}")
    assert out2 == r"\begin{equation}\begin{alignedat}{3}a&=b\end{alignedat}\end{equation}"
    assert normalize.normalize_math(out2) == out2

    assert run_m2._is_empty_formula(r"\begin{equation}\begin{alignedat}{2}\label{eq:1}\end{alignedat}\end{equation}")
    assert not run_m2._is_empty_formula(out1)


# ---------------------------------------------------------------------------
# M2-6: Control-word spacing & empty math delimiters
# ---------------------------------------------------------------------------


def test_m2_6_control_word_spacing_and_empty_math_delimiters() -> None:
    assert normalize.clean(r"$\alpha\hspace{1em}x$") == r"$\alpha x$"
    assert normalize.clean(r"$\alpha\textbf{x}$") == r"$\alpha x$"
    assert normalize.clean(r"\alpha{\bf x}") == r"\alpha x"
    assert normalize.clean("micro% c\nscope.") == "microscope."
    assert normalize.clean("$\\alpha% c\nx$") == "$\\alpha x$"
    assert r"\\" in normalize.clean(r"\begin{tabular}{c}A\\\midrule[1pt] B\end{tabular}")

    assert normalize.normalize_math(r"\begin{math}\end{math}") == r"\begin{math}\end{math}"
    assert normalize.normalize_math(r"a \(\) b \(\) c") == r"a \(\) b \(\) c"
    res = normalize.normalize_math(r"a \begin{math} \end{math} b \begin{math}\end{math} c")
    assert "$$" not in res
    assert r"\begin{equation}" not in res
    assert normalize.normalize_math("$$   $$") == "$$   $$"


# ---------------------------------------------------------------------------
# M2-7: Option B missing \input classification
# ---------------------------------------------------------------------------


def test_m2_7_option_b_missing_input_classification(tmp_path: Path) -> None:
    vdir = tmp_path / "2605-00002" / "v1"
    _write(
        vdir,
        "main.tex",
        (
            "\\documentclass{article}\n"
            "\\input{physics}\n"
            "\\input{epsf}\n"
            "\\input{xy}\n"
            "\\input{macros}\n"
            "\\input{preamble.tex}\n"
            "\\input{diagram.tikz}\n"
            "\\input{plot.pdf_tex}\n"
            "\\input{custom.sty}\n"
            "\\begin{document}\n"
            "Hello world.\n"
            "\\end{document}\n"
        ),
    )
    res = gather.flatten(vdir)
    assert res.missing_files == []
    assert any(d == "missing_distribution_input: physics" for d in res.diagnostics)
    assert any(d == "missing_preamble_input: macros" for d in res.diagnostics)
    assert any(d == "missing_preamble_input: preamble.tex" for d in res.diagnostics)
    assert any(d == "missing_input: diagram.tikz" for d in res.diagnostics)
    assert not any(d.startswith("missing_include:") for d in res.diagnostics)

    # Path-qualified distribution names, body macros, and unrecognized preamble inputs MUST remain missing_files
    vdir2 = tmp_path / "2605-00003" / "v1"
    _write(
        vdir2,
        "main.tex",
        (
            "\\documentclass{article}\n"
            "\\input{./physics}\n"
            "\\input{sections/physics}\n"
            "\\input{genuinely_missing_chapter}\n"
            "\\input{body.inc}\n"
            "\\begin{document}\n"
            "\\input{macros}\n"
            "\\end{document}\n"
        ),
    )
    res2 = gather.flatten(vdir2)
    assert res2.missing_files == [
        "./physics",
        "body.inc",
        "genuinely_missing_chapter",
        "macros",
        "sections/physics",
    ]


def test_m2_7_included_begin_document_flips_in_body(tmp_path: Path) -> None:
    vdir = tmp_path / "2605-00004" / "v1"
    _write(vdir, "main.tex", "\\documentclass{article}\n\\input{start}\n\\input{macros}\n\\end{document}\n")
    _write(vdir, "start.tex", "\\begin{document}\nIntro.")
    res = gather.flatten(vdir)
    assert res.missing_files == ["macros"]


# ---------------------------------------------------------------------------
# M2-8: Extended conditionals, verbatim protection, \lstinline
# ---------------------------------------------------------------------------


def test_m2_8_conditionals_verbatim_and_lstinline(tmp_path: Path) -> None:
    vdir = tmp_path / "2605-00005" / "v1"
    _write(
        vdir,
        "main.tex",
        (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\iftrue\\input{yes}\\else\\input{no_a}\\fi\n"
            "\\ifnum -2<1\\relax\\input{yes2}\\else\\input{no_b}\\fi\n"
            "\\ifnum 10=2 \\input{no_c}\\else\\input{yes3}\\fi\n"
            "\\ifnum 1>0\\more \\fi\n"
            "\\ifthenelse{\\equal{a}{b}}{\\input{missing_a}}{\\input{missing_b}}\n"
            "\\lstinline[columns=fixed]{\\input{fake_lst}}\n"
            "\\lstinline[columns=fixed]|50%| % real comment\n"
            "\\begin{verbatim}\n"
            "\\begin{comment}\n"
            "\\iffalse\n"
            "\\input{fake_verb}\n"
            "\\endinput\n"
            "\\end{verbatim}\n"
            "\\begin{lstlisting}\n"
            "\\input{fake_lst_env}\n"
            "\\end{lstlisting}\n"
            "Tail text.\n"
            "\\end{document}\n"
        ),
    )
    _write(vdir, "yes.tex", "YES1.")
    _write(vdir, "yes2.tex", "YES2.")
    _write(vdir, "yes3.tex", "YES3.")
    res = gather.flatten(vdir)
    assert res.missing_files == []
    assert "YES1." in res.text
    assert "YES2." in res.text
    assert "YES3." in res.text
    assert "Tail text." in res.text
    assert "50%" in res.text
    assert "real comment" not in res.text
    assert "unsupported_conditional: \\ifthenelse" in res.diagnostics


# ---------------------------------------------------------------------------
# M2-9: title_hint root disambiguation
# ---------------------------------------------------------------------------


def test_m2_9_title_hint_and_letter_root_selection(tmp_path: Path) -> None:
    paper_dir = tmp_path / "2605-00006"
    vdir = paper_dir / "sources" / "v1"
    _write(paper_dir, "metadata.json", json.dumps({"arxiv_id": "2605-00006", "title": "Quantum Gravity Survey"}))
    _write(
        vdir,
        "alpha.tex",
        (
            "\\documentclass{article}\n"
            "\\title{Other Unrelated Note}\n"
            "\\begin{document}Other body.\\end{document}\n"
        ),
    )
    _write(
        vdir,
        "beta.tex",
        (
            "\\documentclass{article}\n"
            "% \\title{Other Unrelated Note}\n"
            "\\iffalse\\title{Wrong}\\fi\n"
            "\\begin{verbatim}\\title{Wrong}\\end{verbatim}\n"
            "\\if1\\blind\\title{Quantum Gravity Survey}\\fi\n"
            "\\begin{document}Real manuscript body.\\end{document}\n"
        ),
    )
    res = gather.flatten(vdir, title_hint="Quantum Gravity Survey")
    assert res.root == "beta.tex"
    assert "root_selected_by_title: beta.tex" in res.diagnostics
    assert not any(d.startswith("multiple_root_candidates") for d in res.diagnostics)

    out_root = tmp_path / "out"
    proc = run_m2.process_paper(str(paper_dir), str(out_root))
    assert proc["export_ready"] is True
    assert proc["versions_parsed"] == 1

    # PRL_Letter.tex vs supplement.tex should pick PRL_Letter.tex
    vdir_letter = tmp_path / "2605-00007" / "v1"
    _write(vdir_letter, "PRL_Letter.tex", "\\documentclass{revtex4-2}\\begin{document}Letter.\\end{document}")
    _write(vdir_letter, "supplement.tex", "\\documentclass{article}\\begin{document}" + "S " * 200 + "\\end{document}")
    res_l = gather.flatten(vdir_letter)
    assert res_l.root == "PRL_Letter.tex"
    assert "root_selected_by_name: PRL_Letter.tex" in res_l.diagnostics


# ---------------------------------------------------------------------------
# M2-10: Duplicate BibTeX fields & multiline/malformed header fast path
# ---------------------------------------------------------------------------


def test_m2_10_duplicate_fields_and_multiline_headers(caplog: pytest.LogCaptureFixture) -> None:
    bib_text = (
        "@misc\n"
        "{multiline,\n"
        "  title = {First Title},\n"
        "  title = {Second Title},\n"
        "  year = {2020}\n"
        "}\n"
        "@misc % header comment\n"
        "{commented_hdr,\n"
        "  title = {Header Comment Title},\n"
        "  year = {2021}\n"
        "}\n"
        "@article{@article{doubled, title = {Doubled Header}, year = {2022}}}\n"
        "@misc{literal, title = {Example @misc\n{nested}}, year = {2023}}\n"
    )
    diags: list[dict] = []
    with caplog.at_level(logging.WARNING, logger="src.m2.bib"):
        with patch("src.m2.bib._bibtexparser_loads", side_effect=AssertionError("must not call bibtexparser")):
            records = bib.parse_bib_text(bib_text, diagnostics=diags)

    by_id = {r["ID"]: r for r in records}
    assert set(by_id) == {"multiline", "commented_hdr", "doubled", "literal"}
    assert by_id["multiline"]["title"] == "Second Title"
    assert by_id["commented_hdr"]["title"] == "Header Comment Title"
    assert by_id["doubled"]["title"] == "Doubled Header"
    assert by_id["literal"]["title"] == "Example @misc\n{nested}"
    assert any("duplicate_field_conflict" in rec.message for rec in caplog.records)
    assert any(d["code"] == "duplicate_field_conflict" and d["chosen"] == "Second Title" for d in diags)
    assert any(d["code"] == "multiline_entry_header" for d in diags)


# ---------------------------------------------------------------------------
# M2-11: code_revision, negative --workers, _validate_publication_store, salvage
# ---------------------------------------------------------------------------


def test_m2_11_code_revision_and_negative_workers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out_root = tmp_path / "out"
    out_root.mkdir()
    tables_dir = run_m2.export_parquet_tables(out_root, export_mode="working")
    manifest = json.loads((tables_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["code_revision"] not in ("", "unknown", None)

    args = argparse.Namespace(
        input=str(tmp_path),
        output=str(out_root),
        workers=-1,
        limit=None,
        force=False,
        reprocess_papers=None,
        parquet=False,
        recovery=None,
        export_mode="handoff",
        archive=None,
        inventory=False,
    )
    with pytest.raises(ValueError, match="workers"):
        run_m2.run(args)

    monkeypatch.setattr(sys, "argv", ["run_m2.py", "--input", str(tmp_path), "--workers", "-2"])
    with pytest.raises(SystemExit):
        run_m2.main()


def test_m2_11_validate_publication_store_hardening() -> None:
    # Valid store with abstract + list/item + paragraph under item
    valid = PublicationStore("2605-00008")
    root_id = "2605-00008#root-v1"
    abs_id = "2605-00008#abstract-1"
    list_id = "2605-00008#list-1"
    item_id = "2605-00008#item-1"
    para_id = "2605-00008#paragraph-1"
    sent_id = "2605-00008#sentence-1"
    valid.elements = {
        root_id: ElementRecord(root_id, "2605-00008", "document", "Version 1 root"),
        abs_id: ElementRecord(abs_id, "2605-00008", "abstract", "Abstract"),
        list_id: ElementRecord(list_id, "2605-00008", "list", "itemize"),
        item_id: ElementRecord(item_id, "2605-00008", "item", ""),
        para_id: ElementRecord(para_id, "2605-00008", "paragraph", "Subheading"),
        sent_id: ElementRecord(sent_id, "2605-00008", "sentence", "Item text."),
    }
    valid.hierarchy = {
        HierarchyRecord("2605-00008", 1, abs_id, root_id),
        HierarchyRecord("2605-00008", 1, list_id, root_id),
        HierarchyRecord("2605-00008", 1, item_id, list_id),
        HierarchyRecord("2605-00008", 1, para_id, item_id),
        HierarchyRecord("2605-00008", 1, sent_id, para_id),
    }
    ok, errs = run_m2._validate_publication_store(valid)
    assert ok, errs

    # Invalid store: References heading, cycle, leaf_as_parent, invalid_item_parent
    bad = PublicationStore("2605-00009")
    r_id = "2605-00009#root-v1"
    ref_h = "2605-00009#section-ref"
    a_id = "2605-00009#section-a"
    b_id = "2605-00009#section-b"
    s_id = "2605-00009#sentence-1"
    it_id = "2605-00009#item-1"
    bad.elements = {
        r_id: ElementRecord(r_id, "2605-00009", "document", "Version 1 root"),
        ref_h: ElementRecord(ref_h, "2605-00009", "section", "References"),
        a_id: ElementRecord(a_id, "2605-00009", "section", "A"),
        b_id: ElementRecord(b_id, "2605-00009", "section", "B"),
        s_id: ElementRecord(s_id, "2605-00009", "sentence", "Leaf."),
        it_id: ElementRecord(it_id, "2605-00009", "item", "Orphan item"),
    }
    bad.hierarchy = {
        HierarchyRecord("2605-00009", 1, ref_h, r_id),
        HierarchyRecord("2605-00009", 1, a_id, b_id),
        HierarchyRecord("2605-00009", 1, b_id, a_id),
        HierarchyRecord("2605-00009", 1, s_id, r_id),
        HierarchyRecord("2605-00009", 1, it_id, s_id),
    }
    ok_bad, errs_bad = run_m2._validate_publication_store(bad)
    assert not ok_bad
    assert any(e.startswith("references_heading_element:") for e in errs_bad)
    assert any(e.startswith("cycle_detected:") for e in errs_bad)
    assert any(e.startswith("unreachable_from_root:") for e in errs_bad)
    assert any(e.startswith("leaf_as_parent:") for e in errs_bad)
    assert any(e.startswith("invalid_item_parent:") for e in errs_bad)


def test_m2_11_salvage_contact_email_range_resume_gzip_and_atomic_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_root = tmp_path / "raw"
    cache_dir = tmp_path / "cache"
    paper_dir = raw_root / "2605-00020"
    vdir = paper_dir / "sources" / "v1"
    vdir.mkdir(parents=True)
    main_tex = b"\\documentclass{article}\\begin{document}Hi\\end{document}"
    (vdir / "main.tex").write_bytes(main_tex)
    (paper_dir / "sources" / ".v1.receipt.json").write_text(
        json.dumps(_receipt_for({"main.tex": main_tex})), encoding="utf-8"
    )
    archive_bytes = _make_targz_bytes({"main.tex": main_tex, "main.bbl": b"\\bibitem{k} A."})

    # 1. CONTACT_EMAIL + Range resume across truncated read
    monkeypatch.setenv("CONTACT_EMAIL", "team@example.edu")
    seen_requests: list[dict[str, str]] = []
    split_at = len(archive_bytes) // 2

    class _MockResp:
        def __init__(self, status: int, headers: dict[str, str], payload: bytes) -> None:
            self.status = status
            self.headers = headers
            self._stream = io.BytesIO(payload)

        def read(self, n: int = -1) -> bytes:
            return self._stream.read(n)

        def __enter__(self) -> "_MockResp":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def _mock_urlopen_range(req, timeout: int = 45):
        seen_requests.append(dict(req.header_items()))
        if len(seen_requests) == 1:
            return _MockResp(
                200,
                {
                    "Content-Type": "application/x-eprint-tar",
                    "Accept-Ranges": "bytes",
                    "ETag": '"etag-1"',
                    "Content-Length": str(len(archive_bytes)),
                },
                archive_bytes[:split_at],
            )
        return _MockResp(
            206,
            {
                "Content-Type": "application/x-eprint-tar",
                "Content-Range": f"bytes {split_at}-{len(archive_bytes) - 1}/{len(archive_bytes)}",
                "Content-Length": str(len(archive_bytes) - split_at),
            },
            archive_bytes[split_at:],
        )

    with patch("urllib.request.urlopen", side_effect=_mock_urlopen_range):
        res = salvage_missing_sources.fetch_version_archive("2605-00020", 1, raw_root, cache_dir)
    assert res["status"] == "verified"
    assert len(seen_requests) == 2
    assert "mailto:team@example.edu" in seen_requests[0]["User-agent"]
    assert seen_requests[1]["Range"] == f"bytes={split_at}-"
    assert seen_requests[1]["If-range"] == '"etag-1"'

    # 2. Content-Type HTML rejection
    cache2 = tmp_path / "cache_html"
    with patch(
        "urllib.request.urlopen",
        return_value=_MockResp(200, {"Content-Type": "text/html; charset=utf-8"}, b"<html>captcha</html>"),
    ):
        res_html = salvage_missing_sources.fetch_version_archive("2605-00020", 1, raw_root, cache2)
    assert res_html["status"] == "invalid_content_type"

    # 3. Retry-After exceeding cap fails fast with rate_limited
    cache3 = tmp_path / "cache_429"
    err_429 = urllib.error.HTTPError(
        "https://export.arxiv.org/src/2605.00020v1",
        429,
        "Too Many Requests",
        {"Retry-After": "1200"},
        None,
    )
    with patch("urllib.request.urlopen", side_effect=err_429):
        res_429 = salvage_missing_sources.fetch_version_archive("2605-00020", 1, raw_root, cache3)
    assert res_429["status"] == "rate_limited"

    # 4. Bare-gzip .source handling returns archive_not_tar without saving .source
    cache4 = tmp_path / "cache_gzip"
    gz_payload = gzip.compress(main_tex)
    with patch(
        "urllib.request.urlopen",
        return_value=_MockResp(200, {"Content-Type": "application/x-eprint"}, gz_payload),
    ):
        res_gz = salvage_missing_sources.fetch_version_archive("2605-00020", 1, raw_root, cache4)
    assert res_gz["status"] == "archive_not_tar"
    assert not (cache4 / "2605.00020v1.source").exists()

    # 5. Atomic bundle swap preserves existing output_bundle if temp_bundle rename fails
    existing_bundle = tmp_path / "bundle_out"
    existing_bundle.mkdir()
    marker = existing_bundle / "keep.txt"
    marker.write_text("preserved", encoding="utf-8")

    orig_rename = Path.rename

    def _failing_rename(self: Path, target: Path) -> Path:
        if self.name.startswith(".tmp_") and target == existing_bundle:
            raise OSError("simulated rename failure")
        return orig_rename(self, target)

    with patch("time.sleep", return_value=None):
        with patch.object(Path, "rename", _failing_rename):
            summary = salvage_missing_sources.run_salvage(raw_root, existing_bundle, cache_dir=cache_dir)
    assert summary["manifest_path"] is None
    assert marker.is_file() and marker.read_text(encoding="utf-8") == "preserved"


# ---------------------------------------------------------------------------
# Iteration 2 Remediation Regressions (M2-1, M2-2, M2-5, Unicode \bibitem)
# ---------------------------------------------------------------------------


def test_m2_1_href_and_url_linear_on_unclosed_delimiters() -> None:
    for payload, expected_suffix in [
        (r"\href[x" * 5000 + "abc", "abc"),
        (r"\href{" * 5000 + "abc", "abc"),
        (r"\url{" * 5000 + "abc", "abc"),
    ]:
        t0 = time.perf_counter()
        out = bib.latex_to_text(payload)
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.1, f"Quadratic slowdown detected: {elapsed:.4f}s"
        assert out.endswith(expected_suffix)

    nested = r"\href{https://example.org}{" * 2000 + "Deep Title" + "}" * 2000
    t0 = time.perf_counter()
    assert bib.latex_to_text(nested) == "Deep Title"
    assert time.perf_counter() - t0 < 0.1

    assert bib.latex_to_text(r"\href{\href{https://a.com}{Inner}}{}") == "Inner"
    assert bib.latex_to_text(r"\href{\href{https://a.com}{Inner}") == "Inner"


def test_m2_2_biblatex_unclosed_entry_and_unbalanced_verb_braces() -> None:
    # Unclosed trailing entry must not discard earlier valid entries
    bbl_trailing_broken = (
        "\\entry{good1}{article}{}\n"
        "  \\field{title}{Valid Entry}\n"
        "\\endentry\n"
        "\\entry{broken1}{article}{}\n"
        "  \\field{title}{Missing endentry\n"
    )
    entries_end = bib._parse_bbl(bbl_trailing_broken, "2605-00030", "bbl")
    assert [e.citation_key for e in entries_end] == ["good1"]
    assert entries_end[0].title == "Valid Entry"

    # Unclosed middle entry and malformed header must not discard earlier or later valid entries
    bbl_mid_broken = (
        "\\entry{good1}{article}{}\n"
        "  \\field{title}{First Valid}\n"
        "\\endentry\n"
        "\\entry{broken_mid}{article}{}\n"
        "  \\field{title}{No endentry\n"
        "\\entry{broken_hdr\n"
        "\\entry{good2}{inproceedings}{}\n"
        "  \\field{title}{Second Valid}\n"
        "\\endentry\n"
    )
    entries_mid = bib._parse_bbl(bbl_mid_broken, "2605-00031", "bbl")
    assert [e.citation_key for e in entries_mid] == ["good1", "good2"]
    assert [e.title for e in entries_mid] == ["First Valid", "Second Valid"]

    # Unbalanced braces inside \verb{url|doi|eprint} must not drop entries or inject spurious '}'
    bbl_unbalanced_verb = (
        "\\entry{lbrace}{misc}{}\n"
        "  \\field{title}{Left Brace URL}\n"
        "  \\verb{url}\n"
        "  \\verb https://example.org/a{b\n"
        "  \\endverb\n"
        "\\endentry\n"
        "\\entry{rbrace}{article}{}\n"
        "  \\field{title}{Right Brace URL}\n"
        "  \\verb{url}\n"
        "  \\verb https://example.org/a}b\n"
        "  \\endverb\n"
        "  \\verb{doi}\n"
        "  \\verb 10.1000/test}x\n"
        "  \\endverb\n"
        "  \\verb{eprint}\n"
        "  \\verb https://arxiv.org/abs/2401.00001}y\n"
        "  \\endverb\n"
        "\\endentry\n"
    )
    by_key = {e.citation_key: e for e in bib._parse_bbl(bbl_unbalanced_verb, "2605-00032", "bbl")}
    assert set(by_key) == {"lbrace", "rbrace"}
    assert by_key["lbrace"].url == "https://example.org/a{b"
    assert by_key["rbrace"].url == "https://example.org/a}b"
    assert by_key["rbrace"].doi == "10.1000/test"
    assert by_key["rbrace"].eprint == "2401.00001"


def test_m2_5_is_empty_formula_raw_alignat() -> None:
    assert run_m2._is_empty_formula(r"\begin{alignat}{2}\label{eq:1}\end{alignat}") is True
    assert run_m2._is_empty_formula(r"\begin{alignat*}{2}\label{eq:1}\end{alignat*}") is True
    assert run_m2._is_empty_formula(r"\begin{alignat} {3}\nonumber\end{alignat}") is True
    assert run_m2._is_empty_formula(r"\begin{alignat}{2}a&=b&\quad c&=d\end{alignat}") is False
    assert run_m2._is_empty_formula(r"\begin{alignat*}{2}a&=b\end{alignat*}") is False
    assert run_m2._is_empty_formula(r"\begin{equation}{2}\end{equation}") is False
    assert run_m2._is_empty_formula(r"\begin{equation}\begin{alignedat}{2}\label{eq:1}\end{alignedat}\end{equation}") is True
    assert run_m2._is_empty_formula(r"\begin{equation}\begin{alignedat}{2}x&=y\end{alignedat}\end{equation}") is False


def test_m2_4_plain_bibitem_unicode_surname_period_split() -> None:
    bbl = (
        "\\begin{thebibliography}{9}\n"
        "\\bibitem{nb1} \\newblock J. García. Accented Quantum Dynamics. \\newblock J. Phys. 2024.\n"
        "\\bibitem{nb2} J. García. Accented Quantum Dynamics. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{nb3} \\newblock A. B. Smith. Normal Title. \\newblock J. Phys. 2024.\n"
        "\\end{thebibliography}\n"
    )
    entries = {e.citation_key: e for e in bib.parse_bibitems(bbl, "2605-00033", "bibitem")}
    assert entries["nb1"].authors == ["J. García"]
    assert entries["nb1"].title == "Accented Quantum Dynamics"
    assert entries["nb1"].journal == "J. Phys. 2024"
    assert entries["nb1"].year == 2024

    assert entries["nb2"].authors == ["J. García"]
    assert entries["nb2"].title == "Accented Quantum Dynamics"
    assert entries["nb2"].journal == "J. Phys"
    assert entries["nb2"].year == 2024

    assert entries["nb3"].authors == ["A. B. Smith"]
    assert entries["nb3"].title == "Normal Title"

    nfd_line = "J. " + unicodedata.normalize("NFD", "García") + ". Accented Quantum Dynamics."
    cut = bib._top_level_period_cut(nfd_line)
    assert cut > 2
    assert nfd_line[:cut] == "J. " + unicodedata.normalize("NFD", "García")
    assert bib._top_level_period_cut("A. B. Title.") == len("A. B. Title")


# ---------------------------------------------------------------------------
# Iteration 3 Remediation Regressions (Unicode initials/surnames/short, BibLaTeX)
# ---------------------------------------------------------------------------


def test_m2_4_unicode_initials_surnames_short_surnames_and_parse_free_authors() -> None:
    bbl = (
        "\\begin{thebibliography}{12}\n"
        "\\bibitem{zolc_nb} \\newblock P. Żółć. Polish Title. \\newblock Acta Phys. 2021.\n"
        "\\bibitem{zolc_plain} P. Żółć. Polish Title. \\textit{Acta Phys.} 2021.\n"
        "\\bibitem{capek_nb} \\newblock K. Čapek. Czech Title. \\newblock Acta Phys. 2021.\n"
        "\\bibitem{capek_plain} K. Čapek. Czech Title. \\textit{Acta Phys.} 2021.\n"
        "\\bibitem{kowalski_nb} \\newblock Ż. Kowalski. Initial Unicode. \\newblock J. Phys. 2024.\n"
        "\\bibitem{kowalski_plain} Ż. Kowalski. Initial Unicode. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{alvarez_nb} \\newblock J. Álvarez. Accented Initial Surname. \\newblock J. Phys. 2024.\n"
        "\\bibitem{alvarez_plain} J. Álvarez. Accented Initial Surname. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{li_nb} \\newblock Z. Li. Short Surname. \\newblock J. Phys. 2024.\n"
        "\\bibitem{li_plain} Z. Li. Short Surname. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{multi_nb} \\newblock J. García, P. Żółć. Two Unicode Authors. \\newblock J. Phys. 2024.\n"
        "\\bibitem{multi_plain} J. García, P. Żółć. Two Unicode Authors. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{three_blk} \\newblock J. García. \\newblock Three Block Title. \\newblock \\textit{J. Phys.} 2024.\n"
        "\\end{thebibliography}\n"
    )
    entries = {e.citation_key: e for e in bib.parse_bibitems(bbl, "2605-00034", "bibitem")}

    assert (entries["zolc_nb"].authors, entries["zolc_nb"].title, entries["zolc_nb"].journal, entries["zolc_nb"].year) == (
        ["P. Żółć"], "Polish Title", "Acta Phys. 2021", 2021
    )
    assert (entries["zolc_plain"].authors, entries["zolc_plain"].title, entries["zolc_plain"].journal, entries["zolc_plain"].year) == (
        ["P. Żółć"], "Polish Title", "Acta Phys", 2021
    )
    assert (entries["capek_nb"].authors, entries["capek_nb"].title) == (["K. Čapek"], "Czech Title")
    assert (entries["capek_plain"].authors, entries["capek_plain"].title, entries["capek_plain"].journal) == (
        ["K. Čapek"], "Czech Title", "Acta Phys"
    )
    assert (entries["kowalski_nb"].authors, entries["kowalski_nb"].title) == (["Ż. Kowalski"], "Initial Unicode")
    assert (entries["kowalski_plain"].authors, entries["kowalski_plain"].title, entries["kowalski_plain"].journal) == (
        ["Ż. Kowalski"], "Initial Unicode", "J. Phys"
    )
    assert (entries["alvarez_nb"].authors, entries["alvarez_nb"].title) == (["J. Álvarez"], "Accented Initial Surname")
    assert (entries["alvarez_plain"].authors, entries["alvarez_plain"].title, entries["alvarez_plain"].journal) == (
        ["J. Álvarez"], "Accented Initial Surname", "J. Phys"
    )
    assert (entries["li_nb"].authors, entries["li_nb"].title, entries["li_nb"].year) == (
        ["Z. Li"], "Short Surname", 2024
    )
    assert (entries["li_plain"].authors, entries["li_plain"].title, entries["li_plain"].journal) == (
        ["Z. Li"], "Short Surname", "J. Phys"
    )
    assert (entries["multi_nb"].authors, entries["multi_nb"].title) == (["J. García", "P. Żółć"], "Two Unicode Authors")
    assert (entries["multi_plain"].authors, entries["multi_plain"].title, entries["multi_plain"].journal) == (
        ["J. García", "P. Żółć"], "Two Unicode Authors", "J. Phys"
    )
    assert (entries["three_blk"].authors, entries["three_blk"].title, entries["three_blk"].journal) == (
        ["J. García"], "Three Block Title", "J. Phys"
    )

    nfd_bbl = (
        "\\bibitem{nfd_multi} \\newblock "
        + unicodedata.normalize("NFD", "Ż. Kowalski, P. Żółć. Two NFD Authors.")
        + " \\newblock J. Phys. 2024."
    )
    nfd_entry = bib.parse_bibitems(nfd_bbl, "2605-00034", "bibitem")[0]
    assert nfd_entry.authors == ["Ż. Kowalski", "P. Żółć"]
    assert nfd_entry.title == "Two NFD Authors"

    assert bib.parse_free_authors("J. García.") == ["J. García"]
    assert bib.parse_free_authors("A. Côté.") == ["A. Côté"]
    assert bib.parse_free_authors("P. Żółć.") == ["P. Żółć"]
    assert bib.parse_free_authors("K. Weiß.") == ["K. Weiß"]
    assert bib.parse_free_authors("Z. Li.") == ["Z. Li"]
    assert bib.parse_free_authors("J.") == ["J."]
    assert bib.parse_free_authors("A. D.") == ["A. D."]


def test_m2_4_plain_bibitem_latex_accent_macro_surname_period_split() -> None:
    bbl = (
        "\\begin{thebibliography}{9}\n"
        "\\bibitem{pokorny} J. Pokorn{\\'y}. Accented Surname Macro. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{pokorny_nb} \\newblock J. Pokorn{\\'y}. Accented Surname Macro. \\newblock J. Phys. 2024.\n"
        "\\bibitem{erdos} J. Erd\\H{o}s. Hungarian Umlaut Surname. \\textit{Acta Math.} 1995.\n"
        "\\bibitem{erdos_nb} \\newblock J. Erd\\H{o}s. Hungarian Umlaut Surname. \\newblock Acta Math. 1995.\n"
        "\\bibitem{garcia} J. Garc\\'{\\i}a. Dotless I Accent. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{short_acc} J. {\\'E}r. Short Accented Surname. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{multi_macro} J. Pokorn{\\'y}, P. Erd\\H{o}s. Multiple Macro Surnames. \\textit{J. Phys.} 2024.\n"
        "\\bibitem{real_init} J. R. Smith. Preserved Middle Initial. \\textit{J. Phys.} 2024.\n"
        "\\end{thebibliography}\n"
    )
    entries = {e.citation_key: e for e in bib.parse_bibitems(bbl, "2605-00038", "bibitem")}
    assert (entries["pokorny"].authors, entries["pokorny"].title, entries["pokorny"].journal, entries["pokorny"].year) == (
        ["J. Pokorný"], "Accented Surname Macro", "J. Phys", 2024
    )
    assert (entries["pokorny_nb"].authors, entries["pokorny_nb"].title, entries["pokorny_nb"].journal, entries["pokorny_nb"].year) == (
        ["J. Pokorný"], "Accented Surname Macro", "J. Phys. 2024", 2024
    )
    assert (entries["erdos"].authors, entries["erdos"].title, entries["erdos"].journal, entries["erdos"].year) == (
        ["J. Erdős"], "Hungarian Umlaut Surname", "Acta Math", 1995
    )
    assert (entries["erdos_nb"].authors, entries["erdos_nb"].title, entries["erdos_nb"].journal, entries["erdos_nb"].year) == (
        ["J. Erdős"], "Hungarian Umlaut Surname", "Acta Math. 1995", 1995
    )
    assert (entries["garcia"].authors, entries["garcia"].title) == (["J. García"], "Dotless I Accent")
    assert (entries["short_acc"].authors, entries["short_acc"].title) == (["J. Ér"], "Short Accented Surname")
    assert (entries["multi_macro"].authors, entries["multi_macro"].title) == (
        ["J. Pokorný", "P. Erdős"], "Multiple Macro Surnames"
    )
    assert (entries["real_init"].authors, entries["real_init"].title) == (["J. R. Smith"], "Preserved Middle Initial")
    assert bib.parse_free_authors("J. R.") == ["J. R."]
    assert bib.parse_free_authors("A. B.") == ["A. B."]
    assert bib._initials_first_authors("J. R., Title.") is None
    assert bib._initials_first_authors("A. B., Title.") is None
    assert bib._initials_first_authors("J. {\\v{S}}., Title.") is None


def test_m2_2_biblatex_crossref_xdata_filtering_and_multiline_verb(tmp_path: Path) -> None:
    bbl_inheritance = (
        "\\entry{proc1}{proceedings}{}\n"
        "  \\name{editor}{1}{}{{{family={Chair}, given={Conf}}}{}}\n"
        "  \\field{title}{Proceedings Title}\n"
        "  \\field{booktitle}{ICML 2024}\n"
        "  \\field{year}{2024}\n"
        "  \\verb{doi}\n"
        "  \\verb 10.1000/proc1\n"
        "  \\endverb\n"
        "\\endentry\n"
        "\\entry{paper1}{inproceedings}{}\n"
        "  \\field{title}{My Paper}\n"
        "  \\field{crossref}{proc1}\n"
        "\\endentry\n"
        "\\entry{xd1}{xdata}{}\n"
        "  \\name{author}{1}{}{{{family={Doe}, given={Jane}}}{}}\n"
        "  \\field{journaltitle}{Nature}\n"
        "  \\field{year}{2023}\n"
        "\\endentry\n"
        "\\entry{paper2}{article}{}\n"
        "  \\field{title}{My Article}\n"
        "  \\field{xdata}{xd1}\n"
        "\\endentry\n"
    )
    parsed = bib._parse_bbl(bbl_inheritance, "2605-00035", "bbl")
    by_key = {e.citation_key: e for e in parsed}
    assert "xd1" not in by_key
    assert set(by_key) == {"proc1", "paper1", "paper2"}
    assert by_key["paper1"].journal == "ICML 2024"
    assert by_key["paper1"].year == 2024
    assert by_key["paper1"].doi is None
    assert by_key["paper1"].authors == []
    assert by_key["paper2"].journal == "Nature"
    assert by_key["paper2"].year == 2023
    assert by_key["paper2"].authors == ["Jane Doe"]

    # Multi-line \verb blocks (with CRLF / CRCRLF line endings)
    bbl_multiline_verb = (
        "\\entry{mv1}{misc}{}\r\r\n"
        "  \\field{title}{Long Identifiers}\r\r\n"
        "  \\verb{url}\r\r\n"
        "    \\verb https://example.org/very/long/\r\r\n"
        "    \\verb path/to/resource\r\r\n"
        "  \\endverb\r\r\n"
        "  \\verb{doi}\r\n"
        "    \\verb 10.1000/very-long-\r\n"
        "    \\verb doi-suffix\r\n"
        "  \\endverb\r\n"
        "  \\verb{eprint}\r\n"
        "    \\verb 2401.\r\n"
        "    \\verb 12345\r\n"
        "  \\endverb\r\n"
        "\\endentry\r\n"
    )
    mv_entries = bib._parse_bbl(bbl_multiline_verb, "2605-00036", "bbl")
    assert len(mv_entries) == 1
    assert mv_entries[0].url == "https://example.org/very/long/path/to/resource"
    assert mv_entries[0].doi == "10.1000/very-long-doi-suffix"
    assert mv_entries[0].eprint == "2401.12345"

    # _biblatex_entries produces parseable BibTeX even when \verb contains unbalanced braces
    bbl_unbalanced = (
        "\\entry{rb}{article}{}\n"
        "  \\field{title}{Unbalanced Verb}\n"
        "  \\verb{url}\n"
        "  \\verb https://a.org/a}b\n"
        "  \\endverb\n"
        "\\endentry\n"
    )
    bibtex_str = bib._biblatex_entries(bbl_unbalanced)
    reparsed = bib.parse_bib_text(bibtex_str, is_bibtex=False)
    assert len(reparsed) == 1
    assert reparsed[0]["ID"] == "rb"
    assert reparsed[0]["title"] == "Unbalanced Verb"

    # End-to-end extract() skips xdata and resolves inheritance from .bbl
    vdir = tmp_path / "2605-00037" / "v1"
    _write(vdir, "main.tex", r"\documentclass{article}\begin{document}\cite{paper1}\cite{paper2}\end{document}")
    _write(vdir, "main.bbl", bbl_inheritance)
    extracted = {e.citation_key: e for e in bib.extract(vdir, r"\cite{paper1}\cite{paper2}")}
    assert "xd1" not in extracted
    assert extracted["paper1"].journal == "ICML 2024"
    assert extracted["paper2"].journal == "Nature"



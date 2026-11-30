"""Regression tests from M1-M3 audit on master @ 16d4c62."""
from __future__ import annotations

from src.m2.bib import _initials_first_authors, dedup, normalize_arxiv, parse_bibitems
from src.m2.gather import flatten
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.features import build_features


def test_bibitem_preserves_compound_and_accented_surnames():
    tex = r"""
    \begin{thebibliography}{9}
    \bibitem{CaNeGui09} A.H. Castro Neto, F. Guinea, N.M.R. Peres,
    K.S. Novoselov, A.K. Geim, \emph{The electronic properties of graphene},
    Rev. Mod. Phys. \textbf{81}, 109--162 (2009)
    \bibitem{NZHFB25} S.S. Nair, G. Žlabys, W.-B. He, T. Fogarty and T. Busch,
    \emph{Quench dynamics in topologically nontrivial quantum many-body systems},
    Phys. Rev. A \textbf{111}, 033313 (2025)
    \end{thebibliography}
    """
    graphene, quench = parse_bibitems(tex)
    assert graphene.title == "The electronic properties of graphene"
    assert graphene.authors == ["A.H. Castro Neto", "F. Guinea", "N.M.R. Peres", "K.S. Novoselov", "A.K. Geim"]
    assert graphene.journal == "Rev. Mod. Phys"
    assert quench.title == "Quench dynamics in topologically nontrivial quantum many-body systems"
    assert quench.authors == ["S.S. Nair", "G. Žlabys", "W.-B. He", "T. Fogarty", "T. Busch"]
    assert quench.journal == "Phys. Rev. A"


def test_bibitem_preserves_accented_lead_surname_and_compound_guard():
    tex = r"""
    \begin{thebibliography}{9}
    \bibitem{Smejkal2022_0} L. Šmejkal, J. Sinova, and T. Jungwirth,
    Beyond conventional ferromagnetism and antiferromagnetism: a phase with nonrelativistic spin and crystal rotation symmetry,
    Phys. Rev. X \textbf{12}, 031042 (2022), \url{https://doi.org/10.1103/PhysRevX.12.031042}.
    \end{thebibliography}
    """
    (entry,) = parse_bibitems(tex)
    assert entry.authors == ["L. Šmejkal", "J. Sinova", "T. Jungwirth"]
    assert entry.title == (
        "Beyond conventional ferromagnetism and antiferromagnetism: "
        "a phase with nonrelativistic spin and crystal rotation symmetry"
    )
    assert entry.journal == "Phys. Rev. X"
    assert entry.year == 2022
    assert _initials_first_authors("J. Smith Alpha Beta, K. Doe, Plain Title, J. Phys. 10 (2020).") is None


def test_normalize_arxiv_period_and_preprint_forms():
    """Handle 'Arxiv. <id>' and 'ArXiv <id>' without colon as seen in 2606.18172."""
    assert normalize_arxiv("Preprint. Arxiv. 2512.12231 (2025).") == "2512.12231"
    assert normalize_arxiv("Preprint. ArXiv. 2508.16338v2 (2025).") == "2508.16338"
    assert normalize_arxiv("Preprint. ArXiv 2602.18402 (2026).") == "2602.18402"
    assert normalize_arxiv("Preprint. Arxiv. hep-th/0301234 (2003).") == "hep-th/0301234"
    assert normalize_arxiv("https://arxiv.org/abs/2512.12231") == "2512.12231"
    assert normalize_arxiv("http://export.arxiv.org/pdf/2512.12231v2.pdf") == "2512.12231"
    assert normalize_arxiv("https://doi.org/10.48550/arXiv.2512.12231") == "2512.12231"
    assert normalize_arxiv("10.48550/arXiv.2512.12231") == "2512.12231"
    # DBLP CoRR format: volume = {abs/2310.00749} and wrapped URL: arxiv. org/abs/
    assert normalize_arxiv("abs/2310.00749") == "2310.00749"
    assert normalize_arxiv("CoRR abs/2310.00749") == "2310.00749"
    assert normalize_arxiv("URL https://arxiv. org/abs/2312.02120") == "2312.02120"


def test_normalize_arxiv_rejects_non_arxiv_hosts_and_truncated_tokens():
    """Reject non-arXiv hosts, nested DOIs, bad PDF extensions, and overlong/malformed IDs."""
    assert normalize_arxiv("https://example.org/abs/hep-th/0301234") is None
    assert normalize_arxiv("https://example.org/abs/2512.12231") is None
    assert normalize_arxiv("https://notarxiv.org/abs/2512.12231") is None
    assert normalize_arxiv("https://notarxiv.org/abs/hep-th/0301234") is None
    assert normalize_arxiv("https://arxiv.org/pdf/2512.12231.pdfx") is None
    assert normalize_arxiv("https://arxiv.org/pdf/2512.12231.pdf.exe") is None
    assert normalize_arxiv("https://doi.org/10.1000/10.48550/arxiv.2512.12231") is None
    assert normalize_arxiv("Arxiv. 2512.122311") is None
    assert normalize_arxiv("Arxiv. 2512.12231v2oops") is None
    assert normalize_arxiv("Arxiv. 2512.12231v0") is None
    assert normalize_arxiv("Arxiv. hep-th/03012345") is None
    assert normalize_arxiv("https://arxiv.org/abs/2512.12231oops") is None
    assert normalize_arxiv("2512.122311") is None


def test_parse_bibitem_2606_18172_buyukcolaka_through_m2_to_m3():
    """Verify M2 restores URL from 'Arxiv. 2512.12231' and unchanged M3 cleaning reads it."""
    tex = r"""
    \begin{thebibliography}{9}
    \bibitem{Büyükçolaka}
    Y. Büyükçolaka,
    On Well-VE-Dominated Graphs.
    Preprint. Arxiv. 2512.12231 (2025).
    \end{thebibliography}
    """
    entries = parse_bibitems(tex, arxiv_id="2606.18172")
    assert len(entries) == 1
    entry = entries[0]
    assert entry.citation_key == "Büyükçolaka"
    assert entry.title == "On Well-VE-Dominated Graphs"
    assert entry.authors == ["Y. Büyükçolaka"]
    assert entry.year == 2025
    assert entry.eprint == "2512.12231"

    unified, _, conflicts = dedup({1: entries}, return_conflicts=True)
    assert conflicts == []
    row = unified[0]
    assert row["url"] == "https://arxiv.org/abs/2512.12231"

    cleaned = clean_entry(row)
    assert cleaned["cited_arxiv_ids"] == ["2512.12231"]
    refs = [
        clean_reference(
            {
                "arxiv_id": "2606.18172",
                "ref_arxiv_id": rid,
                "ref_title": title,
                "ref_authors": ["Y. Büyükçolak"],
                "ref_submission_date": "2025-12-01",
                "ref_s2_id": f"s2-{rid}",
            }
        )
        for rid, title in [
            ("2512.12231", "On well-VE-dominated graphs"),
            ("2401.03933", "Unrelated graph paper"),
        ]
    ]
    feats = {f["ref_arxiv_id"]: f for f in build_features([cleaned], refs)}
    assert feats["2512.12231"]["arxiv_id_signal"] == 1.0
    assert feats["2401.03933"]["arxiv_id_signal"] == -1.0


def test_gather_thinhelzan842_regression_cases(tmp_path):
    """Ensure dotted \\input, \\import/\\subimport, wrapper root, and comment env stay handled."""
    (tmp_path / "chapters" / "ch1" / "figs").mkdir(parents=True)
    (tmp_path / "main.tex").write_text(
        r"""\documentclass{article}
\usepackage{import}
\usepackage{comment}
\begin{document}
\input{sec.1}
\import{chapters/ch1/}{body.tex}
\begin{comment}
\cite{ignored_ghost}
\input{missing_in_comment}
\end{comment}
% \begin{comment}
\cite{kept_after_commented_begin}
\end{document}""",
        encoding="utf-8",
    )
    (tmp_path / "sec.1.tex").write_text("Dotted section \\cite{k1}.", encoding="utf-8")
    (tmp_path / "chapters" / "ch1" / "body.tex").write_text(
        "Chapter body.\n\\subimport{figs/}{cap.tex}", encoding="utf-8"
    )
    (tmp_path / "chapters" / "ch1" / "figs" / "cap.tex").write_text(
        "Subimport caption \\cite{k2}.", encoding="utf-8"
    )
    (tmp_path / "supplement.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\nSupplement only.\n\\end{document}",
        encoding="utf-8",
    )

    result = flatten(tmp_path)
    assert result.root == "main.tex"
    assert result.missing_files == []
    assert "Dotted section" in result.text
    assert "Subimport caption" in result.text
    assert "kept_after_commented_begin" in result.text
    assert "ignored_ghost" not in result.text

import pytest
from src.m2.normalize import clean
from src.m2.bib import select_entries, parse_bib_text


def test_phase1_probe():
    raw = r"\begin{equation}\left\{\rm x\right\}\end{equation}"
    cleaned = clean(raw)
    assert cleaned in (
        r"\begin{equation}\left\{\rm x\right\}\end{equation}",
        r"\begin{equation}\left\{x\right\}\end{equation}",
        r"\begin{equation}\left\{ x\right\}\end{equation}",
    )
    assert cleaned.endswith(r"\end{equation}")
    assert r"\left\{" in cleaned


def test_phase1_examples():
    # 2606.16433 v1/v2
    raw_16433 = (
        r"\begin{align}" + "\n"
        r"\langle 0\,|\,\epsilon^{abc}\,u^a_\sigma(a_1 x)\, & u^b_\theta(a_2 x)\, d^c_\phi(a_3 x)\,|\,N(p,s)\rangle" + "\n"
        r"= \frac{1}{4}\,\bigg\{ \nonumber\\" + "\n"
        r"&\;\;\,{\cal S}_1\, m_N\,C_{\sigma\theta}\,(\gamma_5 N)_\phi" + "\n"
        r"+ {\cal S}_2\, m_N^2\,C_{\sigma\theta}\,(\xslash\,\gamma_5 N)_\phi \nonumber\\" + "\n"
        r"&+ {\cal P}_1\, m_N\,(\gamma_5 C)_{\sigma\theta}\,N_\phi" + "\n"
        r"+ {\cal P}_2\, m_N^2\,(\gamma_5 C)_{\sigma\theta}\,(\xslash N)_\phi \bigg\} \label{eq:DA-expansion}" + "\n"
        r"\end{align}"
    )
    cleaned_16433 = clean(raw_16433)
    assert cleaned_16433.endswith(r"\end{align}") or cleaned_16433.endswith(r"\end{equation}")
    assert r"\bigg\}" in cleaned_16433
    assert not cleaned_16433.endswith(r"\end{equation")
    assert not cleaned_16433.endswith(r"\end{align")

    # 2606.17179 v1/v2
    raw_17179 = (
        r"\begin{equation}" + "\n"
        r"\begin{aligned} & {\rm span}\{ \vec v_1, \dots, \vec v_p \}^\perp \\" + "\n"
        r"& \quad = {\rm span}\{ \vec v_1, \dots, \vec v_{p-1}, \vec v_p + \mu \vec v_q \}^\perp," + "\n"
        r"\end{aligned} \label{eq:eac1}" + "\n"
        r"\end{equation}"
    )
    cleaned_17179 = clean(raw_17179)
    assert cleaned_17179.endswith(r"\end{equation}")
    assert not cleaned_17179.endswith(r"\end{equation")
    assert r"\vec v_p" in cleaned_17179


def test_phase2_empty_formulas_not_stored():
    from src.m2.hierarchy import build_tree
    from src.m2.normalize import split_sentences

    text_empty_dollars = "Sentence before. $$$$ Sentence after."
    tree1 = build_tree(text_empty_dollars, split_sentences)
    formulas1 = [n for n, _ in tree1.walk() if n.kind == "formula"]
    assert len(formulas1) == 0

    text_empty_env = "Sentence before. \\begin{equation}\n\\end{equation} Sentence after."
    tree2 = build_tree(text_empty_env, split_sentences)
    formulas2 = [n for n, _ in tree2.walk() if n.kind == "formula"]
    assert len(formulas2) == 0

    text_real = "Sentence before. \\begin{equation}0\\end{equation} Sentence after."
    tree3 = build_tree(text_real, split_sentences)
    formulas3 = [n for n, _ in tree3.walk() if n.kind == "formula"]
    assert len(formulas3) == 1
    assert "0" in formulas3[0].content


def test_phase3_bib_selector_at_in_fields():
    snippet = """
    @inproceedings{ref11,
      author = "Chen, Emma and others",
      booktitle = "Learning @ Scale (L@S '24)",
      year = 2024
    }
    @article{other,
      author = "Other, Author",
      title = "Some Title",
      year = 2023
    }
    @misc{castleGfStill,
      type = {Tweet},
      title = {@devjoshstevens {{Still}} on Twitter},
      year = {2024}
    }
    """
    res11 = select_entries(snippet, {"ref11"})
    parsed11 = parse_bib_text(res11)
    assert len(parsed11) == 1
    assert parsed11[0]["ID"] == "ref11"
    assert "Learning @ Scale" in parsed11[0]["booktitle"]

    res_castle = select_entries(snippet, {"castleGfStill"})
    parsed_castle = parse_bib_text(res_castle)
    assert len(parsed_castle) == 1
    assert parsed_castle[0]["ID"] == "castleGfStill"
    assert "@devjoshstevens" in parsed_castle[0]["title"]


def test_phase4_equation_macros_expansion():
    from src.m2.macros import expand_equation_macros

    # 1. Prefix formatting
    text1 = r"""
    \def\beq{\arraycolsep=1.5pt\begin{eqnarray}}
    \def\eeq{\end{eqnarray}}
    Some text \beq a = b \eeq more text.
    """
    exp1, diags1 = expand_equation_macros(text1)
    assert r"\begin{eqnarray}" in exp1
    assert r"\end{eqnarray}" in exp1
    assert len([d for d in diags1 if "unmatched" in d]) == 0

    # 2. Suffix displaystyle
    text2 = r"""
    \newcommand{\ben}{\begin{eqnarray}\displaystyle}
    \newcommand{\een}{\end{eqnarray}}
    Some text \ben x = y \een more text.
    """
    exp2, diags2 = expand_equation_macros(text2)
    assert r"\begin{eqnarray}" in exp2
    assert r"\end{eqnarray}" in exp2
    assert len([d for d in diags2 if "unmatched" in d]) == 0

    # 3. Label argument
    text3 = r"""
    \newcommand{\be}[1]{\begin{equation}\label{#1}}
    \newcommand{\ee}{\end{equation}}
    Some text \be{eq:foo} E = mc^2 \ee more text.
    """
    exp3, diags3 = expand_equation_macros(text3)
    assert r"\begin{equation}\label{eq:foo}" in exp3
    assert r"\end{equation}" in exp3
    assert len([d for d in diags3 if "unmatched" in d]) == 0


def test_phase5_harvmac_adapter():
    from pathlib import Path
    from src.m2.harvmac import is_harvmac_source, extract_harvmac_bib, adapt_harvmac_text
    from src.m2.hierarchy import build_tree
    from src.m2.normalize import split_sentences

    v1_file = Path("/tmp/m2-audit/prep/2606-15794/sources/v1/integrable.tex")
    if not v1_file.is_file():
        pytest.skip("2606-15794 source not available")

    t1 = v1_file.read_text(encoding="utf-8", errors="ignore")
    assert is_harvmac_source(t1) is True

    # 1. Bib extraction: 19 \lref in v1
    bib1 = extract_harvmac_bib(t1)
    assert len(bib1) == 19
    bib_keys = {e.citation_key for e in bib1}
    assert "AsratA" in bib_keys
    assert "Giveon" in bib_keys

    # 2. Adaptation: 5 sections, 86 equations in v1
    adapted1 = adapt_harvmac_text(t1)
    tree1 = build_tree(adapted1, split_sentences)
    sections1 = [n for n, _ in tree1.walk() if n.kind == "section"]
    formulas1 = [n for n, _ in tree1.walk() if n.kind == "formula"]
    assert len(sections1) == 5
    assert len(formulas1) == 86

    # 3. Ensure NO reference definition sentences exist in tree
    lref_sentences = [n for n, _ in tree1.walk() if n.kind == "sentence" and r"\lref" in n.content]
    assert len(lref_sentences) == 0

    # 4. Test definition adjacent to prose: only drop definition, keep prose
    sample_text = (
        r"\newsec{Introduction}" + "\n"
        r"Prose before definition. \lref\TestRef{Author, ``Title with $E=mc^2$ and {nested {braces}},'' 2024.} Prose after definition." + "\n"
        r"We cite \TestRef here."
    )
    adapted_sample = adapt_harvmac_text(sample_text)
    tree_sample = build_tree(adapted_sample, split_sentences)
    sentences_sample = [n.content for n, _ in tree_sample.walk() if n.kind == "sentence"]
    assert any("Prose before definition." in s for s in sentences_sample)
    assert any("Prose after definition." in s for s in sentences_sample)
    assert any(r"\cite{TestRef}" in s for s in sentences_sample)
    assert not any(r"\lref" in s for s in sentences_sample)

    # 5. Full end-to-end process_paper on 2606-15794
    import tempfile
    import json
    from src.m2.run_m2 import process_paper
    prep_dir = Path("/tmp/m2-audit/prep/2606-15794")
    if prep_dir.is_dir():
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            assert res["status"] in ("ok", "partial")
            pub_dir = out_dir / "2606-15794"
            with open(pub_dir / "elements.jsonl", encoding="utf-8") as f:
                elem_lref = [json.loads(line) for line in f if r"\lref" in json.loads(line).get("content", "")]
            assert len(elem_lref) == 0
            with open(pub_dir / "bibtex.jsonl", encoding="utf-8") as f:
                bib_count = sum(1 for _ in f)
            assert bib_count == 25


def test_phase6_git_info_from_outside_cwd():
    import os
    import tempfile
    from src.m2.run_m2 import _get_git_info

    orig_cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmpdir:
        try:
            os.chdir(tmpdir)
            info = _get_git_info()
            assert info["revision"] != "unknown"
            assert info["revision"] != "unverified"
            assert len(info["revision"]) == 40
            assert isinstance(info["dirty"], bool)
        finally:
            os.chdir(orig_cwd)

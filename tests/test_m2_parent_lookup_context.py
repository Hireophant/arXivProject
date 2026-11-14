"""Parent lookup must share the selector's top-level lexical boundaries."""

import json
from unittest.mock import patch

import pytest

from src.m2.bib import _find_entry_in_text, parse_bib_text, select_entries
from src.m2 import run_m2


PARENT = "@xdata{parent,journaltitle={Real Journal},year={2021}}"
CHILD = "@article{child,title={Child},xdata={parent}}"


@pytest.mark.parametrize("marker", ["@comment(", "@ comment (", "@COMMENT("])
@pytest.mark.parametrize("quoted", [False, True])
def test_comment_text_inside_field_does_not_hide_real_parent(marker, quoted):
    title = f"Example {marker}unclosed text"
    value = f'"{title}"' if quoted else "{" + title + "}"
    text = f"@article{{drop,title={value},year={{2020}}}}\n{PARENT}\n{CHILD}"

    assert _find_entry_in_text(text, "parent") == PARENT
    for keys in [{"child"}, None]:
        records = {r["ID"]: r for r in parse_bib_text(select_entries(text, keys))}
        assert records["child"]["journaltitle"] == "Real Journal"
        assert records["child"]["year"] == "2021"


@pytest.mark.parametrize("context", ["field", "comment", "spaced_comment"])
def test_parent_candidates_inside_fields_and_comments_are_not_entries(context):
    fake = "@xdata{parent,journaltitle={Fake Journal},year={1900}}"
    if context == "field":
        prefix = "@article{drop,title={Example " + fake + "}}"
    elif context == "comment":
        prefix = "@comment(" + fake + ")"
    else:
        prefix = "@ comment (" + fake + ")"

    assert _find_entry_in_text(prefix + "\n" + CHILD, "parent") is None
    text = prefix + "\n" + PARENT + "\n" + CHILD
    assert _find_entry_in_text(text, "parent") == PARENT
    records = {r["ID"]: r for r in parse_bib_text(select_entries(text, {"child"}))}
    assert records["child"]["journaltitle"] == "Real Journal"
    assert records["child"]["year"] == "2021"


def test_string_macro_with_parent_name_does_not_replace_parent_entry():
    text = '@string{parent="Not an entry"}\n' + PARENT + "\n" + CHILD
    assert _find_entry_in_text(text, "parent") == PARENT


@pytest.mark.parametrize("cross_file", [False, True])
def test_comment_literal_preserves_inherited_metadata_end_to_end(tmp_path, cross_file):
    paper = tmp_path / "prep" / "probe-parent"
    version = paper / "sources" / "v1"
    version.mkdir(parents=True)
    prefix = "@article{drop,title={Example @comment(unclosed text},year={2020}}\n"
    if cross_file:
        (version / "refs.bib").write_text(CHILD)
        (version / "parents.bib").write_text(prefix + PARENT)
        libraries = "refs,parents"
    else:
        (version / "refs.bib").write_text(prefix + PARENT + "\n" + CHILD)
        libraries = "refs"
    (version / "main.tex").write_text(
        r"\documentclass{article}\begin{document}Citation \cite{child}."
        + r"\bibliography{" + libraries + r"}\end{document}"
    )
    (paper / "metadata.json").write_text(json.dumps({
        "arxiv_id": "probe-parent",
        "versions": [{"version": 1, "source_status": "ok"}],
    }))
    output = tmp_path / "out"
    result = run_m2.process_paper(str(paper), str(output))
    assert result["export_ready"] is True
    rows = [json.loads(line) for line in (output / "probe-parent/bibtex.jsonl").read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["citation_key"] == "child"
    assert rows[0]["journal"] == "Real Journal"
    assert rows[0]["year"] == 2021


def test_valid_schema16_cache_rebuilds_then_skips_and_detects_corruption(tmp_path):
    paper = tmp_path / "prep" / "probe-cache"
    version = paper / "sources" / "v1"
    version.mkdir(parents=True)
    (version / "main.tex").write_text(r"\documentclass{article}\begin{document}Hello.\end{document}")
    (paper / "metadata.json").write_text(json.dumps({
        "arxiv_id": "probe-cache",
        "versions": [{"version": 1, "source_status": "ok"}],
    }))
    output = tmp_path / "out"
    pub = output / "probe-cache"
    # Produce a complete, valid old-schema cache rather than an invalid stats mock.
    with patch.object(run_m2, "PARSER_SCHEMA_VERSION", 16):
        assert run_m2.process_paper(str(paper), str(output))["status"] == "ok"
        assert run_m2.process_paper(str(paper), str(output))["status"] == "skipped"
    assert run_m2.PARSER_SCHEMA_VERSION > 16
    old = json.loads((pub / "stats.json").read_text())
    assert old["parser_schema_version"] == 16
    assert run_m2._validate_publication_artifacts(pub, old)[0] is True
    assert run_m2.process_paper(str(paper), str(output))["status"] == "ok"
    assert json.loads((pub / "stats.json").read_text())["parser_schema_version"] == run_m2.PARSER_SCHEMA_VERSION
    assert run_m2.process_paper(str(paper), str(output))["status"] == "skipped"
    (pub / "elements.jsonl").write_text("corrupted")
    assert run_m2.process_paper(str(paper), str(output))["status"] == "ok"
    assert run_m2.process_paper(str(paper), str(output))["status"] == "skipped"

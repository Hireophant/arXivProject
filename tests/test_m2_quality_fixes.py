"""Semantic regressions distilled from the supplied 1667-publication snapshot."""
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy

from src.parsing.gather import _resolve_include_path, _resolve_source_path, find_root, gather_version
from src.parsing.hierarchy import extract_bibliography_blocks
from src.parsing.contracts import VersionInput
from src.parsing.reference_dedup import unify_entries
from src.parsing.serialization import write_publication, read_publication
from test_m2_reference_dedup import occurrence, extracts, PAPER
from test_m2_real_list_regressions import parse_list


class SourceResolutionTests(unittest.TestCase):
    def test_dotted_basename_and_exact_case_inventory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root/'sections').mkdir()
            (root/'sections/00.abstract.tex').write_text('Abstract.', encoding='utf-8')
            self.assertEqual(_resolve_include_path(root, 'sections/00.abstract', 'main.tex'),
                             ('sections/00.abstract.tex', None))
            (root/'sections/Refs.tex').write_text('Text.', encoding='utf-8')
            self.assertEqual(_resolve_include_path(root, 'sections/refs', 'main.tex'),
                             ('sections/Refs.tex', 'SOURCE_PATH_CASE_FALLBACK'))
            self.assertEqual(_resolve_include_path(root, '../outside', 'main.tex')[0], None)
            self.assertIsNone(_resolve_source_path(root, 'REFS', 'main.tex', '.bib',
                                                  ('Refs.bib','refs.bib'))[0])
            self.assertEqual(_resolve_source_path(root, 'refs', 'main.tex', '.bib',
                                                 ('Refs.bib','refs.bib'))[0], 'refs.bib')

    def test_bibliography_unique_case_fallback_and_drawing_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'paper.tex').write_text(r'\documentclass{article}\begin{document}See \cite{a}.\bibliography{refs}\end{document}', encoding='utf-8')
            (root/'diagram.tex').write_text(r'\documentclass{standalone}\begin{document}Diagram.\end{document}', encoding='utf-8')
            (root/'Refs.bib').write_text('@article{a,title={A},author={Someone},year={2020}}', encoding='utf-8')
            self.assertEqual(find_root(root), 'paper.tex')
            gathered = gather_version(VersionInput(arxiv_id=PAPER,version=1,source_dir=root,
                                                   source_status='tex',source_fingerprint='fixture'))
            self.assertEqual([(b.path,b.exists) for b in gathered.bib_paths], [('Refs.bib',True)])
            self.assertIn('SOURCE_PATH_CASE_FALLBACK', [d.code for d in gathered.diagnostics])
            (root/'supplement.tex').write_text(r'\documentclass{article}\begin{document}Supplement.\end{document}', encoding='utf-8')
            with self.assertRaises(ValueError): find_root(root)


class IdentityEvidenceTests(unittest.TestCase):
    def test_exact_raw_with_missing_authors_uses_upstream_evidence_rule(self):
        a=occurrence(1,'a',authors=[],complete=False)
        b=occurrence(2,'a',authors=[],complete=False)
        a.raw=b.raw='@article{a,title={A study},year={2020}}'
        result=unify_entries(PAPER,extracts(a,b))
        self.assertEqual(len(result.entries),1)
        self.assertFalse(any(d.severity=='error' for d in result.diagnostics))
        self.assertTrue(any(d.rule=='identity_v1.exact_raw_and_key' for d in result.identity_decisions))
        conflicting=deepcopy(b); conflicting.entry.year=2021
        self.assertEqual(len(unify_entries(PAPER,extracts(a,conflicting)).entries),2)

    def test_truncated_authors_remain_separate_even_with_identical_raw(self):
        a=occurrence(1,'a',authors=['Someone','others'],complete=False)
        b=occurrence(2,'a',authors=['Someone','others'],complete=False)
        result=unify_entries(PAPER,extracts(a,b))
        self.assertEqual(len(result.entries),2)
        self.assertTrue(any(d.severity=='error' for d in result.diagnostics))

    def test_arxiv_identifier_proves_identity_but_doi_conflicts_stay_separate(self):
        a=occurrence(1,'a',authors=['Ryan Hoque'],complete=False)
        b=occurrence(2,'b',authors=['Hoque, Ryan'],complete=False)
        a.entry.url='https://arxiv.org/abs/2505.11709v1'
        b.entry.url='http://arxiv.org/pdf/2505.11709v2.pdf'
        result=unify_entries(PAPER,extracts(a,b))
        self.assertEqual(len(result.entries),1)
        self.assertEqual(result.key_map[(1,'a')],result.key_map[(2,'b')])
        b.entry.url='https://notarxiv.org/abs/2505.11709'
        self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),2)
        b.entry.url=a.entry.url
        a.entry.doi='10.1/a';b.entry.doi='10.1/b'
        self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),2)

    def test_author_format_normalization_does_not_merge_other_people(self):
        a=occurrence(1,'a',authors=['Hoque, Ryan'])
        b=occurrence(2,'b',authors=['Ryan Hoque'])
        self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),1)
        b.entry.authors=['Other Person']
        self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),2)


class ListAndLayoutTests(unittest.TestCase):
    def test_nested_static_labels_start_and_storage_roundtrip(self):
        raw,tree,normalized,publication=parse_list(
            r'\begin{enumerate}[label=(\roman*),start=3]\item First.'
            r'\begin{enumerate}[label=\alph*]\item Nested.\end{enumerate}'
            r'\item Last.\end{enumerate}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertIn(r'label=(\roman*),start=3',next(n.content for n in normalized.nodes if n.kind=='itemize'))
        self.assertIn(r'label=(\roman*),start=3',next(n.content for n in tree.nodes if n.kind=='itemize'))
        with tempfile.TemporaryDirectory() as temp:
            destination=Path(temp).resolve()/'publication';write_publication(publication,destination)
            restored=read_publication(destination)
            self.assertEqual(restored,publication)

    def test_unknown_label_and_cross_list_state_are_not_silently_accepted(self):
        for options in (r'label=\unknown{Hidden}', 'resume', 'start=not_a_number'):
            _,_,_,publication=parse_list(r'\begin{enumerate}['+options+r']\item Body.\end{enumerate}')
            self.assertFalse(publication.export_ready)
            self.assertTrue(any(d.code=='UNSUPPORTED_CONTENT' for d in publication.diagnostics))

    def test_layout_definitions_do_not_become_prose_and_unknown_commands_stay_errors(self):
        _,_,normalized,publication=parse_list(
            r'\definecolor{blue}{rgb}{0,0,1}\setlength{\parindent}{0pt}'
            r'\FloatBarrier Visible \it words.')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertEqual([n.content for n in normalized.nodes if n.kind=='sentence'],['Visible words.'])
        _,_,_,publication=parse_list(r'Visible \unknown{Hidden}.')
        self.assertFalse(publication.export_ready)


class MacroScopeAndBibliographyTests(unittest.TestCase):
    def test_unique_top_level_inline_definition_can_be_retained(self):
        _,_,_,publication=parse_list(r'\newcommand{\term}{Known term}A \term.')
        self.assertTrue(publication.export_ready,publication.diagnostics)

    def test_scoped_redefined_or_used_earlier_macro_still_needs_review(self):
        for body in (r'Before \term.\newcommand{\term}{Late}',
                     r'\begin{quote}\newcommand{\term}{Local}\term.\end{quote} Outside \term.',
                     r'\newcommand{\term}{\unknown{Hidden}}\term.'):
            _,_,_,publication=parse_list(body)
            self.assertFalse(publication.export_ready)

    def test_heading_inside_explicit_bibliography_does_not_duplicate_entries(self):
        g,tree,_,_=parse_list(r'Body.\begin{thebibliography}{9}'
                            r'\section*{References}\bibitem{a}Author. Title. 2020.'
                            r'\end{thebibliography}')
        self.assertEqual(len(tree.bibliography_blocks),1)
        self.assertEqual(len(extract_bibliography_blocks(g)),1)

    def test_uppercase_tex_extension_is_a_root(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'PAPER.TEX').write_text(r'\documentclass{article}\begin{document}Body.\end{document}', encoding='utf-8')
            self.assertEqual(find_root(root),'PAPER.TEX')

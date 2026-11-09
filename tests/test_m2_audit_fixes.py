"""Regression cases for incorrect or incomplete output found in the corpus audit."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.parsing.contracts import ParseConfig, PublicationInput, VersionInput
from src.parsing.pipeline import process_publication
from src.parsing.serialization import _check_storage


def process(root, sources, extra=None, config=None):
    versions = []
    for number, source in enumerate(sources, 1):
        directory = root / f'v{number}'
        directory.mkdir()
        (directory/'main.tex').write_text(source)
        for name, content in (extra or {}).items():
            path = directory/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        versions.append(VersionInput(arxiv_id='2606.20274',version=number,source_dir=directory,
                                     source_status='tex',source_fingerprint=f'fixture-{number}'))
    pub = PublicationInput(arxiv_id='2606.20274',versions=versions,corpus_root=root,
                           snapshot_id='fixture',preparation_run_id='fixture')
    result = process_publication(pub, config or ParseConfig(code_revision='audit-fixture'))
    _check_storage(result)
    return result


def document(body, preamble=''):
    return r'\documentclass{article}' + preamble + r'\begin{document}' + body + r'\end{document}'


class AuditFixesTests(unittest.TestCase):
    def test_include_only_and_opaque_source(self):
        source = document(r'\include{first}\include{excluded}\verb|\input{fake}|.',
                          r'\includeonly{first}\newcommand{\unused}{\input{alsofake}}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [source], {'first.tex':'Included.', 'excluded.tex':'Excluded body.'})
        self.assertTrue(result.export_ready, result.diagnostics)
        content = [element.content for element in result.elements if element.kind=='sentence']
        self.assertEqual(set(content), {'Included.', r'\verb|\input{fake}|.'})
        self.assertTrue(any(span.path=='first.tex' for occ in result.occurrences for span in occ.source_spans))
        self.assertFalse(any(span.path=='excluded.tex' for occ in result.occurrences for span in occ.source_spans))

    def test_literal_input_carries_explicit_flags_in_compilation_order(self):
        source = document(r'\input{child}\ifdraft Wrong after input.\else Visible after input.\fi',
                          r'\newif\ifdraft\drafttrue')
        child = r'\ifdraft Visible in input.\else Wrong in input.\fi\draftfalse'
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [source], {'child.tex':child})
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual({e.content for e in result.elements if e.kind=='sentence'},
                         {'Visible in input.', 'Visible after input.'})

    def test_indirect_flag_mutation_still_needs_evidence(self):
        source = document(r'\input{child}\ifdraft First.\else Second.\fi',
                          r'\newif\ifdraft\drafttrue\newcommand{\toggle}{\draftfalse}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [source], {'child.tex':r'\toggle'})
        self.assertFalse(result.export_ready)
        self.assertTrue(any('Conditional value' in d.message for d in result.diagnostics))

    def test_listing_only_box_preserves_literal_commands_and_visible_title(self):
        preamble = (r'\usepackage{tcolorbox}\newtcblisting{promptbox}[2][]{'
                    r'colback=gray!3,title={#2},listing only,listing options={breaklines=true},#1}')
        body = (r'\begin{promptbox}{Example}'+'\n'+r'Keep \input{fake}, \cite{example} and \iffalse.'
                +'\n'+r'Marker in prose: \end{promptbox}.'+'\n'+r'\end{promptbox}'+'\nAfter.')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [document(body,preamble)])
        self.assertTrue(result.export_ready, result.diagnostics)
        sentences = '\n'.join(e.content for e in result.elements if e.kind=='sentence')
        self.assertIn(r'Keep \input{fake}, \cite{example} and \iffalse.',sentences)
        self.assertIn(r'Marker in prose: \end{promptbox}.',sentences)
        self.assertIn('Example',sentences)
        self.assertIn('After.',sentences)

    def test_inline_math_stays_in_the_same_sentence_and_case_rows_survive(self):
        body = (r'Before \begin{math}x=1.5\end{math} and \ensuremath{y=2.5} after.'
                r'\begin{numcases}{f(x)=}1 & if $x>0$ \\ 0 & otherwise\end{numcases}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [document(body)])
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual([e.content for e in result.elements if e.kind=='sentence'],
                         ['Before $x=1.5$ and $y=2.5$ after.'])
        formula, = [e.content for e in result.elements if e.kind=='block_formula']
        self.assertEqual(formula,r'\begin{equation}f(x)=\begin{cases}1&\text{if $x>0$}\\0&\text{otherwise}\end{cases}\end{equation}')

    def test_math_with_different_macro_values_does_not_share_an_element(self):
        sources = [document(r'Value $\val$.',r'\newcommand{\val}{'+str(value)+'}') for value in (1,2)]
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), sources)
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual({e.content for e in result.elements if e.kind=='sentence'}, {'Value $1$.','Value $2$.'})

    def test_bibliography_missing_paths_even_when_other_entries_exist(self):
        source = document(r'See \cite{found}.\bibliography{present,missing}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [source],
                             {'present.bib':'@article{found, title={Known work}, author={Jane Doe}, year={2025}}'})
        self.assertFalse(result.export_ready)
        self.assertEqual([d.path for d in result.diagnostics if d.code=='BIBLIOGRAPHY_MISSING'], ['missing.bib'])
        self.assertEqual([e.citation_key for e in result.bibtex], ['found'])

    def test_amsrefs_preserves_ordered_authors_and_publication_date(self):
        body = (r'See \cite{a}.\begin{bibdiv}\begin{biblist}'
                r'\bib{a}{article}{author={Doe, Jane}, author={Reed, Sam}, title={The 2024 benchmark},'
                r'date={2025-01}, journal={Example Journal}, url={https://doi.org/10.1234/example}}'
                r'\end{biblist}\end{bibdiv}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [document(body)])
        self.assertTrue(result.export_ready, result.diagnostics)
        entry, = result.bibtex
        self.assertEqual((entry.authors,entry.title,entry.year,entry.doi),
                         (['Doe, Jane','Reed, Sam'],'The 2024 benchmark',2025,'10.1234/example'))
        self.assertTrue(result.bib_occurrences[0].raw.startswith(r'\bib{a}{article}'))

    def test_number_in_quoted_title_is_not_publication_year(self):
        source = document("See " + r'\cite{a}.\begin{thebibliography}{9}\bibitem{a}'
                          + "Jane Doe, ``The 2024 benchmark,'' Journal (2025)."
                          + r'\end{thebibliography}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [source])
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual(result.bibtex[0].year, 2025)

    def test_verified_recovery_uses_explicit_bbl_instead_of_root_name(self):
        from test_m2_completion_fixes import tar_bytes
        from test_m2_preparation import backup
        from src.parsing.inputs import load_publications
        from src.parsing.recovery import build_recovery_manifest
        from src.preparation import prepare_corpus

        source = document(r'See \cite{a}.\input{references.bbl}').encode()
        correct = rb'\begin{thebibliography}{1}\bibitem{a}Jane Doe.\newblock Real work.\newblock Journal, 2025.\end{thebibliography}'
        unrelated = correct.replace(b'{a}',b'{other}').replace(b'Real work',b'Other work')
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            backup(root/'m1','source',versions=(1,),sources={1:source})
            prepare_corpus(root/'m1',root/'raw')
            archives = root/'archives'
            archives.mkdir()
            (archives/'2606.20274v1.source').write_bytes(tar_bytes({
                'main.tex':source,'references.bbl':correct,'main.bbl':unrelated}))
            manifest = build_recovery_manifest(root/'raw',archives,root/'bundle')
            pub, = load_publications(root/'raw')
            result = process_publication(pub,ParseConfig(code_revision='fixture',bibliography_recovery_path=manifest))
        self.assertTrue(result.export_ready,result.diagnostics)
        self.assertEqual([e.citation_key for e in result.bibtex],['a'])
        self.assertEqual(result.bib_occurrences[0].source_spans[0].path,'references.bbl')

    def test_literal_roman_and_layout_keep_scientific_body(self):
        body = (r'\counterwithin{equation}{section}\addcontentsline{toc}{section}{Auxiliary label}'
                r'\begin{landscape}\baselineskip=11pt Phase \uppercase\expandafter{\romannumeral2}.'
                r'\end{landscape}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [document(body)])
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual([e.content for e in result.elements if e.kind=='sentence'], ['Phase II.'])

    def test_formatting_wrapper_can_expose_item_and_declared_float_keeps_caption(self):
        preamble = (r'\newcommand{\coloritem}[1]{\textcolor{blue}{#1}}'
                    r'\DeclareFloatingEnvironment[fileext=proto,name=Protocol]{Protocol}')
        body = (r'\begin{itemize}\coloritem{\item Main claim.}\end{itemize}'
                r'\begin{Protocol}\caption{A scientific caption}\end{Protocol}')
        with TemporaryDirectory() as tmp:
            result = process(Path(tmp), [document(body,preamble)])
        self.assertTrue(result.export_ready, result.diagnostics)
        self.assertEqual([e.content for e in result.elements if e.kind=='item'], ['Main claim.'])
        figure, = [e for e in result.elements if e.kind=='figure']
        self.assertIn(r'\caption{A scientific caption}',figure.content)


if __name__ == '__main__':
    unittest.main()

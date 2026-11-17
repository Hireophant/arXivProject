"""Distilled list failures found in the supplied prepared Danh2 snapshot."""
import unittest

try:
    from tests.m2_support.fixtures import make_gathered
except ImportError:
    from m2_support.fixtures import make_gathered
from src.parsing.contracts import ParseConfig, SourceSpan, UnifiedBibliography
from src.parsing.hierarchy import parse_version
from src.parsing.normalize import normalize_tree
from src.parsing.content_dedup import assemble_publication
from src.parsing.validation import finalize_publication


def parse_list(body):
    gathered=make_gathered()
    gathered.latex=r'\documentclass{article}\begin{document}'+body+r'\end{document}'
    gathered.source_map=[SourceSpan(path='main.tex',start=0,end=len(gathered.latex),
                                    flat_start=0,flat_end=len(gathered.latex))]
    gathered.bib_paths=[]
    tree=parse_version(gathered)
    bib=UnifiedBibliography(arxiv_id=tree.arxiv_id,entries=[],key_map={},occurrences=[])
    normalized=normalize_tree(tree,bib,ParseConfig())
    return gathered,tree,normalized,finalize_publication(assemble_publication([normalized],bib))


class RealListRegressions(unittest.TestCase):
    def test_icml_frontmatter_does_not_become_body_prose(self):
        _,_,normalized,publication=parse_list(
            r'\icmltitle{Paper title}'
            r'\icmlsetsymbol{equal}{*}'
            r'\begin{icmlauthorlist}\icmlauthor{A}{school}\end{icmlauthorlist}'
            r'\icmlaffiliation{school}{University}'
            r'\icmlcorrespondingauthor{A}{a@example.org}'
            r'\icmlkeywords{keyword}'
            r'\printAffiliationsAndNotice{}'
            r'\section{Introduction}Actual body.')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        sentences=[n.content for n in normalized.nodes if n.kind=='sentence']
        self.assertEqual(sentences,['Actual body.'])

    def test_description_labels_are_preserved_in_canonical_items(self):
        _,raw,normalized,publication=parse_list(
            r'\begin{description}\item[RQ1:] First question?'
            r'\item[\textbf{RQ2:}] Second question?\end{description}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertEqual(next(n.content for n in normalized.nodes if n.kind=='itemize'),
                         '\\begin{itemize}\n\\item {RQ1:\nFirst question?}\n'
                         '\\item {RQ2:\nSecond question?}\n\\end{itemize}')
        self.assertEqual(raw.normalized_with,None)

    def test_layout_options_and_math_labels_do_not_break_coverage(self):
        _,raw,normalized,publication=parse_list(
            r'\begin{itemize}[itemindent=0pt,labelindent=\parindent,leftmargin=*]'
            r'\item[($f_1$)] First.\item[($f_2$)] Second.\end{itemize}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        text=next(n.content for n in normalized.nodes if n.kind=='itemize')
        self.assertIn(r'($f_1$)',text)
        self.assertIn(r'($f_2$)',text)
        self.assertNotIn('leftmargin',text)
        self.assertIn('leftmargin',next(n.content for n in raw.nodes if n.kind=='itemize'))

    def test_enumitem_left_spacing_does_not_break_coverage(self):
        _,_,normalized,publication=parse_list(
            r'\begin{itemize}[left=0pt]\item First.\item Second.\end{itemize}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertNotIn('left=0pt',next(n.content for n in normalized.nodes if n.kind=='itemize'))

    def test_numeric_vertical_skip_is_layout_not_a_synthetic_item(self):
        g,raw,normalized,publication=parse_list(
            r'\begin{itemize}\vskip0.06in\item[$f_1$] First.\vskip0.06in'
            r'\item[$f_2$] Second.\end{itemize}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertEqual(len([n for n in raw.nodes if n.kind=='item']),2)
        self.assertFalse(any('0.06in' in n.content for n in normalized.nodes))
        first=next(n for n in raw.nodes if n.kind=='sentence' and n.content=='First.')
        self.assertEqual(first.source_spans[0].start,g.latex.index('First.'))

    def test_static_label_style_options_remain_visible_and_are_supported(self):
        _,raw,normalized,publication=parse_list(
            r'\begin{itemize}[label=\alph*]\item Important.\end{itemize}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertIn(r'label=\alph*',next(n.content for n in normalized.nodes if n.kind=='itemize'))

    def test_unsupported_commands_inside_labels_are_not_accepted_as_plain_text(self):
        for label in (r'\unknownmacro{Hidden meaning}',r'\includegraphics{missing}',
                      r'\begin{figure}\caption{Hidden figure}\end{figure}'):
            with self.subTest(label=label):
                _,_,_,publication=parse_list(r'\begin{description}\item['+label+r'] Body.\end{description}')
                self.assertFalse(publication.export_ready)
                self.assertTrue(any(d.code=='UNSUPPORTED_CONTENT' and d.severity=='error' for d in publication.diagnostics))

    def test_literal_item_syntax_is_unchanged(self):
        _,_,normalized,publication=parse_list(r'Code \verb|\item[keep] \vskip0.06in|. Done.')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertTrue(any(r'\verb|\item[keep] \vskip0.06in|' in n.content for n in normalized.nodes))

    def test_math_and_figure_labels_stay_consistent_with_parent_content(self):
        for leaf in (r'\begin{equation}\label{eq:one}x=1\end{equation}',
                     r'\begin{figure}\caption{Result}\label{fig:one}\end{figure}'):
            with self.subTest(leaf=leaf):
                _,raw,normalized,publication=parse_list(r'\begin{itemize}\item Before.'+leaf+r'After.\end{itemize}')
                self.assertTrue(publication.export_ready,publication.diagnostics)
                self.assertTrue(all('\\label{' in n.content for n in raw.nodes if n.kind in ('item','itemize','block_formula','figure')))
                if '\\begin{figure}' in leaf:
                    figure,=[n for n in normalized.nodes if n.kind=='figure']
                    self.assertEqual(figure.content,leaf)

    def test_kern_does_not_consume_visible_glue_words(self):
        for command,tail in ((r'\kern1pt','plus 2pt After.'),
                             (r'\hskip1pt plus 2pt','plus 3pt After.')):
            with self.subTest(command=command):
                _,_,normalized,publication=parse_list('Before.'+command+' '+tail)
                self.assertTrue(publication.export_ready,publication.diagnostics)
                self.assertTrue(any(tail in n.content for n in normalized.nodes if n.kind=='sentence'))

    def test_plain_enumeration_preserves_order_and_is_export_ready(self):
        _,_,normalized,publication=parse_list(
            r'\begin{enumerate}\item First.\item Second.\end{enumerate}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertEqual(publication.version_states,{1:'parsed'})
        self.assertEqual(next(n.content for n in normalized.nodes if n.kind=='itemize'),
                         '\\begin{enumerate}\n\\item {First.}\n\\item {Second.}\n\\end{enumerate}')

    def test_compact_lists_preserve_items_and_order(self):
        for source, canonical in (('compactitem', 'itemize'), ('compactenum', 'enumerate')):
            with self.subTest(source=source):
                _, _, normalized, publication = parse_list(
                    rf'\begin{{{source}}}\item First.\item Second.\end{{{source}}}')
                self.assertTrue(publication.export_ready, publication.diagnostics)
                self.assertEqual(next(n.content for n in normalized.nodes if n.kind=='itemize'),
                                 f'\\begin{{{canonical}}}\n\\item {{First.}}\n\\item {{Second.}}\n\\end{{{canonical}}}')

    def test_appendices_marker_keeps_following_section(self):
        _, _, normalized, publication = parse_list(
            r'\section{Main}Text.\appendices\section{Extra}More text.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in normalized.nodes if n.kind=='heading'], ['Main', 'Extra'])

    def test_compactitem_decorative_bullet_option_is_removed(self):
        _, _, normalized, publication = parse_list(
            r'\begin{compactitem}[\hspace{\setalign}•]\item First.\item Second.\end{compactitem}')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual(next(n.content for n in normalized.nodes if n.kind=='itemize'),
                         '\\begin{itemize}\n\\item {First.}\n\\item {Second.}\n\\end{itemize}')

    def test_float_barrier_and_acknowledgments_marker_keep_body(self):
        _, _, normalized, publication = parse_list(
            r'\section{Results}Result.\FloatBarrier\acknowledgments Support.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in normalized.nodes if n.kind=='heading'],
                         ['Results', 'Acknowledgments'])
        self.assertIn('Support.', [n.content for n in normalized.nodes if n.kind=='sentence'])

    def test_static_enumeration_counter_change_is_preserved(self):
        _,_,normalized,publication=parse_list(
            r'\begin{enumerate}\setcounter{enumi}{4}\item Fifth.\end{enumerate}')
        self.assertTrue(publication.export_ready,publication.diagnostics)
        self.assertTrue(any(r'\setcounter{enumi}{4}' in n.content for n in normalized.nodes if n.kind=='itemize'))

    def test_tcolorbox_and_ieee_environments_parsed_transparently(self):
        _, _, normalized, publication = parse_list(
            r'\begin{tcolorbox}[colback=white]\section{Boxed}Inside box.\end{tcolorbox}'
        )
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertIn('Boxed', [n.content for n in normalized.nodes if n.kind == 'heading'])
        self.assertIn('Inside box.', [n.content for n in normalized.nodes if n.kind == 'sentence'])

    def test_numcases_parsed_as_math_formula(self):
        _, _, normalized, publication = parse_list(
            r'\begin{numcases}{f(x)=}1 & x > 0\\0 & otherwise\end{numcases}'
        )
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any(n.kind == 'block_formula' for n in normalized.nodes))

    def test_layout_declaration_in_body_emits_warning_not_error(self):
        _, _, normalized, publication = parse_list(
            r'\renewcommand{\arraystretch}{1.2}\begin{itemize}\item Table item.\end{itemize}'
        )
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any(d.code == 'LAYOUT_PRESERVED' and d.severity == 'warning' for d in publication.diagnostics))

    def test_unbraced_control_sequence_in_renewcommand_emits_warning_not_error(self):
        _, _, normalized, publication = parse_list(
            r'\renewcommand\thesection{\Alph{section}}\section{Main}Body text.'
        )
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any(d.code == 'LAYOUT_PRESERVED' and d.severity == 'warning' for d in publication.diagnostics))

    def test_greek_letters_and_strip_teaser_in_document(self):
        _, _, normalized, publication = parse_list(
            r'\begin{strip}\centering Teaser figure.\end{strip}\section{Intro}We evaluate parameter $\alpha$ and \gamma.'
        )
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any(n.kind == 'figure' for n in normalized.nodes))


if __name__=='__main__':
    unittest.main()

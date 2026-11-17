"""Distilled layout/frontmatter cases from the Nguyen1 100-paper pilot."""
import unittest

try:
    from tests.m2_support.fixtures import make_gathered
except ImportError:
    from m2_support.fixtures import make_gathered
from src.parsing.content_dedup import assemble_publication
from src.parsing.contracts import ParseConfig, SourceSpan, UnifiedBibliography
from src.parsing.hierarchy import parse_version
from src.parsing.normalize import normalize_tree
from src.parsing.validation import finalize_publication


def parse_body(body):
    gathered = make_gathered()
    gathered.latex = r'\documentclass{article}\begin{document}' + body + r'\end{document}'
    gathered.source_map = [SourceSpan(path='main.tex', start=0, end=len(gathered.latex),
                                      flat_start=0, flat_end=len(gathered.latex))]
    gathered.bib_paths = []
    tree = parse_version(gathered)
    bibliography = UnifiedBibliography(arxiv_id=tree.arxiv_id, entries=[], key_map={}, occurrences=[])
    normalized = normalize_tree(tree, bibliography, ParseConfig())
    return normalized, finalize_publication(assemble_publication([normalized], bibliography))


class LayoutRegressions(unittest.TestCase):
    def test_icml_twocolumn_frontmatter_is_excluded_without_losing_body(self):
        tree, publication = parse_body(
            r'\twocolumn[\icmltitle{Paper title}'
            r'\begin{icmlauthorlist}\icmlauthor{A}{x}\end{icmlauthorlist}'
            r'\icmlaffiliation{x}{University}\icmlkeywords{topic}]'
            r'\section{Introduction}Body sentence.\onecolumn')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_arxiv_twocolumn_frontmatter_is_excluded_without_losing_body(self):
        tree, publication = parse_body(
            r'\twocolumn[\arxivtitle{Paper title}\arxivsetsymbol{equal}{*}'
            r'\begin{arxivauthorlist}\arxivauthor{A}{equal}\end{arxivauthorlist}'
            r'\arxivaffiliation{x}{University}\arxivcorrespondingauthor{A}{a@example.org}'
            r'\arxivkeywords{topic}]\section{Introduction}Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_twocolumn_preserves_visible_optional_body_and_checks_its_macros(self):
        tree, publication = parse_body(r'\twocolumn[Important visible prose.]Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'],
                         ['Important visible prose.', 'Body sentence.'])
        _, unsupported = parse_body(r'\twocolumn[\unknown{Meaning}]Body.')
        self.assertFalse(unsupported.export_ready)

    def test_twocolumn_with_unclosed_metadata_environment_needs_review(self):
        _, publication = parse_body(r'\twocolumn[\icmltitle{Title}\begin{icmlauthorlist}]Body.')
        self.assertFalse(publication.export_ready)
        self.assertTrue(any('twocolumn' in d.message for d in publication.diagnostics))

    def test_plain_layout_commands_do_not_block_export(self):
        tree, publication = parse_body(
            r'\flushbottom\ninept\twocolumn Body sentence.\onecolumn')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_spacing_and_alignment_declarations_keep_following_prose(self):
        tree, publication = parse_body(
            r'\doublespacing\sloppy\justifying\raggedbottom\leavevmode Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_cjk_wrapper_keeps_its_prose(self):
        tree, publication = parse_body(r'\begin{CJK*}{UTF8}{gbsn}中文内容。\end{CJK*}')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['中文内容。'])

    def test_cjk_wrapper_without_encoding_arguments_needs_review(self):
        _, publication = parse_body(r'\begin{CJK*}中文内容。\end{CJK*}')
        self.assertFalse(publication.export_ready)

    def test_spacing_and_proof_marker_keep_semantic_text(self):
        tree, publication = parse_body(r'\begin{enumerate}\item Critical \quad bound.\end{enumerate}Proof.\qed')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any('Critical' in n.content for n in tree.nodes if n.kind == 'sentence'))
        self.assertTrue(any('Proof.' in n.content for n in tree.nodes if n.kind == 'sentence'))

    def test_ieee_raise_section_heading_retains_heading_and_level(self):
        tree, publication = parse_body(r'\IEEEraisesectionheading{\section{Introduction}} Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any(n.kind == 'heading' and n.content == 'Introduction' and n.heading_level == 1 for n in tree.nodes))
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_ieee_title_abstract_wrapper_retains_abstract(self):
        tree, publication = parse_body(
            r'\IEEEtitleabstractindextext{\begin{abstract}Essential finding.\end{abstract}}'
            r'\section{Introduction}Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        sentences = [n.content for n in tree.nodes if n.kind == 'sentence']
        self.assertIn('Essential finding.', sentences)
        self.assertIn('Body sentence.', sentences)

    def test_tcblisting_code_cannot_create_article_structure(self):
        tree, publication = parse_body(
            r'\begin{tcblisting}{}\section{Example only}Sample code.\end{tcblisting}'
            r'\section{Actual section}Real prose.')
        self.assertFalse(publication.export_ready)
        self.assertTrue(any(d.code == 'UNSUPPORTED_CONTENT' for d in publication.diagnostics))
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'heading'], ['Actual section'])
        self.assertTrue(any(r'\section{Example only}' in n.content for n in tree.nodes))

    def test_tcolorbox_with_title_retains_title_content(self):
        tree, publication = parse_body(r'\begin{tcolorbox}[title=\textbf{Prompt Title}, colback=white] Box inner text.\end{tcolorbox}')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertTrue(any('Prompt Title' in n.content for n in tree.nodes))
        self.assertTrue(any('Box inner text.' in n.content for n in tree.nodes))

    def test_appendix_toc_commands_do_not_appear_as_prose(self):
        tree, publication = parse_body(
            r'\appendix\crefalias{section}{appendix}'
            r'\startcontents[sections]'
            r'\printcontents[sections]{l}{1}{\setcounter{tocdepth}{2}}'
            r'\section{Statistics}Actual appendix prose.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'heading'], ['Statistics'])
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Actual appendix prose.'])

    def test_startcontents_does_not_consume_following_tex_group(self):
        tree, publication = parse_body(r'\startcontents{\section{Real}Visible prose.}')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'heading'], ['Real'])
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Visible prose.'])

    def test_body_header_rule_declaration_is_layout_only(self):
        tree, publication = parse_body(
            r'\renewcommand{\headrulewidth}{0.4pt}'
            r'\begin{abstract}Abstract remains.\end{abstract}')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertIn('Abstract remains.', [n.content for n in tree.nodes if n.kind == 'sentence'])

    def test_semantic_list_numbering_survives_normalization(self):
        for option in ('(i)', '({A}1)', '(C1)'):
            with self.subTest(option=option):
                tree, publication = parse_body(
                    r'\begin{enumerate}[' + option + r']\item First.\item Second.\end{enumerate}')
                self.assertTrue(publication.export_ready, publication.diagnostics)
                lists = [n.content for n in tree.nodes if n.kind == 'itemize']
                self.assertEqual(len(lists), 1)
                self.assertIn(r'\begin{enumerate}[' + option + ']', lists[0])
                self.assertEqual(len([n for n in tree.nodes if n.kind == 'item']), 2)

    def test_running_headers_and_page_fraction_declarations_are_layout(self):
        tree, publication = parse_body(
            r'\let\WriteBookmarks\relax'
            r'\def\floatpagepagefraction{1}\def\textpagefraction{.001}'
            r'\shorttitle{Short title}\shortauthors{A. Author}'
            r'\section{Introduction}Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

    def test_unexpanded_conditional_is_not_silently_exported(self):
        _, publication = parse_body(r'\iffalse Hidden prose.\else Visible prose.\fi')
        self.assertFalse(publication.export_ready)
        self.assertTrue(any(d.code == 'UNSUPPORTED_CONTENT' for d in publication.diagnostics))

    def test_ieee_caption_option_with_only_page_break_is_layout(self):
        tree, publication = parse_body(
            r'\ifCLASSOPTIONcaptionsoff\newpage\fi'
            r'\section{Introduction}Body sentence.')
        self.assertTrue(publication.export_ready, publication.diagnostics)
        self.assertEqual([n.content for n in tree.nodes if n.kind == 'sentence'], ['Body sentence.'])

        _, publication = parse_body(r'\ifCLASSOPTIONcaptionsoff Hidden prose.\fi Visible prose.')
        self.assertFalse(publication.export_ready)


if __name__ == '__main__':
    unittest.main()

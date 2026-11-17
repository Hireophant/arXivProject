"""Package grammar, conditional compilation and acronym provenance regressions."""
import tempfile
import unittest
from pathlib import Path
from src.parsing.contracts import ParseConfig,UnifiedBibliography,SourceSpan,VersionInput
from src.parsing.gather import gather_version
from src.parsing.khang_macros import declarations
from src.parsing.hierarchy import parse_version
from src.parsing.normalize import normalize_tree
from src.parsing.content_dedup import assemble_publication
from src.parsing.validation import finalize_publication
from src.parsing.conditionals import active_source
from m2_support.fixtures import make_gathered


def parse(text):
 g=make_gathered();g.latex=text;g.bib_paths=[]
 g.source_map=[SourceSpan(path='main.tex',start=0,end=len(text),flat_start=0,flat_end=len(text))]
 context=declarations(text);tree=parse_version(g,macro_context=context)
 bib=UnifiedBibliography(arxiv_id=tree.arxiv_id,entries=[],key_map={},occurrences=[])
 normal=normalize_tree(tree,bib,ParseConfig(),macro_context=context)
 return g,normal,finalize_publication(assemble_publication([normal],bib))


class PackageSemanticsTests(unittest.TestCase):
 def test_first_and_subsequent_acronym_uses_keep_original_sentence_spans(self):
  text=(r'\documentclass{article}\newacronym{AI}{AI}{artificial intelligence}'
        r'\begin{document}We use \ac{AI}. Again \ac{AI}.\end{document}')
  g,tree,p=parse(text)
  self.assertTrue(p.export_ready,p.diagnostics)
  sentences=[n for n in tree.nodes if n.kind=='sentence']
  self.assertEqual([n.content for n in sentences],['We use artificial intelligence (AI).','Again AI.'])
  for n,raw in zip(sentences,[r'We use \ac{AI}.',r'Again \ac{AI}.']):
   s=n.source_spans[0];self.assertEqual(text[s.start:s.end],raw)

 def test_nested_formatting_acronym_and_undefined_key(self):
  text=(r'\documentclass{article}\acrodef{AI}{Artificial Intelligence}'
        r'\begin{document}\textbf{Use \ac{AI}}. \acs{AI}.\end{document}')
  _,tree,p=parse(text);self.assertTrue(p.export_ready,p.diagnostics)
  self.assertTrue(any('Artificial Intelligence (AI)' in n.content for n in tree.nodes))
  _,_,p=parse(r'\documentclass{article}\begin{document}\ac{missing}.\end{document}')
  self.assertFalse(p.export_ready)

 def test_unit_expressions_are_canonicalized_without_dropping_units(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}Height \SI{5.72}{\centi\meter}.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn(r'Height \qty{5.72}{\centi\meter}.',[n.content for n in tree.nodes])
  _,_,p=parse(r'\documentclass{article}\begin{document}\SI{2}{\section{Hidden}}\end{document}')
  self.assertFalse(p.export_ready)

 def test_abstract_dropcaps_symbols_and_acknowledgments_are_not_lost(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}\abstract{Abstract sentence.}'
                 r'\IEEEPARstart{T}{his} is \AA.\acknowledgments Thanks.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  content=[n.content for n in tree.nodes]
  for text in ('Abstract sentence.','This is Å.','Acknowledgments','Thanks.'):
   self.assertIn(text,content)

 def test_constant_conditionals_remove_inactive_missing_includes_and_keep_offsets(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);text=(r'\documentclass{article}\begin{document}\iffalse \input{missing}'
     r'Hidden.\else Visible.\fi After.\end{document}')
   (root/'main.tex').write_text(text)
   g=gather_version(VersionInput(arxiv_id='2606.20274',version=1,source_dir=root,
                                source_status='tex',source_fingerprint='fixture'))
   self.assertEqual(g.status,'ready',g.diagnostics)
   self.assertNotIn('Hidden.',g.latex);self.assertIn('Visible.',g.latex)
   self.assertEqual(len(g.latex),len(text))
   self.assertEqual(g.latex.index('Visible.'),text.index('Visible.'))

 def test_empty_and_static_package_conditionals_keep_following_prose(self):
  for conditional in (r'\ifCLASSINFOpdf'+'\n\n'+r'\else'+'\n  \n'+r'\fi',
      r'\ifCLASSINFOpdf\usepackage[pdftex]{graphicx}\else\usepackage[dvips]{graphicx}\fi',
      r'\ifCLASSOPTIONcompsoc\usepackage[nocompress]{cite}\else\usepackage{cite}\fi',
      r'\ifCLASSOPTIONcaptionsoff\newpage\fi'):
   view,errors,_=active_source(conditional+' Body.')
   self.assertFalse(errors);self.assertIn('Body.',view)
   self.assertEqual(len(view),len(conditional+' Body.'))
  _,errors,_=active_source(r'\ifCLASSINFOpdf Hidden scientific text.\else Other text.\fi')
  self.assertTrue(errors)
  _,errors,_=active_source(r'\ifCLASSINFOpdf\usepackage{unknown}\else\fi')
  self.assertTrue(errors)

 def test_exact_revtex_fallback_conditional_does_not_hide_arbitrary_definitions(self):
  for name in ('bibnamefont','bibfnamefont','citenamefont'):
   text=r'\expandafter\ifx\csname '+name+r'\endcsname\relax\def'+chr(92)+name+r'#1{#1}\fi'
   self.assertFalse(active_source(text)[1])
  for text in (r'\ifx\csname url\endcsname\relax\def\url#1{\texttt{#1}}\fi',
               r'\ifx\csname urlprefix\endcsname\relax\def\urlprefix{URL }\fi',
               r'\ifx\csname href\endcsname\relax\def\href#1#2{#2} \def\path#1{#1}\fi'):
   self.assertFalse(active_source(text)[1])
  self.assertTrue(active_source(r'\ifx\csname bibnamefont\endcsname\relax'
       r'\def\bibnamefont#1{Hidden prefix #1}\fi')[1])

 def test_local_newif_and_unknown_cross_file_flags(self):
  text=r'\newif\ifdraft\drafttrue\ifdraft Yes\else No\fi'
  view,errors,_=active_source(text);self.assertFalse(errors);self.assertIn('Yes',view);self.assertNotIn('No',view)
  _,errors,_=active_source(r'\newif\ifdraft\drafttrue\input{settings}\ifdraft Yes\fi')
  self.assertTrue(errors)
  _,errors,_=active_source(r'\iftrue A\else B\else C\fi')
  self.assertTrue(errors)


class ExtendedPackageTests(unittest.TestCase):
 def test_stateless_starred_reset_and_explicit_plural_acronyms(self):
  text=(r'\documentclass{article}\newacro{IC}{Integrated Circuit}'
        r'\newacroplural{IC}[ICs]{Integrated Circuits}\begin{document}'
        r'\acs{IC}. \ac*{IC}. \ac{IC}. \ac{IC}. '
        r'\acreset{IC}\acp{IC}.\end{document}')
  _,tree,p=parse(text);self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],
     ['IC.','Integrated Circuit (IC).','Integrated Circuit (IC).','IC.','Integrated Circuits (ICs).'])

 def test_declared_unit_is_expanded_and_structural_unit_is_rejected(self):
  text=(r'\documentclass{article}\DeclareSIUnit[unit-optional-argument={o}] {\sample}{sample}'
        r'\begin{document}Count \SI{4}{\sample}.\end{document}')
  _,tree,p=parse(text);self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn(r'Count \qty{4}{sample}.',[n.content for n in tree.nodes])
  _,_,p=parse(r'\documentclass{article}\DeclareSIUnit{\bad}{\section{Hidden}}'
              r'\begin{document}\SI{4}{\bad}.\end{document}')
  self.assertFalse(p.export_ready)

 def test_source_command_override_takes_precedence_over_package_registry(self):
  _,tree,p=parse(r'\documentclass{article}\renewcommand{\AA}{Astronomy and Astrophysics}'
                 r'\renewcommand{\SI}[1]{Value #1}\begin{document}'
                 r'Journal \AA. \SI{7} {Tail.}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  all_text=' '.join(n.content for n in tree.nodes)
  self.assertIn('Astronomy and Astrophysics',all_text);self.assertIn('Value 7',all_text);self.assertIn('Tail.',all_text)

 def test_declaration_ends_before_following_prose_group(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                 r'\newcommand\term{Known}{Visible text.} \term.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertTrue(any('Visible text.' in n.content for n in tree.nodes))

 def test_body_display_alias_and_math_wrapper_preserve_following_text(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                r'\def\beq{\begin{equation}}\def\eeq{\end{equation}}'
                r'\newcommand{\eq}[1]{\begin{equation}#1\end{equation}}'
                r'\beq x=1\eeq After. \eq{y=2}Tail.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual(len([n for n in tree.nodes if n.kind=='block_formula']),2)
  self.assertIn('Tail.',[n.content for n in tree.nodes])

 def test_static_box_title_and_acronym_are_kept_once_inside_list(self):
  _,tree,p=parse(r'\documentclass{article}\newacro{AI}{Artificial Intelligence}'
                r'\begin{document}\begin{itemize}\item Before.'
                r'\begin{tcolorbox}[colback=blue!5,colbacktitle=green!6,title={\ac{AI}}]Body \ac{AI}.'
                r'\end{tcolorbox}After.\end{itemize}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  sentences=[n.content for n in tree.nodes if n.kind=='sentence']
  self.assertEqual(sentences,['Before.','Artificial Intelligence (AI)','Body AI.','After.'])

 def test_unknown_dynamic_box_callback_keeps_error(self):
  _,_,p=parse(r'\documentclass{article}\begin{document}'
              r'\begin{tcolorbox}[before upper={Secret visible prefix}]Body.\end{tcolorbox}\end{document}')
  self.assertFalse(p.export_ready)

 def test_inline_macro_starting_if_is_not_a_conditional(self):
  view,errors,_=active_source(r'\newcommand{\ifword}{Word}\ifword Text.')
  self.assertFalse(errors);self.assertIn('Text.',view)


class CitationAndMetadataTests(unittest.TestCase):
 def test_multicite_rewrites_each_group_and_preserves_notes(self):
  from src.parsing.normalize import rewrite_citations
  from m2_support.fixtures import make_unified_bibliography
  source=r'See \cites(global {note)})(post)[p. 2]{beta}[Eq. {3}]{alpha}, done.'
  expected=r'See \cites(global {note)})(post)[p. 2]{alpha}[Eq. {3}]{alpha}, done.'
  self.assertEqual(rewrite_citations(source,version=2,bibliography=make_unified_bibliography()),expected)
  with self.assertRaises(ValueError):rewrite_citations(r'\cites{alpha}[dangling note] Text.',version=2,bibliography=make_unified_bibliography())

 def test_source_defined_citation_macro_is_expanded_before_key_rewrite(self):
  from src.parsing.contracts import BibEntry
  g=make_gathered();g.bib_paths=[]
  g.latex=(r'\documentclass{article}\newcommand{\syscite}[1]{\cite{#1}}'
           r'\begin{document}See \syscite{old}.\end{document}')
  g.source_map=[SourceSpan(path='main.tex',start=0,end=len(g.latex),flat_start=0,flat_end=len(g.latex))]
  context=declarations(g.latex);tree=parse_version(g,macro_context=context)
  bib=UnifiedBibliography(arxiv_id=tree.arxiv_id,entries=[BibEntry(arxiv_id=tree.arxiv_id,citation_key='canonical')],key_map={(1,'old'):'canonical'},occurrences=[])
  normal=normalize_tree(tree,bib,ParseConfig(),macro_context=context)
  self.assertIn(r'See \cite{canonical}.',[n.content for n in normal.nodes])
  self.assertFalse(any(d.severity=='error' for d in normal.diagnostics),normal.diagnostics)

 def test_metadata_and_bare_graphics_keep_scientific_body(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                r'\shorttitle{Header}\shortauthors{Authors}\tnotetext[1]{Title note}'
                r'\bmhead{Results}Body.\resizebox{3cm}{!}{\includegraphics{figure.pdf}}Tail.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn('Results',[n.content for n in tree.nodes if n.kind=='heading'])
  self.assertEqual(len([n for n in tree.nodes if n.kind=='figure']),1)
  self.assertIn('Tail.',[n.content for n in tree.nodes])

class CorpusFollowupTests(unittest.TestCase):
 def test_math_environment_does_not_become_a_siunitx_call(self):
  text=(r'\documentclass{article}\begin{document}'
        r'\begin{equation}x=\qty[\qty(\frac{1}{N})]\end{equation}'
        r'Tail.\end{document}')
  _,tree,p=parse(text)
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertTrue(any(r'\qty[' in n.content for n in tree.nodes if n.kind=='block_formula'))
  self.assertIn('Tail.',[n.content for n in tree.nodes])

 def test_iff_and_layout_only_conditionals_do_not_change_prose(self):
  text=(r'\ifdefined\pdfminorversion\pdfminorversion=7\fi'
        r'\ifpdf\DeclareGraphicsExtensions{.pdf}\else\DeclareGraphicsExtensions{.eps}\fi'
        r'\ifCLASSINFOpdf\else\fi Text $a\iff b$.')
  active,errors,_=active_source(text)
  self.assertFalse(errors);self.assertIn(r'Text $a\iff b$.',active)
  self.assertEqual(len(active),len(text))
  _,errors,_=active_source(r'\ifpdf Actual manuscript text.\else Different text.\fi')
  self.assertTrue(errors)

 def test_bibliography_format_boilerplate_preserves_item_bytes(self):
  header=(r'\expandafter\ifx\csname urlstyle\endcsname\relax'
          r'\providecommand{\doi}[1]{doi: #1}\else'
          r'\providecommand{\doi}{doi: \begingroup \urlstyle{rm}\Url}\fi')
  item=r'\bibitem{a}Jane Doe. Work. 2020.'
  view,errors,_=active_source(header+item)
  self.assertFalse(errors);self.assertTrue(view.endswith(item))
  bad=header.replace('doi: #1',r'\input{dynamic}')
  self.assertTrue(active_source(bad+item)[1])

 def test_source_override_argument_acronym_keeps_first_use_order(self):
  text=(r'\documentclass{article}\newcommand{\SI}[1]{#1}'
        r'\newacronym{AI}{AI}{artificial intelligence}\begin{document}'
        r'\SI{\ac{AI}}. \ac{AI}.\end{document}')
  _,tree,p=parse(text)
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],
                   ['artificial intelligence (AI).','AI.'])

class PartialNormalizationTests(unittest.TestCase):
 def test_malformed_unit_keeps_partial_working_tree_consistent(self):
  from src.parsing.serialization import _check_storage
  _,_,p=parse(r'\documentclass{article}\begin{document}'
             r'Good \SI{5}{\metre}. Incomplete \SI{24}. Tail.\end{document}')
  self.assertFalse(p.export_ready)
  self.assertTrue(any(d.code=='UNSUPPORTED_CONTENT' for d in p.diagnostics))
  self.assertFalse(any(d.code=='INVALID_STRUCTURE' for d in p.diagnostics),p.diagnostics)
  _check_storage(p)

 def test_declared_optional_metadata_keeps_meaning_and_children_consistent(self):
  from src.parsing.serialization import _check_storage
  _,_,p=parse(r'\documentclass{article}\newcommand{\subjclass}[2][]{\textbf{#2}}'
             r'\begin{document}An \emph{important} result. '
             r'\subjclass[2020]{35J20}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertFalse(any(d.code=='INVALID_STRUCTURE' for d in p.diagnostics),p.diagnostics)
  _check_storage(p)

  self.assertTrue(any("35J20" in e.content for e in p.elements))

 def test_empty_color_formatting_does_not_create_an_empty_element(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                 r'\textcolor{red}{}Visible.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Visible.'])

class TeXArgumentAndCommentTests(unittest.TestCase):
 def test_optional_color_model_and_single_token_pdf_argument_keep_visible_text(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                r'\section{\texorpdfstring{$D$}--Volumes}'
                r'\textcolor[HTML]{00008B}{GitHub}.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn('$D$-Volumes',[n.content for n in tree.nodes if n.kind=='heading'])
  self.assertIn('GitHub.',[n.content for n in tree.nodes if n.kind=='sentence'])

 def test_conditional_comment_fi_is_not_a_real_closing_token(self):
  text='\\iffalse\n% Example: remove \\iffalse and \\fi.\nHidden.\n\\fi\nVisible.'
  view,errors,_=active_source(text)
  self.assertFalse(errors);self.assertNotIn('Hidden.',view);self.assertIn('Visible.',view)
  self.assertEqual(len(view),len(text))

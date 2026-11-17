"""Scientific-content regressions from the publications still failing after integration."""
import unittest
from test_m2_package_semantics import parse
from src.parsing.normalize import _content_tokens,rebuild_component_content
from src.parsing.contracts import RawNode
from src.parsing.serialization import _check_storage


class RemainingStructureTests(unittest.TestCase):
 def check(self,body):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'+body+r'\end{document}')
  _check_storage(p)
  self.assertFalse(any(d.code=='INVALID_STRUCTURE' for d in p.diagnostics),p.diagnostics)
  return tree,p
 def test_percent_encoded_url_in_nested_item_is_literal_not_a_comment(self):
  tree,p=self.check(r'\begin{itemize}\item Code: \url{https://host.test/Source%20Code}.\end{itemize}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn('Source%20Code',' '.join(n.content for n in tree.nodes))
 def test_inline_macro_in_optional_item_label_matches_parent_content(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\axiom}[1]{\textsf{(#1)}}'
    r'\begin{document}\begin{description}\item[\axiom{R1}] Actual condition $x=1$.'
    r'\item[\axiom{R2}] Next condition.\end{description}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
  parent=next(n.content for n in tree.nodes if n.kind=='itemize')
  self.assertIn('(R1)',parent);self.assertIn('(R2)',parent);self.assertNotIn(r'\axiom',parent)
 def test_tikz_loop_variable_is_not_a_prose_color_command(self):
  drawing=r'\begin{tikzpicture}\foreach \color in {red,blue}{\draw[\color] (0,0)--(1,1);}\end{tikzpicture}'
  tree,p=self.check(r'\begin{itemize}\item Before.\begin{figure}'+drawing+r'\caption{Visible caption.}\end{figure}After.\end{itemize}')
  self.assertTrue(p.export_ready,p.diagnostics)
  figure=next(n.content for n in tree.nodes if n.kind=='figure')
  self.assertIn(drawing,figure);self.assertIn('Visible caption.',figure)
 def test_optional_label_coverage_preserves_label_math_and_punctuation(self):
  self.assertEqual(_content_tokens(r'\item[(i)] Word.'),_content_tokens(r'\item {(i) Word.}'))
  self.assertNotEqual(_content_tokens(r'\item[($x^2$)] Word.'),_content_tokens(r'\item {($x$) Word.}'))
  self.assertNotEqual(_content_tokens(r'\item[R1:] Word.'),_content_tokens(r'\item {R1 Word.}'))
 def test_heading_descendants_remain_in_owning_item_without_polluting_heading(self):
  tree,p=self.check(r'\begin{itemize}\item Before.\paragraph{Update}After.\[x=2\]Last.\end{itemize}')
  self.assertTrue(p.export_ready,p.diagnostics)
  heading=next(n for n in tree.nodes if n.kind=='heading');self.assertEqual(heading.content,'Update')
  item=next(n for n in tree.nodes if n.kind=='item')
  for fragment in ('Before.','Update','After.','x=2','Last.'):self.assertIn(fragment,item.content)
 def test_control_spaces_and_list_wrappers_do_not_join_command_names(self):
  tree,p=self.check(r'\begin {enumerate}\ \item {Type} One.\ \item Two.\ \end {enumerate}')
  self.assertTrue(p.export_ready,p.diagnostics)
  items=[n.content for n in tree.nodes if n.kind=='item'];self.assertEqual(items,['{Type} One.','Two.'])
  self.assertNotIn(r'\itemType',' '.join(n.content for n in tree.nodes))
 def test_transparent_environment_and_minipage_keep_body_math_and_order(self):
  tree,p=self.check(r'\begin{itemize}\item \begin{minipage}[c]{.6\linewidth}Before.'
      r'\begin{assumption}Actual assumption.\end{assumption}\end{minipage}'
      r'\begin{subequations}\[x=1\]\end{subequations}After.\end{itemize}')
  self.assertTrue(p.export_ready,p.diagnostics)
  item=next(n.content for n in tree.nodes if n.kind=='item')
  self.assertLess(item.index('Before.'),item.index('Actual assumption.'))
  self.assertIn('x=1',item);self.assertIn('After.',item)
 def test_coverage_still_detects_missing_words_and_changed_math_or_literal(self):
  self.assertNotEqual(_content_tokens('Alpha Beta.'),_content_tokens('AlphaBeta.'))
  self.assertNotEqual(_content_tokens('$x^{ab}$'),_content_tokens('$x^ab$'))
  self.assertNotEqual(_content_tokens(r'\url{https://x/a%20b}'),_content_tokens(r'\url{https://x/a b}'))
  nodes=[RawNode(local_id='r',parent_local_id=None,kind='document',content='root',position=0),
    RawNode(local_id='p',parent_local_id='r',kind='paragraph',content='Keep all words.',position=0),
    RawNode(local_id='s',parent_local_id='p',kind='sentence',content='Keep words.',position=0)]
  with self.assertRaises(ValueError):rebuild_component_content(nodes)
 def test_running_author_institution_and_proof_layout_are_metadata(self):
  tree,p=self.check(r'\institute{Example University}\authorrunning{Jane Doe}\titlerunning{Short title}'
     r'\subtitle{Metadata}\pacs{00}\begin{proof}Actual proof.\qedhere\end{proof}'
     r'\allowdisplaybreaks[2]\indent After.')
  self.assertTrue(p.export_ready,p.diagnostics)
  sentences=[n.content for n in tree.nodes if n.kind=='sentence']
  self.assertEqual(sentences,['Actual proof.','After.'])

class RemainingConditionalAndBibTests(unittest.TestCase):
 def test_bibitem_comments_do_not_change_identity_or_create_entries(self):
  from src.parsing.bibliography import parse_bibitems
  from src.parsing.reference_dedup import unify_entries
  plain=(r'\bibitem{proof} J.~Doe, \newblock Proof bounds, '
         r'\newblock {\em Results} (2020). \url{https://host.test/Proof%20bounds}')
  commented=(r'\bibitem{proof} % \bibitem{commented}'+'\n'+r'J.~Doe, \newblock %'
             '\n'+r'Proof bounds, % 1999'+'\n'+r'\newblock {\em Results} (2020). \url{https://host.test/Proof%20bounds}')
  parsed=[parse_bibitems(raw,arxiv_id='2606.20274',version=version,source_spans=[],source_fingerprint=str(version))
          for version,raw in enumerate((plain,commented),1)]
  a,b=(extraction.occurrences[0] for extraction in parsed)
  self.assertEqual(len(parsed[1].occurrences),1);self.assertEqual(b.raw,commented)
  self.assertEqual(a.entry,b.entry);self.assertEqual(b.entry.url,'https://host.test/Proof%20bounds')
  self.assertEqual(len(unify_entries('2606.20274',parsed).entries),1)
 def test_literal_char_switch_drops_inactive_include_and_preserves_offsets(self):
  from src.parsing.conditionals import active_source
  text=r'\def\highres{0}\if\highres1 Hidden.\input{missing}\else Visible.\fi After.'
  view,errors,count=active_source(text)
  self.assertFalse(errors);self.assertGreater(count,0);self.assertEqual(len(view),len(text))
  self.assertNotIn('Hidden.',view);self.assertNotIn('missing',view);self.assertIn('Visible.',view)
  self.assertEqual(view.index('Visible.'),text.index('Visible.'))
  self.assertFalse(active_source(r'\newcommand{\anon}{1}\if1\anon Yes\else No\fi')[1])
 def test_char_switch_scope_unknown_values_and_includes_cannot_be_guessed(self):
  from src.parsing.conditionals import active_source
  text=r'\def\flag{0}\begin{quote}\def\flag{1}\end{quote}\if\flag0 Yes\else No\fi'
  view,errors,_=active_source(text);self.assertFalse(errors);self.assertIn('Yes',view);self.assertNotIn('No',view)
  for text in (r'\if\unknown1 A\else B\fi',
    r'\def\flag{0}\input{settings}\if\flag0 A\else B\fi',
    r'\providecommand{\flag}{0}\if\flag0 A\else B\fi'):
   self.assertTrue(active_source(text)[1])
 def test_doubled_bib_opener_recovers_balanced_entry_with_original_raw(self):
  from src.parsing.bibliography import parse_bibtex
  raw='@article{@article{real,title={Original title},author={Jane Doe},year={2020}}'
  parsed=parse_bibtex(raw,arxiv_id='2606.20274',version=1,path='refs.bib',source_fingerprint='fixture')
  self.assertEqual(len(parsed.occurrences),1);o=parsed.occurrences[0]
  self.assertEqual(o.raw,raw);self.assertEqual(o.original_key,'real');self.assertEqual(o.entry.title,'Original title')
  self.assertTrue(any(d.code=='BIB_PREFIX_RECOVERED' for d in parsed.diagnostics))
  bad=parse_bibtex('@article{broken,title={Unclosed',arxiv_id='2606.20274',version=1,path='refs.bib',source_fingerprint='fixture')
  self.assertTrue(any(d.severity=='error' for d in bad.diagnostics))
 def test_explicit_arxiv_fields_provide_reference_identity_without_name_inference(self):
  from src.parsing.bibliography import parse_bibtex
  from src.parsing.reference_dedup import unify_entries
  extracts=[]
  for version,author,key in ((1,'Doe, Jane','a'),(2,'J. Doe','b')):
   raw='@misc{'+key+',title={Original title},author={'+author+'},year={2020},archivePrefix={arXiv},eprint={2505.11709v'+str(version)+'}}'
   extracts.append(parse_bibtex(raw,arxiv_id='2606.20274',version=version,path='refs.bib',source_fingerprint=str(version)))
  unified=unify_entries('2606.20274',extracts)
  self.assertEqual(len(unified.entries),1);self.assertTrue(any(d.rule=='identity_v2.arxiv' for d in unified.identity_decisions))

class RemainingMacroTests(unittest.TestCase):
 def test_amsart_providecommand_cannot_replace_existing_metadata_signature(self):
  _,tree,p=parse(r'\documentclass{amsart}\providecommand{\subjclass}[2]{#1}'
    r'\subjclass[2020]{91G20}\begin{document}Actual body.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Actual body.'])
 def test_default_and_explicit_optional_arguments_preserve_following_groups(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\term}[2][Default]{\textbf{#1}: #2}'
     r'\begin{document}\term{First}. \term[Custom]{Second}.{Tail.}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  all_text=' '.join(n.content for n in tree.nodes)
  for text in ('Default: First.','Custom: Second.','Tail.'):self.assertIn(text,all_text)
 def test_optional_wrapper_uses_tex_single_token_arguments(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\term}[2][D]{#1=#2}'
     r'\begin{document}\term x.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);self.assertIn('D=x.',' '.join(n.content for n in tree.nodes))
 def test_unsafe_default_and_injected_structure_do_not_silently_pass(self):
  for preamble,body in ((r'\newcommand{\term}[1][\section{Hidden}]{#1}',r'\term.'),
       (r'\newcommand{\term}[1]{#1}',r'\term{\unknown{Meaning}}')):
   _,_,p=parse(r'\documentclass{article}'+preamble+r'\begin{document}'+body+r'\end{document}')
   self.assertFalse(p.export_ready,p.diagnostics)
 def test_inline_macros_with_different_meanings_expand_before_dedup(self):
  for meaning in ('First meaning','Other meaning'):
   _,tree,p=parse(r'\documentclass{article}\newcommand{\term}{'+meaning+r'}\begin{document}\term.\end{document}')
   self.assertTrue(p.export_ready,p.diagnostics);self.assertIn(meaning+'.',[n.content for n in tree.nodes])

class RemainingScopeTests(unittest.TestCase):
 def parse_body(self,body,preamble=''):
  return parse(r'\documentclass{article}'+preamble+r'\begin{document}'+body+r'\end{document}')
 def test_redefinition_uses_source_order_in_each_sentence_and_parent(self):
  _,tree,p=self.parse_body(r'\newcommand{\term}{First}\term.\renewcommand{\term}{Second}\term.')
  self.assertTrue(p.export_ready,p.diagnostics)
  sentences=[n.content for n in tree.nodes if n.kind=='sentence'];self.assertEqual(sentences,['First.','Second.'])
  self.assertIn('First. Second.',[n.content for n in tree.nodes if n.kind=='paragraph'])
 def test_local_shadowing_restores_outer_definition_and_let_is_a_snapshot(self):
  _,tree,p=self.parse_body(r'\term.\begin{quote}\renewcommand{\term}{Inner}\let\saved\term'
      r'\renewcommand{\term}{Newest}\saved. \term.\end{quote}\term.',r'\newcommand{\term}{Outer}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Outer.','Inner.','Newest.','Outer.'])
 def test_scope_violations_cycles_and_signature_changes_still_need_review(self):
  for body in (r'\term.\newcommand{\term}{Late}',
      r'\begin{quote}\newcommand{\term}{Local}\end{quote}\term.',
      r'\newcommand{\term}{First}\renewcommand{\term}[1]{#1}\term{Changed}.',
      r'\newcommand{\term}{\cycle}\newcommand{\cycle}{\term}\term.'):
   _,_,p=self.parse_body(body);self.assertFalse(p.export_ready,p.diagnostics)
 def test_table_inside_item_has_same_cleanup_in_parent_and_leaf(self):
  _,tree,p=self.parse_body(r'\begin{itemize}\item Description.\begin{table}'
      r'\begin{tabularx}{\linewidth}{ll}\toprule A&B\\\midrule C&D\\\bottomrule'
      r'\end{tabularx}\caption{Scientific caption.}\end{table}\end{itemize}')
  _check_storage(p);self.assertTrue(p.export_ready,p.diagnostics)
  item=next(n.content for n in tree.nodes if n.kind=='item');self.assertIn('Scientific caption.',item)
  self.assertNotIn(r'\toprule',item)

class RemainingGatherTests(unittest.TestCase):
 def test_root_in_both_file_existence_branches_is_recognized_without_guessing_installed_class(self):
  from src.parsing.root_evidence import class_in_all_file_branches
  from src.parsing.conditionals import active_source
  text=r'\IfFileExists{local.cls}{\documentclass{local}}{\documentclass{article}}'
  self.assertTrue(class_in_all_file_branches(text))
  self.assertFalse(class_in_all_file_branches(r'\newcommand{\sample}{\documentclass{article}}'))
  source=r'\newif\ifaccess\IfFileExists{local.cls}{\accesstrue}{\accessfalse}\ifaccess Yes\else No\fi'
  self.assertTrue(active_source(source)[1])
  view,errors,_=active_source(source,known_files={'local.cls'});self.assertFalse(errors);self.assertIn('Yes',view);self.assertNotIn('No',view)
 def test_unique_metadata_title_selects_manuscript_but_ties_remain_ambiguous(self):
  import tempfile,json
  from pathlib import Path
  from src.parsing.gather import find_root,gather_version
  from src.parsing.contracts import VersionInput
  with tempfile.TemporaryDirectory() as tmp:
   paper=Path(tmp)/'2606-20274';root=paper/'sources/v1';root.mkdir(parents=True)
   (paper/'metadata.json').write_text(json.dumps(dict(arxiv_id='2606.20274',title='Actual scientific manuscript')))
   main=r'\documentclass{article}\title{Actual scientific manuscript}\begin{document}Body.\end{document}'
   (root/'draft.tex').write_text(main)
   (root/'main.tex').write_text(r'\documentclass{article}\title{Supplementary material}\begin{document}Supplement.\end{document}')
   self.assertEqual(find_root(root),'draft.tex')
   gathered=gather_version(VersionInput(arxiv_id='2606.20274',version=1,source_dir=root,source_status='tex',source_fingerprint='fixture'))
   self.assertTrue(any(d.code=='ROOT_FROM_METADATA' for d in gathered.diagnostics))
   (root/'main.tex').write_text(main)
   with self.assertRaises(ValueError):find_root(root)
   # Latest M1 title cannot select an earlier version's manuscript.
   (root/'main.tex').write_text(r'\documentclass{article}\title{Other title}\begin{document}Other.\end{document}')
   (paper/'metadata.json').write_text(json.dumps(dict(arxiv_id='2606.20274',title='Actual scientific manuscript',revised_dates=['2026-07-01'])))
   with self.assertRaises(ValueError):find_root(root)
 def test_excluded_drawing_is_a_figure_and_missing_text_remains_error(self):
  import tempfile
  from pathlib import Path
  from src.parsing.gather import gather_version
  from src.parsing.contracts import VersionInput
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'main.tex').write_text(r'\documentclass{article}\begin{document}Before.\input{figure.tikz}After.\input{body.inc}\end{document}')
   gathered=gather_version(VersionInput(arxiv_id='2606.20274',version=1,source_dir=root,source_status='tex',source_fingerprint='fixture'))
   errors=[d.message for d in gathered.diagnostics if d.severity=='error'];self.assertEqual(len(errors),1);self.assertIn('body.inc',errors[0])
   _,tree,p=parse(gathered.latex)
   self.assertTrue(any(n.kind=='figure' and 'figure.tikz' in n.content for n in tree.nodes))
   self.assertIn('After.',[n.content for n in tree.nodes if n.kind=='sentence'])

class RemainingExpansionStructureTests(unittest.TestCase):
 def test_proven_format_wrapper_exposes_formula_and_heading_before_splitting(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\red}[1]{\textcolor{red}{#1}}'
     r'\begin{document}\red{Before.\section{Result}Actual body.\begin{align}x&=1.5\\y&=2.0\end{align}After.}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='heading'],['Result'])
  self.assertEqual(len([n for n in tree.nodes if n.kind=='block_formula']),1)
  self.assertIn('Actual body.',[n.content for n in tree.nodes if n.kind=='sentence'])
 def test_empty_named_macro_is_omitted_without_losing_neighbours(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\revision}[1]{}'
      r'\begin{document}Before.\revision{Hidden by source definition}\paragraph{Later}After.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Before.','After.'])
  self.assertFalse(any(n.kind!='document' and not n.content for n in tree.nodes))
 def test_inline_math_in_named_macro_does_not_require_guessing_a_primitive(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\stdv}{$\pm$}\newcommand{\labeltext}[1]{\textbf{#1}}'
     r'\begin{document}\labeltext{Mean (\stdv)}.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn(r'Mean ($\pm$)',' '.join(n.content for n in tree.nodes))

class RemainingDependencyRecoveryTests(unittest.TestCase):
 def test_verified_inc_dependency_recovers_document_and_checks_original_bytes(self):
  import tempfile,json
  from pathlib import Path
  from test_m2_preparation import backup
  from test_m2_completion_fixes import tar_bytes
  from src.preparation import prepare_corpus
  from src.parsing.inputs import load_publications
  from src.parsing.pipeline import process_publication
  from src.parsing.contracts import ParseConfig
  from src.parsing.recovery import build_recovery_manifest,load_recovery
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);tex=rb'\documentclass{article}\input{body.inc}'
   body=rb'\begin{document}Actual recovered text.\end{document}'
   backup(root/'m1','one',versions=(1,),sources={1:tex});prepare_corpus(root/'m1',root/'raw')
   pub,=load_publications(root/'raw');before=process_publication(pub,ParseConfig(code_revision='fixture'))
   self.assertFalse(before.export_ready)
   archives=root/'archives';archives.mkdir();(archives/'2606.20274v1.source').write_bytes(tar_bytes({'main.tex':tex,'body.inc':body}))
   manifest=build_recovery_manifest(root/'raw',archives,root/'bundle')
   result=process_publication(pub,ParseConfig(code_revision='fixture',bibliography_recovery_path=manifest))
   self.assertTrue(result.export_ready,result.diagnostics);_check_storage(result)
   self.assertTrue(any(d.code=='DEPENDENCY_RECOVERED' for d in result.diagnostics))
   self.assertTrue(any(s.path=='body.inc' for n in result.occurrences for s in n.source_spans))
   artifact=next((root/'bundle/dependencies').rglob('*.inc'));artifact.write_bytes(body+b'Changed')
   with self.assertRaisesRegex(ValueError,'checksum'):load_recovery(manifest).entry_for(pub.versions[0])
 def test_verified_class_existence_selects_branch_but_manifest_cannot_invent_files(self):
  import tempfile,json
  from pathlib import Path
  from test_m2_preparation import backup
  from test_m2_completion_fixes import tar_bytes
  from src.preparation import prepare_corpus
  from src.parsing.inputs import load_publications
  from src.parsing.pipeline import process_publication
  from src.parsing.contracts import ParseConfig
  from src.parsing.recovery import build_recovery_manifest,load_recovery
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);tex=(rb'\IfFileExists{local.cls}{\documentclass{local}}{\documentclass{article}}'
     rb'\newif\iflocal\IfFileExists{local.cls}{\localtrue}{\localfalse}'
     rb'\begin{document}\iflocal Right scientific body.\else Wrong scientific body.\fi\end{document}')
   backup(root/'m1','one',versions=(1,),sources={1:tex});prepare_corpus(root/'m1',root/'raw');pub,=load_publications(root/'raw')
   archives=root/'archives';archives.mkdir();(archives/'2606.20274v1.source').write_bytes(tar_bytes({'main.tex':tex,'local.cls':rb'\ProvidesClass{local}'}))
   manifest=build_recovery_manifest(root/'raw',archives,root/'bundle')
   result=process_publication(pub,ParseConfig(code_revision='fixture',bibliography_recovery_path=manifest))
   self.assertTrue(result.export_ready,result.diagnostics)
   text=' '.join(n.content for n in result.elements);self.assertIn('Right scientific body.',text);self.assertNotIn('Wrong scientific body.',text)
   data=json.loads(manifest.read_text());data['entries']['2606.20274v1']['known_files'].append('invented.cls');manifest.write_text(json.dumps(data))
   with self.assertRaisesRegex(ValueError,'existence evidence'):load_recovery(manifest).entry_for(pub.versions[0])

class RemainingListTests(unittest.TestCase):
 def test_static_shortlabels_and_inline_lists_preserve_items(self):
  for env,option in (('compactenum','--'),('enumerate','a)'),('enumerate*','label=\\roman*'),('inparaenum','(i)')):
   _,tree,p=parse(r'\documentclass{article}\begin{document}\begin{'+env+'}['+option+r']\item First.\item Second.\end{'+env+r'}\end{document}')
   self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
   content=next(n.content for n in tree.nodes if n.kind=='itemize');self.assertIn('['+option+']',content)
   self.assertIn('First.',content);self.assertIn('Second.',content)
 def test_static_counter_changes_remain_at_the_correct_item_boundary(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}\begin{enumerate}\setcounter{enumi}{2}'
     r'\item Third.\setcounter{enumi}{9}\item Tenth.\end{enumerate}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
  content=next(n.content for n in tree.nodes if n.kind=='itemize')
  self.assertLess(content.index(r'\setcounter{enumi}{2}'),content.index('Third.'))
  self.assertLess(content.index('Third.'),content.index(r'\setcounter{enumi}{9}'))
  self.assertLess(content.index(r'\setcounter{enumi}{9}'),content.index('Tenth.'))
 def test_dynamic_counter_changes_remain_errors(self):
  _,_,p=parse(r'\documentclass{article}\begin{document}\begin{enumerate}\item Body.'
       r'\setcounter{enumi}{\value{other}}\item Next.\end{enumerate}\end{document}')
  self.assertFalse(p.export_ready)

class RemainingIdentityTests(unittest.TestCase):
 def test_math_case_and_grouping_in_reference_titles_cannot_be_erased(self):
  from test_m2_reference_dedup import occurrence,extracts,PAPER
  from src.parsing.reference_dedup import unify_entries
  for title in (r'A study of $x^ab$',r'A study of $X^{ab}$'):
   a=occurrence(1,'a',title=r'A study of $x^{ab}$');b=occurrence(2,'b',title=title)
   self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),2)
 def test_explicit_tex_accents_and_formatting_match_without_expanding_initials(self):
  from test_m2_reference_dedup import occurrence,extracts,PAPER
  from src.parsing.reference_dedup import unify_entries
  a=occurrence(1,'a',title=r'\textbf{Caf\'{e}} model',authors=[r"Garc\'{i}a, Jos\'{e}"])
  b=occurrence(2,'b',title='Café model',authors=['José García'])
  self.assertEqual(len(unify_entries(PAPER,extracts(a,b)).entries),1)

class RemainingEnvironmentTests(unittest.TestCase):
 def test_declared_box_title_optional_argument_body_and_parent_are_consistent(self):
  _,tree,p=parse(r'\documentclass{article}\newtcolorbox{promptbox}[1][Default]{title={#1},colback=blue!5}'
     r'\begin{document}\begin{itemize}\item Before.\begin{promptbox}[Custom title]'
     r'Actual body.\[x=2\]\end{promptbox}After.\end{itemize}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);_check_storage(p)
  sentences=[n.content for n in tree.nodes if n.kind=='sentence'];self.assertEqual(sentences,['Before.','Custom title','Actual body.','After.'])
  item=next(n.content for n in tree.nodes if n.kind=='item');self.assertIn('Custom title',item);self.assertIn('Actual body.',item)
 def test_declared_formatting_environment_keeps_scientific_text(self):
  _,tree,p=parse(r'\documentclass{article}\newenvironment{revision}{\begingroup\color{blue}}{\endgroup}'
     r'\begin{document}\begin{revision}Actual text.\end{revision}\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics);self.assertIn('Actual text.',[n.content for n in tree.nodes])
 def test_environment_callback_or_hidden_prefix_is_not_ignored(self):
  for definition in (r'\newtcolorbox{promptbox}{before upper={Scientific prefix}}',
      r'\newenvironment{promptbox}{Hidden scientific prefix.}{}'):
   _,_,p=parse(r'\documentclass{article}'+definition+r'\begin{document}\begin{promptbox}Body.\end{promptbox}\end{document}')
   self.assertFalse(p.export_ready,p.diagnostics)
 def test_unused_declaration_does_not_execute_its_body(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}\newcommand{\nevercalled}{\section{Phantom}}Body.\end{document}')
  self.assertFalse(any(n.kind=='heading' for n in tree.nodes));self.assertIn('Body.',[n.content for n in tree.nodes])
  self.assertTrue(p.export_ready,p.diagnostics)

class RemainingPlainTeXTests(unittest.TestCase):
 def publication(self,root,text,change_style=False,versions=1):
  import hashlib
  from unittest.mock import patch
  from src.parsing.contracts import VersionInput,PublicationInput,ParseConfig
  from src.parsing.pipeline import process_publication
  (root/'paper.tex').write_text(text)
  style=b'% Test stand-in for the audited Harvmac layout. The parser never executes it.\n'
  (root/'harvmac.tex').write_bytes(style+(b'% altered revision\n' if change_style else b''))
  arxiv_id='2606.20274'
  inputs=[VersionInput(arxiv_id=arxiv_id,version=number,source_dir=root,source_status='tex',source_fingerprint='fixture')
          for number in range(1,versions+1)]
  pub=PublicationInput(arxiv_id=arxiv_id,versions=inputs,snapshot_id='fixture',preparation_run_id='fixture',corpus_root=root)
  digest=hashlib.sha256(style).hexdigest()
  with patch('src.parsing.plain_tex.HARVMAC_SHA256',digest), patch('src.parsing.gather.HARVMAC_SHA256',digest):
   return process_publication(pub,ParseConfig(code_revision='plain-fixture'))
 def test_plain_references_use_report_and_arxiv_evidence_without_comment_year(self):
  import tempfile
  from pathlib import Path
  text=(r'\input harvmac'+'\n'+r"\lref\report{J. Doe, ``Report title,''"+'\n'
        r'LAB-PHYS-86/40.'+'\n'+r'% last checked 2026'+'\n'+r'}'
        r"\lref\preprint{S. Doe, ``Preprint title,'' [arXiv:2003.12345].}"
        r'\Title{}{Toy title}\newsec{Intro}See \report and \preprint.\listrefs\bye')
  with tempfile.TemporaryDirectory() as tmp:
   result=self.publication(Path(tmp),text,versions=2)
   self.assertTrue(result.export_ready,result.diagnostics)
   self.assertEqual(len(result.bibtex),2)
   self.assertTrue(all(entry.year is None for entry in result.bibtex))
   self.assertIn('https://arxiv.org/abs/2003.12345',{entry.url for entry in result.bibtex})
 def test_harvmac_headings_equations_footnotes_labels_and_raw_references(self):
  import tempfile
  from pathlib import Path
  text=(r'\input harvmac'+'\n'+r"\lref\refA{Jane Doe, ``Original title,'' Journal 2020. doi:10.1234/example}"
    r'\Title{}{Toy title}Abstract.\newsec{Introduction}See \refA.'
    r'\eqn\first{\eqalign{x&=1.5\cr y&=2.0}}After \first.'
    r'\foot{Actual note.\eqn\second{z=3}After \second.}'
    r'\eqn\third{q=4}After \third.\listrefs\bye')
  with tempfile.TemporaryDirectory() as tmp:
   result=self.publication(Path(tmp),text);self.assertTrue(result.export_ready,result.diagnostics);_check_storage(result)
   kinds={e.element_id:e.kind for e in result.elements}
   self.assertEqual(len([n for n in result.occurrences if kinds[n.element_id]=='block_formula']),3)
   all_text=' '.join(e.content for e in result.elements)
   for value in ('Actual note.','(1.1)','(1.2)','(1.3)',r'\begin{aligned}',r'\cite{refA}'):self.assertIn(value,all_text)
   self.assertNotIn(r'\eqalign',all_text)
   self.assertEqual(len(result.bibtex),1);self.assertEqual(result.bibtex[0].title,'Original title')
   self.assertTrue(result.bib_occurrences[0].raw.startswith(r'\lref\refA'))
 def test_unknown_style_or_counter_mutation_cannot_be_assumed_to_match_the_protocol(self):
  import tempfile
  from pathlib import Path
  basic=r'\input harvmac'+'\n'+r'\Title{}{Title}\newsec{Intro}\eqn\first{x=1}\listrefs\bye'
  for text,changed in ((basic,True),(basic.replace(r'\newsec{Intro}',r'\meqno=9\newsec{Intro}'),False)):
   with tempfile.TemporaryDirectory() as tmp:
    result=self.publication(Path(tmp),text,changed);self.assertFalse(result.export_ready)

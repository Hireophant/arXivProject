"""End-to-end regressions from the audited M1/M2 corpus, including hostile paths."""
import io,json,tarfile,tempfile,hashlib,zipfile,unittest
from pathlib import Path
from test_m2_package_semantics import parse
from test_m2_preparation import backup,PAPER,digest
from src.crawling.download import prepare_source
from src.source_paths import validate_paths
from src.preparation import prepare_corpus,validate_prepared_corpus
from src.preparation.transport import pack_prepared_corpus,stage_prepared_archive
from src.parsing.inputs import load_publications
from src.parsing.gather import gather_version
from src.parsing.pipeline import process_publication
from src.parsing.contracts import ParseConfig
from src.parsing.serialization import _check_storage


def tar_bytes(files):
 out=io.BytesIO()
 with tarfile.open(fileobj=out,mode='w:gz') as t:
  for name,body in files.items():
   member=tarfile.TarInfo(name);member.size=len(body);t.addfile(member,io.BytesIO(body))
 return out.getvalue()


class CompletionSemanticsTests(unittest.TestCase):
 def test_math_alias_spacing_assignment_precedes_sentence_splitting(self):
  text=(r'\documentclass{article}\def\beq{\arraycolsep=1.5pt\begin{eqnarray}}\def\eeq{\end{eqnarray}}'
        r'\begin{document}Before.\beq x &=& \frac{1.5}{2.0} \\ y &=& 3.0\eeq After.\end{document}')
  _,tree,p=parse(text);self.assertTrue(p.export_ready,p.diagnostics)
  formulas=[n for n in tree.nodes if n.kind=='block_formula'];self.assertEqual(len(formulas),1)
  self.assertTrue(formulas[0].content.startswith(r'\begin{equation}'))
  self.assertIn(r'\frac{1.5}{2.0}',formulas[0].content)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Before.','After.'])
 def test_heading_macro_keeps_literal_suffix_and_body(self):
  _,tree,p=parse(r'\documentclass{article}\newcommand{\myparagraph}[1]{\subparagraph{#1.}}'
                 r'\begin{document}\myparagraph{Result}Body.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertIn('Result.',[n.content for n in tree.nodes if n.kind=='heading'])
  self.assertIn('Body.',[n.content for n in tree.nodes if n.kind=='sentence'])
 def test_let_binding_does_not_create_phantom_heading(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
                 r'\let\OldAppendixSection\section\renewcommand{\section}[1]{\FloatBarrier\OldAppendixSection{#1}}'
                 r'\section{Actual title}Actual body.\end{document}')
  self.assertEqual([n.content for n in tree.nodes if n.kind=='heading'],['Actual title'])
  self.assertFalse(any(d.code=='INVALID_SCHEMA' for d in p.diagnostics),p.diagnostics)
  _check_storage(p)
 def test_restatable_header_retains_upstream_generated_command_support(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}'
    r'\begin{restatable}{theorem}{mainresult}The result holds.\end{restatable}'
    r'\section{Proof}\mainresult* Proof text.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  text=' '.join(n.content for n in tree.nodes)
  self.assertIn('The result holds.',text);self.assertIn('Proof text.',text)
  self.assertTrue(any(d.code=='MACRO_PRESERVED' and 'mainresult' in d.message for d in p.diagnostics))
 def test_empty_layout_and_heading_preserve_both_sentences(self):
  _,tree,p=parse(r'\documentclass{article}\begin{document}Before.\paragraph{}\mbox{}After.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  self.assertEqual([n.content for n in tree.nodes if n.kind=='sentence'],['Before.','After.'])


class PortableSourceTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve();self.addCleanup(self.temp.cleanup)
 def extract(self,files):
  source=self.root/'original.source';source.write_bytes(tar_bytes(files));dest=self.root/'m1-original/sources/v1'
  result=prepare_source(source,dest,arxiv_id=PAPER,version=1)
  return source,dest,result
 def test_reserved_and_case_colliding_names_roundtrip_through_preparation_and_transport(self):
  files={'main.tex':rb'\documentclass{article}\begin{document}\input{aux}\input{parts/A}\input{parts/a}\import{parts/}{imported}\subfile{parts/child} See \cite{a}.\bibliography{refs}\end{document}',
    'aux.tex':rb'\section{Intro}Body.','parts/A.tex':b'Upper.','parts/a.tex':b'Lower.',
    'parts/imported.tex':rb'Imported \input{A}',
    'parts/child.tex':rb'\documentclass[../main.tex]{subfiles}\begin{document}Child body.\end{document}',
    'A.tex':b'Wrong root-level include.',
    'refs.bib':b'@article{a,title={Real title},author={Jane Doe},year={2020}}'}
  source,dest,result=self.extract(files);self.assertEqual(result['status'],'success',result)
  mapping=result['source_paths'];self.assertEqual(set(mapping.values()),set(files))
  hashes={f.relative_to(dest).as_posix():digest(f.read_bytes()) for f in dest.rglob('*') if f.is_file()}
  validate_paths(mapping,hashes)
  for physical,logical in mapping.items():self.assertEqual((dest/physical).read_bytes(),files[logical])
  folder=backup(self.root/'backups','one',versions=(1,));corpus=folder/'corpus.zip'
  with zipfile.ZipFile(corpus) as z:entries={n:z.read(n) for n in z.namelist()}
  prefix=PAPER.replace('.','-')+'/sources/v1/'
  entries={n:b for n,b in entries.items() if not n.startswith(prefix)};entries[prefix]=b''
  for physical in hashes:entries[prefix+physical]=(dest/physical).read_bytes()
  result=dict(result,attempts=1)
  receipt=dict(schema_version='3.0',arxiv_id=PAPER,version=1,source_url=f'https://export.arxiv.org/src/{PAPER}v1',source_kind='gzip-tar',result=result,files_sha256=hashes)
  entries[PAPER.replace('.','-')+'/sources/.v1.receipt.json']=json.dumps(receipt).encode()
  manifest=json.loads(entries['manifest.json']);manifest['papers'][PAPER]['downloads']['1']=result;entries['manifest.json']=json.dumps(manifest).encode()
  with zipfile.ZipFile(corpus,'w',zipfile.ZIP_DEFLATED) as z:
   for name,body in entries.items():z.writestr(name,body)
  meta=folder/'backup_receipt.json';r=json.loads(meta.read_text());r['archives']['corpus'].update(bytes=corpus.stat().st_size,sha256=digest(corpus.read_bytes()));meta.write_text(json.dumps(r))
  raw=self.root/'raw';prepare_corpus(self.root/'backups',raw);self.assertTrue(validate_prepared_corpus(raw)['valid'])
  pub,=load_publications(raw);g=gather_version(pub.versions[0]);self.assertEqual(g.root_path,'main.tex')
  self.assertIn('Body.',g.latex);self.assertIn('Upper.',g.latex);self.assertIn('Lower.',g.latex)
  self.assertIn('Child body.',g.latex);self.assertNotIn('Wrong root-level include.',g.latex)
  self.assertEqual({f.path for f in g.source_files},{'main.tex','aux.tex','parts/A.tex','parts/a.tex','parts/imported.tex','parts/child.tex'})
  parsed=process_publication(pub,ParseConfig(code_revision='portable-fixture'));self.assertTrue(parsed.export_ready,parsed.diagnostics);_check_storage(parsed)
  # Root metadata and bibliography recovery must use original logical names,
  # while the prepared fingerprint continues binding the encoded physical files.
  from src.parsing.recovery import build_recovery_manifest,load_recovery
  originals=self.root/'archives';originals.mkdir()
  (originals/(PAPER+'v1.source')).write_bytes(tar_bytes({**files,
    'main.bbl':rb'\begin{thebibliography}{9}\bibitem{a}Jane Doe. Real title. 2020.\end{thebibliography}',
    '00README.json':json.dumps({'sources':[{'usage':'toplevel','filename':'main.tex'}]}).encode()}))
  recovery=build_recovery_manifest(raw,originals,self.root/'recovery')
  store=load_recovery(recovery);entry=store.entry_for(pub.versions[0])
  self.assertEqual(entry['root_override'],'main.tex')
  self.assertEqual(entry['source_paths'],mapping)
  self.assertEqual(store.bibliographies(pub.versions[0],'main.tex')[0][0],'main.bbl')
  archive=self.root/'prepared.zip';transport=pack_prepared_corpus(raw,archive);restored=stage_prepared_archive(archive,self.root/'restored',expected_sha256=transport['sha256'])
  self.assertTrue(validate_prepared_corpus(restored)['valid'])
  after=process_publication(load_publications(restored)[0],ParseConfig(code_revision='portable-fixture'))
  self.assertEqual(parsed.elements,after.elements)
 def test_colliding_discarded_images_do_not_block_tex(self):
  _,dest,result=self.extract({'main.tex':rb'\documentclass{article}\begin{document}Body.\end{document}', 'plot.png':b'one','Plot.png':b'two'})
  self.assertEqual(result['status'],'success',result);self.assertNotIn('source_paths',result)
  self.assertEqual([f.name for f in dest.rglob('*') if f.is_file()],['main.tex'])
 def test_empty_and_conflicting_archive_paths_are_rejected(self):
  _,_,result=self.extract({})
  self.assertEqual(result['status'],'failed')
  source=self.root/'conflicting.source';out=io.BytesIO()
  with tarfile.open(fileobj=out,mode='w:gz') as t:
   directory=tarfile.TarInfo('part');directory.type=tarfile.DIRTYPE;t.addfile(directory)
   file=tarfile.TarInfo('part');file.size=4;t.addfile(file,io.BytesIO(b'text'))
   main=tarfile.TarInfo('main.tex');body=rb'\documentclass{article}';main.size=len(body);t.addfile(main,io.BytesIO(body))
  source.write_bytes(out.getvalue())
  self.assertEqual(prepare_source(source,self.root/'conflicting/v1',arxiv_id=PAPER,version=1)['status'],'failed')
 def test_traversal_and_mapping_tamper_still_fail(self):
  _,_,result=self.extract({'../escape.tex':b'unsafe','main.tex':rb'\documentclass{article}'})
  self.assertEqual(result['status'],'failed')
  with self.assertRaises(ValueError):validate_paths({'_m1src/not-a-hash.tex':'aux.tex'},['_m1src/not-a-hash.tex'])

class ClosedScopeTests(unittest.TestCase):
 def test_unique_inline_definition_inside_closed_environment_does_not_leak(self):
  _,_,p=parse(r'\documentclass{article}\begin{document}\begin{quote}'
             r'\newcommand{\term}{Local term}A \term.\end{quote}Outside.\end{document}')
  self.assertTrue(p.export_ready,p.diagnostics)
  _,_,p=parse(r'\documentclass{article}\begin{document}\begin{quote}'
             r'\newcommand{\term}{Local term}A \term.\end{quote}Outside \term.\end{document}')
  self.assertFalse(p.export_ready)

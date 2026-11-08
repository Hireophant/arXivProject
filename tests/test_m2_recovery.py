"""Recovery must prove original manuscript identity and invalidate stale caches."""
import io,json,tarfile,tempfile,unittest,re
from pathlib import Path
from unittest.mock import patch
from src.preparation import prepare_corpus
from src.parsing.inputs import load_publications
from src.parsing.recovery import build_recovery_manifest,load_recovery
from src.parsing.recovery_fetch import fetch_sources
from src.parsing.pipeline import process_publication,checkpoint_signature,run
from src.parsing.contracts import ParseConfig
from src.parsing.serialization import read_publication
from src.parsing.bibliography import parse_bibtex,parse_bibitems
from src.parsing.reference_dedup import unify_entries
from src.parsing.contracts import SourceSpan
from test_m2_preparation import backup

PAPER='2606.20274'
TEX=rb'\documentclass{article}\begin{document}See \cite{alpha}.\bibliography{refs}\end{document}'
BBL=rb'\begin{thebibliography}{9}\bibitem{alpha}Jane Doe.\newblock A genuine title.\newblock {\em Journal}, 2020.\end{thebibliography}'


def archive_bytes(tex=TEX):
 output=io.BytesIO()
 with tarfile.open(fileobj=output,mode='w:gz') as tar:
  for name,data in {'main.tex':tex,'main.bbl':BBL,'00README.json':json.dumps({'sources':[{'usage':'toplevel','filename':'main.tex'}]}).encode()}.items():
   info=tarfile.TarInfo(name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
 return output.getvalue()


class RecoveryTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve()
  backup(self.root/'m1','one',versions=(1,),sources={1:TEX})
  self.raw=self.root/'raw';prepare_corpus(self.root/'m1',self.raw)
  self.pub,=load_publications(self.raw);self.archives=self.root/'archives';self.archives.mkdir()
 def tearDown(self):self.temp.cleanup()
 def bundle(self,data=None):
  (self.archives/(PAPER+'v1.source')).write_bytes(archive_bytes() if data is None else data)
  return build_recovery_manifest(self.raw,self.archives,self.root/'bundle')
 def test_verified_recovery_resolves_missing_cites_and_roundtrips_real_pipeline(self):
  before=process_publication(self.pub,ParseConfig(code_revision='fixture'))
  self.assertFalse(before.export_ready)
  manifest=self.bundle();config=ParseConfig(code_revision='fixture',bibliography_recovery_path=manifest)
  result=process_publication(self.pub,config)
  self.assertTrue(result.export_ready,result.diagnostics)
  self.assertEqual([(e.title,e.authors,e.year) for e in result.bibtex],[('A genuine title',['Jane Doe'],2020)])
  self.assertTrue(any(d.code=='BIBLIOGRAPHY_RECOVERED' for d in result.diagnostics))
  self.assertFalse((self.pub.versions[0].source_dir/'main.bbl').exists())
  signature=checkpoint_signature(self.pub,config)
  self.assertNotEqual(signature,checkpoint_signature(self.pub,ParseConfig(code_revision='fixture')))
  executed=run(self.raw,self.root/'parsed',config)
  record=json.loads(executed.manifest_path.read_text())['publications'][0]
  self.assertTrue(read_publication(executed.manifest_path.parent/record['working_path']).export_ready)
  self.assertTrue((executed.manifest_path.parent/'profile/recovery.json').is_file())
 def test_altered_original_cannot_supply_bibliography(self):
  manifest=self.bundle(archive_bytes(TEX+b'Changed'))
  report=json.loads((manifest.parent/'report.json').read_text())
  self.assertEqual(report['entries'],0);self.assertIn('differs',report['failures'][0]['error'])
 def test_tampered_artifact_is_rejected_even_with_unchanged_manifest(self):
  manifest=self.bundle();store=load_recovery(manifest);store.entry_for(self.pub.versions[0])
  artifact=next((manifest.parent/'bibliographies').iterdir());artifact.write_bytes(BBL+b'Changed')
  with self.assertRaisesRegex(ValueError,'checksum'):store.entry_for(self.pub.versions[0])
 def test_manifest_bytes_affect_checkpoint_signature(self):
  manifest=self.bundle();config=ParseConfig(code_revision='fixture',bibliography_recovery_path=manifest)
  old=checkpoint_signature(self.pub,config);manifest.write_text(json.dumps(json.loads(manifest.read_text()),indent=2))
  self.assertNotEqual(old,checkpoint_signature(self.pub,config))
 def test_downloader_stops_on_rate_limit_without_fabricating_an_archive(self):
  class Response:
   status_code=429;headers={'Retry-After':'60'}
   def close(self):pass
  class Session:
   calls=0
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def get(self,*args,**kwargs):self.calls+=1;return Response()
  session=Session()
  with patch('src.parsing.recovery_fetch.requests.Session',return_value=session),patch('src.parsing.recovery_fetch.time.sleep'):
   report=fetch_sources(self.raw,self.root/'cache')
  self.assertEqual(report['completed'],0);self.assertEqual(session.calls,1)
  self.assertEqual(report['stopped']['status'],429)
  self.assertFalse(list((self.root/'cache').glob('*.source')))
 def test_range_transfer_is_verified_against_prepared_manuscript(self):
  data=archive_bytes()
  class Response:
   status_code=206
   def __init__(self,a,b):self.data=data[a:b+1];self.headers={'Content-Range':f'bytes {a}-{b}/{len(data)}'}
   def raise_for_status(self):pass
   def iter_content(self,size):yield self.data
   def close(self):pass
  class Session:
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def get(self,url,headers,**kwargs):
    a,b=map(int,re.findall(r'\d+',headers['Range']));return Response(a,min(b,len(data)-1))
  with patch('src.parsing.recovery_fetch.requests.Session',Session),patch('src.parsing.recovery_fetch.time.sleep'):
   report=fetch_sources(self.raw,self.root/'cache')
  self.assertEqual(report['completed'],1)
  self.assertEqual((self.root/'cache'/(PAPER+'v1.source')).read_bytes(),data)


class BibliographyGrammarTests(unittest.TestCase):
 def test_anonymous_entry_keeps_fields_without_inventing_a_source_key(self):
  extracted=parse_bibtex('@article{,title={An unkeyed work},author={Jane Doe},year={2020}}',
       arxiv_id=PAPER,version=1,path='refs.bib',source_fingerprint='source')
  occurrence,=extracted.occurrences
  self.assertIsNone(occurrence.original_key)
  self.assertEqual(occurrence.entry.title,'An unkeyed work')
  unified=unify_entries(PAPER,[extracted]);self.assertEqual(len(unified.entries),1)
  self.assertFalse(unified.key_map);self.assertFalse(any(d.severity=='error' for d in unified.diagnostics))
 def test_newblock_and_structured_bibinfo_preserve_author_title_and_year(self):
  raw=r'\bibitem% header comment'+'\n'+r'[1]{a}\bibinfo{author}{\bibfnamefont{Jane} \bibnamefont{Doe}}. \bibinfo{title}{A title}. \bibinfo{journal}{Journal}. \bibinfo{year}{2020}.'
  entry=parse_bibitems(raw,arxiv_id=PAPER,version=1,source_spans=[SourceSpan(path='main.bbl',start=0,end=len(raw))],source_fingerprint='source').occurrences[0].entry
  self.assertEqual((entry.title,entry.authors,entry.year),('A title',['Jane Doe'],2020))

class CorpusBibliographyFollowupTests(unittest.TestCase):
 def entry(self,body):
  text=r'\bibitem{a}'+body
  return parse_bibitems(text,arxiv_id=PAPER,version=1,
      source_spans=[SourceSpan(path='main.bbl',start=0,end=len(text))],source_fingerprint='source').occurrences[0]
 def test_quoted_title_is_not_overwritten_by_journal_newblock(self):
  o=self.entry('Gregory Kahn et al. “Uncertainty-Aware Reinforcement Learning”.'+r'\newblock In: {\em ArXiv} (2017).')
  self.assertEqual(o.entry.title,'Uncertainty-Aware Reinforcement Learning')
  self.assertFalse(o.authors_complete)
 def test_semicolon_authors_balanced_title_doi_and_url(self):
  o=self.entry(r'Dettmers, T.; Lewis, M.; and Belkada, Y.\newblock {LLM.int8()}: A title.'
               r'\newblock Journal, 2022.\newblock \doi{10.1234/example}. \url{https://example.org/work}.')
  self.assertEqual(o.entry.authors,['Dettmers, T.','Lewis, M.','Belkada, Y.'])
  self.assertFalse(o.authors_complete)
  self.assertEqual(o.entry.title,'{LLM.int8()}: A title')
  self.assertEqual(o.entry.doi,'10.1234/example')
  self.assertEqual(o.entry.url,'https://example.org/work')

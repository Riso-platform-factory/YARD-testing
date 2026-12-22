"""Regression tests for real Markdown evidence and strict negative checks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('checks',Path(__file__).with_name('checks.py'))
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class Checks(unittest.TestCase):
 def test_code_exact(self):
  c.clipboard_check(c.CODE,'copy-code')
  for bad in (c.CODE+'\n',c.CODE[:-1],'',c.CODE.replace('report','other')):
   with self.assertRaises(AssertionError): c.clipboard_check(bad,'copy-code')
 def test_sample_fragments(self):
  text='A Markdown report\n\nRefused link\n\nAlpha\tMiddle\t42\nBeta\tValue\t100\nFifth item\nSixth item\n'+c.CODE+'\n\nA hard line break\ncontinues here.'
  c.clipboard_check(text,'select-copy')
  for bad in (text.replace('\t',' '),text+'•',text.replace('report','different'),text.replace('\n\n','\n')):
   with self.assertRaises(AssertionError): c.clipboard_check(bad,'select-copy')
 def test_tree_roles_and_scope(self):
  nodes=[dict(id=0,parent=None,name='Markdown document',role='document text',text='A Markdown report')]
  for i,role in enumerate(('heading','list','list item','table','table row','table cell','link','push button'),1):
   nodes.append(dict(id=i,parent=0,name='Copy code' if role=='push button' else '',role=role))
  nodes[5]['parent']=4;nodes[6]['parent']=5
  c.tree_check(nodes,'render')
  for i in range(1,len(nodes)):
   with self.assertRaises(AssertionError): c.tree_check(nodes[:i]+nodes[i+1:],'render')
  nodes[-1]['parent']=None
  with self.assertRaises(AssertionError): c.tree_check(nodes,'render')
 def test_stream_completion(self):
  n=[dict(id=0,parent=None,name='Markdown document',role='document text',text='The reply is complete. Accessibility'),dict(id=1,parent=0,name='',role='table'),dict(id=2,parent=0,name='Copy code',role='push button')]
  n.append(dict(id=3,parent=None,name=f'Bytes received: {c.STREAM_BYTES}; parses run: 12; blocks laid out: 1',role='status bar'))
  c.tree_check(n,'stream')
  for i in range(len(n)):
   with self.assertRaises(AssertionError): c.tree_check(n[:i]+n[i+1:],'stream')
 def test_trace_privacy_and_errors(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'home/logs';p.mkdir(parents=True)
   rows=[dict(kind='line',group=1,message='fields recorded',fields=dict(blocks=3)),dict(kind='group-start',id=1,name='markdown-parse',fields=dict(bytes=42)),dict(kind='line',group=1,level='DEBUG',fields=dict(reason='append'))]
   f=p/'lifecycle.jsonl';f.write_text(''.join(json.dumps(x)+'\n' for x in rows))
   c.trace_check(d,'stream')
   for leak in ('ERROR broken','WARN unexpected','https://example.com','A Markdown report'):
    (p/'yard.log').write_text(leak)
    with self.assertRaises(AssertionError): c.trace_check(d,'stream')
   (p/'yard.log').unlink()
   rows[-1]['fields']['reason']='set-text';f.write_text(''.join(json.dumps(x)+'\n' for x in rows))
   with self.assertRaises(AssertionError): c.trace_check(d,'stream')
 def test_large_complete_and_truncated(self):
  tail='Result\tReady\tWide report data in first column\tWide report data in second column\tWide report data in third column'
  text='\n\n'.join(f'Report section {i}\n\n'+('report '*50)+'\n\n'+tail for i in range(200))
  c.clipboard_check(text,'large')
  for bad in (text[:200],text[:-10],text.replace('Report section 40','Report section 41')):
   with self.assertRaises(AssertionError): c.clipboard_check(bad,'large')
 def test_manifest_and_cleanup(self):
  p=Path(__file__).parent;m=json.loads((p/'feature.json').read_text())
  self.assertEqual(m['cases']['linux'],m['cases']['windows'])
  self.assertEqual(len(m['cases']['linux']),5)
  self.assertEqual(m['issues'],dict(linux=0,windows=0))
  self.assertIn('ctrl+shift+w',(p/'linux.sh').read_text())
  self.assertIn('Close-MarkdownClean',(p/'windows.ps1').read_text())
if __name__=='__main__': unittest.main()

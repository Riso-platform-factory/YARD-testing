"""Regression tests for real Markdown evidence and strict negative checks."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import subprocess
import copy
import os
import sys
from types import SimpleNamespace
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('checks',Path(__file__).with_name('checks.py'))
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class Checks(unittest.TestCase):
 def test_windows_copy_reads_once_after_shared_sequence_wait(self):
  source=Path(__file__).with_name('windows.ps1').read_text(encoding='utf-8-sig')
  self.assertIn("Read-YardClipboard { [Windows.Forms.SendKeys]::SendWait('{ENTER}') }",source)
  self.assertIn("Read-YardClipboard { [Windows.Forms.SendKeys]::SendWait('^c') }",source)
  self.assertNotIn('Clipboard]::GetText()',source)
  self.assertNotIn("Wait-Observation 'Markdown clipboard'",source)
  self.assertIn("throw 'Markdown clipboard evidence check failed'",source)
 def test_windows_clipboard_open_error_still_fails(self):
  with tempfile.TemporaryDirectory() as temporary:
   logs=Path(temporary)/'home/logs';logs.mkdir(parents=True)
   (logs/'lifecycle.jsonl').write_text('')
   (logs/'yard.log').write_text('2026-12-21T03:00:00+00:00 ERROR [gpui_platform_windows::clipboard] Failed to open clipboard: Access is denied.\n')
   with self.assertRaises(AssertionError): c.diagnostic_check(temporary,'windows')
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
   (p/'yard.log').write_text('2026-12-21T03:00:00+00:00 INFO [yard_log::diagnostic_log] yard starting\n')
   c.trace_check(d,'stream')
   for leak in ('2026-12-21T03:00:01+00:00 ERROR [yard_ui] broken','2026-12-21T03:00:01+00:00 WARN [yard_ui] unexpected','https://example.com','A Markdown report'):
    (p/'yard.log').write_text(leak)
    with self.assertRaises(AssertionError): c.trace_check(d,'stream')
   (p/'yard.log').write_text('2026-12-21T03:00:00+00:00 INFO [yard_log::diagnostic_log] yard starting\n')
   rows[-1]['fields']['reason']='set-text';f.write_text(''.join(json.dumps(x)+'\n' for x in rows))
   with self.assertRaises(AssertionError): c.trace_check(d,'stream')
 def test_trace_reads_rotated_lifecycle_old_first(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'home/logs';p.mkdir(parents=True)
   (p/'yard.log').write_text('2026-12-21T03:00:00+00:00 INFO [yard_log::diagnostic_log] yard starting\n')
   old_rows=[dict(kind='group-start',id=1,name='markdown-parse',fields=dict(bytes=42,blocks=3)),
             dict(kind='line',group=1,level='DEBUG',fields=dict(reason='append'))]
   (p/'lifecycle.old.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in old_rows))
   (p/'lifecycle.jsonl').write_text(json.dumps(dict(kind='cut',t=1,file='lifecycle.old.jsonl'))+'\n')
   c.trace_check(d,'stream')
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

 def test_empty_document_and_button_role(self):
  rows=[dict(id=0,parent=None,role='document frame',name='Markdown document',bounds=None),
        dict(id=1,parent=None,role='heading',name='Stream a reply',bounds=[5,5,100,20]),
        dict(id=2,parent=None,role='push button',name='Stream a reply',bounds=[5,30,100,22])]
  self.assertEqual(c.document(rows),[rows[0]])
  self.assertEqual(c.button_target(rows,'Stream a reply'),rows[2])
  with self.assertRaises(AssertionError): c.button_target(rows[:2],'Stream a reply')
 def test_focus_skips_document_margin(self):
  doc=dict(id=0,parent=None,role='document frame',name='Markdown document',bounds=[75,198,544,903])
  heading=dict(id=1,parent=0,role='heading',name='',bounds=[75,214,544,29])
  self.assertEqual(c.focus_target([doc,heading]),heading)
  with self.assertRaises(AssertionError): c.focus_target([doc])
 def test_clipboard_utf8_and_retry(self):
  def missing(*args,**kwargs): raise subprocess.CalledProcessError(1,args)
  with self.assertRaises(AssertionError): c.read_clipboard(missing)
  with patch.object(c.subprocess,'check_output') as run:
   run.return_value='copied'
   # Pass explicitly: the default runner is captured at definition time.
   self.assertEqual(c.read_clipboard(run),'copied')
   self.assertIn('UTF8_STRING',run.call_args.args[0])
 def test_shared_known_line_policy(self):
  with tempfile.TemporaryDirectory() as d:
   logs=Path(d)/'home/logs';logs.mkdir(parents=True)
   (logs/'lifecycle.jsonl').write_text('')
   log=logs/'yard.log'
   prefix='2026-12-21T03:00:00+00:00 '
   log.write_text(prefix+'INFO [yard_log::diagnostic_log] yard starting\n'+prefix+'ERROR [gpui_platform_linux::linux::x11::client] Found no xinput mouse pointers.\n')
   c.diagnostic_check(d,'linux')
   log.write_text(prefix+'WARN [yard_shell::system_events] system events: network unavailable\n')
   c.diagnostic_check(d,'linux')
   log.write_text(prefix+'WARN [gpui_platform_linux::linux::x11::clipboard] Could not hand the clipboard contents over to the clipboard manager. The request timed out.\n')
   c.diagnostic_check(d,'linux')
   for message in ('unknown problem','Could not hand the clipboard contents over to the clipboard manager. The request timed out. unexpected'):
    log.write_text(prefix+'WARN [gpui_platform_linux::linux::x11::clipboard] '+message+'\n')
    with self.assertRaises(AssertionError): c.diagnostic_check(d,'linux')

 def test_windows_uses_button_role_and_preserves_python_failure(self):
  script=Path(__file__).with_name('windows.ps1').read_text()
  self.assertIn('ControlType=[System.Windows.Automation.ControlType]::Button',script)
  self.assertIn('Driver-Log ([string]$line)',script)
  self.assertIn("$ErrorActionPreference = 'Continue'",script)


 def known_fixture(self,case):
  path=Path(__file__).with_name('fixtures')/(case+'-missing-text.json')
  return json.loads(path.read_text())
 def add_fixture_text(self,rows,case):
  rows=copy.deepcopy(rows)
  node=next(n for n in rows if n['role']=='paragraph')
  node['text']='The reply is complete. Accessibility' if case=='stream' else 'Report section 0'
  node['has_text_iface']=True
  return rows
 def test_linux_missing_block_text_fails(self):
  for case in ('stream','large'):
   with self.subTest(case=case):
    rows=self.known_fixture(case)
    with self.assertRaises(AssertionError):
     c.tree_check(rows,case,'linux')
    c.tree_check(self.add_fixture_text(rows,case),case,'linux')
 def test_missing_text_and_other_missing_evidence_fail(self):
  for case in ('stream','large'):
   rows=self.known_fixture(case)
   for role in ('document frame','table','heading') if case=='large' else ('document frame','table','push button','status bar'):
    changed=[n for n in rows if n['role']!=role]
    with self.subTest(case=case,role=role), self.assertRaises(AssertionError):
     c.tree_check(changed,case,'linux')
   changed=copy.deepcopy(rows)
   next(n for n in changed if n['role'] in c.ROLES['document'])['text']='some unexpected accessible text'
   with self.assertRaises(AssertionError):
    c.tree_check(changed,case,'linux')
  for status in ('Bytes received: 669; parses run: 15; blocks laid out: 31','Bytes received: 670; parses run: 1; blocks laid out: 31'):
   rows=self.known_fixture('stream')
   next(n for n in rows if n['role']=='status bar')['name']=status
   with self.assertRaises(AssertionError): c.tree_check(rows,'stream','linux')
 def test_windows_still_requires_text(self):
  mapping={'document frame':'ControlType.Document','heading':'ControlType.Text',
           'paragraph':'ControlType.Text','static':'ControlType.Custom',
           'table':'ControlType.Table','push button':'ControlType.Button','status bar':'ControlType.StatusBar'}
  for case in ('stream','large'):
   rows=self.known_fixture(case)
   for n in rows: n['role']=mapping.get(n['role'],n['role'])
   with self.assertRaises(AssertionError): c.tree_check(rows,case,'windows')
   # Text restoration, not an OS exception, makes the Windows check pass.
   next(n for n in rows if n['role']=='ControlType.Document')['text']='The reply is complete. Accessibility' if case=='stream' else 'Report section 0'
   c.tree_check(rows,case,'windows')
 def test_report_requires_native_text(self):
  spec=importlib.util.spec_from_file_location('markdown_report',Path(__file__).with_name('report.py'))
  report_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(report_module)
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d)/'markdown-stream';logs=folder/'home/logs';logs.mkdir(parents=True)
   rows=[dict(kind='group-start',id=1,name='markdown-parse',fields=dict(bytes=670,blocks=5)),
         dict(kind='line',group=1,level='DEBUG',fields=dict(reason='append'))]
   (logs/'lifecycle.jsonl').write_text(''.join(json.dumps(n)+'\n' for n in rows))
   (logs/'yard.log').write_text('2026-12-22T00:00:00+00:00 INFO [yard_log::diagnostic_log] yard starting\n')
   (folder/'render.png').write_bytes(b'test fixture')
   native=self.known_fixture('stream')
   (folder/'tree.json').write_text(json.dumps(native))
   feature={'cases':{'linux':['markdown-stream']}}
   report=SimpleNamespace(ROOT=Path(d),read_case=lambda *args:dict(case='markdown-stream',status='PASS',detail='',evidence=[]))
   result=report_module.rows(report,feature,'linux')[0]
   self.assertEqual(result['status'],'FAIL')
   (folder/'tree.json').write_text(json.dumps(self.add_fixture_text(native,'stream')))
   result=report_module.rows(report,feature,'linux')[0]
   self.assertEqual(result['status'],'PASS')
   self.assertNotIn('YARD#209',result['detail'])
   (folder/'tree.json').write_text(json.dumps(native))
   (logs/'yard.log').write_text('2026-12-22T00:00:00+00:00 WARN [yard_ui] new problem\n')
   self.assertEqual(report_module.rows(report,feature,'linux')[0]['status'],'FAIL')
 def test_linux_strict_exit_keeps_cleanup_and_trace_checks(self):
  script=Path(__file__).with_name('linux.sh').read_text()
  self.assertIn('driver_status != 0',script)
  self.assertLess(script.index('ctrl+shift+w'),script.index('return "$driver_status"',script.index('trace "$case_dir"')))
  driver=Path(__file__).with_name('linux-atspi.py').read_text()
  self.assertNotIn('return 77',driver)


 def test_cli_missing_text_fails(self):
  env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
  script=Path(__file__).with_name('checks.py')
  for case in ('stream','large'):
   fixture=Path(__file__).with_name('fixtures')/(case+'-missing-text.json')
   result=subprocess.run([sys.executable,str(script),'tree',str(fixture),case],env=env,text=True,capture_output=True)
   self.assertEqual(result.returncode,1,result.stderr)
   self.assertNotIn('Known issue',result.stdout)
   with tempfile.TemporaryDirectory() as d:
    path=Path(d)/'tree.json'
    path.write_text(json.dumps(self.add_fixture_text(self.known_fixture(case),case)))
    result=subprocess.run([sys.executable,str(script),'tree',str(path),case],env=env,text=True,capture_output=True)
    self.assertEqual(result.returncode,0,result.stderr)
    self.assertNotIn('Known issue',result.stdout+result.stderr)

if __name__=='__main__': unittest.main()

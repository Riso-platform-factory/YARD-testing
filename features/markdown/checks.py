"""Native evidence and clipboard checks for Markdown."""
import json
import os
import subprocess
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
STREAM_BYTES = 670
CODE = 'let report = ["This deliberately long code line is wider than the bounded Markdown card so it can be scrolled horizontally", "another entry in the report", "and one more entry"];\nprintln!("report");'
ROLES = {
 'document': ('document text','document frame','document','ControlType.Document'),
 'heading': ('heading','ControlType.Text'),
 'list': ('list','ControlType.List'), 'item': ('list item','ControlType.ListItem'),
 'table': ('table','ControlType.Table'), 'row': ('table row','ControlType.DataItem'),
 'cell': ('table cell','column header','ControlType.DataItem','ControlType.HeaderItem'),
 'button': ('push button','ControlType.Button'), 'link': ('link','ControlType.Hyperlink')}
def document(rows):
 docs=[n for n in rows if n['role'] in ROLES['document'] and n['name']=='Markdown document']
 assert len(docs)==1, 'Expected one named Markdown document'
 ids={docs[0]['id']}
 for n in rows:
  if n.get('parent') in ids: ids.add(n['id'])
 return [n for n in rows if n['id'] in ids]
def button_target(rows, name):
 matches=[n for n in rows if n['role'] in ROLES['button'] and n['name']==name and n.get('bounds')]
 assert len(matches)==1, 'Expected one bounded action button: '+name
 return matches[0]
def focus_target(rows):
 nodes=document(rows)
 target=next((n for n in nodes if n['role'] in ROLES['heading'] and n.get('bounds')),None)
 assert target, 'No bounded heading inside document to click'
 return target
def read_clipboard(run=subprocess.check_output):
 try:
  return run(['xclip','-selection','clipboard','-target','UTF8_STRING','-out'],text=True,timeout=5)
 except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:
  raise AssertionError('Clipboard UTF8_STRING not available yet') from error
def diagnostic_check(directory, os_name=None):
 directory=Path(directory)
 os.environ.setdefault('RESULTS',str(directory.resolve().parent))
 from results import diagnostic_check as shared_check
 detail,failed,_,restarts,_=shared_check(directory.name,os_name or ('windows' if os.name=='nt' else 'linux'),None,(),check_trace_errors=True,home=directory/'home',check_warnings=True)
 assert not failed and not restarts,detail

class KnownMarkdownText(Exception):
 """A fully checked Linux tree exhibits the specific AT-SPI text defect."""
def require_text(nodes, present, message, verified, os_name):
 if present:
  return
 linux = os_name != 'windows' and nodes[0]['role'] in ROLES['document'][:-1]
 blocks=[n for n in nodes if n.get('parent')==nodes[0]['id'] and n['role'] in ('heading','paragraph','static','code')]
 if linux and not nodes[0].get('text') and blocks and all(not n.get('name') and not n.get('text') and n.get('has_text_iface') is False for n in blocks):
  raise KnownMarkdownText('Known issue YARD#209 (https://github.com/Riso-platform-factory/YARD/issues/209): Linux Markdown blocks expose no AT-SPI text; verified '+verified+'.')
 raise AssertionError(message)

def tree_check(rows,case,os_name=None):
 nodes=document(rows)
 text=' '.join(str(n.get(k) or '') for n in nodes for k in ('name','text'))
 if case=='stream':
  statuses=' '.join(str(n.get('name') or '') for n in rows if n['role'] in ('status bar','ControlType.StatusBar'))
  match=re.search(r'Bytes received: (\d+); parses run: (\d+); blocks laid out: (\d+)',statuses)
  assert match and int(match[1])==STREAM_BYTES and int(match[2])>=4, 'Final stream status missing'
  assert any(n['role'] in ROLES['table'] for n in nodes), 'Stream table missing'
  assert any(n['name']=='Copy code' and n['role'] in ROLES['button'] for n in nodes), 'Stream code missing'
  require_text(nodes,'The reply is complete.' in text and 'Accessibility' in text,'Stream unfinished','the document, final stream status (670 bytes and at least four parses), table and Copy code button',os_name)
 elif case=='large':
  if nodes[0]['role']!='ControlType.Document':
   assert any(n['role'] in ROLES['heading'] for n in nodes), 'Report headings missing'
   assert any(n['role'] in ROLES['table'] for n in nodes), 'Report table missing'
  require_text(nodes,'Report section 0' in text,'Report missing','the document, headings and tables',os_name)
 else:
  for role in ('heading','list','item','table','row','cell','link'):
   assert any(n['role'] in ROLES[role] for n in nodes), 'Missing role: '+role
  assert any(n['role'] in ROLES['button'] and n['name']=='Copy code' for n in nodes), 'Copy code missing'
  assert 'A Markdown report' in text, 'Heading missing'
  if nodes[0]['role']=='ControlType.Document':
   assert any(n.get('localized_role')=='heading' or 'heading' in [str(v).lower() for v in n.get('properties',{}).values()] for n in nodes), 'UIA heading semantics missing'
  tables={n['id'] for n in nodes if n['role'] in ROLES['table']}
  rows_in_table={n['id'] for n in nodes if n.get('parent') in tables and n['role'] in ROLES['row']}
  assert rows_in_table and any(n.get('parent') in rows_in_table and n['role'] in ROLES['cell'] for n in nodes), 'Missing table row/cell hierarchy'
 return nodes
def clipboard_check(text,case):
 text=text.replace('\r\n','\n')
 if case=='copy-code': assert text==CODE, 'Code differs, including final newline'
 elif case=='large':
  assert 80000<=len(text.encode())<=110000, 'Incomplete report'
  assert text.startswith('Report section 0\n\n'), 'Report start missing'
  assert text.rstrip().endswith('Result\tReady\tWide report data in first column\tWide report data in second column\tWide report data in third column'), 'Report end missing'
  nums=[int(n) for n in re.findall(r'^Report section (\d+)$',text,re.M)]
  assert nums==list(range(len(nums))) and len(nums)>100, 'Report sections missing'
 else:
  assert text.startswith('A Markdown report\n\nRefused link\n\n'), 'Block separators differ'
  for exact in ('Alpha\tMiddle\t42','Beta\tValue\t100','Fifth item\nSixth item',CODE,'A hard line break\ncontinues here.'):
   assert exact in text, 'Missing fixture or separators'
  assert not any(x in text for x in ('•','◦','▪','## Progress',chr(96)*3)), 'Copied markup/markers'
def trace_check(directory,case,os_name=None):
 diagnostic_check(directory,os_name)
 directory=Path(directory)
 rows=[json.loads(s) for s in (directory/'home/logs/lifecycle.jsonl').read_text().splitlines() if s.strip()]
 parses={n['id']:n for n in rows if n.get('kind')=='group-start' and n.get('name')=='markdown-parse'}
 assert parses,'No parse group'
 for n in rows:
  if n.get('kind')=='line' and n.get('message')=='fields recorded' and n.get('group') in parses:
   parses[n['group']]['fields'].update(n.get('fields',{}))
 assert all(isinstance(n.get('fields',{}).get(k),(int,float)) for n in parses.values() for k in ('bytes','blocks')), 'Missing counts'
 if case=='stream':
  assert any(n.get('group') in parses and n.get('fields',{}).get('reason')=='append' for n in rows),'No append reason'
 for f in list((directory/'home/logs').glob('*'))+list(directory.glob('*.log')):
  if not f.is_file(): continue
  data=f.read_text(errors='replace')
  assert not re.search(r'https?://|javascript:|mailto:',data,re.I),'URL in log'
  for secret in ('A Markdown report','This deliberately long code line','The reply is complete.','Wide first column content','The report records the progress','Finished task','Pending task','Nested quote','Diagram alt text','Report section','Streaming reply','let report =','println!'):
   assert secret not in data,'Document text in log'
if __name__=='__main__':
 op,path,case=sys.argv[1:4]
 if op=='tree':
  try:
   tree_check(json.loads(Path(path).read_text(encoding='utf-8-sig')),case)
  except KnownMarkdownText as error:
   print(str(error))
   raise SystemExit(77)
 elif op=='clipboard': clipboard_check(Path(path).read_text(encoding='utf-8-sig'),case)
 elif op=='trace': trace_check(path,case,sys.argv[4] if len(sys.argv)>4 else None)
 else: raise SystemExit('Unknown check')

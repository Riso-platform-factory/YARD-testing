"""Recheck saved Markdown evidence before publishing results."""
import importlib.util
from pathlib import Path
def rows(report, feature, os_name):
 spec=importlib.util.spec_from_file_location('markdown_checks',Path(__file__).with_name('checks.py'))
 checks=importlib.util.module_from_spec(spec);spec.loader.exec_module(checks)
 result=[report.read_case(name,os_name) for name in feature['cases'][os_name]]
 for row in result:
  folder=report.ROOT/row['case'];case=row['case'].removeprefix('markdown-')
  known_block = row['status']=='BLOCKED' and 'Known issue YARD#209' in row['detail']
  if row['status']=='PASS' or known_block:
   try:
    import json
    issue=None
    try:
     checks.tree_check(json.loads((folder/'tree.json').read_text(encoding='utf-8-sig')),case,os_name)
    except checks.KnownMarkdownText as error:
     issue=str(error)
    checks.trace_check(folder,case,os_name)
    if case in ('select-copy','copy-code','large'):
     checks.clipboard_check((folder/'clipboard.txt').read_text(encoding='utf-8-sig'),case)
    assert (folder/'render.png').is_file(), 'Screenshot missing'
    if case in ('select-copy','copy-code','large'):
     assert (folder/'escape.png').is_file(), 'Escape screenshot missing'
    if issue:
     row['status']='BLOCKED'
     if issue not in row['detail']:
      row['detail']+=' '+issue
   except (AssertionError,OSError,ValueError) as error:
    row['status']='FAIL';row['detail']+=' '+str(error)
  if (folder/'clipboard.txt').is_file():
   row['evidence'].append((folder/'clipboard.txt').relative_to(report.ROOT).as_posix())
  row['evidence'].extend(x.relative_to(report.ROOT).as_posix() for x in sorted(folder.glob('*.json')))
 return result

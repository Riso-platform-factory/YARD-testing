"""Negative native and trace evidence tests for both S45 adapters."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from checks import CATALOG, list_check, tabs_check, case_check, trace_check, fold
from plan import plan


def tree(system='linux',locale='en',query=''):
    labels=CATALOG['labels'][locale];rows=[]
    roles=('list','entry','grouping','list item','label') if system=='linux' else ('ControlType.List','ControlType.Edit','ControlType.Group','ControlType.ListItem','ControlType.Text')
    def add(name,role,parent=None,**kw):
        row=dict(id=len(rows),parent=parent,name=name,role=role,value='',selected=False,focused=False,description='');row.update(kw);rows.append(row);return row['id']
    root=add(labels['title'],roles[0]);add(labels['search'],roles[1],value=query)
    matches=[t for t in CATALOG['tours'] if fold(query) in fold(t['title']) or fold(query) in fold(t['description'])]
    for g in CATALOG['groups']:
        tours=sorted((t for t in matches if t['group']==g),key=lambda t:t['title'])
        if not tours:continue
        group=add(labels['group.'+g],roles[2],root)
        for t in tours:
            item=add(t['title'],roles[3],group,description=t['description'])
            add(t['title'],roles[4],item);add(t['description'],roles[4],item)
            if t['own'] or t['system']:add(labels['own_window'] if t['own'] else labels['uses_system'],roles[4],item)
    if not matches:add(labels['empty'],roles[4],root)
    return rows


class NativeEvidence(unittest.TestCase):
    def test_static_tag_text_is_read_without_an_accessible_name(self):
        rows=tree()
        for row in rows:
            if row['role']=='label':row['text'],row['name']=row['name'],''
        list_check(rows)
        tag=next(row for row in rows if row.get('text')=='Own window')
        tag.update(text='',value='Own window')
        with self.assertRaises(AssertionError):list_check(rows)

    def test_groups_order_description_tags_locales_and_search(self):
        for system in ('linux','windows'):
            for locale in ('en','vi'):
                for query in ('','cÁCHE','s45-nomatch-7291','ACCESSIBILITY'):
                    list_check(tree(system,locale,query),locale,query)

    def test_missing_or_wrong_native_evidence_fails(self):
        for system in ('linux','windows'):
            for mutation in ('group','title','description','ancestry','query'):
                rows=tree(system)
                item=next(r for r in rows if r['name']=='Layout' and r['description'])
                if mutation=='group':rows[2]['name']='Wrong'
                if mutation=='title':item['name']='Translated title'
                if mutation=='description':item['description']=''
                if mutation=='visible-description':next(r for r in rows if r['parent']==item['id'] and r['name']==item['description'])['name']=''
                if mutation=='tag':next(r for r in rows if r['parent']==item['id'] and r['name']=='Own window')['name']=''
                if mutation=='ancestry':item['parent']=0
                if mutation=='query':rows[1]['value']='wrong'
                with self.subTest(system=system,mutation=mutation),self.assertRaises(AssertionError):list_check(rows)

    def test_tabs_require_selection_and_cases_require_refusal(self):
        for roles in (('page tab list','page tab','label'),('ControlType.Tab','ControlType.TabItem','ControlType.Text')):
            rows=[dict(id=0,parent=None,name='Pages',role=roles[0]),dict(id=1,parent=0,name='yard',role=roles[1],selected=False),dict(id=2,parent=0,name='Data table',role=roles[1],selected=True)]
            tabs_check(rows,['Data table'],'Data table')
            rows[1]['selected']=True
            with self.assertRaises(AssertionError):tabs_check(rows,['Data table'],'Data table')
            rows=[dict(id=0,parent=None,name='Cases',role=roles[0])]+[dict(id=i+1,parent=0,name=c,role=roles[1],selected=False) for i,c in enumerate(('wide','selection','copy','empty'))]
            rows.append(dict(id=5,parent=None,name='Unknown or refused tour case',role=roles[2]))
            case_check(rows,'Data table','s45-unknown')
            rows[-1]['name']=''
            with self.assertRaises(AssertionError):case_check(rows,'Data table','s45-unknown')


class TraceEvidence(unittest.TestCase):
    def test_own_window_pid_is_recorded_later_in_the_run_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'home/logs').mkdir(parents=True)
            rows=[dict(kind='group-start',id=1,name='tour-run',fields=dict(tour='layout_tour',case='card')),
                  dict(kind='line',group=1,level='DEBUG',message='fields recorded',fields=dict(pid=123)),
                  dict(kind='line',group=1,level='INFO',message='started own window',fields={})]
            path=root/'home/logs/lifecycle.jsonl'
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            trace_check(root,'own-window')
            rows[1]['group']=2
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            with self.assertRaises(AssertionError):trace_check(root,'own-window')

    def test_routes_stop_and_lazy_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'home/logs').mkdir(parents=True);path=root/'home/logs/lifecycle.jsonl'
            def write(rows):path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            rows=[dict(kind='group-start',id=i,name='tour-open',fields=dict(tour=tour,via=via)) for i,(tour,via) in enumerate((('data_table_tour','list'),('rich_text_tour','list'),('data_table_tour','palette')))]
            write(rows);trace_check(root,'open')
            for i in range(3):
                write(rows[:i]+rows[i+1:])
                with self.assertRaises(AssertionError):trace_check(root,'open')
            write([]);trace_check(root,'list')
            write([dict(kind='group-start',id=1,name='data-table-tour-init',fields={})])
            with self.assertRaises(AssertionError):trace_check(root,'list')
            rows=[dict(kind='group-start',id=0,name='tour-case',fields=dict(tour='data_table_tour',case='empty'))]
            rows += [dict(kind='group-start',id=i+1,name='tour-stop',fields=dict(tour='data_table_tour',reason=r)) for i,r in enumerate(('case','close','quit'))]
            rows += [dict(kind='group-start',id=i+4,name='data-table-tour-init',fields={}) for i in range(2)]
            write(rows);trace_check(root,'cases-and-close')
            for i in range(len(rows)):
                write(rows[:i]+rows[i+1:])
                with self.assertRaises(AssertionError):trace_check(root,'cases-and-close')

    def test_all_scenarios_have_native_observations(self):
        for name in ('list','open','variables','unknown','cases-and-close','own-window','language'):
            self.assertTrue(any(s['op']=='observe' for s in plan(name)))


if __name__=='__main__':unittest.main()

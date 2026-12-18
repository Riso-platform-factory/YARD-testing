"""Use only pointer and keyboard input in the observed YARD window."""
import json
from pathlib import Path
import subprocess
import sys
import time
import gi
gi.require_version('Atspi','2.0')
from gi.repository import Atspi,GLib
from checks import check,one,trace_groups
from plan import plan
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from atspi_text import read_atspi_text, display_text


def snapshot(pid):
    rows=[]
    def walk(node,parent):
        state=node.get_state_set();content=read_atspi_text(node,Atspi);component=node.get_component_iface()
        b=component.get_extents(Atspi.CoordType.SCREEN) if component else None
        row=dict(id=len(rows),parent=parent,name=node.get_name() or '',description=node.get_description() or '',role=node.get_role_name(),
                 focused=state.contains(Atspi.StateType.FOCUSED),selected=state.contains(Atspi.StateType.SELECTED),
                 text=content,value=content if node.get_role_name() in ('entry','text') else '',bounds=[b.x,b.y,b.width,b.height] if b else None)
        rows.append(row)
        for i in range(node.get_child_count()):
            child=node.get_child_at_index(i)
            if child:walk(child,row['id'])
    desktop=Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app=desktop.get_child_at_index(i)
        if app and app.get_process_id()==pid:walk(app,None)
    return rows


def command(*args): return subprocess.check_output(args,text=True,timeout=8).strip()


def run(pid,directory,scenario):
    Atspi.init();directory=Path(directory)
    def key(value):command('xdotool','key','--clearmodifiers',value)
    def click(node):
        x,y,w,h=node['bounds']
        window=command('xdotool','search','--onlyvisible','--pid',str(pid)).splitlines()[0]
        geometry=dict(line.split('=',1) for line in command('xdotool','getwindowgeometry','--shell',window).splitlines() if '=' in line)
        wx,wy,ww,wh=(int(geometry[k]) for k in ('X','Y','WIDTH','HEIGHT'))
        assert w>0 and h>0 and wx<=x+w/2<wx+ww and wy<=y+h/2<wy+wh,'Pointer target outside YARD'
        command('xdotool','mousemove','--sync',str(int(x+w/2)),str(int(y+h/2)),'click','1')
    def wait_for(fn):
        deadline=time.monotonic()+12;error='No native evidence'
        while time.monotonic()<deadline:
            try:return fn()
            except (AssertionError,GLib.Error,StopIteration) as e:error=str(e)
            time.sleep(.15)
        raise AssertionError(error)
    roles=dict(item=('list item',),tab=('page tab',),button=('push button',))
    keys=dict(close='ctrl+w',palette='ctrl+shift+p',enter='Return')
    for i,step in enumerate(plan(scenario)):
        op=step['op']
        if op=='observe':
            def observe():
                rows=snapshot(pid);(directory/f'{scenario}-{i}-atspi.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
                check(rows,step['spec'])
            wait_for(observe)
            window=command('xdotool','search','--onlyvisible','--pid',str(pid)).splitlines()[0]
            command('import','-window',window,str(directory/f'{scenario}-{i}.png'))
        elif op=='search':
            names=('Search tours','Tìm chuyến tham quan')
            node=wait_for(lambda:next(r for r in snapshot(pid) if r['name'] in names and r['role'] in ('entry','text')))
            click(node);key('ctrl+a');key('BackSpace')
            if step['text']:command('xdotool','type','--clearmodifiers',step['text'])
            wait_for(lambda:one([r for r in snapshot(pid) if r.get('value')==step['text']],node['name']))
        elif op in ('click','enter'):
            target=lambda:one(snapshot(pid),step['name'],roles[step['role']])
            if op=='click':click(wait_for(target))
            else:
                for _ in range(100):
                    if wait_for(target)['focused']:break
                    key('Tab');time.sleep(.04)
                else:raise AssertionError('Tour row not keyboard reachable')
                key('Return')
        elif op=='key':key(keys[step['key']])
        elif op=='type':command('xdotool','type','--clearmodifiers',step['text'])
        elif op=='child':
            def child_pid():
                rows=[json.loads(l) for l in (directory/'home/logs/lifecycle.jsonl').read_text(encoding="utf-8-sig").splitlines()]
                return int(next(r['fields']['pid'] for r in trace_groups(rows) if r.get('name')=='tour-run' and r['fields'].get('pid')))
            child=wait_for(child_pid)
            try:
                child_rows=wait_for(lambda:snapshot(child) or (_ for _ in ()).throw(AssertionError('No child tree')))
                assert child!=pid and any(r['role'] in ('frame','window') for r in child_rows),'No second process window'
                assert not any(r['name']=='Tours' and r['role'] in ('list','list box') for r in child_rows),'Own-window variable lost its root'
                (directory/'child-atspi.json').write_text(json.dumps(child_rows,indent=2))
            finally:
                window=command('xdotool','search','--onlyvisible','--pid',str(child)).splitlines()[0]
                command('xdotool','windowactivate','--sync',window);key('ctrl+shift+w')
                wait_for(lambda:None if not snapshot(child) else (_ for _ in ()).throw(AssertionError('Child remains open')))
                main=command('xdotool','search','--onlyvisible','--pid',str(pid)).splitlines()[0]
                command('xdotool','windowactivate','--sync',main)


if __name__=='__main__':run(int(sys.argv[1]),*sys.argv[2:])

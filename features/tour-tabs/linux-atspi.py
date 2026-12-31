"""Use only pointer and keyboard input in the observed YARD window."""

import sys as _atspi_sys
from pathlib import Path as _AtspiPath
_atspi_sys.path.insert(0, str(_AtspiPath(__file__).resolve().parents[2] / 'scripts'))
from atspi_walk import skip_stale_node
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
    @skip_stale_node
    def walk(node,parent):
        state=node.get_state_set();content=read_atspi_text(node,Atspi);component=node.get_component_iface()
        b=component.get_extents(Atspi.CoordType.WINDOW) if component else None
        row=dict(id=len(rows),parent=parent,name=node.get_name() or '',description=node.get_description() or '',role=node.get_role_name(),
                 focused=state.contains(Atspi.StateType.FOCUSED),selected=state.contains(Atspi.StateType.SELECTED),
                 pressed=state.contains(Atspi.StateType.PRESSED),checked=state.contains(Atspi.StateType.CHECKED),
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


def window_box(pid):
    wids=[line.strip() for line in command('xdotool','search','--onlyvisible','--pid',str(pid)).splitlines() if line.strip().isdigit()]
    boxes=[]
    for wid in wids:
        vals={}
        try:
            for line in command('xwininfo','-id',wid).splitlines():
                s=line.strip()
                if s.startswith('Absolute upper-left X:'): vals['x']=int(s.split(':',1)[1].strip())
                elif s.startswith('Absolute upper-left Y:'): vals['y']=int(s.split(':',1)[1].strip())
                elif s.startswith('Width:'): vals['w']=int(s.split(':',1)[1].strip())
                elif s.startswith('Height:'): vals['h']=int(s.split(':',1)[1].strip())
        except (ValueError,subprocess.SubprocessError): vals={}
        if len(vals)!=4:
            geometry=dict(line.split('=',1) for line in command('xdotool','getwindowgeometry','--shell',wid).splitlines() if '=' in line)
            vals=dict(x=int(geometry['X']),y=int(geometry['Y']),w=int(geometry['WIDTH']),h=int(geometry['HEIGHT']))
        if vals['w']>50 and vals['h']>50: boxes.append((wid,vals['x'],vals['y'],vals['w'],vals['h']))
    assert boxes,'No visible YARD window'
    return max(boxes,key=lambda item:item[3]*item[4])


def run(pid,directory,scenario):
    Atspi.init();directory=Path(directory)
    def key(value):command('xdotool','key','--clearmodifiers',value)
    def type_text(text):
        buf=[]
        for ch in text:
            if ord(ch)<128: buf.append(ch)
            else:
                if buf:
                    command('xdotool','type','--delay','25','--clearmodifiers','--',''.join(buf))
                    buf.clear()
                key(f'U{ord(ch):04x}')
                time.sleep(.06)
        if buf: command('xdotool','type','--delay','25','--clearmodifiers','--',''.join(buf))
    def paste_text(text,verify):
        proc=subprocess.Popen(['xclip','-selection','clipboard','-i','-quiet'],
                              stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            proc.stdin.write(text.encode('utf-8'))
            proc.stdin.close()
            time.sleep(.08)
            key('ctrl+a');key('ctrl+v')
            wait_for(verify,timeout=8)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try: proc.wait(timeout=2)
                except subprocess.TimeoutExpired: proc.kill()
    def click(node):
        x,y,w,h=node['bounds']
        _,wx,wy,ww,wh=window_box(pid)
        assert w>0 and h>0 and 0<=x+w/2<ww and 0<=y+h/2<wh,'Pointer target outside YARD'
        command('xdotool','mousemove',str(wx+int(x+w/2)),str(wy+int(y+h/2)),'click','1')
    def wait_for(fn,timeout=12):
        deadline=time.monotonic()+timeout;error='No native evidence'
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
            window=window_box(pid)[0]
            command('import','-window',window,str(directory/f'{scenario}-{i}.png'))
        elif op=='search':
            names=('Search tours','Tìm chuyến tham quan')
            node=wait_for(lambda:next(r for r in snapshot(pid) if r['name'] in names and r['role'] in ('entry','text')))
            click(node);key('ctrl+a');key('BackSpace')
            def verify_search():
                entry=one(snapshot(pid),node['name'],('entry','text'))
                assert entry.get('value')==step['text'],f"Search {node['name']!r} expected {step['text']!r}, got {entry.get('value')!r}"
                return entry
            if step['text']:
                type_text(step['text'])
                if not step['text'].isascii():
                    try: wait_for(verify_search,timeout=2.5)
                    except AssertionError: paste_text(step['text'],verify_search)
                else:
                    wait_for(verify_search)
            else:
                wait_for(verify_search)
        elif op in ('click','enter'):
            target=lambda:one(snapshot(pid),step['name'],roles[step['role']])
            if op=='click':click(wait_for(target))
            else:
                for _ in range(100):
                    if wait_for(target)['focused']:break
                    key('Tab');time.sleep(.04)
                else:raise AssertionError('Tour row not keyboard reachable')
                key('Return')
        elif op=='key':
            key(keys[step['key']])
            if step['key']=='palette':
                wait_for(lambda:one(snapshot(pid),'Command palette',('dialog',)))
        elif op=='type':type_text(step['text'])
        elif op=='child':
            def child_pid():
                _scripts=str(Path(__file__).resolve().parents[2]/'scripts')
                if _scripts not in sys.path: sys.path.insert(0,_scripts)
                from logs import iter_lifecycle_lines
                rows=[json.loads(l) for l in iter_lifecycle_lines(directory/'home/logs') if l.strip()]
                return int(next(r['fields']['pid'] for r in trace_groups(rows) if r.get('name')=='tour-run' and r['fields'].get('pid')))
            child=wait_for(child_pid)
            try:
                child_rows=wait_for(lambda:snapshot(child) or (_ for _ in ()).throw(AssertionError('No child tree')))
                assert child!=pid and any(r['role'] in ('frame','window') for r in child_rows),'No second process window'
                assert not any(r['name']=='Tours' and r['role'] in ('list','list box','push button','toggle button') for r in child_rows),'Own-window variable must not register Tours view'
                assert not any(r['name']=='Activity Bar' for r in child_rows),'Own-window variable must not show Tours Activity Bar'
                (directory/'child-atspi.json').write_text(json.dumps(child_rows,indent=2))
            finally:
                window=window_box(child)[0]
                command('xdotool','windowactivate','--sync',window);key('ctrl+shift+w')
                wait_for(lambda:None if not snapshot(child) else (_ for _ in ()).throw(AssertionError('Child remains open')))
                main=window_box(pid)[0]
                command('xdotool','windowactivate','--sync',main)


if __name__=='__main__':run(int(sys.argv[1]),*sys.argv[2:])

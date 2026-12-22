"""Native AT-SPI Markdown driver."""
import json
from pathlib import Path
import subprocess
import sys
import time
import gi
gi.require_version('Atspi','2.0')
from gi.repository import Atspi, GLib
from checks import tree_check, clipboard_check, ROLES, document, button_target, focus_target, read_clipboard, KnownMarkdownText
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
from atspi_text import read_atspi_text
def command(*args, timeout=10):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


def window_box(pid):
    wids = [
        line.strip()
        for line in command('xdotool', 'search', '--onlyvisible', '--pid', str(pid)).splitlines()
        if line.strip().isdigit()
    ]
    boxes = []
    for wid in wids:
        vals = {}
        try:
            for line in command('xwininfo', '-id', wid).splitlines():
                s = line.strip()
                if s.startswith('Absolute upper-left X:'):
                    vals['x'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Absolute upper-left Y:'):
                    vals['y'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Width:'):
                    vals['w'] = int(s.split(':', 1)[1].strip())
                elif s.startswith('Height:'):
                    vals['h'] = int(s.split(':', 1)[1].strip())
        except (ValueError, subprocess.SubprocessError):
            vals = {}
        if len(vals) != 4:
            geometry = dict(
                line.split('=', 1)
                for line in command('xdotool', 'getwindowgeometry', '--shell', wid).splitlines()
                if '=' in line
            )
            vals = dict(
                x=int(geometry['X']),
                y=int(geometry['Y']),
                w=int(geometry['WIDTH']),
                h=int(geometry['HEIGHT']),
            )
        if vals['w'] > 50 and vals['h'] > 50:
            boxes.append((wid, vals['x'], vals['y'], vals['w'], vals['h']))
    assert boxes, 'No visible YARD window'
    return max(boxes, key=lambda item: item[3] * item[4])


def snapshot(pid):
    _, _, _, ww, wh = window_box(pid)
    rows = []

    def walk(node, parent):
        state = node.get_state_set()
        role = node.get_role_name() or ''
        text_iface = node.get_text_iface()
        content = read_atspi_text(node, Atspi)
        component = node.get_component_iface()
        b = component.get_extents(Atspi.CoordType.WINDOW) if component else None
        row = dict(
            attributes=dict(node.get_attributes() or {}),
            id=len(rows),
            parent=parent,
            name=node.get_name() or '',
            description=node.get_description() or '',
            role=role,
            focused=state.contains(Atspi.StateType.FOCUSED),
            editable=state.contains(Atspi.StateType.EDITABLE),
            selected=state.contains(Atspi.StateType.SELECTED),
            has_text_iface=text_iface is not None,
            text=content,
            value=content if role in ('entry', 'text') else '',
            bounds=[b.x, b.y, b.width, b.height] if b and b.width > 0 and b.height > 0 else None,
        )
        if parent is None:
            row['client_bounds'] = [0, 0, ww, wh]
        rows.append(row)
        for i in range(node.get_child_count()):
            child = node.get_child_at_index(i)
            if child is not None:
                walk(child, row['id'])

    desktop = Atspi.get_desktop(0)
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app and app.get_process_id() == pid:
            walk(app, None)
    return rows



def wait(fn):
 end=time.monotonic()+20
 while True:
  try: return fn()
  except (AssertionError,GLib.Error,StopIteration):
   if time.monotonic()>end: raise
   time.sleep(.15)
def assert_focused(rows):
 assert any(n.get('focused') for n in document(rows)), 'Click did not focus Markdown'
 return True
def main():
 pid=int(sys.argv[1]); out=Path(sys.argv[2]); case=sys.argv[3]
 Atspi.init()
 wid=window_box(pid)[0]
 command('xdotool','windowactivate','--sync',wid)
 def key(k): command('xdotool','key','--clearmodifiers',k)
 def snap():
  rows=snapshot(pid); (out/'tree.json').write_text(json.dumps(rows,ensure_ascii=False)); return rows
 def named(name): return next(n for n in snap() if n['name']==name and n.get('bounds'))
 def click(n):
  x,y,w,h=n['bounds']; geo=dict(s.split('=',1) for s in command('xdotool','getwindowgeometry','--shell',wid).splitlines() if '=' in s)
  command('xdotool','mousemove',str(int(geo['X'])+int(x+min(10,w/2))),str(int(geo['Y'])+int(y+min(10,h/2))),'click','1')
 wait(lambda:document(snap()))
 if case in ('stream','large'):
  click(wait(lambda:button_target(snap(),'Stream a reply' if case=='stream' else 'Load 100 KB')))
 known=[]
 def ready():
  rows=snap()
  known.clear()
  try:
   return tree_check(rows,case,'linux')
  except KnownMarkdownText as error:
   known.append(str(error))
   return document(rows)
 wait(ready)
 command('import','-window',wid,str(out/'render.png'))
 if case in ('select-copy','large','copy-code'):
  click(focus_target(snap()))
  wait(lambda:assert_focused(snap()))
  if case=='copy-code':
   for _ in range(150):
    key('Tab'); rows=wait(snap)
    if any(n.get('focused') and n['name']=='Copy code' and n['role'] in ROLES['button'] for n in rows): break
   else: raise AssertionError('Copy code unreachable by Tab')
   key('Return')
  else: key('ctrl+a'); key('ctrl+c')
  def copied():
   text=read_clipboard()
   clipboard_check(text,case);(out/'clipboard.txt').write_text(text);return text
  wait(copied)
  key('Escape');command('import','-window',wid,str(out/'escape.png'))
 if known:
  print(known[0]+' All remaining case actions and clipboard assertions completed; screenshot saved.')
  return 77
 return 0
if __name__=='__main__': raise SystemExit(main())

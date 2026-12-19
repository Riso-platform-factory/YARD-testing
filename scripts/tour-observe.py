"""Observe actual accessible text or enhance a screenshot's quiet caption text."""
import argparse
from pathlib import Path
import re
import subprocess
from atspi_text import read_atspi_text


def contains(text, expected):
    if expected == 'Registered':
        # "Not registered" is the opposite state, not acceptable evidence.
        return any(line.strip().casefold() == 'registered' for line in text.splitlines())
    normalized = ' '.join(re.sub(r'[›»>]+', '>', text.casefold()).split())
    needle = ' '.join(re.sub(r'[›»>]+', '>', expected.casefold()).split())
    return re.search(r'(?<!\w)' + re.escape(needle) + r'(?!\w)', normalized) is not None


def accessible_text(pid, expected):
    # Caption labels in the pinned GPUI often have no accessible node. Prefer
    # actual named/text nodes where present, then inspect the rendered pixels.
    try:
        import gi
        gi.require_version('Atspi', '2.0')
        from gi.repository import Atspi
        Atspi.init()
        desktop = Atspi.get_desktop(0)
        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if app.get_process_id() != pid:
                continue
            stack = [app]
            while stack:
                node = stack.pop()
                if contains(node.get_name() or '', expected):
                    return True
                text = read_atspi_text(node, Atspi)
                if text and contains(text, expected):
                    return True
                stack.extend(node.get_child_at_index(i) for i in range(node.get_child_count()))
    except Exception:
        # Some adapter nodes reject Text queries. Pixel observation still
        # has to prove the same caption; failure here never passes a case.
        pass
    return False


def observe(image, expected, pid=None):
    if pid is not None and accessible_text(pid, expected):
        print('Accessible text verified:', expected)
        return
    processed = image.with_name(image.stem + '-caption.png')
    # The card is at the left. Avoid the large blank canvas and give muted
    # captions full contrast; never change the text or synthesize a pixel.
    subprocess.run(['convert', str(image), '-crop', '1400x+0+0', '+repage',
                    '-colorspace', 'Gray', '-threshold', '65%', str(processed)],
                   check=True, timeout=8, stderr=subprocess.DEVNULL)
    text = subprocess.check_output(['tesseract', str(processed), 'stdout', '--psm', '6'],
                                   text=True, timeout=10, stderr=subprocess.DEVNULL)
    processed.with_suffix('.txt').write_text(text)
    if not contains(text, expected):
        raise SystemExit('Rendered caption missing: ' + expected)
    print('Rendered caption verified:', expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('image', type=Path)
    parser.add_argument('expected')
    parser.add_argument('--pid', type=int)
    args = parser.parse_args()
    observe(args.image, args.expected, args.pid)

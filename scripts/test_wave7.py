"""Regression checks for stale evidence, privacy and saved-file comparisons."""
import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


tour = module('tour-case')
sample = module('sample-checks')
features = module('features')
observe = module('tour-observe')
job_errors = module('case_errors')
controls = module('tour-controls')
managed_spec = importlib.util.spec_from_file_location(
    'managed_checks', Path(__file__).parents[1] / 'features/managed-config/checks.py')
managed = importlib.util.module_from_spec(managed_spec)
managed_spec.loader.exec_module(managed)


class RunnerEvidence(unittest.TestCase):

    def test_tour_drags_cross_only_the_requested_edge_and_release_on_error(self):
        desktop = module('linux-desktop')
        box = SimpleNamespace(x=100, y=200, width=500, height=120)
        for action, end in [('drag_inside', '300'), ('drag_past', '352')]:
            with self.subTest(action=action), patch.object(desktop.subprocess, 'run') as run:
                desktop.pointer_action(action, box)
                down, move, up = [call.args[0] for call in run.call_args_list]
                self.assertEqual(down[1:], ['mousemove', '112', '220', 'mousedown', '1'])
                self.assertEqual(move[-6:-4], ['350', end])
                self.assertEqual(up[1:], ['mouseup', '1'])
        with patch.object(desktop.subprocess, 'run', side_effect=[None, OSError, None]) as run:
            with self.assertRaises(OSError):
                desktop.pointer_action('drag_inside', box)
            self.assertEqual(run.call_args.args[0][-2:], ['mouseup', '1'])

    def test_tour_clipboard_length_keeps_the_final_newline_and_rejects_the_sentinel(self):
        source = Path(__file__).with_name('tour-case.sh')
        command = """
source "$1"
case_dir=$2
timeout() { printf '%s' "$fixture"; }
fixture='?'
if tour_clipboard_length selection; then exit 1; fi
fixture=$'one\\ntwo\\n'
tour_clipboard_length selection
"""
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(['bash', '-ec', command, 'test', source, folder], check=True)
            self.assertEqual(int((Path(folder) / 'selection-length.txt').read_text()), 8)

    def test_selection_and_list_cases_are_in_both_default_plans(self):
        cases = {'text-area': 'text-area-select-all-keeps-view',
                 'text-area-grow': 'text-area-grow-drag-keeps-parent',
                 'data-table': 'data-table-selection-open',
                 'virtual-list': 'virtual-list-chat-follow'}
        plan = {f['slug']: f for f in features.selected_features((features.REPO / 'features.txt').read_text())}
        for slug, case in cases.items():
            feature = plan[slug]
            for system in features.SYSTEMS:
                self.assertIn(case, feature['cases'][system])
            self.assertTrue(feature['runner'][case]['steps'])
            self.assertNotIn('yard_ui', feature['lifecycle_trace_targets'])

    def test_atspi_frame_retries_with_new_native_bounds_and_retains_rejected_image(self):
        frame = module('atspi_frame')
        with tempfile.TemporaryDirectory() as temporary:
            shot = Path(temporary) / 'phase.png'
            states = iter(['old bounds', 'new bounds'])
            seen = []
            def capture(path, budget):
                self.assertGreater(budget, 0)
                path.write_text('stale' if not seen else 'ready')
            def validate(state, path, budget):
                seen.append(state)
                self.assertLessEqual(budget, 1)
                self.assertEqual(path.read_text(), 'ready')
            result = frame.observe_frame(lambda: next(states), capture, validate, shot,
                                         deadline=time.monotonic() + 1, phase='phase', interval=0)
            self.assertEqual(result, 'new bounds')
            self.assertEqual(seen, ['old bounds', 'new bounds'])
            self.assertEqual(shot.read_text(), 'ready')
            self.assertEqual(shot.with_name('phase-before-frame.png').read_text(), 'stale')

    def test_atspi_frame_never_accepts_missing_or_forbidden_text_at_deadline(self):
        frame = module('atspi_frame')
        for error in ('Quill missing', 'Forbidden Linus still drawn'):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as temporary:
                shot = Path(temporary) / 'phase.png'
                with self.assertRaisesRegex(AssertionError, 'Screenshot stayed behind the accessibility tree'):
                    frame.observe_frame(lambda: None, lambda path, budget: path.write_text('stale'),
                                        lambda *args: self.fail(error), shot,
                                        deadline=time.monotonic() + .02, phase='phase')
                self.assertEqual(shot.read_text(), 'stale')
                self.assertEqual(shot.with_name('phase-before-frame.png').read_text(), 'stale')

    def test_atspi_frame_cli_recaptures_and_keeps_ocr_arguments(self):
        frame = Path(__file__).with_name('atspi_frame.py')
        with tempfile.TemporaryDirectory() as temporary:
            shot = Path(temporary) / 'phase.png'
            count = Path(temporary) / 'count'
            capture = ('from pathlib import Path; import sys; p=Path(sys.argv[1]); '
                       'c=Path(sys.argv[2]); n=int(c.read_text())+1 if c.exists() else 1; '
                       'c.write_text(str(n)); p.write_text("stale" if n==1 else "Quill Vesper")')
            check = ('from pathlib import Path; import sys; '
                     'assert sys.argv[2:]==["--present","Quill","--present","Vesper"]; '
                     'assert Path(sys.argv[1]).read_text()=="Quill Vesper"')
            command = [sys.executable, str(frame), '--shot', str(shot), '--timeout', '3', '--',
                       sys.executable, '-c', capture, str(shot), str(count), '--check',
                       sys.executable, '-c', check, str(shot), '--present', 'Quill', '--present', 'Vesper']
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(count.read_text(), '2')
            self.assertEqual(shot.with_name('phase-before-frame.png').read_text(), 'stale')

    def test_all_shell_atspi_ocr_uses_shared_frame_retry(self):
        root = Path(__file__).resolve().parents[1]
        for slug in ('text-area', 'context-menu', 'app-menu-bar', 'form-controls'):
            source = (root / f'features/{slug}/linux.sh').read_text()
            self.assertIn('atspi_frame_ocr ' + slug, source)
            self.assertNotRegex(source, r'\b(?:ta|cm|amb|fc)_check ocr tesseract')
        shared = (root / 'scripts/linux.sh').read_text()
        self.assertIn('"$scripts/atspi_frame.py" --shot "$image" --timeout 8', shared)
        self.assertIn('"${crop_args[@]}" --out "$image" "${native_args[@]}" --check', shared)

    def test_windows_clipboard_waits_for_sequence_before_reading_and_never_polls_text(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'scripts/windows.ps1').read_text(encoding='utf-8-sig')
        helper = source.split('function Read-YardClipboard(', 1)[1].split('\nfunction ', 1)[0]
        self.assertIn('public static extern uint GetClipboardSequenceNumber()', source)
        self.assertLess(helper.index('$before = [DesktopInput]::GetClipboardSequenceNumber()'), helper.index('& $Copy'))
        self.assertLess(helper.index('& $Copy'), helper.index("Wait-Observation 'YARD clipboard sequence change'"))
        self.assertLess(helper.index('GetClipboardSequenceNumber() -ne $before'), helper.index('Clipboard]::GetText()'))
        self.assertEqual(helper.count('Clipboard]::GetText()'), 1)
        self.assertIn('$attempt -lt 5', helper)
        self.assertIn('catch [System.Runtime.InteropServices.ExternalException]', helper)
        self.assertIn('if ($attempt -eq 4) { throw }', helper)
        for path in (root / 'features').glob('*/windows.ps1'):
            feature = path.read_text(encoding='utf-8-sig')
            self.assertNotRegex(feature, r'Clipboard\]::GetText|Get-Clipboard|GetClipboardData', path.as_posix())

    @unittest.skipUnless(shutil.which('pwsh'), 'PowerShell is unavailable on this host')
    def test_windows_clipboard_protocol_with_delayed_copy_and_busy_read(self):
        source = (Path(__file__).parent / 'windows.ps1').read_text(encoding='utf-8-sig')
        helper = 'function Read-YardClipboard(' + source.split('function Read-YardClipboard(', 1)[1].split('\nfunction ', 1)[0]
        # Execute the actual function with fake native calls. Fail if GetText
        # happens before ownership changes, or if Copy is triggered twice.
        helper = helper.replace('[DesktopInput]::GetClipboardSequenceNumber()', '(Get-TestSequence)')
        helper = helper.replace('[Windows.Forms.Clipboard]::GetText()', '(Get-TestClipboard)')
        wait = 'function Wait-Observation(' + source.split('function Wait-Observation(', 1)[1].split('\nfunction ', 1)[0]
        wait = wait.replace('[System.Windows.Forms.Application]::DoEvents()', '')
        test = '''
$script:sequence=3; $script:copies=0; $script:polls=0; $script:reads=0
function Get-TestSequence {
    if ($script:copies -eq 1) {
        $script:polls++
        if ($script:polls -eq 3) { $script:sequence=4 }
    }
    return $script:sequence
}
function Get-TestClipboard {
    if ($script:sequence -ne 4) { throw 'Premature clipboard read' }
    $script:reads++
    if ($script:reads -eq 1) { throw [System.Runtime.InteropServices.ExternalException]::new('busy') }
    return 'copied'
}
$value=Read-YardClipboard { $script:copies++ }
if ($value -cne 'copied' -or $script:copies -ne 1 -or $script:reads -ne 2) { throw 'Invalid clipboard protocol' }
'''
        result = subprocess.run(['pwsh', '-NoProfile', '-Command', wait + helper + test], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_yard_window_enumeration_is_class_aware_without_narrowing_dialogs(self):
        root = Path(__file__).resolve().parents[1]
        source = (root/'scripts/windows.ps1').read_text(encoding='utf-8-sig')
        native = source.split('public static IntPtr[] TopLevelWindowsOfClass',1)[1].split('public static void TryForeground',1)[0]
        self.assertIn('String.IsNullOrEmpty(className)',native)
        self.assertIn('owner == processId && IsWindowVisible(window)',native)
        self.assertIn('String.Equals(GetWindowClassName(window), className, StringComparison.Ordinal)',native)
        start = source.split('function Start-Yard(',1)[1].split('function Stop-TestProcess',1)[0]
        self.assertIn("FindWindow($processId, 'Zed::Window', '')",start)
        self.assertIn("GetWindowClassName($window) -ceq 'Zed::Window'",start)
        self.assertLess(start.index("GetWindowClassName($handle) -cne 'Zed::Window'"),start.index('$script:yardHandle = $handle'))
        for slug in ('app-menu-bar','ui-design-rules'):
            text = (root/f'features/{slug}/windows.ps1').read_text(encoding='utf-8-sig')
            self.assertIn("TopLevelWindowsOfClass([uint32]$script:app.Id, 'Zed::Window')",text)
        # These already require the GPUI class while selecting a YARD window.
        for slug in ('app-menu-bar','close-guard'):
            text = (root/f'features/{slug}/windows.ps1').read_text(encoding='utf-8-sig')
            self.assertRegex(text,r"Current.ClassName -c?eq 'Zed::Window'")
        for slug in ('close-guard','prompt-and-close-guard'):
            text = (root/f'features/{slug}/windows.ps1').read_text(encoding='utf-8-sig')
            self.assertIn('$dialogHandle -notin [DesktopInput]::TopLevelWindows($processId)',text)
        external = (root/'features/external-open/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('::TopLevelWindows($ProcessId)',external)
        self.assertIn('::TopLevelWindows($process.Id)',external)
        self.assertIn('::TopLevelWindows($shell.Id)',source)

    def test_console_minimization_has_no_process_tree_or_json_array_dependency(self):
        source = (Path(__file__).parent / 'windows.ps1').read_text(encoding='utf-8-sig')
        wrapper = source.split('function Minimize-HarnessConsole(',1)[1].split('function Focus-Window',1)[0]
        self.assertIn('[DesktopInput]::MinimizeHarnessConsoles($Target)',wrapper)
        for forbidden in ('ConvertFrom-Json', 'Get-CimInstance', 'console-hosts.py', '$owners'):
            self.assertNotIn(forbidden,wrapper)
        self.assertIn('if ($count -gt 0)',wrapper)
        self.assertEqual(wrapper.count('Driver-Log'),1)
        self.assertIn('Minimized $count runner console window(s).',wrapper)
        self.assertFalse((Path(__file__).parent / 'console-hosts.py').exists())

    def test_windows_minimizes_only_harness_hosts_and_alt_release_is_single_pair(self):
        source = (Path(__file__).parent / 'windows.ps1').read_text(encoding='utf-8-sig')
        native = source.split('public static int MinimizeHarnessConsoles',1)[1].split('public static void TryForegroundWithAlt',1)[0]
        for check in ('window == target', '!IsWindowVisible(window)', 'IsIconic(window)',
                      '"ConsoleWindowClass"', '"CASCADIA_HOSTING_WINDOW_CLASS"',
                      'nameOfProcess != "conhost"', 'nameOfProcess != "openconsole"', 'nameOfProcess != "windowsterminal"',
                      'process.SessionId != session', 'GetCurrentProcess()'):
            self.assertIn(check,native)
        self.assertNotIn('allowed',native)
        self.assertNotIn('ParentProcessId',native)
        self.assertIn('ShowWindowAsync(window, 6)',native)
        self.assertNotIn('ShowWindowAsync(window, 9)',native)
        start = source.split('function Start-Yard(',1)[1].split('function Stop-TestProcess',1)[0]
        self.assertLess(start.index('Minimize-HarnessConsole'),start.index('Start-Process $binary'))
        focus = source.split('function Focus-Window(',1)[1].split('function Driver-Log',1)[0]
        self.assertIn('Minimize-HarnessConsole $Handle',focus)
        self.assertIn('::TryForegroundWithAlt($Handle)',focus)
        self.assertLess(focus.index('$focusState = @{ AltReleased = $false }'),focus.index('for ($attempt'))
        self.assertIn('if (-not $focusState.AltReleased)',focus)
        self.assertIn('$focusState.AltReleased = $true',focus)
        alt = source.split('public static void TryForegroundWithAlt',1)[1].split('public static void RaiseForFocus',1)[0]
        self.assertEqual(alt.count('Key = 0x12'),2)
        self.assertIn('Key = 0x12, Flags = 2',alt)
        self.assertIn('SendKeyboardInput(2, new KeyboardPacket[] { down, up }, size)',alt)
        self.assertIn('SendKeyboardInput(1, new KeyboardPacket[] { up }, size)',alt)
        self.assertLess(alt.index('SendKeyboardInput(2,'),alt.index('SetForegroundWindow(window)'))
        self.assertNotIn('keybd_event',alt)

    def test_windows_focus_retries_foreground_with_bounded_verified_fallback(self):
        source = (Path(__file__).parent / 'windows.ps1').read_text(encoding='utf-8-sig')
        focus = source.split('function Focus-Window([IntPtr]$Handle) {', 1)[1].split('\nfunction Driver-Log', 1)[0]
        predicate = focus.split('Wait-Observation "foreground window $Handle" {', 1)[1]
        self.assertIn('[DesktopInput]::TryForeground($Handle)', predicate)
        self.assertIn('$clock.Elapsed.TotalSeconds -lt 10', focus)
        self.assertIn('[Math]::Min(4, [Math]::Ceiling(10 - $clock.Elapsed.TotalSeconds))', focus)
        self.assertIn('$attempt -lt 3', focus)
        self.assertIn('$state.FallbackTried = $true', predicate)
        self.assertLess(predicate.index('::RaiseForFocus($Handle)'), predicate.index('::TryClickFocusTitle($Handle)'))
        self.assertIn('return [DesktopInput]::GetForegroundWindow() -eq $Handle', predicate)
        self.assertNotIn('[DesktopInput]::Click(', focus)
        self.assertNotIn('SendWait', focus)
        self.assertIn("-notlike 'Timed out observing foreground window *'", focus)

    def test_windows_console_minimization_logs_details_and_settles_foreground(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / 'scripts/windows.ps1').read_text(encoding='utf-8-sig')
        native = source.split('public static int MinimizeHarnessConsoles', 1)[1].split('public static void TryForegroundWithAlt', 1)[0]
        for token in ('LastMinimizedConsoles.Clear()', 'ConsoleMinimizeCounts.TryGetValue', 'className', 'nameOfProcess', 'count={3}'):
            self.assertIn(token, native)
        wrapper = source.split('function Minimize-HarnessConsole(', 1)[1].split('function Focus-Window', 1)[0]
        self.assertIn('$script:lastMinimizedConsoleCount = $count', wrapper)
        self.assertIn('[DesktopInput]::TakeMinimizedConsoleDetails()', wrapper)
        focus = source.split('function Focus-Window([IntPtr]$Handle) {', 1)[1].split('\nfunction Driver-Log', 1)[0]
        predicate = focus.split('Wait-Observation "foreground window $Handle" {', 1)[1]
        self.assertIn('$script:settledForegroundHandle -ne $Handle', focus)
        self.assertIn('$settle.Timer.Reset()', predicate)
        self.assertIn('$settle.Timer.Restart()', predicate)
        self.assertIn('ElapsedMilliseconds -ge 500', predicate)
        self.assertIn('$script:settledForegroundHandle = $Handle', focus)
        capture = source.split('function Capture(', 1)[1].split('\nfunction Click-YardVisibleLabel', 1)[0]
        self.assertIn("if ($Name -ne 'failure')", capture)
        self.assertIn('Minimize-HarnessConsole $target', capture)
        tour = (root / 'scripts/tour-case.ps1').read_text(encoding='utf-8-sig')
        self.assertGreaterEqual(tour.count('Minimize-HarnessConsole $script:yardHandle'), 3)

    def test_windows_focus_click_requires_target_hit_and_never_resizes_windows(self):
        source = (Path(__file__).parent / 'windows.ps1').read_text(encoding='utf-8-sig')
        raise_window = source.split('public static void RaiseForFocus(IntPtr window) {', 1)[1].split('public static bool TryClickFocusTitle', 1)[0]
        self.assertIn('if (IsIconic(window)) ShowWindowAsync(window, 9)', raise_window)
        self.assertIn('SetWindowPos(window, IntPtr.Zero, 0, 0, 0, 0, 0x4053)', raise_window)
        # NOMOVE/NOSIZE/NOACTIVATE/SHOWWINDOW/ASYNCWINDOWPOS keep the
        # target's bounds and avoid blocking on its event thread.
        flags = 0x4053
        self.assertEqual(flags, 0x0001 | 0x0002 | 0x0010 | 0x0040 | 0x4000)
        self.assertNotIn('MoveWindow(', raise_window)
        click = source.split('public static bool TryClickFocusTitle(IntPtr window) {', 1)[1].split('public static void ClickNativeButton', 1)[0]
        self.assertEqual(click.count('WindowFromPoint('), 2)
        self.assertLess(click.index('WindowFromPoint('), click.index('SetCursorPos(x, y)'))
        self.assertIn('hit == IntPtr.Zero || (hit != window && GetAncestor(hit, 2) != window)) continue', click)
        self.assertIn('hit != window && (hit == IntPtr.Zero || GetAncestor(hit, 2) != window)) continue', click)
        self.assertLess(click.rindex('WindowFromPoint('), click.index('ClickWithSendInput(x, y)'))
        self.assertIn('return false;', click)

    def test_startup_safety_commands_have_supported_features_and_all_targets(self):
        startup = module('startup-tests')
        linux = startup.commands('core', 'linux')
        windows = startup.commands('core', 'win32')
        expected = [
            ['-p', 'yard_shell', '--features', 'test-support', '--test', 'profile_lock_retry'],
            ['-p', 'yard_paths', '--test', 'profile_lock', '--test', 'write_atomic_mode'],
            ['-p', 'yard_settings', '--test', 'write_symlink'],
            ['-p', 'yard_app', '--features', 'test-support', '--test', 'open_file_limit', '--test', 'startup_limits'],
            ['-p', 'yard', '--test', 'profile_lock_process', '--test', 'profile_lock_refusal_panic_logging', '--test', 'open_file_limit_logging'],
        ]
        self.assertEqual(linux, [['cargo', 'test', '--locked', *args] for args in expected])
        self.assertEqual(windows[1], ['cargo', 'test', '--locked', '-p', 'yard_shell', '--features', 'test-support', '--lib', 'instance::'])
        self.assertEqual(windows[:1] + windows[2:], linux)
        for system in ('linux', 'win32'):
            self.assertEqual(startup.commands('desktop', system), [
                ['cargo', 'test', '--locked', '-p', 'yard', '--test', 'profile_lock_process', '--', '--include-ignored']])
        for command in linux + windows:
            self.assertLessEqual(command.count('--test'), 10)

    def test_startup_safety_failures_continue_and_are_logged_without_changing_cache(self):
        startup = module('startup-tests')
        with tempfile.TemporaryDirectory() as temporary:
            for phase, system, status, count in (
                ('core', 'linux', 0, 5), ('core', 'win32', 0, 6),
                ('core', 'linux', 42, 5), ('desktop', 'linux', 43, 1),
            ):
                with self.subTest(phase=phase, system=system, status=status), \
                     patch.dict(os.environ, RESULTS=temporary), \
                     patch.object(startup.subprocess, 'Popen') as launch:
                    process = launch.return_value.__enter__.return_value
                    process.wait.return_value = status
                    def write_output(*args, **kwargs):
                        kwargs['stdout'].write('fake test output\n')
                        kwargs['stdout'].flush()
                        return launch.return_value
                    launch.side_effect = write_output
                    self.assertEqual(startup.run(phase, system), status)
                    self.assertEqual(launch.call_count, count)
                    log = (Path(temporary) / f'startup-tests-{phase}.log').read_text()
                    self.assertIn('fake test output', log)
                    for call in launch.call_args_list:
                        self.assertNotIn('env', call.kwargs)
                        self.assertNotIn('cwd', call.kwargs)

    def test_startup_tests_unconditionally_gate_both_jobs_and_use_live_desktops(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / '.github/workflows/runner-tests.yml').read_text()
        for job in ('linux', 'windows'):
            section = workflow.split(f'\n  {job}:', 1)[1]
            section = section.split('\n  windows:', 1)[0].split('\n  record:', 1)[0]
            build = section.index('- name: Build pinned YARD for startup checks')
            tests = section.index('- name: Test startup and profile safety')
            tours = section.index('- name: Run tours')
            self.assertLess(build, tests)
            self.assertLess(tests, tours)
            self.assertNotIn('if:', section[build:tests])
            core = section[tests:section.index('\n      - name:', tests + 1)]
            self.assertNotIn('if:', core)
            self.assertIn('working-directory: yard', core)
            self.assertIn('scripts/startup-tests.py core', core)
            self.assertNotIn('continue-on-error', core)
        linux = (root / 'scripts/linux.sh').read_text()
        self.assertLess(linux.index('wait_until 15 wm_ready'), linux.index('"$scripts/startup-tests.py" desktop'))
        self.assertLess(linux.index('"$scripts/startup-tests.py" desktop'), linux.index('while read -r -a feature;'))
        windows = (root / 'scripts/windows.ps1').read_text()
        desktop = windows.index('(Join-Path $PSScriptRoot startup-tests.py) desktop')
        self.assertLess(desktop, windows.index('foreach ($feature in $plan)'))
        self.assertIn('if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }', windows[desktop:])

    def test_all_manifests_and_readme_use_round22_pin(self):
        root = Path(__file__).resolve().parents[1]
        pin = "f1634e30f8105c97959d2188b8b17f71fc608090"
        manifests = list((root / "features").glob("*/feature.json"))
        self.assertGreater(len(manifests), 60)
        for path in manifests:
            with self.subTest(feature=path.parent.name):
                self.assertEqual(json.loads(path.read_text())["commit"], pin)
        self.assertIn(pin, (root / "README.md").read_text())

    def test_settings_renamed_field_selection(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/runner-tests.yml").read_text()
        default = next(line.split("default: ", 1)[1] for line in workflow.splitlines()
                       if line.strip().startswith("default: "))
        slug = "settings-renamed-field"
        for selection in (default, (root / "features.txt").read_text().strip()):
            self.assertEqual(selection.split(",").count(slug), 1)
        feature, = features.selected_features(slug)
        self.assertEqual(feature["tour"], "SETTINGS_TOUR")
        self.assertEqual(feature["cases"], {"linux": ["renamed-field"], "windows": ["renamed-field"]})
        self.assertEqual(feature["runner"]["renamed-field"]["value"], "write")
        self.assertTrue(feature["check_trace_errors"])
        catalog = json.loads((root / "features/tour-tabs/catalog.json").read_text())
        tour = next(t for t in catalog["tours"] if t["variable"] == feature["tour"])
        self.assertIn("write", tour["cases"])

    def test_linux_clipboard_manager_timeout_is_exact_environment_warning(self):
        report = module('results')
        logs = self.home / 'clipboard-exit' / 'home' / 'logs'
        logs.mkdir(parents=True)
        target = 'gpui_platform_linux::linux::x11::clipboard'
        message = ('Could not hand the clipboard contents over to the clipboard manager. '
                   'The request timed out.')
        variants = (
            ('linux', target, message, 'WARN', False),
            ('windows', target, message, 'WARN', True),
            ('linux', 'yard_ui::clipboard', message, 'WARN', True),
            ('linux', target + '::other', message, 'WARN', True),
            ('linux', target, message + ' extra', 'WARN', True),
            ('linux', target, 'Unknown clipboard warning', 'WARN', True),
            ('linux', target, message, 'ERROR', True),
        )
        # Exercise diagnostic and lifecycle matching independently as well as
        # together, so neither path can hide a warning from the other stream.
        for system, source, text, level, failed in variants:
            for stream in ('both', 'diagnostic', 'lifecycle'):
                with self.subTest(system=system, source=source, text=text, level=level, stream=stream):
                    rows = [dict(kind='group-start', id=1, name='app-running', fields={})]
                    if stream != 'diagnostic':
                        rows.append(dict(kind='line', group=1, level=level,
                                         target=source, message=text, fields={}))
                    (logs / 'lifecycle.jsonl').write_text(
                        ''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
                    log = '2026-12-22T00:00:00+00:00 INFO [yard_log::diagnostic_log] yard starting\n'
                    if stream != 'lifecycle':
                        log += f'2026-12-22T00:00:01+00:00 {level} [{source}] {text}\n'
                    (logs / 'yard.log').write_text(log, encoding='utf-8')
                    with patch.object(report, 'ROOT', self.home):
                        detail, actual_failed, environment, restarts, _ = report.diagnostic_check(
                            'clipboard-exit', system, None, (), check_trace_errors=True,
                            check_warnings=True)
                    self.assertEqual(actual_failed, failed, detail)
                    self.assertEqual(environment, 0)  # WARN is not an environment ERROR.
                    self.assertEqual(restarts, 0)

    def test_linux_client_unknown_connection_only_after_last_completed_close(self):
        report=module('results')
        logs=self.home/'client-close'/'home'/'logs';logs.mkdir(parents=True)
        for mutation in ('valid','before-close-end','another-window','no-shutdown','wrong-message'):
            error=dict(kind='line',t=4_000_000,group=2,level='ERROR',target='gpui_platform_linux::linux::x11::client',message='Unknown connection error',fields={})
            rows=[dict(kind='group-start',t=0,id=1,name='window-open',fields={}),
                  dict(kind='group-start',t=1_000_000,id=2,name='app-shutdown',fields={}),
                  dict(kind='group-start',t=2_000_000,id=3,name='window-close',fields={'window':4294967297}),
                  dict(kind='group-end',t=3_000_000,id=3,outcome='success'),error,
                  dict(kind='run-end',t=5_000_000)]
            if mutation=='before-close-end':
                error['t']=2_500_000
                rows[3],rows[4]=rows[4],rows[3]
            if mutation=='another-window':rows.insert(1,dict(kind='group-start',t=1,id=4,name='window-open',fields={}))
            if mutation=='no-shutdown':rows[1]['name']='app-running'
            if mutation=='wrong-message':error['message'] += ' extra'
            (logs/'lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
            (logs/'yard.log').write_text('2026-12-18T00:00:00+00:00 INFO [yard_log::diagnostic_log] yard 0.1.0 starting\n'
                +'2026-12-18T00:00:04+00:00 ERROR [crates/gpui_platform_linux/src/linux/x11/client.rs:2114] '+error['message']+'\n',encoding='utf-8')
            with patch.object(report,'ROOT',self.home):
                detail,failed,*_=report.diagnostic_check('client-close','linux',None,(),check_trace_errors=True)
            self.assertEqual(failed,mutation!='valid',detail)

    def test_linux_disconnect_requires_exact_message_adjacent_shutdown(self):
        report = module('results')
        case = self.home / 'close' / 'home' / 'logs'
        case.mkdir(parents=True)
        message = 'other error during loop operation: Unknown connection error'
        for mutation in ('valid','wrong-message','no-shutdown','too-early'):
            rows = [dict(kind='group-start',t=0,id=1,name='app-running',fields={}),
                    dict(kind='line',t=2_000_000,group=1,level='ERROR',target='gpui_platform_linux::linux::platform',message=message,fields={}),
                    dict(kind='group-start',t=2_000_100,id=2,name='app-shutdown',fields={}),
                    dict(kind='run-end',t=3_000_000)]
            if mutation=='wrong-message':rows[1]['message'] += ' unexpected'
            if mutation=='no-shutdown':rows.pop(2)
            if mutation=='too-early':rows[1]['t']=1
            (case/'lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
            (case/'yard.log').write_text('2026-12-18T00:00:00+00:00 INFO [yard_log::diagnostic_log] yard 0.1.0 starting\n'
                +'2026-12-18T00:00:03+00:00 ERROR [crates/gpui_platform_linux/src/linux/platform.rs:654] '+rows[1]['message']+'\n',encoding='utf-8')
            with patch.object(report,'ROOT',self.home):
                detail,failed,*_=report.diagnostic_check('close','linux',None,(),check_trace_errors=True)
            self.assertEqual(failed,mutation!='valid',detail)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        (self.home / 'logs').mkdir()
        self.results_env = patch.dict(os.environ, RESULTS=str(self.home))
        self.results_env.start()
        self.addCleanup(self.results_env.stop)

    def trace(self, fields):
        rows = [dict(kind='group-start', id=1, name='pdf-export', fields={}),
                dict(kind='line', group=1, level='DEBUG', fields=fields)]
        (self.home / 'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))

    def test_managed_card_uses_adapter_roles_and_names(self):
        status = "Automatic updates off by policy; updater did not start."
        for heading_role, text_role in (("heading", "status bar"),
                                        ("ControlType.Text", "ControlType.StatusBar")):
            with self.subTest(adapter=heading_role, text=text_role):
                title = dict(name="Managed configuration", role=heading_role, children=[])
                result = dict(name=status, role=text_role, children=[])
                root = dict(name="", children=[title, result])
                managed.tree_check(root, "updates", "card", {})
                # Descriptions, values, wrong roles and absent nodes cannot stand in
                # for the title/status announced by the real adapter.
                for node in (title, result):
                    name = node["name"]
                    node.update(name="", description=name, value=name)
                    with self.assertRaises(AssertionError):
                        managed.tree_check(root, "updates", "card", {})
                    node["name"] = name
                    role = node["role"]
                    node["role"] = "button"
                    with self.assertRaises(AssertionError):
                        managed.tree_check(root, "updates", "card", {})
                    node["role"] = role
                # The named main landmark is distinct from its title heading.
                title['role'] = 'landmark' if heading_role == 'heading' else 'ControlType.Group'
                with self.assertRaisesRegex(AssertionError, 'Missing accessible card title'):
                    managed.tree_check(root, "updates", "card", {})
                title['role'] = heading_role
                root["children"].remove(result)
                with self.assertRaises(AssertionError):
                    managed.tree_check(root, "updates", "card", {})

    def test_managed_status_required_for_every_case(self):
        policies = {'ProxyUrl': 'http://policy-proxy.invalid:8473'}
        for role, heading in (('status bar', 'heading'), ('ControlType.StatusBar', 'ControlType.Text')):
            for case, view, text in (
                ('invalid', 'card', 'Refused: ThemeMode. Unknown names: 1. Applied: AutomaticUpdates, ProxyUrl.'),
                ('locked', 'card', 'theme: dark (' + managed.MANAGED + '); network: ' + policies['ProxyUrl'] + ' (' + managed.MANAGED + ')'),
                ('locked', 'refusal', 'theme: dark (' + managed.MANAGED + '); network: ' + policies['ProxyUrl'] + ' (' + managed.MANAGED + '). ' + managed.MANAGED),
            ):
                with self.subTest(role=role, case=case, view=view):
                    status = dict(name=text, role=role, children=[])
                    root = dict(children=[dict(name='Managed configuration', role=heading, children=[]), status])
                    managed.tree_check(root, case, view, policies)
                    status['name'] = ''
                    status['value'] = status['description'] = text
                    with self.assertRaises(AssertionError):
                        managed.tree_check(root, case, view, policies)

    def test_managed_linux_unexposed_value_is_a_finding_and_never_passes(self):
        row = dict(name='Mode', role='panel', description=managed.MANAGED, value='',
                   editable=False, action=False, children=[])
        root = dict(name='', description='', children=[row])
        with self.assertRaisesRegex(AssertionError, 'YARD finding:.*not exposed over AT-SPI'):
            managed.tree_check(root, 'locked', 'Appearance', {})
        for role in ('ControlType.Group', 'button'):
            row['role'] = role
            with self.assertRaisesRegex(AssertionError, 'Missing or ambiguous managed value Label child'):
                managed.tree_check(root, 'locked', 'Appearance', {})

    def test_managed_report_labels_observed_value_finding_and_keeps_other_failures(self):
        path = Path(__file__).parents[1] / 'features/managed-config/report.py'
        spec = importlib.util.spec_from_file_location('managed_report', path)
        report_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report_module)
        directory = self.home / 'managed-config-locked'
        directory.mkdir()
        snapshot = directory / 'Appearance.json'
        row = dict(name='Mode', role='panel', description=managed.MANAGED, value='', children=[])
        report = SimpleNamespace(ROOT=self.home, read_case=lambda name, os_name: dict(
            case=name, status='FAIL', detail='Unexpected diagnostic ERROR', evidence=[]))
        feature = {'cases': {'linux': ['managed-config-locked'], 'windows': ['managed-config-locked']}}
        for content, finding in ((json.dumps(row), True), ('{', False),
                                 (json.dumps(dict(row, value='Dark')), False)):
            snapshot.write_text(content)
            result = report_module.rows(report, feature, 'linux')[0]
            self.assertEqual(result['status'], 'FAIL')
            self.assertIn('Unexpected diagnostic ERROR', result['detail'])
            self.assertEqual('YARD finding:' in result['detail'], finding)
        snapshot.write_text(json.dumps(row))
        self.assertNotIn('YARD finding:', report_module.rows(report, feature, 'windows')[0]['detail'])

    def test_managed_load_rejects_missing_duplicate_warning_and_leaks_anywhere(self):
        policies = {'ThemeMode': 'INVALID_TOUR_VALUE', 'UNKNOWN_TOUR_NAME_CANARY': True,
                    'ProxyUrl': 'http://managed-tour-proxy.internal:8473', 'AutomaticUpdates': False}
        warning = dict(kind='line', group=1, level='WARN',
                       message='managed-config-load outcome=entries-refused accepted=2 refused=2', fields={})
        base = [dict(kind='group-start', id=1, name='managed-config-load', fields={'source':'file'}),
                dict(kind='line', group=1, level='DEBUG', target='yard_settings', message='',
                     fields=dict(accepted=2, refused=2, outcome='loaded')),
                warning]
        diagnostic = 'WARN [yard_settings] managed-config-load outcome=entries-refused accepted=2 refused=2\n'
        for scenario in ('valid', 'no-warning', 'duplicate-warning', 'diagnostic-duplicate',
                         'diagnostic-missing', 'wrong-count', 'wrong-warning-count',
                         'wrong-warning-group', 'structured-warning', 'extra-warning-fields', 'wrong-warning-case', 'leak-other-group', 'diagnostic-leak', 'error'):
            with self.subTest(scenario=scenario):
                rows = json.loads(json.dumps(base))
                log = diagnostic
                if scenario == 'no-warning': rows.pop()
                if scenario == 'duplicate-warning': rows.append(warning)
                if scenario == 'diagnostic-duplicate': log *= 2
                if scenario == 'diagnostic-missing': log = ''
                if scenario == 'wrong-warning-count': rows[2]['message'] = warning['message'].replace('accepted=2', 'accepted=1')
                if scenario == 'wrong-warning-group': rows[2]['group'] = 99
                if scenario == 'extra-warning-fields': rows[2]['fields'] = dict(accepted=2)
                if scenario == 'structured-warning': rows[2].update(message='', fields=dict(accepted=2, refused=2, outcome='entries-refused'))
                if scenario == 'wrong-warning-case': rows[2]['message'] = warning['message'].upper()
                if scenario == 'wrong-count': rows[1]['fields']['accepted'] = 0
                if scenario == 'leak-other-group': rows.append(dict(kind='line', group=99, message='UNKNOWN_TOUR_NAME_CANARY'))
                if scenario == 'diagnostic-leak': log += 'DEBUG managed-tour-proxy.internal\n'
                if scenario == 'error': log += '2026-12-13T00:00:00Z ERROR [fixture] unexpected\n'
                (self.home / 'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
                (self.home / 'logs/yard.log').write_text(log)
                if scenario == 'valid': managed.logs_check(self.home, 'invalid', policies)
                else:
                    with self.assertRaises(AssertionError): managed.logs_check(self.home, 'invalid', policies)

    def test_managed_row_requires_lock_and_rejects_edit_reset_and_disabled_sibling(self):
        def node(name='', **kw):
            return dict(name=name, description='', value='', editable=False,
                        enabled=True, action=False, children=[], **kw)
        root = node()
        row = node('Mode')
        row.update(description=managed.MANAGED, value='', children=[node('Dark', role='label')])
        sibling = node('UI font size')
        sibling['editable'] = True
        root['children'] = [row, sibling]
        managed.tree_check(root, 'locked', 'Appearance', {})
        for key, value in (('action', True), ('description', '')):
            saved = row[key]
            row[key] = value
            with self.assertRaises(AssertionError): managed.tree_check(root, 'locked', 'Appearance', {})
            row[key] = saved
        row['children'] = [node('Reset Mode')]
        with self.assertRaises(AssertionError): managed.tree_check(root, 'locked', 'Appearance', {})
        row['children'] = [node('Dark', role='label')]
        sibling['enabled'] = False
        with self.assertRaises(AssertionError): managed.tree_check(root, 'locked', 'Appearance', {})

    def test_managed_logs_scope_warnings_and_scan_values_instead_of_field_names(self):
        home = self.home / "case" / "home"
        (home / "logs").mkdir(parents=True)
        for case, accepted, refused in (('locked', 2, 0), ('invalid', 2, 2), ('updates', 1, 0)):
            policies = {'ProxyUrl': 'http://policy-proxy.invalid:8473', 'ThemeMode': 'POLICY_VALUE_CANARY',
                        'UNKNOWN_POLICY_CANARY': True}
            rows = [dict(kind='group-start', id=1, name='managed-config-load', fields={'source': 'file'}),
                    dict(kind='line', group=1, level='DEBUG', target='yard_settings', message='',
                         fields=dict(accepted=accepted, refused=refused, outcome='loaded')),
                    dict(kind='group-start', id=2, name='http-configure', fields={'proxy': 'managed'}),
                    dict(kind='line', group=2, level='WARN', target='yard_shell::system_events',
                         message='system events: network unavailable', fields={})]
            log = '2026-12-13T00:00:00Z WARN [yard_shell::system_events] system events: network unavailable\n'
            if case == 'invalid':
                message = 'managed-config-load outcome=entries-refused accepted=2 refused=2'
                rows.append(dict(kind='line', group=1, level='WARN', target='yard_settings', message=message, fields={}))
                log += '2026-12-13T00:00:00Z WARN [yard_settings] ' + message + '\n'
            trace = home / 'logs/lifecycle.jsonl'
            diagnostic = home / 'logs/yard.log'
            original = ''.join(json.dumps(r) + '\n' for r in rows)
            trace.write_text(original)
            diagnostic.write_text(log)
            with self.subTest(case=case, scenario='classification-and-unrelated-warning'):
                managed.logs_check(home, case, policies)
            # The same bytes remain private in every stream, regardless of key
            # names or whether they appear outside the policy-load group.
            for marker in (policies['ProxyUrl'], 'policy-proxy.invalid', policies['ThemeMode'], 'UNKNOWN_POLICY_CANARY'):
                for destination in ('trace', 'diagnostic', 'stdout', 'stderr'):
                    with self.subTest(case=case, marker=marker, destination=destination):
                        path = {'trace': trace, 'diagnostic': diagnostic,
                                'stdout': home.parent / 'stdout.log',
                                'stderr': home.parent / 'stderr.log'}[destination]
                        if destination == 'trace':
                            path.write_text(original + json.dumps(dict(kind='group-start', id=3,
                                name='other', fields={'proxy': marker})) + '\n')
                        else:
                            path.write_text((log if destination == 'diagnostic' else '') + marker + '\n')
                        with self.assertRaisesRegex(AssertionError, 'Policy content leaked'):
                            managed.logs_check(home, case, policies)
                        if destination == 'trace': path.write_text(original)
                        elif destination == 'diagnostic': path.write_text(log)
                        else: path.unlink()

    def test_managed_theme_element_id_is_safe_but_policy_values_are_private(self):
        policies = {'ThemeMode': 'dark', 'ProxyUrl': 'http://managed-tour-proxy.internal:8473'}
        rows = [dict(kind='group-start', id=1, name='managed-config-load', fields={'source': 'file'}),
                dict(kind='line', group=1, level='DEBUG', message='', target='yard_settings',
                     fields=dict(accepted=2, refused=0, outcome='loaded')),
                dict(kind='line', group=2, level='TRACE', message='rendering dropdown',
                     target='yard_ui::dropdown', fields={'id': 'field:theme.dark'})]
        (self.home / 'logs/yard.log').write_text('')
        trace = self.home / 'logs/lifecycle.jsonl'
        trace.write_text(''.join(json.dumps(r) + '\n' for r in rows))
        managed.logs_check(self.home, 'locked', policies)
        for value in (*policies.values(), 'managed-tour-proxy.internal:8473'):
            with self.subTest(value=value):
                rows[-1]['fields']['value'] = value
                trace.write_text(''.join(json.dumps(r) + '\n' for r in rows))
                with self.assertRaisesRegex(AssertionError, 'Policy content leaked'):
                    managed.logs_check(self.home, 'locked', policies)

    def test_managed_updates_value_is_exact_editor_word(self):
        for role in ('label', 'ControlType.Text'):
            label = dict(name='Off', role=role, value='', editable=False,
                         action=False, children=[])
            row = dict(name='Automatic updates', role='panel', description=managed.MANAGED,
                       value='Off', editable=False, enabled=True, action=False, children=[label])
            root = dict(name='General', children=[row])
            managed.tree_check(root, 'updates', 'General', {})
            for value in ('off', 'OFF', 'false', False, 'On', ''):
                with self.subTest(role=role, value=value):
                    label['name'] = value
                    with self.assertRaises(AssertionError):
                        managed.tree_check(root, 'updates', 'General', {})
            label['name'] = 'Off'
            for children in ([], [label, label], [dict(label, role='button')]):
                row['children'] = children
                with self.assertRaises(AssertionError):
                    managed.tree_check(root, 'updates', 'General', {})

    def test_managed_label_reads_text_with_empty_accessible_name(self):
        label=dict(name='',text='Off',value='',role='label',editable=False,action=False,children=[])
        root=dict(name='General',children=[dict(name='Automatic updates',role='panel',description=managed.MANAGED,
                  value='',editable=False,enabled=True,action=False,children=[label])])
        managed.tree_check(root,'updates','General',{})
        label.update(text='',value='Off')
        with self.assertRaises(AssertionError):managed.tree_check(root,'updates','General',{})

    def test_managed_updates_rejects_update_check_outside_tour(self):
        rows = [dict(kind='group-start', id=1, name='managed-config-load', fields={'source':'file'}),
                dict(kind='line', group=1, level='DEBUG', target='yard_settings', message='',
                     fields=dict(accepted=1, refused=0, outcome='loaded'))]
        path = self.home / 'logs/lifecycle.jsonl'
        (self.home / 'logs/yard.log').write_text('')
        path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        managed.logs_check(self.home, 'updates', {'AutomaticUpdates':False})
        rows.append(dict(kind='group-start', id=2, name='update-check', fields={}))
        path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        with self.assertRaises(AssertionError): managed.logs_check(self.home, 'updates', {'AutomaticUpdates':False})

    def test_managed_logs_use_shared_environment_and_counted_close_rules(self):
        for scenario in ('linux-environment', 'windows-close', 'unknown-trace', 'unknown-log',
                         'wrong-environment-message', 'before-close', 'wrong-window', 'duplicate-close-log',
                         'known-error-with-policy-leak'):
            with self.subTest(scenario=scenario):
                rows = [dict(kind='group-start', id=1, name='managed-config-load', fields={'source': 'file'}),
                        dict(kind='line', group=1, level='DEBUG', target='yard_settings', message='',
                             fields=dict(accepted=1, refused=0, outcome='loaded'))]
                linux = scenario in ('linux-environment', 'wrong-environment-message')
                target = 'gpui_platform_linux::linux::x11::client' if linux else 'gpui::window'
                message = ('Found no xinput mouse pointers.' if linux else
                           'handling active status change for window WindowId(1v1): window not found')
                if scenario == 'wrong-environment-message': message += ' unexpected'
                error = dict(kind='line', group=2, level='ERROR', target=target, message=message, fields={})
                if not linux:
                    rows.append(dict(kind='group-start', id=2, name='window-close',
                                     fields={'window': 4294967298 if scenario == 'wrong-window' else 4294967297}))
                else:
                    error['group'] = 1
                if scenario == 'before-close':
                    error['group'] = 1
                    rows.insert(2, error)
                else:
                    rows.append(error)
                log_target = target if linux else 'gpui/src/window.rs:123'
                log = f'2026-12-13T00:00:00Z ERROR [{log_target}] {message}\n'
                if scenario == 'duplicate-close-log': log *= 2
                if scenario == 'unknown-trace':
                    rows.append(dict(error, message='Unexpected application error'))
                if scenario == 'unknown-log':
                    log += '2026-12-13T00:00:00Z ERROR [fixture] Unexpected application error\n'
                policies = {'AutomaticUpdates': False}
                if scenario == 'known-error-with-policy-leak':
                    policies['ProxyUrl'] = 'http://private-policy.invalid'
                    error['fields']['proxy_url'] = policies['ProxyUrl']
                (self.home / 'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows))
                (self.home / 'logs/yard.log').write_text(log)
                if scenario in ('linux-environment', 'windows-close'):
                    managed.logs_check(self.home, 'updates', policies, 'linux' if linux else 'windows')
                else:
                    with self.assertRaises(AssertionError):
                        managed.logs_check(self.home, 'updates', policies, 'linux' if linux else 'windows')

    def test_previous_export_cannot_pass_new_export(self):
        self.trace({'result': 'saved'})
        with patch.object(tour.time, 'monotonic', side_effect=[0, 20]):
            with self.assertRaises(SystemExit):
                tour.check(self.home, {'group':'pdf-export', 'fields':{'result':'saved'}}, after=2)

    def test_new_export_result_is_observed(self):
        self.trace({'result': 'saved'})
        tour.check(self.home, {'group':'pdf-export', 'fields':{'result':'saved'}}, after=1)

    def test_private_fields_fail_even_when_operation_passes(self):
        self.trace({'result':'saved', 'path':'fixture'})
        with self.assertRaises(SystemExit):
            tour.privacy(self.home, {'privacy_groups':['pdf-export']})

    def test_fixture_content_in_log_message_fails(self):
        self.trace({'result':'saved', 'reason':'planted sample content'})
        with self.assertRaises(SystemExit):
            tour.privacy(self.home, {'privacy_groups':['pdf-export'], 'private_markers':['planted sample content']})

    def test_saved_files_must_exist_and_parse(self):
        with self.assertRaises(ValueError):
            sample.snapshot(self.home)
        (self.home / 'data').mkdir()
        p = self.home / 'data/session.json'
        p.write_text('{"windows":[]}')
        before = sample.snapshot(self.home)
        p.write_text('{"windows":[1]}')
        self.assertNotEqual(before, sample.snapshot(self.home))
        p.write_text('{')
        with self.assertRaises(ValueError):
            sample.snapshot(self.home)

    def test_old_and_new_features_can_be_selected_together(self):
        plan = features.selected_features('app-menu-bar,ui-design-rules,printing,three-system-checks')
        self.assertEqual(len(plan), 4)
        self.assertTrue(all(row['issue'] > 0 for row in features.issue_matrix(plan)))
        pending = features.selected_features('printing')
        pending[0]['issues'] = {'linux':0, 'windows':0}
        self.assertEqual(features.issue_matrix(pending), [])

    def test_lifecycle_trace_targets_are_isolated_in_a_mixed_run(self):
        targets = {
            'data-table': {'yard_ui::data_table'},
            'tree-view': {'yard_ui::tree_view::interaction'},
            'virtual-list': {'yard_ui::virtual_list', 'yard_ui::scroll'},
            'text-area-grow': {'yard_ui::text_area'},
            'text-completion': {'yard_ui::text_input::completion', 'yard_ui::text_area'},
            'documents': {'yard_shell::file_watch'},
            'managed-config': set(), 'system-info': set(), 'markdown': set(), 'log-files-unclean-exit': set(),
        }
        env = dict(os.environ, YARD_FEATURES=','.join(targets))
        command = [sys.executable, features.__file__, 'lifecycle']
        shared = subprocess.check_output(command, env=env, text=True)
        self.assertNotIn('=trace', shared)
        for feature in features.selected_features(env['YARD_FEATURES']):
            slug = feature['slug']
            with self.subTest(feature=slug):
                output = subprocess.check_output(command + ['--feature', slug], env=env, text=True)
                expected = {name + '=debug' for name in [feature['lifecycle'], *feature['lifecycle_targets']]}
                expected.update(name + '=trace' for name in targets[slug])
                self.assertCountEqual(output.strip().split(','), ['', *expected])

    def test_completed_group_needs_no_debug_line(self):
        records = [dict(kind='group-start',id=1,name='locale-formatter-init',fields={'kind':'number'}),
                   dict(kind='group-end',id=1,outcome='success')]
        (self.home/'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        tour.check(self.home, {'group':'locale-formatter-init','completed':True,'group_fields':{'kind':'number'}})

    def test_caption_phrase_keeps_word_boundaries_and_opposite_states(self):
        self.assertTrue(observe.contains('Saved, 1 pages', 'Saved'))
        self.assertTrue(observe.contains('Row 50000', '50000'))
        self.assertFalse(observe.contains('Unsaved', 'Saved'))
        self.assertFalse(observe.contains('Not registered', 'Registered'))

    def test_ocr_retries_timeout_once_and_reports_infrastructure_block(self):
        report = module('results')
        args = SimpleNamespace(engine='tesseract', image=str(self.home/'caption.png'),
                               text=['Ready'], phrase=True, wrapped_phrase=False)
        timeout = subprocess.TimeoutExpired(['tesseract'], 30)
        with patch.object(report.subprocess, 'check_output', side_effect=[timeout, 'Ready\n']) as read:
            report.ocr(args)
            self.assertEqual(read.call_count, 2)
            self.assertTrue(all(call.kwargs['timeout'] == 30 for call in read.call_args_list))
        with patch.object(report.subprocess, 'check_output', side_effect=timeout) as read, \
             patch('sys.stderr') as stderr:
            with self.assertRaises(SystemExit) as failure:
                report.ocr(args)
            self.assertEqual(failure.exception.code, report.OCR_TIMEOUT_EXIT)
            self.assertEqual(read.call_count, 2)
            self.assertIn('OCR timed out', stderr.write.call_args_list[0].args[0])
        with patch.object(report.subprocess, 'check_output', return_value='Wrong\n'):
            with self.assertRaises(SystemExit) as failure:
                report.ocr(args)
            self.assertNotEqual(failure.exception.code, report.OCR_TIMEOUT_EXIT)

    def test_focused_placeholder_requires_visible_suffix_and_only_tolerates_first_glyph(self):
        report = module('results')
        args = SimpleNamespace(engine='tesseract', image=str(self.home/'field.png'),
            text=['Search settings'], phrase=False, wrapped_phrase=False, focused_placeholder=True)
        report.write_crop_png(args.image, 2, 2, [b'\xff' * 6] * 2)
        for output in ('Search settings', 'earch settings', 'Bearch settings', '|earch settings'):
            with self.subTest(output=output), patch.object(report, 'run_ocr', return_value=output) as read:
                report.ocr(args)
                self.assertEqual(read.call_args.args[0][-2:], ['--psm', '7'])
        for output in ('', 'Search', 'settings', 'earch setting', 'eorch settings',
                       'BBearch settings', 'Other earch settings', 'Search settings Proxy'):
            with self.subTest(output=output), patch.object(report, 'run_ocr', return_value=output), \
                 self.assertRaises(SystemExit):
                report.ocr(args)
        args.focused_placeholder = False
        with patch.object(report, 'run_ocr', return_value='Bearch settings'), self.assertRaises(SystemExit):
            report.ocr(args)  # Ordinary captions retain their exact expectations.

    def test_placeholder_crop_padding_scale_and_source_pixels(self):
        report = module('results')
        path = self.home / 'field.png'
        background = bytes((30, 40, 50))
        foreground = bytes((210, 220, 230))
        source = [background * 3, background + foreground + background, background * 3]
        report.write_crop_png(path, 3, 3, source)
        original = path.read_bytes()
        result = report.prepare_placeholder_crop(path, padding=16, scale=3)
        width, height, channels, rows = report.crop_png_reader()(result)
        self.assertEqual((width, height, channels), (105, 105, 3))
        self.assertEqual(rows[0], background * width)
        self.assertEqual(rows[-1], background * width)
        for y in range(51, 54):
            self.assertEqual(rows[y][51 * 3:54 * 3], foreground * 3)
            self.assertEqual(rows[y][:48 * 3], background * 48)
        self.assertEqual(path.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, 'requires an image'):
            report.prepare_placeholder_crop(None)

    def test_count_ocr_reads_pixels_again_and_requires_the_exact_number(self):
        with patch.dict(os.environ, RESULTS=str(self.home)):
            report = module('results')
        args = SimpleNamespace(engine='tesseract', image=str(self.home/'caption.png'),
                               text=['0 nodes'], phrase=True, wrapped_phrase=False)
        with patch.object(report.subprocess, 'check_output', side_effect=['O nodes\n', '0 nodes\n']) as read:
            report.ocr(args)
            self.assertEqual(read.call_count, 2)
            self.assertIn('tessedit_char_whitelist=0123456789abcdefghijklmnopqrstuvwxyz ',
                          read.call_args.args[0])
        for wrong in ('1 nodes\n', '10 nodes\n', 'O nodes\n', 'nodes\n', '0 nodes missing\n'):
            with self.subTest(wrong=wrong), patch.object(report.subprocess, 'check_output',
                                                      side_effect=['O nodes\n', wrong]):
                with self.assertRaises(SystemExit):
                    report.ocr(args)

    def test_shell_tests_run_all_packages_on_both_platforms(self):
        shell = ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_shell']
        packages = ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_data', '-p', 'yard_keymap', '-p', 'yard_ui']
        log = ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_log']
        settings = ['cargo', 'test', '--locked', '--no-fail-fast', '-p', 'yard_settings']
        printing = ['cargo', 'test', '--locked', '-p', 'yard_shell',
                    '--test', 'printing_print_windows', '--', '--ignored', '--nocapture']
        for platform, expected, env in (
                ('linux', [shell, packages, log, settings], dict(os.environ, YARD_REQUIRE_DBUS='1')),
                ('win32', [shell, packages, log, settings, printing], None)):
            with self.subTest(platform=platform), \
                 patch('sys.argv', ['sample-checks.py', 'shell-tests', str(self.home)]), \
                 patch.object(sample.sys, 'platform', platform), \
                 patch.object(sample.subprocess, 'run') as run:
                sample.main()
                self.assertEqual([call.args[0] for call in run.call_args_list], expected)
                for call in run.call_args_list:
                    self.assertEqual(call.kwargs, dict(cwd=self.home, check=True, timeout=1800, env=env))

    def test_sample_test_command_failure_stays_a_failure(self):
        failure = subprocess.CalledProcessError(101, ['cargo', 'test'])
        for outcomes in ([failure, None, None, None], [None, failure, None, None]):
            with self.subTest(command=len(outcomes)), \
                 patch('sys.argv', ['sample-checks.py', 'shell-tests', str(self.home)]), \
                 patch.object(sample.sys, 'platform', 'linux'), \
                 patch.object(sample.subprocess, 'run', side_effect=outcomes):
                with self.assertRaisesRegex(SystemExit, 'FAIL \\(exit 101\\): cargo test'):
                    sample.main()

    def test_profile_lock_runs_the_platform_acceptance_tests(self):
        paths = ['cargo', 'test', '--locked', '-p', 'yard_paths',
                 '--test', 'profile_lock', '--test', 'profile_lock_logging']
        process = ['cargo', 'test', '--locked', '-p', 'yard',
                   '--test', 'profile_lock_process', '--', '--include-ignored']
        for platform, expected in (
                ('linux', [paths + ['--test', 'profile_lock_fifo'], process]),
                ('win32', [paths])):
            with self.subTest(platform=platform), \
                 patch('sys.argv', ['sample-checks.py', 'profile-lock', str(self.home)]), \
                 patch.object(sample.sys, 'platform', platform), \
                 patch.object(sample.subprocess, 'run') as run:
                sample.main()
                self.assertEqual([call.args[0] for call in run.call_args_list], expected)
                for call in run.call_args_list:
                    self.assertEqual(call.kwargs, dict(cwd=self.home, check=True, timeout=1800, env=None))

    def test_profile_lock_failure_in_either_linux_command_fails_the_case(self):
        failure = subprocess.CalledProcessError(101, ['cargo', 'test'])
        for outcomes in ([failure, None], [None, failure]):
            with self.subTest(command=len(outcomes)), \
                 patch('sys.argv', ['sample-checks.py', 'profile-lock', str(self.home)]), \
                 patch.object(sample.sys, 'platform', 'linux'), \
                 patch.object(sample.subprocess, 'run', side_effect=outcomes):
                with self.assertRaisesRegex(SystemExit, 'FAIL \\(exit 101\\): cargo test'):
                    sample.main()

    def test_profile_lock_is_a_no_app_case_with_test_output_evidence(self):
        root = Path(__file__).parents[1]
        feature = json.loads((root / 'features/three-system-checks/feature.json').read_text(encoding="utf-8-sig"))
        name = 'three-system-checks-profile-lock'
        for platform in ('linux', 'windows'):
            self.assertIn(name, feature['cases'][platform])
        self.assertNotIn(name, feature['cases']['macos'])
        self.assertIn(name, feature['no_app_cases'])
        directory = self.home / name
        directory.mkdir()
        (directory / 'result.txt').write_text('PASS\nAll checks passed.\n')
        (directory / 'checks.txt').write_text('test result: ok\n')
        report = module('results')
        with patch.object(report, 'report_features', return_value=[feature]):
            for platform in ('linux', 'windows'):
                result = report.read_case(name, platform)
                self.assertEqual(result['status'], 'PASS', result)
                self.assertIn(name + '/checks.txt', result['evidence'])

    def test_profile_lock_linux_dispatch_does_not_start_the_sample(self):
        script = Path(__file__).with_name('sample-case.sh')
        command = "set -euo pipefail; feature_root=. slug=fixture; source " + shlex.quote(str(script)) + "\n"
        command += """case_name=three-system-checks-profile-lock
case_dir=$PWD
source_dir=$PWD
scripts=/runner/scripts
python() { [[ $* == '/runner/scripts/sample-checks.py profile-lock .' ]]; }
python=python
start_app() { exit 90; }
mktemp() { exit 91; }
sample_case
"""
        subprocess.run(['bash', '-c', command], cwd=self.home, check=True)

    def test_sample_short_home_preserves_artifacts_and_stays_below_socket_limit(self):
        script = Path(__file__).with_name('sample-case.sh')
        long_directory = self.home / ('artifacts-' * 15)
        long_directory.mkdir()
        command = 'set -euo pipefail; feature_root=. slug=fixture; source ' + shlex.quote(str(script)) + '\n'
        command += 'case_dir=' + shlex.quote(str(long_directory)) + '\n'
        command += """case_name=fixture-two-process
cleanup_case() { :; }
sample_prepare_home
[[ $POCKET_TASKS_HOME == "$case_home" ]]
[[ ${#POCKET_TASKS_HOME} -lt 60 ]]
mkdir -p "$POCKET_TASKS_HOME/data"
printf '%s' '{"windows":[]}' > "$POCKET_TASKS_HOME/data/session.json"
# Exercise the real cleanup used on success and failure, with the real file.
"""
        subprocess.run(['bash', '-c', command], check=True)
        self.assertEqual(json.loads((long_directory/'home/data/session.json').read_text(encoding="utf-8-sig")),
                         {'windows': []})

    def test_sample_close_predicate_does_not_accept_a_live_visible_window(self):
        script = Path(__file__).with_name('sample-case.sh')
        command = 'set -euo pipefail; feature_root=. slug=fixture; source ' + shlex.quote(str(script)) + '\n'
        command += """app_pid=7
kill() { return "$ALIVE_STATUS"; }
xdotool() { [[ $VISIBLE == yes ]]; }
ALIVE_STATUS=0 VISIBLE=yes
if sample_original_closed; then exit 1; fi
VISIBLE=no
sample_original_closed
ALIVE_STATUS=1 VISIBLE=yes
sample_original_closed
"""
        subprocess.run(['bash', '-c', command], check=True)

    def test_close_policy_requires_fresh_completed_boolean_decision(self):
        path = self.home / 'logs/lifecycle.jsonl'
        for value, expected in [(False, 'exit'), (True, 'resident')]:
            rows = [dict(kind='group-start', id=7, name='last-window-closed',
                         fields={'keep_alive': value}),
                    dict(kind='group-end', id=7, outcome='success')]
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            self.assertEqual(sample.close_policy(self.home, 0), expected)
            with self.assertRaises(ValueError):
                sample.close_policy(self.home, 2)
            path.write_text(json.dumps(rows[0]) + '\n')
            with self.assertRaises(ValueError):
                sample.close_policy(self.home, 0)
        for value in [None, 'False', 0]:
            rows[0]['fields']['keep_alive'] = value
            path.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            with self.assertRaises(ValueError):
                sample.close_policy(self.home, 0)

    def test_sample_live_process_shutting_down_is_not_treated_as_resident(self):
        script = Path(__file__).with_name('sample-case.sh')
        command = 'set -euo pipefail; feature_root=. slug=fixture; source ' + shlex.quote(str(script)) + '\n'
        command += 'case_dir=' + shlex.quote(str(self.home)) + '\n'
        command += 'scripts=' + shlex.quote(str(script.parent)) + '\n'
        command += """case_name=builder-guides-sample-smoke
sample_prepare_home() { POCKET_TASKS_HOME=$case_dir; python=python3; }
start_app() { app_pid=7; yard_window=99; }
card() { :; }
a11y() { :; }
xprop() { echo 7; }
gsettings() { echo close; }
shot() { :; }
kill() { return 0; } # PID remains live during shutdown.
trace() { [[ $1 != last-window-closed ]]; } # Wrong resident branch must fail.
timeout() {
    if [[ $* == *alt+F4* ]]; then
        printf '%s\\n' '{"kind":"group-start","id":9,"name":"last-window-closed","fields":{"keep_alive":false}}' '{"kind":"group-end","id":9,"outcome":"success"}' >> "$case_dir/logs/lifecycle.jsonl"
    fi
}
wait_until() { :; }
wait() { :; }
sample_case
[[ -z $app_pid ]]
"""
        (self.home / 'logs/lifecycle.jsonl').write_text('')
        subprocess.run(['bash', '-c', command], check=True)

    def test_formatter_started_before_input_is_not_new_evidence(self):
        records = [dict(kind='group-start',id=1,name='locale-formatter-init',fields={}),
                   dict(kind='group-end',id=1,outcome='success')]
        (self.home/'logs/lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
        with patch.object(tour.time, 'monotonic', side_effect=[0,20]):
            with self.assertRaises(SystemExit):
                tour.check(self.home, {'group':'locale-formatter-init','completed':True}, after=1)

    def test_product_diagnostic_error_is_not_skipped(self):
        logs = self.home / 'sample/home/logs'
        logs.mkdir(parents=True)
        (logs / 'Pocket Tasks.log').write_text('2026-12-12T00:00:00Z ERROR [fixture] synthetic failure\n')
        with patch.dict(os.environ, RESULTS=str(self.home)):
            report = module('results')
            detail, failed, *_ = report.diagnostic_check('sample','linux',None,[], diagnostic_log='Pocket Tasks.log')
            self.assertTrue(failed)
            self.assertIn('synthetic failure', detail)

    def test_simulated_job_error_allowance_is_exact_and_counted(self):
        for scenario in ('single', 'duplicate-log', 'duplicate-trace', 'duplicate-event', 'missing-event',
                         'private-message', 'private-field', 'private-event-field', 'wrong-reason',
                         'wrong-result', 'event-other-group', 'other-error', 'missing'):
            with self.subTest(scenario=scenario):
                root = self.home / scenario
                home = root / job_errors.CASE / 'home'
                logs = home / 'logs'
                logs.mkdir(parents=True)
                error = dict(kind='line', group=1, level='ERROR', target=job_errors.TARGET,
                             message=job_errors.MESSAGE, fields={})
                event = dict(error, message='background job failed', fields={'reason':'failed'})
                result = dict(error, level='DEBUG', message='finished', fields={'result':'failed'})
                records = [dict(kind='group-start', id=1, name='job-run', fields=job_errors.GROUP_FIELDS), error, event, result]
                diagnostic = f'2026-12-12T00:00:00Z ERROR [{job_errors.TARGET}] {job_errors.MESSAGE}\n'
                if scenario == 'duplicate-log': diagnostic *= 2
                if scenario == 'duplicate-trace': records.append(dict(error))
                if scenario == 'duplicate-event': records.append(dict(event))
                if scenario == 'missing-event': records.remove(event)
                if scenario == 'private-message': error['message'] += ' private fixture title'
                if scenario == 'private-field': error['fields'] = {'title':'private fixture title'}
                if scenario == 'private-event-field': event['fields']['title'] = 'private fixture title'
                if scenario == 'wrong-reason': event['fields'] = {'reason':'private error text'}
                if scenario == 'wrong-result': result['fields'] = {'result':'succeeded'}
                if scenario == 'event-other-group':
                    records.insert(0, dict(records[0], id=2))
                    event['group'] = 2
                if scenario == 'other-error': records.append(dict(error, target='other', message='unexpected'))
                if scenario == 'missing': records = records[:1]; diagnostic = ''
                (logs/'lifecycle.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
                (logs/'yard.log').write_text(diagnostic)
                with patch.dict(os.environ, RESULTS=str(root)):
                    report = module('results')
                    _, failed, *_ = report.diagnostic_check(job_errors.CASE,'linux',None,[],True)
                    self.assertEqual(failed, scenario != 'single')
                manifest = {'privacy_groups':['job-']}
                if scenario in ('single', 'duplicate-log'):
                    tour.privacy(home, manifest, job_errors.CASE)
                else:
                    with self.assertRaises(SystemExit):
                        tour.privacy(home, manifest, job_errors.CASE)

    def test_simulated_error_cannot_be_allowed_in_another_case(self):
        self.assertFalse(job_errors.simulated_job_error('background-jobs-progress-smoke', job_errors.TARGET, job_errors.MESSAGE))

    def test_background_jobs_failure_uses_read_report_and_private_markers(self):
        self.assertEqual(job_errors.GROUP_FIELDS['operation'], 'read-report')
        self.assertEqual(job_errors.MESSAGE, 'background job 1 (background_jobs_tour/read-report) failed')
        self.assertFalse(job_errors.simulated_job_error(
            job_errors.CASE,
            job_errors.TARGET,
            'background job 1 (background_jobs_tour/simulated-failure) failed',
        ))
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'features/background-jobs/feature.json').read_text(encoding='utf-8'))
        markers = manifest['private_markers']
        for allowed in ('read-report', job_errors.MESSAGE):
            self.assertFalse(any(marker in allowed for marker in markers), allowed)
        for private in (
            'Failing job',
            'Could not find report.txt. Check the file name and try again.',
            'Could not read report.txt. Check that you have permission to open it.',
            '/tmp/yard-background-jobs-tour-123/report.txt',
        ):
            self.assertTrue(any(marker in private for marker in markers), private)

    def test_content_close_selection_rejects_ambiguous_caption_matches(self):
        self.assertEqual(controls.content_button([(100,'content'),(10,'caption')]), 'content')
        self.assertIsNone(controls.content_button([(10,'caption')]))
        self.assertIsNone(controls.content_button([(10,'caption'),(10,'other')]))
        self.assertIsNone(controls.content_button([(10,'caption'),(100,'content'),(200,'other')]))

    def test_sample_window_predicate_waits_for_a_distinct_visible_window(self):
        script = Path(__file__).with_name('sample-case.sh')
        command = "set -euo pipefail; feature_root=. slug=fixture; source " + shlex.quote(str(script)) + "\n"
        command += """app_pid=7; yard_window=10; second=''
xdotool() { printf '%s\\n' "$TASK_WINDOW_IDS"; }
TASK_WINDOW_IDS=10
if sample_find_second_window; then exit 1; fi
TASK_WINDOW_IDS=$'10\\n20'
sample_find_second_window
[[ $second == 20 ]]
"""
        subprocess.run(['bash','-c',command], check=True)

    def test_known_native_finding_keeps_other_failures(self):
        path = Path(__file__).parents[1] / 'features/app-menu-bar/report.py'
        spec = importlib.util.spec_from_file_location('menu_report', path)
        menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(menu)
        directory = self.home / 'amb-accessibility'
        directory.mkdir()
        (directory / 'known-yard-27.txt').write_text('Observed existing native defect')
        report = SimpleNamespace(ROOT=self.home, read_case=lambda name, os_name: dict(
            case=name, status='FAIL', detail='Unexpected diagnostic ERROR', evidence=[]))
        result = menu.rows(report, {'cases':{'linux':['amb-accessibility']}}, 'linux')[0]
        self.assertEqual(result['status'], 'FAIL')
        self.assertNotIn('Behaviour passed', result['detail'])
        self.assertEqual(result['known_issues'][0]['issue'], 'YARD#27')

    def test_windows_yard2_matches_unflushed_close_and_rejects_mid_run(self):
        start_line = '2026-12-13T14:14:51+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
        info_line = '2026-12-13T14:14:52+00:00 INFO  [gpui::window] Accessibility activated\n'
        err_msg = 'handling active status change for window WindowId(1v1): window not found'
        err_late = f'2026-12-13T14:15:04+00:00 ERROR [crates/gpui/src/window.rs:2474] {err_msg}\n'
        err_mid = f'2026-12-13T14:14:53+00:00 ERROR [crates/gpui/src/window.rs:2474] {err_msg}\n'
        base_rows = [
            dict(kind='run-start', t=32, name='yard', version='0.1.0', os='windows'),
            dict(kind='group-start', t=75, id=1, name='app-running', fields={}),
            dict(kind='group-start', t=12154062, id=2, name='button-click', fields={}),
            dict(kind='group-end', t=12158191, id=2, outcome='success'),
        ]
        close_stderr = '  13.380s ▶ [app-running > window-close-request{window=4294967297} > window-close{window=4294967297}]\n'

        for scenario in ('unflushed-close', 'mid-run-followed-by-info', 'mid-run-early-timestamp',
                         'mid-run-in-lifecycle', 'mid-run-in-stderr', 'no-close-in-stderr',
                         'wrong-window-in-stderr', 'other-error-present'):
            with self.subTest(scenario=scenario):
                root = self.home / scenario
                case_dir = root / 'websocket-echo-smoke'
                logs = case_dir / 'home/logs'
                logs.mkdir(parents=True)
                rows = list(base_rows)
                stderr = close_stderr
                yard_log = start_line + info_line + err_late
                if scenario == 'mid-run-followed-by-info':
                    yard_log = start_line + err_mid + info_line
                elif scenario == 'mid-run-early-timestamp':
                    yard_log = start_line + info_line + err_mid
                elif scenario == 'mid-run-in-lifecycle':
                    rows.append(dict(kind='line', t=12158191, group=1, level='ERROR',
                                     target='gpui::window', message=err_msg, fields={}))
                elif scenario == 'mid-run-in-stderr':
                    stderr = f'   2.000s ERROR [app-running] {err_msg}\n' + close_stderr
                elif scenario == 'no-close-in-stderr':
                    stderr = '  12.158s ✓ [app-running > button-click] (4ms)\n'
                elif scenario == 'wrong-window-in-stderr':
                    stderr = '  13.380s ▶ [app-running > window-close-request{window=4294967298} > window-close{window=4294967298}]\n'
                elif scenario == 'other-error-present':
                    yard_log = start_line + info_line + '2026-12-13T14:15:04+00:00 ERROR [yard_shell] unexpected failure\n' + err_late
                (logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
                (logs / 'yard.log').write_text(yard_log, encoding='utf-8')
                (case_dir / 'stderr.log').write_text(stderr, encoding='utf-8')
                with patch.dict(os.environ, RESULTS=str(root)):
                    report = module('results')
                    detail, failed, _, _, known = report.diagnostic_check('websocket-echo-smoke', 'windows', None, [])
                if scenario == 'unflushed-close':
                    self.assertFalse(failed, detail)
                    self.assertEqual(known, [{'issue': 'YARD#2', 'count': 1, 'phase': 'at close'}])
                    self.assertIn('Known: YARD#2 (1 line at close).', detail)
                    md = report.render_markdown(
                        'windows', 'windows-2025', 'Windows', 'https://example.invalid', 'ref', 'sha',
                        [{'label': 'YARD', 'commit': 'abc'}],
                        [{'case': 'websocket-echo-smoke', 'status': 'PASS', 'detail': detail,
                          'evidence': [], 'known_issues': known}],
                    )
                    self.assertIn('PASS (known defects): 1', md)
                else:
                    self.assertTrue(failed, f'{scenario} unexpectedly passed: {detail}')
                    if scenario != 'other-error-present':
                        self.assertEqual(known, [])

    def test_windows_yard2_matches_hover_status_only_for_closed_window(self):
        start_line = '2026-12-13T20:26:40+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
        hover_msg = 'handling hover status change for window WindowId(1v1): window not found'
        active_msg = 'handling active status change for window WindowId(1v1): window not found'
        unrelated_msg = 'handling focus status change for window WindowId(1v1): window not found'
        hover_log = f'2026-12-13T20:26:48+00:00 ERROR [crates/gpui/src/window.rs:2507] {hover_msg}\n'
        active_log = f'2026-12-13T20:26:48+00:00 ERROR [crates/gpui/src/window.rs:2474] {active_msg}\n'
        unrelated_log = f'2026-12-13T20:26:48+00:00 ERROR [crates/gpui/src/window.rs:2507] {unrelated_msg}\n'

        for scenario in ('after-close', 'hover-and-active-after-close', 'unflushed-close',
                         'before-close-window-open', 'different-window-still-open',
                         'unrelated-window-not-found', 'wrong-os-linux'):
            with self.subTest(scenario=scenario):
                root = self.home / f'yard2-hover-{scenario}'
                case_dir = root / 'tree-view-large-smoke'
                logs = case_dir / 'home/logs'
                logs.mkdir(parents=True)
                os_name = 'linux' if scenario == 'wrong-os-linux' else 'windows'
                yard_log = start_line + hover_log
                stderr = ''
                if scenario in ('after-close', 'wrong-os-linux'):
                    rows = [
                        dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                        dict(kind='group-start', t=7689403, id=2, name='window-close', fields={'window': 4294967297}),
                        dict(kind='group-end', t=7690232, id=2, outcome='success'),
                        dict(kind='line', t=7717326, group=1, level='ERROR', target='gpui::window', message=hover_msg, fields={}),
                        dict(kind='group-start', t=7725116, id=3, name='app-shutdown', fields={}),
                        dict(kind='group-end', t=7737046, id=3, outcome='success'),
                        dict(kind='run-end', t=7737046),
                    ]
                elif scenario == 'hover-and-active-after-close':
                    rows = [
                        dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                        dict(kind='group-start', t=7689403, id=2, name='window-close', fields={'window': 4294967297}),
                        dict(kind='group-end', t=7690232, id=2, outcome='success'),
                        dict(kind='line', t=7717326, group=1, level='ERROR', target='gpui::window', message=hover_msg, fields={}),
                        dict(kind='line', t=7720544, group=1, level='ERROR', target='gpui::window', message=active_msg, fields={}),
                        dict(kind='group-start', t=7725116, id=3, name='app-shutdown', fields={}),
                        dict(kind='group-end', t=7737046, id=3, outcome='success'),
                        dict(kind='run-end', t=7737046),
                    ]
                    yard_log += active_log
                elif scenario == 'unflushed-close':
                    rows = [
                        dict(kind='run-start', t=32, name='yard', version='0.1.0', os='windows'),
                        dict(kind='group-start', t=75, id=1, name='app-running', fields={}),
                        dict(kind='group-start', t=4819230, id=2, name='button-click', fields={}),
                        dict(kind='group-end', t=4819312, id=2, outcome='success'),
                    ]
                    stderr = '   7.689s ▶ [app-running > window-close-request{window=4294967297} > window-close{window=4294967297}]\n'
                elif scenario == 'before-close-window-open':
                    rows = [
                        dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                        dict(kind='line', t=4000000, group=1, level='ERROR', target='gpui::window', message=hover_msg, fields={}),
                        dict(kind='group-start', t=7689403, id=2, name='window-close', fields={'window': 4294967297}),
                        dict(kind='group-end', t=7690232, id=2, outcome='success'),
                        dict(kind='run-end', t=7737046),
                    ]
                elif scenario == 'different-window-still-open':
                    rows = [
                        dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                        dict(kind='group-start', t=7689403, id=2, name='window-close', fields={'window': 4294967298}),
                        dict(kind='group-end', t=7690232, id=2, outcome='success'),
                        dict(kind='line', t=7717326, group=1, level='ERROR', target='gpui::window', message=hover_msg, fields={}),
                        dict(kind='run-end', t=7737046),
                    ]
                else:
                    rows = [
                        dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                        dict(kind='group-start', t=7689403, id=2, name='window-close', fields={'window': 4294967297}),
                        dict(kind='group-end', t=7690232, id=2, outcome='success'),
                        dict(kind='line', t=7717326, group=1, level='ERROR', target='gpui::window', message=unrelated_msg, fields={}),
                        dict(kind='run-end', t=7737046),
                    ]
                    yard_log = start_line + unrelated_log
                (logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
                (logs / 'yard.log').write_text(yard_log, encoding='utf-8')
                if stderr:
                    (case_dir / 'stderr.log').write_text(stderr, encoding='utf-8')
                with patch.dict(os.environ, RESULTS=str(root)):
                    report = module('results')
                    detail, failed, _, _, known = report.diagnostic_check(
                        'tree-view-large-smoke', os_name, None, [], check_trace_errors=True,
                    )
                if scenario in ('after-close', 'hover-and-active-after-close', 'unflushed-close'):
                    expected_count = 2 if scenario == 'hover-and-active-after-close' else 1
                    self.assertFalse(failed, detail)
                    self.assertEqual(known, [{'issue': 'YARD#2', 'count': expected_count, 'phase': 'at close'}])
                    expected_label = '2 lines' if expected_count == 2 else '1 line'
                    self.assertIn(f'Known: YARD#2 ({expected_label} at close).', detail)
                else:
                    self.assertTrue(failed, f'{scenario} unexpectedly passed: {detail}')
                    self.assertEqual(known, [])
                    self.assertIn('unexpected yard.log ERROR', detail)
                    self.assertIn('unexpected lifecycle ERROR', detail)

    def test_yard3_app_will_quit_timeout_only_inside_app_shutdown(self):
        msg = 'timed out waiting on app_will_quit'
        for os_name, log_name in (('linux', 'Pocket Tasks.log'), ('windows', 'yard.log')):
            product = Path(log_name).stem
            start_line = f'2026-12-13T14:17:35+00:00 INFO  [yard_log::diagnostic_log] {product} 0.1.0 starting\n'
            err_line = f'2026-12-13T14:17:40+00:00 ERROR [gpui::app] {msg}\n'
            for scenario in ('inside-app-shutdown', 'before-app-shutdown', 'wrong-group-after-shutdown-start',
                             'other-error-in-shutdown'):
                with self.subTest(os_name=os_name, scenario=scenario):
                    root = self.home / f'{os_name}-{scenario}'
                    case_dir = root / 'builder-guides-sample-smoke'
                    logs = case_dir / 'home/logs'
                    logs.mkdir(parents=True)
                    yard_log = start_line + err_line
                    if scenario == 'inside-app-shutdown':
                        rows = [
                            dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                            dict(kind='group-start', t=4541523, id=2, name='app-shutdown', fields={}),
                            dict(kind='line', t=4742518, group=2, level='ERROR', target='gpui::app', message=msg, fields={}),
                            dict(kind='group-end', t=5448171, id=2, outcome='failure'),
                            dict(kind='run-end', t=5448172),
                        ]
                    elif scenario == 'before-app-shutdown':
                        rows = [
                            dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                            dict(kind='line', t=500000, group=1, level='ERROR', target='gpui::app', message=msg, fields={}),
                            dict(kind='group-start', t=4541523, id=2, name='app-shutdown', fields={}),
                            dict(kind='group-end', t=4600000, id=2, outcome='success'),
                            dict(kind='run-end', t=4600001),
                        ]
                    elif scenario == 'wrong-group-after-shutdown-start':
                        rows = [
                            dict(kind='group-start', t=100, id=1, name='app-running', fields={}),
                            dict(kind='group-start', t=4541523, id=2, name='app-shutdown', fields={}),
                            dict(kind='line', t=4742518, group=1, level='ERROR', target='gpui::app', message=msg, fields={}),
                            dict(kind='group-end', t=5448171, id=2, outcome='success'),
                            dict(kind='run-end', t=5448172),
                        ]
                    else:
                        rows = [
                            dict(kind='group-start', t=4541523, id=2, name='app-shutdown', fields={}),
                            dict(kind='line', t=4742518, group=2, level='ERROR', target='gpui::app', message=msg, fields={}),
                            dict(kind='line', t=4742600, group=2, level='ERROR', target='yard_shell', message='unexpected shutdown error', fields={}),
                            dict(kind='group-end', t=5448171, id=2, outcome='failure'),
                            dict(kind='run-end', t=5448172),
                        ]
                        yard_log += '2026-12-13T14:17:40+00:00 ERROR [yard_shell] unexpected shutdown error\n'
                    (logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
                    (logs / log_name).write_text(yard_log, encoding='utf-8')
                    with patch.dict(os.environ, RESULTS=str(root)):
                        report = module('results')
                        detail, failed, _, _, known = report.diagnostic_check(
                            'builder-guides-sample-smoke', os_name, None, [],
                            check_trace_errors=True, diagnostic_log=log_name,
                        )
                    if scenario == 'inside-app-shutdown':
                        self.assertFalse(failed, detail)
                        self.assertEqual(known, [{'issue': 'YARD#3', 'count': 1, 'phase': 'at shutdown'}])
                        self.assertIn('Known: YARD#3 (1 line at shutdown).', detail)
                        md = report.render_markdown(
                            os_name, 'ubuntu-24.04' if os_name == 'linux' else 'windows-2025',
                            'System', 'https://example.invalid', 'ref', 'sha',
                            [{'label': 'YARD', 'commit': 'abc'}],
                            [{'case': 'builder-guides-sample-smoke', 'status': 'PASS', 'detail': detail,
                              'evidence': [], 'known_issues': known}],
                        )
                        self.assertIn('PASS (known defects): 1', md)
                    else:
                        self.assertTrue(failed, f'{os_name}/{scenario} unexpectedly passed: {detail}')
                        if scenario != 'other-error-in-shutdown':
                            self.assertEqual(known, [])

    def test_non_ascii_powershell_scripts_have_utf8_bom(self):
        repo = Path(__file__).parents[1]
        missing = []
        for path in sorted(repo.rglob('*.ps1')):
            if '.temp' in path.parts:
                continue
            raw = path.read_bytes()
            has_bom = raw.startswith(b'\xef\xbb\xbf')
            body = raw[3:] if has_bom else raw
            if any(byte >= 128 for byte in body) and not has_bom:
                missing.append(str(path.relative_to(repo)))
        self.assertEqual(missing, [], f'Non-ASCII PowerShell scripts without UTF-8 BOM: {missing}')

    def test_breadcrumb_chevron_ocr_variants_match_and_wrong_page_fails(self):
        obs = module('tour-observe')
        for sample in ('Settings › General', 'Settings » General', 'Settings >» General', 'Settings > General'):
            self.assertTrue(obs.contains(sample, 'Settings › General'), sample)
        for wrong in ('Settings » Appearance', 'Settings General'):
            self.assertFalse(obs.contains(wrong, 'Settings › General'), wrong)

        report = module('results')
        img = self.home / 'step-3-caption.png'
        img.write_bytes(b'')
        for sample in ('Settings » General\n', 'Settings >» General\n'):
            with patch.object(report, 'run_ocr', return_value=sample):
                report.ocr(SimpleNamespace(engine='tesseract', image=str(img), text=['Settings › General'],
                                           phrase=True, wrapped_phrase=False, focused_placeholder=False))
        for wrong in ('Settings » Appearance\n', 'Settings General\n'):
            with patch.object(report, 'run_ocr', return_value=wrong), self.assertRaises(SystemExit):
                report.ocr(SimpleNamespace(engine='tesseract', image=str(img), text=['Settings › General'],
                                           phrase=True, wrapped_phrase=False, focused_placeholder=False))

    def test_linux_case_functions_are_not_subshells_and_cases_and_close_quits(self):
        repo = Path(__file__).parents[1]
        sg = (repo / 'features/settings-groups/linux.sh').read_text(encoding='utf-8')
        tt = (repo / 'features/tour-tabs/linux.sh').read_text(encoding='utf-8')
        tt_win = (repo / 'features/tour-tabs/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('settings_groups_case() {', sg)
        self.assertNotIn('settings_groups_case() (', sg)
        self.assertIn('tour_tabs_case() {', tt)
        self.assertNotIn('tour_tabs_case() (', tt)
        self.assertIn('ctrl+q', tt)
        self.assertIn("'^q'", tt_win)

    def test_windows_harness_fits_work_area_and_guards_pointer_targets(self):
        repo = Path(__file__).parents[1]
        win = (repo / 'scripts/windows.ps1').read_text(encoding='utf-8')
        self.assertIn('PrimaryScreen.WorkingArea', win)
        self.assertIn('Fit-YardWindowToWorkArea $handle', win)
        self.assertIn('Test-ElementInWindow $Element $script:yardHandle', win)
        self.assertIn('Assert-PointerTargetVisible $Element $script:yardHandle', win)
        self.assertIn('under the taskbar', win)

    def test_windows_caption_rescale_and_uia_crops_avoid_fixed_geometry(self):
        repo = Path(__file__).parents[1]
        win = (repo / 'scripts/windows.ps1').read_text(encoding='utf-8')
        self.assertNotIn('[Math]::Min(1100, $original.Width)', win)
        self.assertIn('function Get-WindowRelativeRegion(', win)
        self.assertIn('function Get-VisibleClientRect(', win)
        self.assertIn('public static void ScrollWheel(', win)
        self.assertIn('if ($Phrase -and -not $FocusedPlaceholder)', win)

        settings_ui = (repo / 'features/settings-ui/windows.ps1').read_text(encoding='utf-8')
        self.assertIn("Get-WindowRelativeRegion $toast", settings_ui)
        self.assertIn("Read-Card reset-toast @($toastMessage) -Phrase -Region $toastRegion", settings_ui)
        self.assertIn("Page size UIA ValuePattern == '10'", settings_ui)

        i18n_win = (repo / 'features/i18n/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('function Get-I18nPaletteRegion', i18n_win)
        self.assertIn("Read-I18nCard no-matches phrase @('vie', 'Không có kết quả') -RegionScript { Get-I18nPaletteRegion }", i18n_win)

        forced = (repo / 'features/windows-forced-colors/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertNotIn('$client.X + 400, $client.Y + 500', forced)
        ext_open = (repo / 'features/external-open/windows.ps1').read_text(encoding='utf-8')
        self.assertNotIn('$bounds.Left + 65), [int]($bounds.Top + 200)', ext_open)
        self.assertIn('Assert-PointInWindowAndWorkArea $clickX $clickY $script:yardHandle $Label', ext_open)

    def test_windows_settings_click_helpers_scroll_controls_into_view(self):
        repo = Path(__file__).parents[1]
        common = (repo / 'features/settings-page/common.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('function Ensure-SettingsControlInView(', common)
        self.assertIn('function Click-SettingsElement(', common)
        self.assertIn('[DesktopInput]::ScrollWheel(', common)
        self.assertIn("SendKeys]::SendWait('{TAB}')", common)
        for rel in (
            'features/settings-ui/windows.ps1',
            'features/vscode-themes/windows.ps1',
            'features/icon-registry/windows.ps1',
            'features/i18n/windows.ps1',
        ):
            text = (repo / rel).read_text(encoding='utf-8-sig')
            self.assertIn('Click-SettingsElement', text, rel)
        sg = (repo / 'features/settings-groups/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('Ensure-SettingsControlInView', sg)
        self.assertIn('Focused Advanced button not scrolled into view (settings-groups.md:70)', sg)

    def test_i18n_palette_phrase_accepts_merged_line_and_stays_strict(self):
        repo = Path(__file__).parents[1]
        spec = importlib.util.spec_from_file_location('i18n_checks', repo / 'features/i18n/checks.py')
        i18n = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(i18n)
        img = self.home / 'no-matches.png'
        img.write_bytes(b'')
        merged = 'Bản địa hóa\nXin chào Không có kết quả\nChào mừng Linh!\n'
        with patch.object(i18n.subprocess, 'check_output', return_value=merged):
            i18n.screen('tesseract', str(img), 'vie', ['Không có kết quả'], phrase=True)
        for bad in (
            'Xin chào Không có kết qu\n',
            'Xin chào Không có ket qua\n',
            'Xin chào Không có kết quảx\n',
            'Xin chào No matches\n',
            'Xin chào\n',
        ):
            with self.subTest(bad=bad), \
                 patch.object(i18n.subprocess, 'check_output', return_value=bad), \
                 self.assertRaises(SystemExit):
                i18n.screen('tesseract', str(img), 'vie', ['Không có kết quả'], phrase=True)

    def test_tours_sidebar_manifest_scripts_and_s47_pin(self):
        repo = Path(__file__).parents[1]
        pin = 'f1634e30f8105c97959d2188b8b17f71fc608090'
        plan = features.selected_features('tours-sidebar')
        self.assertEqual(len(plan), 1)
        manifest = plan[0]
        self.assertEqual(manifest['commit'], pin)
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        expected_cases = [
            'tours-sidebar-fresh',
            'tours-sidebar-open',
            'tours-sidebar-enter',
            'tours-sidebar-variable',
            'tours-sidebar-vi',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertEqual(features.issue_matrix(plan), [])

        ts_sh = (repo / 'features/tours-sidebar/linux.sh').read_text(encoding='utf-8')
        ts_ps = (repo / 'features/tours-sidebar/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('tours_sidebar_case() {', ts_sh)
        self.assertNotIn('tours_sidebar_case() (', ts_sh)
        self.assertIn('ctrl+shift+w', ts_sh)
        self.assertIn("'^+w'", ts_ps)

        readme = (repo / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`tours-sidebar`', readme)
        self.assertTrue((repo / 'features/tours-sidebar/coverage.md').is_file())
        self.assertIn('tours-sidebar', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))

        for slug in ('page-tabs', 'tour-tabs', 'window-bars', 'keyboard-navigation', 'tours-sidebar'):
            data = json.loads((repo / 'features' / slug / 'feature.json').read_text(encoding='utf-8'))
            self.assertEqual(data['commit'], pin, slug)

        # S47 keyboard-navigation and window-bars checks reflect Toggle Left Side Bar / Tours / no root tab.
        kb_sh = (repo / 'features/keyboard-navigation/linux.sh').read_text(encoding='utf-8')
        kb_ps = (repo / 'features/keyboard-navigation/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('Toggle Left Side Bar', kb_sh)
        self.assertIn('Toggle Left Side Bar', kb_ps)
        self.assertIn('kbnav_close_clean', kb_sh)
        self.assertIn('Close-KbNavClean', kb_ps)

        wb_py = (repo / 'features/window-bars/checks.py').read_text(encoding='utf-8')
        self.assertNotIn('spec["root_tab"]', wb_py)
        self.assertIn('spec["title_middle_item"]', wb_py)

    def test_shared_environment_warn_rule_and_toggle_icon_drivers(self):
        repo = Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            logs = root / 'tours-sidebar-fresh' / 'home' / 'logs'
            logs.mkdir(parents=True)
            rows = [
                dict(kind='group-start', id=1, name='app-startup', fields={}),
                dict(kind='line', t=100, group=1, level='ERROR', target='gpui_platform_linux::linux::x11::client',
                     message='Found no xinput mouse pointers.', known='gpui-x11-no-xinput-pointers', fields={}),
                dict(kind='group-start', id=2, name='app-running', fields={}),
                dict(kind='line', t=200, group=2, level='WARN', target='yard_shell::system_events',
                     message='system events: power-source unavailable', fields={}),
                dict(kind='line', t=210, group=2, level='WARN', target='yard_shell::system_events',
                     message='system events: power-saver unavailable', fields={}),
                dict(kind='line', t=220, group=2, level='WARN', target='yard_shell::system_events',
                     message='system events: network unavailable', fields={}),
                dict(kind='line', t=230, group=2, level='WARN', target='yard_shell::system_events',
                     message='system events: display-events unavailable', fields={}),
            ]
            (logs / 'lifecycle.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')
            (logs / 'yard.log').write_text(
                '2026-12-19T10:00:00+00:00 INFO  [yard_log::diagnostic_log] yard 0.1.0 (vn.risotech.yard) starting\n'
                '2026-12-19T10:00:00+00:00 ERROR [gpui_platform_linux::linux::x11::client] Found no xinput mouse pointers.\n'
                '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: power-source unavailable\n'
                '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: power-saver unavailable\n'
                '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: network unavailable\n'
                '2026-12-19T10:00:00+00:00 WARN  [yard_shell::system_events] system events: display-events unavailable\n',
                encoding='utf-8',
            )
            with patch.dict(os.environ, RESULTS=str(root)):
                report = module('results')
                detail, failed, env_count, restarts, known = report.diagnostic_check(
                    'tours-sidebar-fresh', 'linux', None, (), check_trace_errors=True,
                    home=logs.parent, check_warnings=True,
                )
                self.assertFalse(failed, detail)
                self.assertEqual(restarts, 0)
                self.assertEqual(known, [])
                # Only environment ERRORs count toward environment_error_count.
                self.assertEqual(env_count, 1)
                md = report.render_markdown(
                    'linux', 'ubuntu-24.04', 'sys', 'https://example.invalid', 'ref', 'sha',
                    [dict(label='tours-sidebar', commit='ddcdbb22')],
                    [dict(case='tours-sidebar-fresh', status='PASS', detail='ok', evidence=[],
                          environment_error_count=env_count)],
                )
                self.assertEqual(md.count('**Environment** —'), 1)
                # Windows must not accept Linux-only system_events WARNs.
                _, win_failed, *_ = report.diagnostic_check(
                    'tours-sidebar-fresh', 'windows', None, (), check_trace_errors=True,
                    home=logs.parent, check_warnings=True,
                )
                self.assertTrue(win_failed)

        # Drivers capture toggle button state (YARD#87) and Linux chrome checks accept toggle button.
        for rel in ('features/tours-sidebar/windows.ps1', 'features/tour-tabs/windows.ps1'):
            ps = (repo / rel).read_text(encoding='utf-8-sig')
            self.assertIn('[System.Windows.Automation.TogglePattern]::Pattern', ps, rel)
            self.assertIn('ToggleState', ps, rel)
        for rel in ('features/tours-sidebar/linux-atspi.py', 'features/tour-tabs/linux-atspi.py'):
            py = (repo / rel).read_text(encoding='utf-8')
            self.assertIn('Atspi.StateType.PRESSED', py, rel)
            self.assertIn('Atspi.StateType.CHECKED', py, rel)
        self.assertIn("--not-role 'push button,toggle button'",
                      (repo / 'features/window-bars/linux.sh').read_text(encoding='utf-8'))
        self.assertIn("--name Tours --role 'push button,toggle button'",
                      (repo / 'features/keyboard-navigation/linux.sh').read_text(encoding='utf-8'))

    def test_tabs_trailing_actions_manifest_scripts_and_pin(self):
        repo = Path(__file__).parents[1]
        pin = 'f1634e30f8105c97959d2188b8b17f71fc608090'
        plan = features.selected_features('tabs-trailing-actions')
        self.assertEqual(len(plan), 1)
        manifest = plan[0]
        self.assertEqual(manifest['commit'], pin)
        self.assertEqual(manifest['tour'], 'LAYOUT_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        expected_cases = [
            'tab-actions-layout',
            'tab-actions-count',
            'tab-actions-popup',
            'tab-actions-keys',
            'tab-actions-narrow',
            'tab-actions-drop',
            'tab-actions-zoom',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertEqual(features.issue_matrix(plan), [])

        sh = (repo / 'features/tabs-trailing-actions/linux.sh').read_text(encoding='utf-8')
        ps = (repo / 'features/tabs-trailing-actions/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('tab_actions_case() {', sh)
        self.assertNotIn('tab_actions_case() (', sh)
        self.assertIn('tab_actions_close_clean', sh)
        self.assertIn('Close-TabActionsClean', ps)

        readme = (repo / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`tabs-trailing-actions`', readme)
        self.assertTrue((repo / 'features/tabs-trailing-actions/coverage.md').is_file())
        self.assertIn('tabs-trailing-actions', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))

    def test_list_row_controls_manifest_scripts_and_pin(self):
        repo = Path(__file__).parents[1]
        pin = 'f1634e30f8105c97959d2188b8b17f71fc608090'
        plan = features.selected_features('list-row-controls')
        self.assertEqual(len(plan), 1)
        manifest = plan[0]
        self.assertEqual(manifest['commit'], pin)
        self.assertEqual(manifest['tour'], 'VIRTUAL_LIST_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        expected_cases = [
            'rowctl-tree',
            'rowctl-tab',
            'rowctl-back',
            'rowctl-act',
            'rowctl-remove',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertEqual(features.issue_matrix(plan), [])

        sh = (repo / 'features/list-row-controls/linux.sh').read_text(encoding='utf-8')
        ps = (repo / 'features/list-row-controls/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('rowctl_case() {', sh)
        self.assertNotIn('rowctl_case() (', sh)
        self.assertIn('rowctl_close_clean', sh)
        self.assertIn('Close-RowCtlClean', ps)

        readme = (repo / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`list-row-controls`', readme)
        self.assertTrue((repo / 'features/list-row-controls/coverage.md').is_file())
        self.assertIn('list-row-controls', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))

    def test_text_area_grow_manifest_scripts_and_pin(self):
        repo = Path(__file__).parents[1]
        pin = 'f1634e30f8105c97959d2188b8b17f71fc608090'
        plan = features.selected_features('text-area-grow')
        self.assertEqual(len(plan), 1)
        manifest = plan[0]
        self.assertEqual(manifest['commit'], pin)
        self.assertEqual(manifest['tour'], 'TEXT_AREA_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        self.assertEqual(manifest['lifecycle_trace_targets'], ['yard_ui::text_area'])
        expected_cases = [
            'grow-type',
            'grow-limit',
            'grow-send',
            'grow-width',
            'grow-notes',
            'text-area-grow-drag-keeps-parent',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertEqual(features.issue_matrix(plan), [])

        sh = (repo / 'features/text-area-grow/linux.sh').read_text(encoding='utf-8')
        ps = (repo / 'features/text-area-grow/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('grow_case() {', sh)
        self.assertNotIn('grow_case() (', sh)
        self.assertIn('grow_close_clean', sh)
        self.assertIn('Close-GrowClean', ps)

        readme = (repo / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`text-area-grow`', readme)
        self.assertTrue((repo / 'features/text-area-grow/coverage.md').is_file())
        self.assertIn('text-area-grow', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))

    def test_text_completion_manifest_scripts_and_pin(self):
        repo = Path(__file__).parents[1]
        pin = 'f1634e30f8105c97959d2188b8b17f71fc608090'
        plan = features.selected_features('text-completion')
        self.assertEqual(len(plan), 1)
        manifest = plan[0]
        self.assertEqual(manifest['commit'], pin)
        self.assertEqual(manifest['tour'], 'TEXT_AREA_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        self.assertEqual(manifest['lifecycle_trace_targets'],
                         ['yard_ui::text_input::completion', 'yard_ui::text_area'])
        expected_cases = [
            'complete-open',
            'complete-keys',
            'complete-pending',
            'complete-closed-keys',
            'complete-dialog',
        ]
        self.assertEqual(manifest['cases']['linux'], expected_cases)
        self.assertEqual(manifest['cases']['windows'], expected_cases)
        self.assertEqual(features.issue_matrix(plan), [])

        sh = (repo / 'features/text-completion/linux.sh').read_text(encoding='utf-8')
        ps = (repo / 'features/text-completion/windows.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('complete_case() {', sh)
        self.assertNotIn('complete_case() (', sh)
        self.assertIn('complete_close_clean', sh)
        self.assertIn('Close-CompleteClean', ps)

        readme = (repo / 'README.md').read_text(encoding='utf-8')
        self.assertIn('`text-completion`', readme)
        self.assertTrue((repo / 'features/text-completion/coverage.md').is_file())
        self.assertIn('text-completion', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))

    def test_text_completion_lifecycle_filter_traces_text_area_edits(self):
        result = subprocess.run(
            [sys.executable, str(features.REPO / 'scripts/features.py'),
             'lifecycle', '--feature', 'text-completion'],
            capture_output=True, text=True, check=True,
        )
        self.assertIn('yard_ui::text_area=trace', result.stdout.strip().split(','))

    def test_markdown_manifest_scripts_and_pin(self):
        repo = Path(__file__).parents[1]
        manifest = features.selected_features('markdown')[0]
        self.assertEqual(manifest['commit'], 'f1634e30f8105c97959d2188b8b17f71fc608090')
        self.assertEqual(manifest['tour'], 'MARKDOWN_TOUR')
        self.assertEqual(manifest['issues'], {'linux': 0, 'windows': 0})
        cases = ['markdown-render', 'markdown-select-copy', 'markdown-copy-code', 'markdown-stream', 'markdown-large']
        self.assertEqual(manifest['cases'], {'linux': cases, 'windows': cases})
        self.assertEqual(features.issue_matrix([manifest]), [])
        self.assertIn('markdown', (repo / 'features.txt').read_text().strip().split(','))
        self.assertIn('Close-MarkdownClean', (repo / 'features/markdown/windows.ps1').read_text())
        self.assertIn('ctrl+shift+w', (repo / 'features/markdown/linux.sh').read_text())

    def test_headless_feature_cargo_steps_continue_and_verify_refuses_failure(self):
        root = Path(__file__).resolve().parents[1]
        workflow = (root / '.github/workflows/runner-tests.yml').read_text(encoding='utf-8')
        linux, rest = workflow.split('\n  windows:', 1)
        windows, _ = rest.split('\n  record:', 1)
        checks = (
            (linux, 'Test Linux desktop proxy without a desktop session'),
            (linux, 'Test file watching without a desktop session'),
            (windows, 'Test file watching without a desktop session'),
        )
        for section, name in checks:
            with self.subTest(step=name, os='linux' if section is linux else 'windows'):
                start = section.index(f'- name: {name}')
                tours = section.index('- name: Run tours')
                self.assertLess(start, tours)
                next_step = section.index('\n      - name:', start + 1)
                block = section[start:next_step]
                self.assertIn('continue-on-error: true', block)

        cases = (
            ('http-client', 'features/http-client/linux-proxy-tests.sh',
             'http-desktop-proxy-tests', 'http-desktop-proxy-tests.log'),
            ('file-watch', 'features/file-watch/linux-tests.sh',
             'file-watch-tests', 'file-watch-tests.log'),
        )
        for slug, script, case_name, log_name in cases:
            with self.subTest(feature=slug), tempfile.TemporaryDirectory() as temporary:
                folder = Path(temporary)
                results = folder / 'results'
                cargo = folder / 'cargo'
                cargo.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nexit "$FAKE_CARGO_STATUS"\n')
                cargo.chmod(0o755)
                env = dict(
                    os.environ,
                    PATH=str(folder) + os.pathsep + os.environ['PATH'],
                    RESULTS=str(results),
                    FAKE_CARGO_STATUS='42',
                    YARD_FEATURES=slug,
                    GITHUB_SERVER_URL='https://example.invalid',
                    GITHUB_REPOSITORY='org/repo',
                    GITHUB_RUN_ID='123',
                    GITHUB_STEP_SUMMARY=str(folder / 'summary.md'),
                )
                run = subprocess.run(['bash', str(root / script)], cwd=folder, env=env,
                                     text=True, capture_output=True, timeout=10)
                self.assertEqual(run.returncode, 42, run.stderr)
                recorded = (results / case_name / 'result.txt').read_text(encoding='utf-8').splitlines()
                self.assertEqual(recorded[0], 'FAIL')
                self.assertIn(log_name, recorded[1])
                render = subprocess.run(['python3', str(root / 'scripts/results.py'), 'render', 'linux'],
                                        cwd=root, env=env, text=True, capture_output=True, timeout=10)
                self.assertEqual(render.returncode, 0, render.stderr)
                data = json.loads((results / 'results.json').read_text(encoding='utf-8'))
                row = next(r for r in data['results'] if r['case'] == case_name)
                self.assertEqual(row['status'], 'FAIL')
                self.assertIn(log_name, row['evidence'])
                verify = subprocess.run(['python3', str(root / 'scripts/results.py'), 'verify'],
                                        cwd=root, env=env, text=True, capture_output=True, timeout=10)
                self.assertEqual(verify.returncode, 1, verify.stderr)

    def test_tray_uses_shared_build_and_checks_button_rows(self):
        repo = Path(__file__).resolve().parents[1]
        self.assertIn('tray', (repo / 'features.txt').read_text(encoding='utf-8').strip().split(','))
        self.assertFalse((repo / 'features/tray/build.py').exists())
        self.assertFalse((repo / 'features/tray/wire-tour.patch').exists())
        linux_script = (repo / 'features/tray/linux.sh').read_text(encoding='utf-8')
        self.assertNotIn('before_feature_build', linux_script)
        self.assertNotIn('feature_build_script', linux_script)
        report_script = (repo / 'features/tray/report.py').read_text(encoding='utf-8')
        self.assertNotIn('The runner wired tray_tour', report_script)

        spec = importlib.util.spec_from_file_location('tray_checks', repo / 'features/tray/checks.py')
        tray_checks = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tray_checks)

        # (left, top, right, bottom)
        cases = (
            ('wide-row', [(20, 40, 120, 80), (140, 40, 260, 80), (280, 40, 400, 80), (20, 140, 140, 180)], True),
            ('row-jitter', [(20, 40, 120, 80), (140, 50, 260, 90), (280, 32, 400, 72), (20, 140, 140, 180)], True),
            ('narrow-wrap', [(20, 40, 120, 80), (140, 40, 260, 80), (20, 100, 140, 140), (20, 190, 140, 230)], True),
            ('one-per-row', [(20, 40, 120, 80), (20, 100, 140, 140), (20, 160, 140, 200), (20, 240, 140, 280)], True),
            ('swapped-in-row', [(140, 40, 260, 80), (20, 40, 120, 80), (280, 40, 400, 80), (20, 140, 140, 180)], False),
            ('swapped-after-wrap', [(20, 40, 120, 80), (20, 100, 140, 140), (140, 40, 260, 80), (20, 190, 140, 230)], False),
            ('second-group-above', [(20, 140, 120, 180), (140, 140, 260, 180), (280, 140, 400, 180), (20, 40, 140, 80)], False),
        )
        for name, rects, expected in cases:
            with self.subTest(layout=name):
                self.assertEqual(tray_checks.button_order_ok(rects), expected)

        def make_tsv(entries):
            header = 'level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
            rows = []
            for idx, (label, (left, top, right, bottom)) in enumerate(entries, 1):
                rows.append(f'5\t1\t{idx}\t1\t1\t1\t{left}\t{top}\t{right - left}\t{bottom - top}\t95\t{label}\n')
            return header + ''.join(rows)

        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / 'buttons.png'
            image.write_bytes(b'')
            wide_tsv = make_tsv([
                ('Show tray', (20, 40, 120, 80)),
                ('Change menu', (140, 40, 260, 80)),
                ('Remove tray', (280, 40, 400, 80)),
                ('Invalid icon', (20, 140, 140, 180)),
            ])
            with patch.object(tray_checks.subprocess, 'check_output', return_value=wide_tsv):
                tray_checks.screen('tesseract', image, 'card', None)
            swapped_tsv = make_tsv([
                ('Change menu', (20, 40, 120, 80)),
                ('Show tray', (140, 40, 260, 80)),
                ('Remove tray', (280, 40, 400, 80)),
                ('Invalid icon', (20, 140, 140, 180)),
            ])
            with patch.object(tray_checks.subprocess, 'check_output', return_value=swapped_tsv):
                with self.assertRaises(SystemExit):
                    tray_checks.screen('tesseract', image, 'card', None)


if __name__ == '__main__':
    unittest.main()

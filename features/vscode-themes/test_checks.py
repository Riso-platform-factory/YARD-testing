"""Locate the right-aligned swatch without depending on card position or color."""
import unittest
from checks import find_swatches
from checks import DERIVED_THEME, seed_derived, derived_logs
from checks import derived_pixels, check_logs
from unittest.mock import patch
import json
from pathlib import Path
import tempfile


class SwatchEvidence(unittest.TestCase):
    def test_log_checks_read_rotated_trace_and_reject_color_leaks(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            logs = home / 'logs'
            logs.mkdir()
            (home / 'config').mkdir()
            (home / 'config/settings.json').write_text(json.dumps({'theme': {'dark': 'Mine'}}))
            for mode, color, diagnostic in (
                    ('no-missing-dark-modern', '#3ba4cb', ''),
                    ('missing-mine', '#221133', '1 WARN [yard_ui::theme_catalog] theme Mine is not registered\n')):
                (logs / 'yard.log').write_text(diagnostic)
                (logs / 'lifecycle.jsonl').write_text('{}\n')
                old = logs / 'lifecycle.old.jsonl'
                old.write_text('{}\n')
                check_logs([mode, str(home)])
                for source in (old, logs / 'lifecycle.jsonl'):
                    source.write_text(json.dumps({'kind': 'line', 'fields': {'color': color}}) + '\n')
                    with self.subTest(mode=mode, source=source.name), self.assertRaises(SystemExit):
                        check_logs([mode, str(home)])
                    source.write_text('{}\n')

    def test_derived_case_checks_actual_heading_and_fixture_background(self):
        root = Path(__file__).resolve().parent
        self.assertIn("card derived-theme 'Registered themes'", (root/'linux.sh').read_text())
        self.assertIn("Read-Card derived-theme @('Registered themes')", (root/'windows.ps1').read_text(encoding='utf-8-sig'))
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder)/'surface.png'
            pixels = [bytearray([245,247,250]*20) for _ in range(20)]
            with patch('checks.read_png', return_value=(20,20,3,pixels)):
                derived_pixels(image)
                evidence = json.loads(image.with_name('derived-pixel-subcheck.json').read_text())
                self.assertEqual(evidence['background']['status'],'PASS')
                self.assertEqual(evidence['derived-key-pixels']['status'],'BLOCKED')
                for row in pixels: row[:] = bytes([255,255,255])*20
                with self.assertRaises(AssertionError): derived_pixels(image)

    def test_derived_fixture_omits_derived_keys_and_contains_invalid_accent(self):
        style = DERIVED_THEME['themes'][0]['style']
        for key in ('border','panel_background','element_hover','accents'): self.assertIn(key,style)
        for key in ('pane_group_border','panel_overlay_background','panel_overlay_hover'): self.assertNotIn(key,style)
        self.assertEqual(len(style['panel_background']),9)
        self.assertEqual(style['accents'][1],'invalid-accent-fixture')

    def test_derived_logs_require_apply_one_warning_no_colour_and_no_appearance_change(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder); seed_derived(home); (home/'logs').mkdir()
            trace = home/'logs/lifecycle.jsonl'; diag = home/'logs/yard.log'
            apply = {'kind':'group-start','name':'theme-apply','fields':{'theme':'Round22 Light'}}
            good = '1 WARN [yard_ui::theme_catalog] the theme file derived.json has an invalid color for accents key "1"\n'
            def write(rows, message):
                trace.write_text('\n'.join(json.dumps(r) for r in rows));diag.write_text(message)
            write([apply],good);derived_logs(home)
            for rows,message in (([],good),([apply],''),([apply],good*2),
                                 ([apply,{'name':'appearance-change'}],good),([apply],good+'#315579')):
                write(rows,message)
                with self.assertRaises(AssertionError): derived_logs(home)

    def test_plain_shell_pixel_case_is_explicitly_blocked_on_both_platforms(self):
        root = Path(__file__).resolve().parent
        for system in ('linux','windows'):
            self.assertIn('themes-plain-shell-text',json.loads((root/'feature.json').read_text())['cases'][system])
        self.assertIn('return 77',(root/'linux.sh').read_text())
        self.assertIn('DesktopInputUnavailableException',(root/'windows.ps1').read_text(encoding='utf-8-sig'))
    def test_rounded_bordered_swatch_changes_run_width(self):
        rows=[bytearray([31,31,31]*700) for _ in range(200)]
        for y in range(120,142):
            inset=3 if y in (120,141) else 1 if y in (121,122,139,140) else 0
            left,right=529+inset,559-inset
            rows[y][left*3:right*3]=bytes([68,68,68])*(right-left)
        points=find_swatches(700,200,3,rows,0,0,1)
        self.assertEqual(len(points),1)
        self.assertTrue(120<points[0][1]<142)

    def test_swatches_move_with_tabs_and_right_aligned_rows(self):
        for scale in (1,2):
            for left in (30,220,580):
                width,height=700*scale,240*scale
                rows=[bytearray([31,31,31]*width) for _ in range(height)]
                for y in range(120*scale,144*scale):
                    rows[y][left*scale*3:(left+32)*scale*3]=bytes([59,164,203])*32*scale
                points=find_swatches(width,height,3,rows,0,0,scale)
                self.assertEqual(len(points),1)
                x,y=points[0]
                self.assertTrue(left*scale<x<(left+32)*scale)
                self.assertTrue(120*scale<y<144*scale)

    def test_background_and_wide_controls_do_not_count_as_swatch(self):
        rows=[bytearray([31,31,31]*400) for _ in range(180)]
        for y in range(80,104):rows[y][100*3:250*3]=bytes([60,60,60])*150
        self.assertEqual(find_swatches(400,180,3,rows,0,0,1),[])


if __name__=='__main__':unittest.main()

"""Build hooks use runpy from the YARD checkout, without scripts on sys.path."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class IsolatedScriptImports(unittest.TestCase):
    def test_log_readers_load_from_runpy_outside_the_script_directory(self):
        scripts = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, RESULTS=str(Path(folder) / 'results'))
            for name in ('sample-checks.py', 'tour-case.py', 'results.py', 'reveal-checks.py'):
                with self.subTest(script=name):
                    result = subprocess.run([
                        sys.executable, '-I', '-c',
                        'import runpy, sys; runpy.run_path(sys.argv[1], run_name="import_test")',
                        str(scripts / name)], cwd=folder, env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()

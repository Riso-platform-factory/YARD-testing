"""Build the real sample without modifying its sources."""
from pathlib import Path
import runpy
import sys
sys.argv = ['sample-checks.py', 'build', str(Path.cwd())]
runpy.run_path(str(Path(__file__).resolve().parents[2] / 'scripts/sample-checks.py'), run_name='__main__')

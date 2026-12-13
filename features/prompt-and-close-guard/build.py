"""Build both real applications at the lead's pin; never alter their sources."""
import subprocess

subprocess.run(['cargo', 'build', '--locked', '-p', 'pocket_tasks'], check=True)
subprocess.run(['cargo', 'build', '--locked', '-p', 'yard', '--features', 'dev'], check=True)

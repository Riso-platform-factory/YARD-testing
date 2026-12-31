"""Record the outcome of the file-watch cargo test step without aborting tours."""
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import read_log_text

CASE = "file-watch-tests"
LOG_NAME = "file-watch-tests.log"
OK_RE = re.compile(r"^test result: ok\.", re.MULTILINE)
FAILED_RE = re.compile(r"^test result: FAILED\.", re.MULTILINE)


def evaluate(log_path):
    if not log_path.is_file():
        return "FAIL", f"Missing {LOG_NAME} from the workflow test step."
    text = read_log_text(log_path).replace("\r\n", "\n").replace("\r", "\n")
    if FAILED_RE.search(text):
        lines = [line for line in text.splitlines() if FAILED_RE.search(line)]
        return "FAIL", f"File-watch tests failed: {'; '.join(lines)}. See {LOG_NAME}."
    ok_lines = [line for line in text.splitlines() if OK_RE.search(line)]
    if not ok_lines:
        return "FAIL", f"No passing test result summary found in {LOG_NAME}."
    return "PASS", f"All file-watch test binaries passed ({len(ok_lines)} summaries). See {LOG_NAME}."


def write_result(results_dir, status, detail):
    case_dir = Path(results_dir) / CASE
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "result.txt").write_text(f"{status}\n{detail}\n", encoding="utf-8")
    (case_dir / "checks.txt").write_text(f"{detail}\n", encoding="utf-8")


def main():
    _source, results = sys.argv[1:3]
    results_path = Path(results)
    result_file = results_path / CASE / "result.txt"
    if result_file.is_file():
        recorded = result_file.read_text(encoding="utf-8-sig").splitlines()
        if recorded and recorded[0].strip() == "FAIL":
            print("\n".join(recorded))
            return
    status, detail = evaluate(results_path / LOG_NAME)
    write_result(results_path, status, detail)
    print(f"{status}: {detail}")


if __name__ == "__main__":
    main()

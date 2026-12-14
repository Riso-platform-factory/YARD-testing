"""Retry Linux window capture and OCR until expected draft text renders."""
import argparse
from pathlib import Path
import subprocess
import sys
import time

RESULTS_SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/results.py'
DEFAULT_TIMEOUT = 20.0
DEFAULT_MIN_ATTEMPTS = 3
DEFAULT_INTERVAL = 0.25
DEFAULT_CAPTURE_TIMEOUT = 8.0
DEFAULT_OCR_TIMEOUT = 15.0


class AttemptError(RuntimeError):
    """Single capture or OCR attempt did not observe the expected text."""


class DraftOcrTimeout(RuntimeError):
    """Expected text was not recognized within the retry budget."""


def capture_window(window_id, image, *, timeout=DEFAULT_CAPTURE_TIMEOUT, run=subprocess.run):
    """Capture the window at 200% scale, replacing image only on a valid capture."""
    if timeout <= 0:
        raise ValueError('capture timeout must be positive')
    image = Path(image)
    image.parent.mkdir(parents=True, exist_ok=True)
    temp = image.with_name(f'.{image.stem}.tmp{image.suffix}')
    try:
        try:
            completed = run(
                ['import', '-window', str(window_id), '-resize', '200%', str(temp)],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AttemptError(f'import timed out after {timeout:g}s') from exc
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or f'exit {completed.returncode}').strip()
            raise AttemptError(f'import failed: {detail}')
        if not temp.is_file() or temp.stat().st_size == 0:
            raise AttemptError(f'import produced no image for {image.name}')
        temp.replace(image)
        # Drop any OCR transcript from an earlier capture so .png and .txt stay paired.
        image.with_suffix('.txt').unlink(missing_ok=True)
    finally:
        temp.unlink(missing_ok=True)


def recognize_text(
    image,
    expected,
    *,
    phrase=False,
    engine='tesseract',
    results_script=RESULTS_SCRIPT,
    python=sys.executable,
    timeout=DEFAULT_OCR_TIMEOUT,
    run=subprocess.run,
):
    """Run the shared results.py OCR check without loosening matching rules."""
    if timeout <= 0:
        raise ValueError('OCR timeout must be positive')
    command = [str(python), str(results_script), 'ocr', str(engine), str(image), *expected]
    if phrase:
        command.append('--phrase')
    try:
        completed = run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AttemptError(f'OCR timed out after {timeout:g}s') from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or f'OCR exited {completed.returncode}').strip()
        raise AttemptError(detail)
    return completed.stdout.strip()


def wait_for_ocr(
    capture,
    recognize,
    *,
    timeout=DEFAULT_TIMEOUT,
    min_attempts=DEFAULT_MIN_ATTEMPTS,
    interval=DEFAULT_INTERVAL,
    monotonic=time.monotonic,
    sleep=time.sleep,
):
    """Retry capture + OCR until text matches or both min_attempts and deadline pass."""
    if timeout < 0:
        raise ValueError('timeout must be non-negative')
    if min_attempts < 1:
        raise ValueError('min_attempts must be at least 1')
    if interval < 0:
        raise ValueError('interval must be non-negative')
    deadline = monotonic() + timeout
    attempts = 0
    last_error = 'no attempts executed'
    while True:
        attempts += 1
        try:
            capture()
            return recognize(), attempts
        except AttemptError as exc:
            last_error = str(exc).strip() or exc.__class__.__name__
        if attempts >= min_attempts and monotonic() >= deadline:
            raise DraftOcrTimeout(
                f'OCR failed after {attempts} attempts '
                f'(timeout {timeout:g}s, min_attempts {min_attempts}): {last_error}'
            )
        sleep(interval)


def wait_for_draft_ocr(
    window_id,
    image,
    expected,
    *,
    phrase=False,
    engine='tesseract',
    timeout=DEFAULT_TIMEOUT,
    min_attempts=DEFAULT_MIN_ATTEMPTS,
    interval=DEFAULT_INTERVAL,
    capture_timeout=DEFAULT_CAPTURE_TIMEOUT,
    ocr_timeout=DEFAULT_OCR_TIMEOUT,
    results_script=RESULTS_SCRIPT,
    python=sys.executable,
    run=subprocess.run,
    monotonic=time.monotonic,
    sleep=time.sleep,
):
    """Capture the target window and run shared OCR with bounded retries."""
    return wait_for_ocr(
        lambda: capture_window(window_id, image, timeout=capture_timeout, run=run),
        lambda: recognize_text(
            image,
            expected,
            phrase=phrase,
            engine=engine,
            results_script=results_script,
            python=python,
            timeout=ocr_timeout,
            run=run,
        ),
        timeout=timeout,
        min_attempts=min_attempts,
        interval=interval,
        monotonic=monotonic,
        sleep=sleep,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description='Wait for expected draft text via window capture and OCR.')
    parser.add_argument('window')
    parser.add_argument('image', type=Path)
    parser.add_argument('text', nargs='+')
    parser.add_argument('--phrase', action='store_true')
    parser.add_argument('--engine', default='tesseract')
    parser.add_argument('--timeout', type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument('--min-attempts', type=int, default=DEFAULT_MIN_ATTEMPTS)
    parser.add_argument('--interval', type=float, default=DEFAULT_INTERVAL)
    parser.add_argument('--capture-timeout', type=float, default=DEFAULT_CAPTURE_TIMEOUT)
    parser.add_argument('--ocr-timeout', type=float, default=DEFAULT_OCR_TIMEOUT)
    args = parser.parse_args(argv)
    try:
        output, attempts = wait_for_draft_ocr(
            args.window,
            args.image,
            args.text,
            phrase=args.phrase,
            engine=args.engine,
            timeout=args.timeout,
            min_attempts=args.min_attempts,
            interval=args.interval,
            capture_timeout=args.capture_timeout,
            ocr_timeout=args.ocr_timeout,
        )
    except DraftOcrTimeout as exc:
        raise SystemExit(f'{args.image.name}: {exc}') from None
    print(f'{output} (attempt {attempts})' if attempts > 1 else output)


if __name__ == '__main__':
    main()

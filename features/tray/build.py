"""Build YARD with the tray tour registered for this runner."""

from pathlib import Path
import subprocess

WIRING_NOTE = "The runner wired tray_tour into the development app for this build."


def main():
    cargo = ["cargo", "build", "--locked", "--package", "yard", "--features", "dev"]
    review = Path("app/yard/src/dev/review.rs")
    if '("tray_tour", tray_tour::init)' in review.read_text(encoding="utf-8"):
        return subprocess.call(cargo)

    patch = Path(__file__).with_name("wire-tour.patch").resolve()
    originals = {
        path: path.read_bytes()
        for path in (review, Path("app/yard/Cargo.toml"), Path("Cargo.lock"))
    }
    subprocess.run(["git", "apply", "--ignore-space-change", str(patch)], check=True)
    try:
        print(WIRING_NOTE, flush=True)
        return subprocess.call(cargo)
    finally:
        for path, contents in originals.items():
            path.write_bytes(contents)


if __name__ == "__main__":
    raise SystemExit(main())

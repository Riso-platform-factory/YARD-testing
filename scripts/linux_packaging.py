"""Linux package inspection shared by linux-flatpak and bundle-symbols."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile


FEDORA_CONTAINER_IMAGE = "fedora:latest"


def run_command(cmd, *, cwd=None, env=None, timeout=None):
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def extract_rpm_archive(rpm_path, extract_dir, *, runner=run_command, which=None, errors=None):
    extract_path = Path(extract_dir).resolve()
    extract_path.mkdir(parents=True, exist_ok=True)
    rpm_file = Path(rpm_path).resolve()
    if which is None:
        which = shutil.which
    if errors is None:
        errors = []

    # 1. Preferred: bsdtar (libarchive) reads RPM headers and zstd/gzip/xz payloads natively
    # without an rpm2cpio|cpio pipe (avoiding Ubuntu 24.04 rpm2cpio EPIPE/payload exit 1).
    bsdtar = which("bsdtar")
    if bsdtar:
        code, _out, err = runner([bsdtar, "-xf", str(rpm_file), "-C", str(extract_path)], timeout=120)
        if code == 0 and any(extract_path.iterdir()):
            return "bsdtar"
        errors.append(f"bsdtar exited {code}: {err.strip()}")
        shutil.rmtree(extract_path, ignore_errors=True)
        extract_path.mkdir(parents=True, exist_ok=True)

    # 2. Fallback: rpm2archive -n writing to a temporary tar file (no pipe EPIPE), then tar -xf.
    rpm2archive = which("rpm2archive")
    tar_bin = which("tar")
    if rpm2archive and tar_bin:
        with tempfile.TemporaryDirectory(prefix="yard-rpm2archive-") as tmp_dir:
            tar_file = Path(tmp_dir) / "payload.tar"
            with tar_file.open("wb") as handle:
                proc = subprocess.run(
                    [rpm2archive, "-n", str(rpm_file)],
                    stdout=handle,
                    stderr=subprocess.PIPE,
                    timeout=120,
                )
            if proc.returncode == 0 and tar_file.stat().st_size > 0:
                t_code, _t_out, t_err = runner(
                    [tar_bin, "-xf", str(tar_file), "-C", str(extract_path)], timeout=120,
                )
                if t_code == 0 and any(extract_path.iterdir()):
                    return "rpm2archive+tar"
                errors.append(f"tar -xf after rpm2archive exited {t_code}: {t_err.strip()}")
            else:
                errors.append(
                    f"rpm2archive -n exited {proc.returncode}: "
                    f"{proc.stderr.decode('utf-8', 'replace').strip()}"
                )
        shutil.rmtree(extract_path, ignore_errors=True)
        extract_path.mkdir(parents=True, exist_ok=True)

    # 3. Fallback: extract inside fedora:latest container via rpm2cpio to file + cpio.
    docker_bin = which("docker")
    if docker_bin:
        uid = os.getuid() if hasattr(os, "getuid") else 0
        gid = os.getgid() if hasattr(os, "getgid") else 0
        if os.name != "nt":
            os.chmod(extract_path, 0o777)
        script = (
            "set -eu; "
            f'trap \'chown -R "{uid}:{gid}" /out 2>/dev/null || true\' EXIT; '
            "rpm2cpio /pkg.rpm > /tmp/pkg.cpio; "
            "(cd /out && cpio -idmu --quiet < /tmp/pkg.cpio)"
        )
        d_code, _d_out, d_err = runner(
            [
                docker_bin, "run", "--rm",
                "-v", f"{rpm_file}:/pkg.rpm:ro",
                "-v", f"{extract_path}:/out:rw",
                FEDORA_CONTAINER_IMAGE, "sh", "-c", script,
            ],
            timeout=180,
        )
        if d_code == 0 and any(extract_path.iterdir()):
            return f"docker:{FEDORA_CONTAINER_IMAGE}"
        errors.append(f"docker {FEDORA_CONTAINER_IMAGE} extract exited {d_code}: {d_err.strip()}")

    if not errors:
        raise AssertionError(
            "No RPM extraction tool found on PATH (`bsdtar`, `rpm2archive`+`tar`, or `docker`)"
        )
    raise AssertionError(f"Failed to extract RPM {rpm_file.name}: {'; '.join(errors)}")

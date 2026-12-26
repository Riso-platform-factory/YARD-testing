"""Verify linux-flatpak parts A–D (metadata, AppStream, Flatpak, portals, fixture, .deb and .rpm packages) on Linux."""

import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET


LINUX_CASES = (
    "linux-metadata-bundle",
    "linux-metadata-refused",
    "linux-metadata-absent",
    "flatpak-manifest",
    "flatpak-build-run",
    "flatpak-portals",
    "linux-package-deb",
    "linux-package-rpm",
)
NO_APP_CASES = (
    "linux-metadata-bundle",
    "linux-metadata-refused",
    "linux-metadata-absent",
    "flatpak-manifest",
)
XTASK_LIFECYCLE = "info,xtask=debug,yard_build_config=debug"
FLATPAK_APP_LIFECYCLE = "info,yard_shell=debug,yard_ui=debug,yard_update=debug,yard_app=debug,command_palette=debug"
LINUX_STEPS = ("stages", "build", "icon", "bundle", "archive")
FLATPAK_STEPS = ("metadata", "sources", "manifest", "publish")
FLATPAK_MANIFEST_ONLY_STEPS = ("metadata", "manifest", "publish")
PACKAGE_STEPS = ("stages", "build", "stage", "package")
BUNDLE_STEP_LINES = frozenset(LINUX_STEPS)
NOTICES = ("VSCode-NOTICE", "Fonts-NOTICE", "Lilex-OFL.txt", "Lucide-NOTICE")
XML_LANG_ATTR = "{http://www.w3.org/XML/1998/namespace}lang"

FLATPAK_RUNTIME = "org.freedesktop.Platform"
FLATPAK_RUNTIME_VERSION = "26.08"
FLATPAK_SDK = "org.freedesktop.Sdk"
FLATPAK_RUST_EXTENSION = "org.freedesktop.Sdk.Extension.rust-stable"
FLATPAK_APPEND_PATH = "/usr/lib/sdk/rust-stable/bin"
FLATPAK_CARGO_HOME = "/run/build/application/cargo"
FLATPAK_PRODUCT_CONFIG_ENV = "/run/build/application/flatpak-product.toml"
FLATPAK_VENDOR_ARCHIVE = "vendor.tar"
FLATPAK_VENDOR_CONFIG = "cargo-config.toml"
FLATPAK_MAX_ICON_SIZE = 512
HICOLOR_ICON_RE = re.compile(r"^icons/hicolor/(\d+)x(\d+)/apps/([^/]+)$")
FLATPAK_BASE_FINISH_ARGS = (
    "--socket=wayland",
    "--socket=fallback-x11",
    "--share=ipc",
    "--device=dri",
)
FLATPAK_FORBIDDEN_FINISH_ARGS = (
    "--filesystem=home",
    "--filesystem=host",
    "--socket=session-bus",
    "--socket=system-bus",
    "--talk-name=org.freedesktop.Flatpak",
)
FLATPAK_FORBIDDEN_ARG_PREFIXES = (
    "--filesystem=",
    "--talk-name=",
    "--own-name=",
    "--system-talk-name=",
    "--system-own-name=",
)
FLATPAK_UPDATE_URL = "https://updates.yardtest.invalid/latest.json"
FLATPAK_UPDATE_HOST = "updates.yardtest.invalid"
FLATPAK_REMOTE_NAME = "yard-flatpak-test"
FLATPAK_BUILDER_APP_ID = "org.flatpak.Builder"
FLATPAK_STATE_ENV = "YARD_FLATPAK_STATE_DIR"
FLATPAK_SKIP_MESSAGE = "skipped update check inside Flatpak"
FLATPAK_NOT_ON_SYSTEM_MESSAGE = "updates on this system come with the release-updates slice"
EXPECTED_NON_FLATHUB_LINT_ERRORS = {
    "module-application-source-git-url-not-http": (
        "generated local manifest pins the checkout via file:// rather than an HTTPS repository URL"
    ),
    "appid-url-not-reachable": (
        "Flathub domain reachability check does not apply to generated non-Flathub manifests"
    ),
    "appid-url-check-internal-error": (
        "Flathub domain reachability lookup cannot verify generated non-Flathub manifests"
    ),
}
LINUX_ENV_ERROR_RULES = (
    ("gpui_platform_linux::linux::x11::client", "Found no xinput mouse pointers."),
)

DIAGNOSTIC_ERROR_RE = re.compile(r"^\S+\s+ERROR\s+\[", re.MULTILINE)
DIAGNOSTIC_ERROR_LINE_RE = re.compile(r"^\S+\s+ERROR\s+\[([^\]]+)\]\s*(.*)$")
COMPILING_LINE_RE = re.compile(r"^\s*Compiling\s+(\S+)", re.MULTILINE)
ICON_LINE_RE = re.compile(r'^icon\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
VERSION_LINE_RE = re.compile(r'^version\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

PACKAGE_LICENSE = "MIT OR Apache-2.0"
PACKAGE_LICENSE_DIR = "planted_pkg_lic_9102"
PACKAGE_LICENSE_FILE = "PRODUCT-LICENSE.txt"
PACKAGE_LICENSE_REL = f"{PACKAGE_LICENSE_DIR}/{PACKAGE_LICENSE_FILE}"
PACKAGE_LICENSE_SENTINEL = "YARD-RUNNER-TEST-LICENSE-9102"
PACKAGE_LICENSE_TEXT = (
    "MIT License\n"
    "\n"
    "Copyright (c) 2026 Example Maintainer\n"
    "\n"
    "Permission is hereby granted, free of charge, to any person obtaining a copy\n"
    "of this software and associated documentation files.\n"
    f"{PACKAGE_LICENSE_SENTINEL}\n"
)
PACKAGE_DESCRIPTION_TOKEN = "planted_pkg_desc_9103"
PACKAGE_DESCRIPTION = (
    f"Desktop workspace for structured notes and diagrams ({PACKAGE_DESCRIPTION_TOKEN})."
)
PACKAGE_MAINTAINER_NAME = "Example Maintainer"
PACKAGE_MAINTAINER_EMAIL = "maintainer@example.invalid"
PACKAGE_MAINTAINER = f"{PACKAGE_MAINTAINER_NAME} <{PACKAGE_MAINTAINER_EMAIL}>"
PACKAGE_FILE_TYPE_NAME = "Yard Runner Note"
PACKAGE_FILE_TYPE_EXT = "yardnote"
PACKAGE_FILE_TYPE_MIME = "application/x-yard-runner-note"
PACKAGE_UPGRADE_VERSION = "0.1.1"
DEBIAN_CONTAINER_IMAGE = "debian:stable-slim"
FEDORA_CONTAINER_IMAGE = "fedora:latest"

FIXTURE_REL_DIR = "examples/linux_packaging_fixture"
FIXTURE_REL_CONFIG = f"{FIXTURE_REL_DIR}/product.toml"
FIXTURE_REL_METAINFO = f"{FIXTURE_REL_DIR}/metainfo.xml"
FIXTURE_COMMENT = "A platform for desktop applications"
FIXTURE_CATEGORIES = ("Utility", "Development")
FIXTURE_CATEGORIES_VALUE = "Utility;Development;"
FIXTURE_FILE_TYPE_EXT = "yardnote"
FIXTURE_FILE_TYPE_MIME = "application/x-yard-fixture-note"
FIXTURE_LICENSE = "GPL-3.0-or-later"
FIXTURE_LICENSE_SENTINEL = "GNU GENERAL PUBLIC LICENSE"
FIXTURE_DESCRIPTION = "YARD is a platform for building desktop applications."
FIXTURE_MAINTAINER_NAME = "Example Maintainer"
FIXTURE_MAINTAINER_EMAIL = "maintainer@example.invalid"
FIXTURE_MAINTAINER = f"{FIXTURE_MAINTAINER_NAME} <{FIXTURE_MAINTAINER_EMAIL}>"
FIXTURE_META_SUMMARY = "A platform for building desktop applications"
FIXTURE_META_DESC = (
    "YARD is a platform for building desktop applications with Rust and GPUI. "
    "It provides engines that applications use to build their own features."
)
FIXTURE_META_LICENSE = "CC0-1.0"
FIXTURE_PROJECT_LICENSE = "GPL-3.0-or-later"
FIXTURE_META_URL = "https://github.com/Riso-platform-factory/YARD"
FIXTURE_RELEASE_DATE = "2026-12-14"
FIXTURE_METAINFO_EXPECTATIONS = {
    "expected_summary": FIXTURE_META_SUMMARY,
    "expected_desc": FIXTURE_META_DESC,
    "expected_metadata_license": FIXTURE_META_LICENSE,
    "expected_project_license": FIXTURE_PROJECT_LICENSE,
    "expected_url": FIXTURE_META_URL,
    "expected_dev_id": None,
    "expected_dev_name": None,
    "expected_caption": None,
    "expected_image": None,
    "expected_date": FIXTURE_RELEASE_DATE,
    "expected_release_desc": None,
}

HOST_PORTAL_SECRET_DIR = "yard-host-secret-8472"
HOST_PORTAL_SECRET_FILE = "sample-8472.yardnote"
METAINFO_LINE_RE = re.compile(r'^metainfo\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
LICENSE_FILE_LINE_RE = re.compile(r'^license_file\s*=\s*"([^"]+)"\s*$', re.MULTILINE)

READELF_NEEDED_RE = re.compile(r"\(NEEDED\)\s+[^\[]*\[([^\]]+)\]")
OBJDUMP_NEEDED_RE = re.compile(r"^\s*NEEDED\s+(\S+)\s*$", re.MULTILINE)
VDSO_SONAME_PREFIXES = ("linux-vdso.so", "linux-gate.so")
GLIBC_SONAME_PREFIXES = (
    "libc.so.",
    "libm.so.",
    "libdl.so.",
    "libpthread.so.",
    "librt.so.",
    "libresolv.so.",
    "libanl.so.",
    "libutil.so.",
    "libnsl.so.",
    "ld-linux",
)
DEB_LIBC_PACKAGES = frozenset({"libc6", "libc6.1", "libc0.1", "libc0.3"})
DEB_LIBGCC_PACKAGES = frozenset({"libgcc-s1", "libgcc1"})
DEB_SONAME_SPECIAL_PACKAGES = {
    "libz.so.1": ("zlib1g",),
    "libbz2.so.1": ("libbz2-1.0",),
    "libbz2.so.1.0": ("libbz2-1.0",),
    "libstdc++.so.6": ("libstdc++6",),
}
DLOPEN_RUNTIME_LIBRARIES = (
    ("libwayland-client", ("libwayland-client", "wayland-client")),
    ("libvulkan", ("libvulkan", "vulkan-loader")),
)

PLANTED_ICON_NAME = "planted_linux_icon_7341.png"
PLANTED_COMMENT_TOKEN = "planted_linux_comment_6419"
PLANTED_COMMENT = f" Fast\\clean\tnotes; {PLANTED_COMMENT_TOKEN} "
EXPECTED_ESCAPED_COMMENT = f"\\sFast\\\\clean\\tnotes; {PLANTED_COMMENT_TOKEN}\\s"
FULL_CATEGORIES = ("Utility", "Office")
EXPECTED_CATEGORIES_VALUE = "Utility;Office;"

PLANTED_META_DIR = "planted_meta_8821"
PLANTED_META_FILE = "planted_template_8821.metainfo.xml"
PLANTED_META_REL = f"{PLANTED_META_DIR}/{PLANTED_META_FILE}"
PLANTED_META_SUMMARY_TOKEN = "planted_meta_summary_4291"
PLANTED_META_SUMMARY = f"Fast workspace for structured notes {PLANTED_META_SUMMARY_TOKEN}"
PLANTED_META_DESC = "Organize technical notes, links, and diagrams in one fast desktop workspace."
PLANTED_META_LICENSE = "CC0-1.0"
PLANTED_PROJECT_LICENSE = "MIT"
PLANTED_META_URL = "https://yardtest.org/yard"
PLANTED_META_DEV_ID = "vn.risotech"
PLANTED_META_DEV_NAME = "Yard Test"
PLANTED_META_CAPTION = "Main workspace view"
PLANTED_META_IMAGE = "https://yardtest.org/yard/main.png"
PLANTED_RELEASE_DATE = "2025-01-15"
PLANTED_RELEASE_DESC = "Initial release."
PLACEHOLDER_APP_NAME = "Placeholder Template Name"
PLACEHOLDER_LAUNCHABLE = "placeholder.desktop"


def render_metainfo_template(identifier):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        f"  <id>{identifier}</id>\n"
        f"  <metadata_license>{PLANTED_META_LICENSE}</metadata_license>\n"
        f"  <project_license>{PLANTED_PROJECT_LICENSE}</project_license>\n"
        f"  <name>{PLACEHOLDER_APP_NAME}</name>\n"
        f"  <summary>{PLANTED_META_SUMMARY}</summary>\n"
        "  <description>\n"
        f"    <p>{PLANTED_META_DESC}</p>\n"
        "  </description>\n"
        f'  <launchable type="desktop-id">{PLACEHOLDER_LAUNCHABLE}</launchable>\n'
        f'  <url type="homepage">{PLANTED_META_URL}</url>\n'
        f'  <developer id="{PLANTED_META_DEV_ID}">\n'
        f"    <name>{PLANTED_META_DEV_NAME}</name>\n"
        "  </developer>\n"
        "  <screenshots>\n"
        '    <screenshot type="default">\n'
        f"      <caption>{PLANTED_META_CAPTION}</caption>\n"
        f'      <image type="source" width="1280" height="720">{PLANTED_META_IMAGE}</image>\n'
        "    </screenshot>\n"
        "  </screenshots>\n"
        '  <content_rating type="oars-1.1"/>\n'
        "  <releases>\n"
        f'    <release version="0.0.1" date="{PLANTED_RELEASE_DATE}">\n'
        "      <description>\n"
        f"        <p>{PLANTED_RELEASE_DESC}</p>\n"
        "      </description>\n"
        "    </release>\n"
        "  </releases>\n"
        "</component>\n"
    )


def toml_basic_string(value):
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


@dataclass(frozen=True)
class RefusalFixture:
    label: str
    expected_field: str
    expect_config_refusal: bool
    extra_toml: str
    planted_markers: tuple[str, ...]
    metainfo_rel: str | None = None
    metainfo_xml: str | None = None
    extra_path_markers: tuple[str, ...] = ()


MISMATCH_META_DIR = "planted_meta_5104"
MISMATCH_META_FILE = "planted_mismatch_5104.metainfo.xml"
MISMATCH_META_REL = f"{MISMATCH_META_DIR}/{MISMATCH_META_FILE}"
MISSING_META_DIR = "planted_meta_5105"
MISSING_META_FILE = "missing_template_5105.metainfo.xml"
MISSING_META_REL = f"{MISSING_META_DIR}/{MISSING_META_FILE}"

REFUSAL_FIXTURES = (
    RefusalFixture(
        label="audio-without-audiovideo",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused audio comment planted-refused-audio-q7z4"\n'
            'categories = ["Audio"]\n'
        ),
        planted_markers=("Planted refused audio comment planted-refused-audio-q7z4", "planted-refused-audio-q7z4"),
    ),
    RefusalFixture(
        label="unregistered-category",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused unregistered comment planted-refused-unregistered-r8y5"\n'
            'categories = ["Utility", "NotACategory"]\n'
        ),
        planted_markers=("Planted refused unregistered comment planted-refused-unregistered-r8y5", "planted-refused-unregistered-r8y5"),
    ),
    RefusalFixture(
        label="no-main-category",
        expected_field="release.linux.categories",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused nomain comment planted-refused-nomain-s9x6"\n'
            'categories = ["TextEditor"]\n'
        ),
        planted_markers=("Planted refused nomain comment planted-refused-nomain-s9x6", "planted-refused-nomain-s9x6"),
    ),
    RefusalFixture(
        label="mismatched-metainfo-id",
        expected_field="release.linux.metainfo",
        expect_config_refusal=False,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused mismatch comment 5104"\n'
            'categories = ["Utility"]\n'
            f'metainfo = "{MISMATCH_META_REL}"\n'
        ),
        planted_markers=(
            "Planted refused mismatch comment 5104",
            "org.other.wrong_id_5104",
            "wrong_id_5104",
            "Planted mismatch summary 5104",
            "<component",
            "<summary",
        ),
        metainfo_rel=MISMATCH_META_REL,
        metainfo_xml=(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<component type="desktop-application">\n'
            "  <id>org.other.wrong_id_5104</id>\n"
            "  <metadata_license>CC0-1.0</metadata_license>\n"
            "  <project_license>MIT</project_license>\n"
            "  <summary>Planted mismatch summary 5104</summary>\n"
            "  <description><p>Mismatch template body.</p></description>\n"
            '  <content_rating type="oars-1.1"/>\n'
            "</component>\n"
        ),
        extra_path_markers=(MISMATCH_META_DIR, MISMATCH_META_FILE),
    ),
    RefusalFixture(
        label="missing-metainfo-path",
        expected_field="release.linux.metainfo",
        expect_config_refusal=True,
        extra_toml=(
            "[release.linux]\n"
            'comment = "Planted refused missing comment 5105"\n'
            f'metainfo = "{MISSING_META_REL}"\n'
        ),
        planted_markers=("Planted refused missing comment 5105",),
        extra_path_markers=(MISSING_META_DIR, MISSING_META_FILE),
    ),
)


def is_linux_host():
    return os.name != "nt" and sys.platform.startswith("linux")


def host_arch():
    machine = platform.machine().lower()
    mapping = {
        "x86_64": "x86_64",
        "amd64": "x86_64",
        "aarch64": "aarch64",
        "arm64": "aarch64",
    }
    if machine not in mapping:
        raise RuntimeError(f"Unsupported architecture {machine!r}")
    return mapping[machine]


def deb_arch_for(arch):
    mapping = {"x86_64": "amd64", "aarch64": "arm64"}
    if arch not in mapping:
        raise RuntimeError(f"Unsupported Debian architecture for {arch!r}")
    return mapping[arch]


def rpm_arch_for(arch):
    mapping = {"x86_64": "x86_64", "aarch64": "aarch64"}
    if arch not in mapping:
        raise RuntimeError(f"Unsupported RPM architecture for {arch!r}")
    return mapping[arch]


def target_dir_for(source, env=None):
    environ = os.environ if env is None else env
    raw = (environ.get("CARGO_TARGET_DIR") or "").strip()
    if not raw:
        return (Path(source) / "target").resolve()
    path = Path(raw)
    if not path.is_absolute():
        path = Path(source) / path
    return path.resolve()


def norm_path(value):
    text = str(value)
    if text.startswith("\\\\?\\"):
        text = text[4:]
    return os.path.normcase(os.path.abspath(text))


def png_dimensions(path):
    data = Path(path).read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"{path} is not a valid PNG")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def png_width(path):
    return png_dimensions(path)[0]


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_product_toml(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


def prepare_config(
    source,
    temp_dir,
    extra_toml,
    *,
    icon_name=PLANTED_ICON_NAME,
    metainfo_rel=None,
    metainfo_xml=None,
    version_override=None,
    extra_files=None,
):
    yard_dir = Path(source) / "app/yard"
    base_path = yard_dir / "product.toml"
    base_text = base_path.read_text(encoding="utf-8")
    match = ICON_LINE_RE.search(base_text)
    if not match:
        raise ValueError('app/yard/product.toml has no `icon = "..."` entry')
    source_icon = (yard_dir / match.group(1)).resolve()
    if not source_icon.is_file():
        raise FileNotFoundError(f"Missing product icon {source_icon}")
    temp_dir = Path(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    icon_copy = temp_dir / icon_name
    shutil.copy2(source_icon, icon_copy)
    rewritten = ICON_LINE_RE.sub(f'icon = "{icon_name}"', base_text, count=1)
    if version_override is not None:
        if not VERSION_LINE_RE.search(rewritten):
            raise ValueError('app/yard/product.toml has no `version = "..."` entry')
        rewritten = VERSION_LINE_RE.sub(
            f'version = {toml_basic_string(version_override)}', rewritten, count=1
        )
    full_text = rewritten.rstrip("\n") + "\n\n" + extra_toml.lstrip("\n")
    config_path = (temp_dir / "product.toml").resolve()
    config_path.write_text(full_text, encoding="utf-8")
    metainfo_path = None
    if metainfo_rel is not None and metainfo_xml is not None:
        metainfo_path = temp_dir / metainfo_rel
        metainfo_path.parent.mkdir(parents=True, exist_ok=True)
        metainfo_path.write_text(metainfo_xml, encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        target = temp_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    return config_path, full_text, icon_copy.resolve(), metainfo_path


def fixture_paths(source):
    src = Path(source)
    config_rel = Path(FIXTURE_REL_CONFIG)
    config_abs = (src / config_rel).resolve()
    if not config_abs.is_file():
        raise FileNotFoundError(f"Missing Linux packaging fixture config {config_abs}")
    product = read_product_toml(config_abs)
    icon_abs = (config_abs.parent / product["icon"]).resolve()
    linux_cfg = (product.get("release") or {}).get("linux") or {}
    metainfo_abs = (config_abs.parent / linux_cfg["metainfo"]).resolve()
    license_abs = (config_abs.parent / linux_cfg["license_file"]).resolve()
    return {
        "product": product,
        "config_rel": FIXTURE_REL_CONFIG,
        "config_abs": config_abs,
        "icon_abs": icon_abs,
        "metainfo_abs": metainfo_abs,
        "license_abs": license_abs,
    }


def fixture_planted_content():
    return (
        FIXTURE_COMMENT,
        FIXTURE_DESCRIPTION,
        FIXTURE_MAINTAINER,
        FIXTURE_MAINTAINER_NAME,
        FIXTURE_MAINTAINER_EMAIL,
        FIXTURE_META_SUMMARY,
        "<component",
        "<summary",
        "<description",
        "<launchable",
        "<content_rating",
    )


def prepare_fixture_copy(
    source,
    temp_dir,
    *,
    version_override=None,
    include_network=False,
):
    info = fixture_paths(source)
    raw = info["config_abs"].read_text(encoding="utf-8")
    dest = Path(temp_dir)
    dest.mkdir(parents=True, exist_ok=True)
    icon_copy = dest / "fixture-icon.png"
    meta_copy = dest / "fixture-metainfo.xml"
    lic_copy = dest / "fixture-LICENSE"
    shutil.copy2(info["icon_abs"], icon_copy)
    shutil.copy2(info["metainfo_abs"], meta_copy)
    shutil.copy2(info["license_abs"], lic_copy)

    rewritten = ICON_LINE_RE.sub('icon = "fixture-icon.png"', raw, count=1)
    rewritten = METAINFO_LINE_RE.sub('metainfo = "fixture-metainfo.xml"', rewritten, count=1)
    rewritten = LICENSE_FILE_LINE_RE.sub('license_file = "fixture-LICENSE"', rewritten, count=1)
    if version_override is not None:
        if not VERSION_LINE_RE.search(rewritten):
            raise ValueError("Fixture product.toml has no `version = ...` entry")
        rewritten = VERSION_LINE_RE.sub(
            f"version = {toml_basic_string(version_override)}", rewritten, count=1
        )
    if include_network:
        rewritten = rewritten.rstrip("\n") + "\nnetwork = true\n"
    config_path = (dest / "product.toml").resolve()
    config_path.write_text(rewritten, encoding="utf-8")
    return config_path, read_product_toml(config_path), icon_copy.resolve(), meta_copy.resolve(), lic_copy.resolve()


def parse_desktop_entry(text):
    if not text.endswith("\n"):
        raise AssertionError(f"Desktop entry must end with a newline:\n{text}")
    lines = text.splitlines()
    if not lines or lines[0] != "[Desktop Entry]":
        raise AssertionError(f"Desktop entry must start with [Desktop Entry]:\n{text}")
    fields = {}
    for line in lines[1:]:
        if not line:
            raise AssertionError(f"Unexpected blank line in desktop entry:\n{text}")
        if "=" not in line:
            raise AssertionError(f"Expected Key=Value line in desktop entry, got {line!r}")
        key, value = line.split("=", 1)
        if key in fields:
            raise AssertionError(f"Duplicate desktop entry key {key!r}")
        fields[key] = value
    return fields


def _direct_children(element, tag):
    return [child for child in element if child.tag == tag]


def verify_metainfo_xml(
    xml_text,
    *,
    expected_id,
    expected_name,
    expected_version,
    expected_summary=PLANTED_META_SUMMARY,
    expected_desc=PLANTED_META_DESC,
    expected_metadata_license=PLANTED_META_LICENSE,
    expected_project_license=PLANTED_PROJECT_LICENSE,
    expected_url=PLANTED_META_URL,
    expected_dev_id=PLANTED_META_DEV_ID,
    expected_dev_name=PLANTED_META_DEV_NAME,
    expected_caption=PLANTED_META_CAPTION,
    expected_image=PLANTED_META_IMAGE,
    expected_date=PLANTED_RELEASE_DATE,
    expected_release_desc=PLANTED_RELEASE_DESC,
):
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise AssertionError(f"Metainfo XML is not well-formed: {error}\n{xml_text}") from error

    if root.tag != "component" or root.attrib.get("type") != "desktop-application":
        raise AssertionError(
            f"Expected <component type=\"desktop-application\"> root, got <{root.tag} {root.attrib}>"
        )

    ids = _direct_children(root, "id")
    if len(ids) != 1 or (ids[0].text or "") != expected_id:
        raise AssertionError(f"Expected single <id>{expected_id}</id>, got {[(e.text, e.attrib) for e in ids]}")

    names = [child for child in _direct_children(root, "name") if XML_LANG_ATTR not in child.attrib]
    if len(names) != 1 or (names[0].text or "") != expected_name:
        raise AssertionError(
            f"Expected single unlocalized <name>{expected_name}</name>, "
            f"got {[(e.text, e.attrib) for e in names]}"
        )
    if PLACEHOLDER_APP_NAME in xml_text:
        raise AssertionError("Placeholder template name remained in rendered metainfo XML")

    launchables = [
        child for child in _direct_children(root, "launchable")
        if child.attrib.get("type") == "desktop-id"
    ]
    expected_launchable = f"{expected_id}.desktop"
    if len(launchables) != 1 or (launchables[0].text or "") != expected_launchable:
        raise AssertionError(
            f"Expected single <launchable type=\"desktop-id\">{expected_launchable}</launchable>, "
            f"got {[(e.text, e.attrib) for e in launchables]}"
        )
    if PLACEHOLDER_LAUNCHABLE in xml_text:
        raise AssertionError("Placeholder launchable remained in rendered metainfo XML")

    releases_nodes = _direct_children(root, "releases")
    if len(releases_nodes) != 1:
        raise AssertionError(f"Expected one <releases> element, got {len(releases_nodes)}")
    releases = _direct_children(releases_nodes[0], "release")
    if not releases:
        raise AssertionError("Expected at least one <release> element")
    first_release = releases[0]
    if first_release.attrib.get("version") != expected_version:
        raise AssertionError(
            f"Expected release version={expected_version!r}, got {first_release.attrib!r}"
        )
    if expected_date is not None and first_release.attrib.get("date") != expected_date:
        raise AssertionError(
            f"Expected release date={expected_date!r} preserved, got {first_release.attrib!r}"
        )
    if expected_release_desc is not None:
        rel_desc = _direct_children(first_release, "description")
        rel_p = _direct_children(rel_desc[0], "p") if rel_desc else []
        if not rel_p or (rel_p[0].text or "") != expected_release_desc:
            raise AssertionError("Release <description><p> from template was not preserved")

    for tag, want in (
        ("metadata_license", expected_metadata_license),
        ("project_license", expected_project_license),
        ("summary", expected_summary),
    ):
        found = _direct_children(root, tag)
        if len(found) != 1 or (found[0].text or "") != want:
            raise AssertionError(f"Expected <{tag}>{want}</{tag}>, got {[e.text for e in found]}")

    descs = _direct_children(root, "description")
    desc_ps = _direct_children(descs[0], "p") if len(descs) == 1 else []
    actual_desc = " ".join((desc_ps[0].text or "").split()) if len(desc_ps) == 1 else ""
    want_desc = " ".join(expected_desc.split()) if expected_desc is not None else ""
    if len(desc_ps) != 1 or actual_desc != want_desc:
        raise AssertionError(
            f"Template <description><p> was not preserved: actual={actual_desc!r}, expected={want_desc!r}"
        )

    urls = [c for c in _direct_children(root, "url") if c.attrib.get("type") == "homepage"]
    if len(urls) != 1 or (urls[0].text or "") != expected_url:
        raise AssertionError(f"Template homepage <url> was not preserved: {[u.text for u in urls]}")

    if expected_dev_id is not None or expected_dev_name is not None:
        devs = _direct_children(root, "developer")
        dev_names = _direct_children(devs[0], "name") if len(devs) == 1 else []
        if (
            len(devs) != 1
            or devs[0].attrib.get("id") != expected_dev_id
            or len(dev_names) != 1
            or (dev_names[0].text or "") != expected_dev_name
        ):
            raise AssertionError("Template <developer><name> was not preserved untouched")

    if expected_caption is not None or expected_image is not None:
        screenshots = _direct_children(root, "screenshots")
        shots = _direct_children(screenshots[0], "screenshot") if len(screenshots) == 1 else []
        captions = _direct_children(shots[0], "caption") if len(shots) == 1 else []
        images = _direct_children(shots[0], "image") if len(shots) == 1 else []
        if (
            len(shots) != 1
            or shots[0].attrib.get("type") != "default"
            or len(captions) != 1
            or (captions[0].text or "") != expected_caption
            or len(images) != 1
            or (images[0].text or "") != expected_image
            or images[0].attrib.get("width") != "1280"
            or images[0].attrib.get("height") != "720"
        ):
            raise AssertionError("Template <screenshots> block was not preserved")

    ratings = _direct_children(root, "content_rating")
    if len(ratings) != 1 or ratings[0].attrib.get("type") != "oars-1.1":
        raise AssertionError("Template <content_rating type=\"oars-1.1\"/> was not preserved")


def run_validator(tool, args):
    binary = shutil.which(tool)
    if not binary:
        raise AssertionError(f"Required validator `{tool}` is not installed on PATH")
    proc = subprocess.run(
        [binary, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout, proc.stderr


def verify_desktop_file_validate(desktop_path, *, runner=run_validator):
    code, stdout, stderr = runner("desktop-file-validate", [str(desktop_path)])
    if code != 0:
        raise AssertionError(
            f"desktop-file-validate failed (exit {code}) for {desktop_path}:\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )
    return f"desktop-file-validate exited 0 ({desktop_path.name})."


def verify_appstreamcli_validate(metainfo_path, *, runner=run_validator):
    code, stdout, stderr = runner("appstreamcli", ["validate", "--no-net", str(metainfo_path)])
    if code != 0:
        raise AssertionError(
            f"appstreamcli validate --no-net failed (exit {code}) for {metainfo_path}:\n"
            f"stdout: {stdout}\nstderr: {stderr}"
        )
    summary = " ".join(line.strip() for line in stdout.splitlines() if line.strip())
    return f"appstreamcli validate --no-net exited 0 ({metainfo_path.name}): {summary or 'OK'}"


def unpack_tarball(archive_path, dest_dir):
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    files = {}
    modes = {}
    with tarfile.open(archive_path, "r:gz") as tar:
        for member in tar.getmembers():
            rel = member.name.lstrip("./")
            if not rel:
                continue
            target = (dest / rel).resolve()
            if dest not in target.parents and target != dest:
                raise AssertionError(f"Tarball member escapes destination: {member.name!r}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise AssertionError(f"Unexpected non-regular member in tarball: {member.name!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = tar.extractfile(member)
            assert extracted is not None
            data = extracted.read()
            target.write_bytes(data)
            if os.name != "nt":
                os.chmod(target, member.mode & 0o777)
            files[rel] = data
            modes[rel] = member.mode & 0o777
    return files, modes


def parse_lifecycle(text):
    records = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.strip():
            continue
        try:
            records.append(json.loads(raw))
        except json.JSONDecodeError as error:
            raise AssertionError(f"Invalid JSON in lifecycle.jsonl line {lineno}: {error}") from error
    return records


def read_log_delta(log_path, offset):
    log_path = Path(log_path)
    if not log_path.is_file():
        return ""
    size = log_path.stat().st_size
    start = offset if size >= offset else 0
    with log_path.open("rb") as handle:
        handle.seek(start)
        return handle.read().decode("utf-8", errors="replace")


def check_no_text_leaks(streams, forbidden):
    for stream_name, text in streams.items():
        for needle in forbidden:
            if needle and needle in text:
                raise AssertionError(f"Forbidden text leaked into {stream_name}: {needle!r}")


def _check_no_errors(records, xtask_log, *, forbid_warn=False):
    bad_levels = ("ERROR", "WARN") if forbid_warn else ("ERROR",)
    trace_bad = [
        record for record in records
        if record.get("kind") == "line" and record.get("level") in bad_levels
    ]
    if trace_bad:
        raise AssertionError(f"Unexpected {'/'.join(bad_levels)} in xtask lifecycle.jsonl: {trace_bad[:3]}")
    if DIAGNOSTIC_ERROR_RE.search(xtask_log):
        raise AssertionError("Unexpected ERROR line in xtask.log")


def _find_groups(records, name):
    return [
        record for record in records
        if record.get("kind") == "group-start" and record.get("name") == name
    ]


def _lines_for_group(records, group_id):
    return [
        record for record in records
        if record.get("kind") == "line" and record.get("group") == group_id
    ]


def _scrub_allowed_paths(text, allowed_paths):
    scrubbed = text
    for path in sorted(allowed_paths, key=len, reverse=True):
        if path:
            scrubbed = scrubbed.replace(path, "")
    return scrubbed


def check_trace_no_extra_paths(
    records,
    *,
    allowed_config_paths,
    disallowed_markers,
    strict_extensions=True,
    extra_forbidden=(),
):
    allowed = tuple(dict.fromkeys(str(p) for p in allowed_config_paths if p))
    forbidden_substrings = ("/", "\\", ".toml", ".png", ".tar.gz", ".bundle-", "yard-binary")
    if strict_extensions:
        forbidden_substrings = (*forbidden_substrings, ".xml", ".app")
    if extra_forbidden:
        forbidden_substrings = (*forbidden_substrings, *extra_forbidden)

    for record in records:
        kind = record.get("kind")
        if kind == "line" and record.get("group") is None:
            raise AssertionError(f"Lifecycle line outside any group: {record!r}")
        if kind not in ("group-start", "line"):
            continue
        pairs = []
        if kind == "group-start":
            pairs.append(("name", str(record.get("name", ""))))
        else:
            pairs.append(("message", str(record.get("message", ""))))
        for key, value in (record.get("fields") or {}).items():
            pairs.append((str(key), str(value)))

        for key, text in pairs:
            if key == "log.file":
                continue
            scrubbed = _scrub_allowed_paths(text, allowed)
            for token in forbidden_substrings:
                if token in scrubbed:
                    raise AssertionError(
                        f"Lifecycle {kind} leaked disallowed path token {token!r} in "
                        f"{key}={text!r} (allowed only {allowed!r}): {record!r}"
                    )
            for marker in disallowed_markers:
                if marker and (marker in key or marker in scrubbed):
                    raise AssertionError(
                        f"Lifecycle {kind} leaked disallowed marker {marker!r} in "
                        f"{key}={text!r}: {record!r}"
                    )


def _check_step_order(stdout_lines, expected_steps):
    pos = -1
    for step in expected_steps:
        try:
            idx = stdout_lines.index(step, pos + 1)
        except ValueError as error:
            raise AssertionError(
                f"Expected step {step!r} in bundle stdout; saw {stdout_lines!r}"
            ) from error
        pos = idx


def _extract_printed_digests(stdout_lines):
    pairs = []
    for idx, line in enumerate(stdout_lines):
        if line.startswith("sha256 ") and idx + 1 < len(stdout_lines):
            digest = line.split(" ", 1)[1].strip()
            if re.fullmatch(r"[0-9a-f]{64}", digest):
                pairs.append((digest, stdout_lines[idx + 1]))
    return pairs


def verify_bundle_run(
    result,
    *,
    arch,
    product,
    config,
    out_dir,
    unpack_dir,
    icon_width,
    expect_metadata,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
    expected_comment=EXPECTED_ESCAPED_COMMENT,
    expected_categories=FULL_CATEGORIES,
    expected_file_types=(),
    metainfo_expectations=None,
    validator_runner=run_validator,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"Expected `cargo xtask bundle linux` to succeed (exit {returncode}): {stderr[-500:]}"
        )

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    _check_step_order(stdout_lines, LINUX_STEPS)

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for bundle run")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    bundle_group_id = bundle_groups[0]["id"]
    bundle_lines = _lines_for_group(records, bundle_group_id)

    expected_categories_count = len(expected_categories) if expect_metadata else 0
    expected_categories_value = (
        ";".join(expected_categories) + ";" if expect_metadata and expected_categories else ""
    )
    expected_comment_flag = bool(expect_metadata)
    expected_metainfo = bool(expect_metadata)

    meta_lines = [
        line for line in bundle_lines
        if line.get("level") == "DEBUG" and line.get("message") == "metadata"
    ]
    if len(meta_lines) != 1:
        raise AssertionError(
            f"Expected one DEBUG `metadata` event inside bundle-linux; saw {meta_lines!r}"
        )
    meta_fields = meta_lines[0].get("fields") or {}
    want_meta = {
        "categories": expected_categories_count,
        "comment": expected_comment_flag,
        "metainfo": expected_metainfo,
    }
    if {k: meta_fields.get(k) for k in want_meta} != want_meta:
        raise AssertionError(
            f"Unexpected bundle-linux metadata fields: {meta_fields!r} (expected {want_meta!r})"
        )

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_lines = _lines_for_group(records, config_groups[0]["id"])
    cfg_meta_lines = [
        line for line in config_lines
        if line.get("level") == "DEBUG" and line.get("message") == "linux metadata"
    ]
    if expect_metadata:
        if len(cfg_meta_lines) != 1:
            raise AssertionError(
                f"Expected one DEBUG `linux metadata` line in build-config-read; saw {cfg_meta_lines!r}"
            )
        cfg_fields = cfg_meta_lines[0].get("fields") or {}
        if {k: cfg_fields.get(k) for k in want_meta} != want_meta:
            raise AssertionError(
                f"Unexpected build-config-read linux metadata fields: {cfg_fields!r}"
            )
    else:
        if cfg_meta_lines:
            raise AssertionError(
                f"Expected no `linux metadata` line when [release.linux] is absent; saw {cfg_meta_lines!r}"
            )

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=True,
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        planted_content_markers,
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    name = product["name"]
    version = product["version"]
    identifier = product["identifier"]
    url_scheme = product["url_scheme"]

    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"Expected bundle output directory {out_path}")
    archive = out_path / f"{name}-{version}-linux-{arch}.tar.gz"
    app = out_path / f"{name}.app"
    actual_out = sorted(p.name for p in out_path.iterdir())
    expected_out = sorted([archive.name, app.name])
    if actual_out != expected_out:
        raise AssertionError(f"Unexpected entries in {out_path}: {actual_out!r} != {expected_out!r}")
    if not archive.is_file() or not app.is_dir():
        raise AssertionError(f"Missing expected Linux outputs: {archive}, {app}")

    printed = _extract_printed_digests(stdout_lines)
    if not printed or norm_path(printed[-1][1]) != norm_path(archive):
        raise AssertionError(f"Expected sha256 + {archive} in stdout; saw {printed!r}")
    actual_sha = sha256_file(archive)
    if printed[-1][0] != actual_sha:
        raise AssertionError(f"Archive sha256 mismatch: printed {printed[-1][0]} != actual {actual_sha}")

    desktop_rel = f"share/applications/{identifier}.desktop"
    metainfo_rel = f"share/metainfo/{identifier}.metainfo.xml"
    mime_rel = f"share/mime/packages/{identifier}.xml"
    expected_files = {
        f"bin/{name}",
        "install.sh",
        desktop_rel,
        f"share/icons/hicolor/512x512/apps/{identifier}.png",
        *NOTICES,
    }
    if icon_width >= 1024:
        expected_files.add(f"share/icons/hicolor/1024x1024/apps/{identifier}.png")
    if expected_file_types:
        expected_files.add(mime_rel)
    if expect_metadata:
        expected_files.add(metainfo_rel)

    app_files = {}
    for item in sorted(app.rglob("*")):
        if item.is_dir():
            continue
        rel = item.relative_to(app).as_posix()
        app_files[rel] = item.read_bytes()
    if set(app_files) != expected_files:
        raise AssertionError(
            f"Unexpected {name}.app layout: {sorted(app_files)!r} != {sorted(expected_files)!r}"
        )
    if not app_files[f"bin/{name}"].startswith(b"\x7fELF"):
        raise AssertionError(f"{name}.app/bin/{name} is not an ELF binary")
    if os.name != "nt":
        for exe in (f"bin/{name}", "install.sh"):
            mode = stat.S_IMODE((app / exe).stat().st_mode)
            if not (mode & 0o111):
                raise AssertionError(f"{name}.app/{exe} is not executable (mode {oct(mode)})")
        if expect_metadata:
            meta_mode = stat.S_IMODE((app / metainfo_rel).stat().st_mode)
            if meta_mode != 0o644:
                raise AssertionError(f"{metainfo_rel} mode expected 0o644, got {oct(meta_mode)}")

    tar_files, tar_modes = unpack_tarball(archive, unpack_dir)
    expected_tar = {f"{name}.app/{rel}" for rel in expected_files}
    if set(tar_files) != expected_tar:
        raise AssertionError(
            f"Unexpected tarball entries: {sorted(tar_files)!r} != {sorted(expected_tar)!r}"
        )
    for rel, data in app_files.items():
        if tar_files[f"{name}.app/{rel}"] != data:
            raise AssertionError(f"Tarball entry {name}.app/{rel} differs from unpacked {name}.app file")

    unpack_app = Path(unpack_dir) / f"{name}.app"
    desktop_path = unpack_app / desktop_rel
    desktop_bytes = desktop_path.read_bytes()
    desktop_fields = parse_desktop_entry(desktop_bytes.decode("utf-8"))

    mime_types = [f"x-scheme-handler/{url_scheme}", *(mime for _ext, mime in expected_file_types)]
    expected_desktop = {
        "Version": "1.0",
        "Type": "Application",
        "Name": name,
        "Exec": f"{name} %U",
        "TryExec": name,
        "Icon": identifier,
        "StartupNotify": "true",
        "StartupWMClass": identifier,
        "MimeType": ";".join(mime_types) + ";",
    }
    if expect_metadata:
        expected_desktop["Comment"] = expected_comment
        expected_desktop["Categories"] = expected_categories_value

    if desktop_fields != expected_desktop:
        raise AssertionError(
            f"Desktop entry fields mismatch:\nactual:   {desktop_fields!r}\nexpected: {expected_desktop!r}"
        )

    if expected_file_types:
        mime_text = (unpack_app / mime_rel).read_text(encoding="utf-8")
        for ext, mime in expected_file_types:
            if mime not in mime_text or f"*.{ext}" not in mime_text:
                raise AssertionError(f"Unpacked tarball MIME XML missing {mime} / *.{ext}")

    install_bytes = (unpack_app / "install.sh").read_bytes()
    install_text = install_bytes.decode("utf-8")
    if f"    printf '%s\\n' 'StartupWMClass={identifier}'" not in install_text.splitlines():
        raise AssertionError("install.sh missing StartupWMClass line")
    if expect_metadata:
        for expected_line in (
            f"    printf '%s\\n' 'Comment={expected_comment}'",
            f"    printf '%s\\n' 'Categories={expected_categories_value}'",
        ):
            if expected_line not in install_text.splitlines():
                raise AssertionError(f"install.sh missing line {expected_line!r}")
    else:
        if "Comment=" in install_text or "Categories=" in install_text:
            raise AssertionError("install.sh unexpectedly emitted Comment= or Categories= when absent")

    evidence = [
        f"bundle-linux exited 0 with steps {list(LINUX_STEPS)}, sha256={actual_sha[:12]}..., "
        f"metadata={want_meta}, zero WARN/ERROR, no extra paths.",
        verify_desktop_file_validate(desktop_path, runner=validator_runner),
    ]

    metainfo_bytes = None
    if expect_metadata:
        metainfo_path = unpack_app / metainfo_rel
        if not metainfo_path.is_file():
            raise AssertionError(f"Unpacked tarball missing {metainfo_rel}")
        if tar_modes.get(f"{name}.app/{metainfo_rel}") not in (None, 0o644):
            raise AssertionError(
                f"Tarball {metainfo_rel} mode expected 0o644, got {oct(tar_modes[f'{name}.app/{metainfo_rel}'])}"
            )
        metainfo_bytes = metainfo_path.read_bytes()
        verify_metainfo_xml(
            metainfo_bytes.decode("utf-8"),
            expected_id=identifier,
            expected_name=name,
            expected_version=version,
            **(metainfo_expectations or {}),
        )
        evidence.append(verify_appstreamcli_validate(metainfo_path, runner=validator_runner))
    else:
        if (unpack_app / "share/metainfo").exists() or (app / "share/metainfo").exists():
            raise AssertionError("Unexpected share/metainfo directory when metainfo is absent")
        if any(rel.endswith(".metainfo.xml") for rel in tar_files):
            raise AssertionError("Unexpected .metainfo.xml file in tarball when metainfo is absent")
        evidence.append("Verified no share/metainfo directory or .metainfo.xml file in bundle or tarball.")

    return evidence, desktop_bytes, metainfo_bytes, install_bytes


def verify_determinism(first, second):
    first_desktop, first_metainfo, first_install = first
    second_desktop, second_metainfo, second_install = second
    if first_desktop != second_desktop:
        raise AssertionError("Desktop entry bytes differed across two identical runs")
    if first_metainfo != second_metainfo:
        raise AssertionError("Metainfo XML bytes differed across two identical runs")
    if first_install != second_install:
        raise AssertionError("install.sh bytes differed across two identical runs")
    return "Two runs produced byte-identical desktop entry, metainfo XML, and install.sh."


def verify_refusal(
    result,
    *,
    config,
    out_dir,
    expected_field,
    expect_config_refusal,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode == 0:
        raise AssertionError(f"Expected non-zero exit code for refused {expected_field}")

    combined = f"{stdout}\n{stderr}"
    compiling = COMPILING_LINE_RE.findall(combined)
    if compiling:
        raise AssertionError(f"Bundle compiled crate(s) {compiling!r} despite refusal")

    stdout_lines = [line.strip() for line in stdout.splitlines()]
    ran_steps = [line for line in stdout_lines if line in BUNDLE_STEP_LINES]
    if ran_steps:
        raise AssertionError(f"Bundle reached post-config step(s) {ran_steps!r}")

    out_path = Path(out_dir)
    if out_path.exists():
        entries = sorted(p.name for p in out_path.iterdir())
        raise AssertionError(f"Refused bundle created output folder {out_path} with entries {entries!r}")

    expected_token = f"`{expected_field}`"
    if expected_token not in stderr:
        raise AssertionError(f"Expected refusal stderr to name {expected_token}; got: {stderr!r}")

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for refusal")
    _check_no_errors(records, xtask_log, forbid_warn=False)

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )
    config_lines = _lines_for_group(records, config_groups[0]["id"])
    if expect_config_refusal:
        expected_info = f"refused: invalid product config field `{expected_field}`"
        if not any(
            line.get("level") == "INFO" and line.get("message") == expected_info
            for line in config_lines
        ):
            raise AssertionError(
                f"Expected INFO refusal line {expected_info!r} inside build-config-read; saw {config_lines!r}"
            )
    else:
        if not any(
            line.get("level") == "DEBUG" and line.get("message") == "linux metadata"
            for line in config_lines
        ):
            raise AssertionError(
                f"Expected build-config-read to read linux metadata before metainfo refusal; saw {config_lines!r}"
            )

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    bundle_lines = _lines_for_group(records, bundle_groups[0]["id"])
    if not any(
        line.get("level") == "INFO"
        and (line.get("fields") or {}).get("step") == "config"
        and str(line.get("message", "")).startswith("refused:")
        for line in bundle_lines
    ):
        raise AssertionError(
            f"Expected INFO step=config refusal in bundle-linux; saw {bundle_lines!r}"
        )
    if any(
        line.get("level") == "DEBUG" and line.get("message") == "metadata"
        for line in bundle_lines
    ):
        raise AssertionError("Refused bundle should not emit bundle-linux `metadata` event")

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=False,
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        planted_content_markers,
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    return [
        f"exit={returncode}; no compile; --out untouched; stderr named {expected_token}; "
        "INFO refusal logged with zero ERROR and zero leaks."
    ]


def build_xtask(source, results):
    env = {**os.environ, "CARGO_TERM_COLOR": "never"}
    proc = subprocess.run(
        ["cargo", "build", "--locked", "--package", "xtask"],
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    (Path(results) / "build-xtask.log").write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout


def run_xtask_bundle_linux(source, out_dir, target_dir, *, config=None):
    xtask_log_path = Path(target_dir) / "xtask.log"
    lifecycle_path = Path(target_dir) / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    cmd = ["cargo", "xtask", "bundle", "linux"]
    if config is not None:
        cmd.extend(["--config", str(config)])
    cmd.extend(["--out", str(out_dir)])
    proc = subprocess.run(
        cmd,
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    lifecycle_text = (
        lifecycle_path.read_text(encoding="utf-8", errors="replace")
        if lifecycle_path.is_file()
        else ""
    )
    xtask_log_delta = read_log_delta(xtask_log_path, offset)
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "lifecycle": lifecycle_text,
        "xtask_log": xtask_log_delta,
    }


def write_case(
    results,
    name,
    status,
    detail,
    checks_lines,
    *,
    stdout="",
    stderr="",
    lifecycle="",
    xtask_log="",
    extra_files=None,
):
    directory = Path(results) / name
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "result.txt").write_text(f"{status}\n{detail}\n", encoding="utf-8")
    (directory / "checks.txt").write_text("\n".join(checks_lines) + "\n", encoding="utf-8")
    (directory / "stdout.log").write_text(stdout, encoding="utf-8")
    (directory / "stderr.log").write_text(stderr, encoding="utf-8")
    (directory / "lifecycle.jsonl").write_text(lifecycle, encoding="utf-8")
    (directory / "xtask.log").write_text(xtask_log, encoding="utf-8")
    for rel, content in (extra_files or {}).items():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    print(f"{name}: {status} - {detail}", flush=True)


def run_refused_case(source, results, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    try:
        for fixture in REFUSAL_FIXTURES:
            with tempfile.TemporaryDirectory(prefix=f"yard-linux-meta-refused-{fixture.label}-") as tmp:
                tmp_path = Path(tmp).resolve()
                config, _config_text, icon_copy, _meta = prepare_config(
                    source,
                    tmp_path / "cfg",
                    fixture.extra_toml,
                    metainfo_rel=fixture.metainfo_rel,
                    metainfo_xml=fixture.metainfo_xml,
                )
                out_dir = tmp_path / f"planted_out_{fixture.label}"
                run = run_xtask_bundle_linux(source, out_dir, target_dir, config=config)
                stdout_parts.append(f"=== {fixture.label} ===\n{run['stdout']}")
                stderr_parts.append(f"=== {fixture.label} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                disallowed = (
                    str(tmp_path),
                    out_dir.name,
                    icon_copy.name,
                    *fixture.extra_path_markers,
                )
                summary = verify_refusal(
                    run,
                    config=config,
                    out_dir=out_dir,
                    expected_field=fixture.expected_field,
                    expect_config_refusal=fixture.expect_config_refusal,
                    allowed_config_paths=(str(config), str(config.resolve())),
                    disallowed_markers=disallowed,
                    planted_content_markers=fixture.planted_markers,
                )
                checks_lines.extend(f"[{fixture.label}] {line}" for line in summary)
        detail = (
            f"Refused all {len(REFUSAL_FIXTURES)} bad [release.linux] fixtures before compiling, "
            "naming each failing field with --out untouched, INFO-only refusals, and zero leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-refused",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
    )


def run_bundle_case(source, results, arch, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    extra_files = {}
    try:
        product = read_product_toml(Path(source) / "app/yard/product.toml")
        identifier = product["identifier"]
        extra_toml = (
            "[release.linux]\n"
            f"comment = {toml_basic_string(PLANTED_COMMENT)}\n"
            f"categories = [{', '.join(toml_basic_string(c) for c in FULL_CATEGORIES)}]\n"
            f"metainfo = {toml_basic_string(PLANTED_META_REL)}\n"
        )
        with tempfile.TemporaryDirectory(prefix="yard-linux-meta-bundle-") as tmp:
            tmp_path = Path(tmp).resolve()
            config, _config_text, icon_copy, _meta = prepare_config(
                source,
                tmp_path / "cfg",
                extra_toml,
                metainfo_rel=PLANTED_META_REL,
                metainfo_xml=render_metainfo_template(identifier),
            )
            icon_width = png_width(icon_copy)
            planted_content = (
                PLANTED_COMMENT,
                PLANTED_COMMENT_TOKEN,
                EXPECTED_ESCAPED_COMMENT,
                PLANTED_META_SUMMARY,
                PLANTED_META_SUMMARY_TOKEN,
                PLANTED_META_DESC,
                PLANTED_META_DEV_NAME,
                PLANTED_META_CAPTION,
                "<component",
                "<summary",
                "<description",
                "<launchable",
                "<content_rating",
            )
            runs_bytes = []
            for idx in (1, 2):
                out_dir = tmp_path / f"planted_out_run{idx}"
                unpack_dir = tmp_path / f"unpack_run{idx}"
                run = run_xtask_bundle_linux(source, out_dir, target_dir, config=config)
                stdout_parts.append(f"=== run-{idx} ===\n{run['stdout']}")
                stderr_parts.append(f"=== run-{idx} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                disallowed = (
                    str(tmp_path),
                    out_dir.name,
                    icon_copy.name,
                    PLANTED_META_DIR,
                    PLANTED_META_FILE,
                )
                evidence, desktop_bytes, metainfo_bytes, install_bytes = verify_bundle_run(
                    run,
                    arch=arch,
                    product=product,
                    config=config,
                    out_dir=out_dir,
                    unpack_dir=unpack_dir,
                    icon_width=icon_width,
                    expect_metadata=True,
                    allowed_config_paths=(str(config), str(config.resolve())),
                    disallowed_markers=disallowed,
                    planted_content_markers=planted_content,
                )
                checks_lines.extend(f"[run-{idx}] {line}" for line in evidence)
                runs_bytes.append((desktop_bytes, metainfo_bytes, install_bytes))
                if idx == 1 and metainfo_bytes is not None:
                    extra_files[f"{identifier}.metainfo.xml"] = metainfo_bytes

            checks_lines.append(verify_determinism(runs_bytes[0], runs_bytes[1]))

            # Also bundle the repository's linux_packaging_fixture directly as a tarball.
            fixture = fixture_paths(source)
            fixture_out = tmp_path / "planted_out_fixture_tarball"
            fixture_unpack = tmp_path / "unpack_fixture_tarball"
            fix_run = run_xtask_bundle_linux(
                source, fixture_out, target_dir, config=fixture["config_rel"]
            )
            stdout_parts.append(f"=== fixture-tarball ===\n{fix_run['stdout']}")
            stderr_parts.append(f"=== fixture-tarball ===\n{fix_run['stderr']}")
            if fix_run["lifecycle"]:
                lifecycle_parts.append(fix_run["lifecycle"].rstrip("\n"))
            if fix_run["xtask_log"]:
                xtask_log_parts.append(fix_run["xtask_log"].rstrip("\n"))
            fix_evidence, _f_desk, f_meta, _f_inst = verify_bundle_run(
                fix_run,
                arch=arch,
                product=fixture["product"],
                config=fixture["config_abs"],
                out_dir=fixture_out,
                unpack_dir=fixture_unpack,
                icon_width=png_width(fixture["icon_abs"]),
                expect_metadata=True,
                allowed_config_paths=(fixture["config_rel"], str(fixture["config_abs"])),
                disallowed_markers=(str(tmp_path), fixture_out.name, "icon.png", "metainfo.xml"),
                planted_content_markers=fixture_planted_content(),
                expected_comment=FIXTURE_COMMENT,
                expected_categories=FIXTURE_CATEGORIES,
                expected_file_types=((FIXTURE_FILE_TYPE_EXT, FIXTURE_FILE_TYPE_MIME),),
                metainfo_expectations=FIXTURE_METAINFO_EXPECTATIONS,
            )
            checks_lines.extend(f"[fixture] {line}" for line in fix_evidence)
            if f_meta is not None:
                extra_files[f"fixture-{identifier}.metainfo.xml"] = f_meta

        detail = (
            "Bundled Linux tarballs from both the escaping/determinism config and "
            "examples/linux_packaging_fixture/product.toml (with .yardnote MIME data, "
            "Comment, Categories, StartupWMClass, and AppStream metainfo); "
            "desktop-file-validate and appstreamcli validate --no-net passed with clean traces."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-bundle",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
        extra_files=extra_files,
    )


def run_absent_case(source, results, arch, target_dir):
    checks_lines = []
    run = {"stdout": "", "stderr": "", "lifecycle": "", "xtask_log": ""}
    try:
        default_config = Path(source) / "app/yard/product.toml"
        product = read_product_toml(default_config)
        icon_path = (default_config.parent / product["icon"]).resolve()
        icon_width = png_width(icon_path)
        with tempfile.TemporaryDirectory(prefix="yard-linux-meta-absent-") as tmp:
            tmp_path = Path(tmp).resolve()
            out_dir = tmp_path / "planted_out_absent"
            unpack_dir = tmp_path / "unpack_absent"
            run = run_xtask_bundle_linux(source, out_dir, target_dir, config=None)
            disallowed = (str(tmp_path), out_dir.name, icon_path.name)
            checks_lines, _desktop, _metainfo, _install = verify_bundle_run(
                run,
                arch=arch,
                product=product,
                config=default_config.resolve(),
                out_dir=out_dir,
                unpack_dir=unpack_dir,
                icon_width=icon_width,
                expect_metadata=False,
                allowed_config_paths=(str(default_config), str(default_config.resolve())),
                disallowed_markers=disallowed,
                planted_content_markers=(),
            )
        detail = (
            "Unchanged app/yard/product.toml bundled on Linux with StartupWMClass only (no Comment, "
            "no Categories, no share/metainfo), desktop-file-validate passed, and metadata trace "
            "logged zero counts with no extra paths."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "linux-metadata-absent",
        status,
        detail,
        checks_lines,
        stdout=run["stdout"],
        stderr=run["stderr"],
        lifecycle=run["lifecycle"],
        xtask_log=run["xtask_log"],
    )


def product_file_name(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def flatpak_app_data_dir(identifier, *, home=None):
    base = Path.home() if home is None else Path(home)
    return base / ".var/app" / identifier


def flatpak_app_logs_dir(identifier, file_name, *, home=None):
    return flatpak_app_data_dir(identifier, home=home) / "data" / file_name / "logs"


def flatpak_work_base(results, *, env=None):
    environ = os.environ if env is None else env
    runner_temp = (environ.get("RUNNER_TEMP") or "").strip()
    if runner_temp:
        candidate = Path(runner_temp).resolve()
        if candidate.is_dir() and not str(candidate).startswith("/tmp"):
            return candidate
    results_parent = Path(results).resolve().parent
    if results_parent.is_dir() and not str(results_parent).startswith("/tmp"):
        return results_parent
    return Path(results).resolve()


def flatpak_state_dir(work_dir, *, env=None):
    environ = os.environ if env is None else env
    configured = (environ.get(FLATPAK_STATE_ENV) or "").strip()
    if configured:
        path = Path(os.path.expanduser(configured)).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    path = Path(work_dir).resolve() / ".flatpak-builder"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _run_cmd(cmd, *, cwd=None, env=None, timeout=None):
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


def verify_git_clean_at_pin(source, *, runner=_run_cmd):
    code, stdout, stderr = runner(["git", "-C", str(source), "rev-parse", "HEAD"])
    if code != 0:
        raise AssertionError(f"git rev-parse HEAD failed (exit {code}): {stderr.strip()}")
    commit = stdout.strip()
    if not COMMIT_SHA_RE.fullmatch(commit):
        raise AssertionError(f"Expected 40-char HEAD commit SHA, got {commit!r}")
    status_cmd = [
        "git", "-C", str(source), "status", "--porcelain", "--",
        "Cargo.lock", "Cargo.toml", "app/yard",
    ]
    status_code, status_out, status_err = runner(status_cmd)
    if status_code != 0:
        raise AssertionError(f"git status failed (exit {status_code}): {status_err.strip()}")
    if status_out.strip():
        raise AssertionError(
            f"YARD checkout is dirty at pinned inputs before Flatpak generation:\n{status_out}"
        )
    return commit


def run_xtask_bundle_flatpak(source, out_dir, target_dir, *, config=None, manifest_only=False):
    xtask_log_path = Path(target_dir) / "xtask.log"
    lifecycle_path = Path(target_dir) / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    cmd = ["cargo", "xtask", "bundle", "linux", "--format", "flatpak"]
    if manifest_only:
        cmd.append("--manifest-only")
    if config is not None:
        cmd.extend(["--config", str(config)])
    cmd.extend(["--out", str(out_dir)])
    proc = subprocess.run(
        cmd,
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    lifecycle_text = (
        lifecycle_path.read_text(encoding="utf-8", errors="replace")
        if lifecycle_path.is_file()
        else ""
    )
    xtask_log_delta = read_log_delta(xtask_log_path, offset)
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "lifecycle": lifecycle_text,
        "xtask_log": xtask_log_delta,
    }


def verify_flatpak_finish_args(finish_args, *, expect_network=False):
    if not isinstance(finish_args, list) or not all(isinstance(arg, str) for arg in finish_args):
        raise AssertionError(f"Manifest finish-args must be a list of strings; got {finish_args!r}")
    expected = list(FLATPAK_BASE_FINISH_ARGS)
    if expect_network:
        expected.append("--share=network")
    for forbidden in FLATPAK_FORBIDDEN_FINISH_ARGS:
        if forbidden in finish_args:
            raise AssertionError(f"Manifest finish-args must never grant {forbidden!r}: {finish_args!r}")
    for arg in finish_args:
        for prefix in FLATPAK_FORBIDDEN_ARG_PREFIXES:
            if arg.startswith(prefix):
                raise AssertionError(
                    f"Manifest finish-args granted forbidden sandbox permission {arg!r}: {finish_args!r}"
                )
    if not expect_network and "--share=network" in finish_args:
        raise AssertionError(f"Manifest granted --share=network without network = true: {finish_args!r}")
    if len(finish_args) != len(expected) or set(finish_args) != set(expected):
        raise AssertionError(
            f"Manifest finish-args mismatch (expect_network={expect_network}): "
            f"actual={finish_args!r}, expected={expected!r}"
        )


def verify_flatpak_manifest(
    manifest_text,
    *,
    product,
    source,
    commit,
    config,
    icon_path,
    metainfo_path=None,
    license_path=None,
    expected_license_bytes=None,
    expect_network=False,
    expect_vendor_sources=True,
    expected_vendor_sha256=None,
    package="yard",
    binary="yard",
):
    if "flatpak-cargo-generator" in manifest_text or "cargo-sources.json" in manifest_text:
        raise AssertionError(
            "Flatpak manifest must not reference flatpak-cargo-generator or cargo-sources.json"
        )
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as error:
        raise AssertionError(f"Flatpak manifest is not valid JSON: {error}") from error
    if not isinstance(manifest, dict):
        raise AssertionError("Flatpak manifest root must be a JSON object")

    identifier = product["identifier"]
    command = product_file_name(product["name"])

    for key, expected in (
        ("id", identifier),
        ("runtime", FLATPAK_RUNTIME),
        ("runtime-version", FLATPAK_RUNTIME_VERSION),
        ("sdk", FLATPAK_SDK),
        ("command", command),
    ):
        actual = manifest.get(key)
        if actual != expected:
            raise AssertionError(f"Manifest {key!r} mismatch: actual={actual!r}, expected={expected!r}")

    sdk_extensions = manifest.get("sdk-extensions")
    if sdk_extensions != [FLATPAK_RUST_EXTENSION]:
        raise AssertionError(
            f"Manifest sdk-extensions mismatch: actual={sdk_extensions!r}, "
            f"expected={[FLATPAK_RUST_EXTENSION]!r}"
        )

    verify_flatpak_finish_args(manifest.get("finish-args"), expect_network=expect_network)

    build_options = manifest.get("build-options")
    if not isinstance(build_options, dict):
        raise AssertionError(f"Manifest missing build-options object: {build_options!r}")
    if build_options.get("append-path") != FLATPAK_APPEND_PATH:
        raise AssertionError(
            f"Manifest build-options.append-path mismatch: {build_options.get('append-path')!r}"
        )
    env = build_options.get("env")
    if not isinstance(env, dict):
        raise AssertionError(f"Manifest missing build-options.env object: {env!r}")
    if env.get("CARGO_HOME") != FLATPAK_CARGO_HOME:
        raise AssertionError(f"Manifest CARGO_HOME mismatch: {env.get('CARGO_HOME')!r}")
    if env.get("PRODUCT_CONFIG") != FLATPAK_PRODUCT_CONFIG_ENV:
        raise AssertionError(
            f"Manifest PRODUCT_CONFIG mismatch: actual={env.get('PRODUCT_CONFIG')!r}, "
            f"expected={FLATPAK_PRODUCT_CONFIG_ENV!r}"
        )
    if "--share=network" in (build_options.get("build-args") or []):
        raise AssertionError("Manifest build-options must not grant network during offline build")

    modules = manifest.get("modules")
    if not isinstance(modules, list) or len(modules) != 1 or not isinstance(modules[0], dict):
        raise AssertionError(f"Manifest must contain one application module, got {modules!r}")
    app = modules[0]
    if app.get("name") != "application":
        raise AssertionError(f"Expected module name 'application', got {app.get('name')!r}")
    if app.get("buildsystem") != "simple":
        raise AssertionError(f"Expected buildsystem 'simple', got {app.get('buildsystem')!r}")
    if "--share=network" in ((app.get("build-options") or {}).get("build-args") or []):
        raise AssertionError("Application module must build offline without --share=network")

    commands = app.get("build-commands")
    if not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
        raise AssertionError(f"Invalid build-commands: {commands!r}")
    expected_cargo = (
        f"cargo --offline build --release --locked --no-default-features "
        f"--package {package} --bin {binary}"
    )
    if commands[0] != "cp flatpak-build-product.toml flatpak-product.toml":
        raise AssertionError(
            f"Expected first build-command to copy normalized product config; got {commands[0]!r}"
        )
    if expected_cargo not in commands:
        raise AssertionError(f"Missing offline Cargo build command {expected_cargo!r} in {commands!r}")
    if not any(
        f"/app/bin/{command}" in cmd
        and (f"target/release/'{binary}'" in cmd or f"target/release/{binary}" in cmd)
        for cmd in commands
    ):
        raise AssertionError(f"Missing /app/bin/{command} install command in {commands!r}")
    if not any("/app/share" in cmd and "share" in cmd for cmd in commands):
        raise AssertionError(f"Missing /app/share staging command in {commands!r}")

    sources = app.get("sources")
    if not isinstance(sources, list):
        raise AssertionError(f"Manifest module missing sources list: {sources!r}")

    if "cargo-sources.json" in sources:
        raise AssertionError("Manifest sources must not include legacy 'cargo-sources.json'")

    allowed_source_types = {"git", "dir", "inline", "archive", "file"}
    for src in sources:
        if not isinstance(src, dict) or src.get("type") not in allowed_source_types:
            raise AssertionError(f"Unexpected source entry in Flatpak manifest: {src!r}")

    resolved_license_path = license_path
    if resolved_license_path is None:
        cfg_file = Path(config)
        if cfg_file.is_file():
            cfg_text = cfg_file.read_text(encoding="utf-8")
            if cfg_text.strip():
                cfg_data = tomllib.loads(cfg_text)
                cfg_lic = ((cfg_data.get("release") or {}).get("linux") or {}).get("license_file")
                if cfg_lic:
                    resolved_license_path = (cfg_file.parent / cfg_lic).resolve()

    git_sources = [s for s in sources if s.get("type") == "git"]
    if len(git_sources) != 1:
        raise AssertionError(f"Expected one git source in manifest, found {git_sources!r}")
    git_src = git_sources[0]
    git_url = str(git_src.get("url", ""))
    if not git_url.startswith("file://"):
        raise AssertionError(f"Expected local file:// git source URL, got {git_url!r}")
    if norm_path(git_url.removeprefix("file://")) != norm_path(source):
        raise AssertionError(
            f"Manifest git source URL {git_url!r} does not point to checkout {source}"
        )
    if git_src.get("commit") != commit:
        raise AssertionError(
            f"Manifest git source commit mismatch: actual={git_src.get('commit')!r}, expected={commit!r}"
        )
    if "branch" in git_src:
        raise AssertionError(f"Manifest git source must pin commit without branch: {git_src!r}")

    dir_sources = [s for s in sources if s.get("type") == "dir"]
    if dir_sources != [{"type": "dir", "path": "share", "dest": "share"}]:
        raise AssertionError(f"Unexpected dir sources in manifest: {dir_sources!r}")

    inline_sources = [s for s in sources if s.get("type") == "inline"]
    if len(inline_sources) != 1 or inline_sources[0].get("dest-filename") != "flatpak-build-product.toml":
        raise AssertionError(f"Expected one flatpak-build-product.toml inline source, found {inline_sources!r}")
    inline_cfg = tomllib.loads(str(inline_sources[0].get("contents", "")))
    if inline_cfg.get("icon") != "flatpak-icon.png":
        raise AssertionError(f"Normalized inline product config icon mismatch: {inline_cfg.get('icon')!r}")
    inline_release = inline_cfg.get("release") or {}
    if "macos" in inline_release or "windows" in inline_release:
        raise AssertionError("Normalized inline product config kept macos/windows release tables")
    inline_linux = inline_release.get("linux") or {}
    if metainfo_path is not None:
        inline_meta = inline_linux.get("metainfo")
        if inline_meta != "flatpak-metainfo.xml":
            raise AssertionError(
                f"Normalized inline product config metainfo mismatch: {inline_meta!r}"
            )
    if resolved_license_path is not None:
        inline_lic = inline_linux.get("license_file")
        if inline_lic != "flatpak-license.txt":
            raise AssertionError(
                f"Normalized inline product config license_file mismatch: {inline_lic!r}"
            )
    elif "license_file" in inline_linux:
        raise AssertionError(
            f"Normalized inline product config unexpectedly set license_file: {inline_linux.get('license_file')!r}"
        )

    archive_sources = [s for s in sources if s.get("type") == "archive"]
    if expect_vendor_sources:
        if len(archive_sources) != 1:
            raise AssertionError(
                f"Expected one vendor archive source in manifest, found {archive_sources!r}"
            )
        vendor_src = archive_sources[0]
        if vendor_src.get("path") != FLATPAK_VENDOR_ARCHIVE:
            raise AssertionError(
                f"Manifest vendor archive path mismatch: actual={vendor_src.get('path')!r}, "
                f"expected={FLATPAK_VENDOR_ARCHIVE!r}"
            )
        if vendor_src.get("dest") != "vendor":
            raise AssertionError(
                f"Manifest vendor archive dest mismatch: actual={vendor_src.get('dest')!r}, expected='vendor'"
            )
        if vendor_src.get("strip-components") != 0:
            raise AssertionError(
                f"Manifest vendor archive strip-components mismatch: {vendor_src.get('strip-components')!r}"
            )
        archive_sha = vendor_src.get("sha256")
        if not isinstance(archive_sha, str) or not SHA256_HEX_RE.fullmatch(archive_sha):
            raise AssertionError(
                f"Manifest vendor archive sha256 must be 64-char lowercase hex, got {archive_sha!r}"
            )
        if expected_vendor_sha256 is not None and archive_sha != expected_vendor_sha256:
            raise AssertionError(
                f"Manifest vendor archive sha256 mismatch: manifest={archive_sha!r} != "
                f"actual={expected_vendor_sha256!r}"
            )
    else:
        if archive_sources:
            raise AssertionError(
                f"Manifest in --manifest-only mode must omit vendor archive source: {archive_sources!r}"
            )

    raw_file_sources = [s for s in sources if s.get("type") == "file"]
    cargo_cfg_sources = [
        s for s in raw_file_sources
        if s.get("dest-filename") == "config.toml" or s.get("path") == FLATPAK_VENDOR_CONFIG
    ]
    if expect_vendor_sources:
        expected_cargo_cfg = {
            "type": "file",
            "path": FLATPAK_VENDOR_CONFIG,
            "dest": ".cargo",
            "dest-filename": "config.toml",
        }
        if cargo_cfg_sources != [expected_cargo_cfg]:
            raise AssertionError(
                f"Manifest cargo-config.toml file source mismatch: "
                f"actual={cargo_cfg_sources!r}, expected={[expected_cargo_cfg]!r}"
            )
    else:
        if cargo_cfg_sources:
            raise AssertionError(
                f"Manifest in --manifest-only mode must omit cargo-config.toml source: {cargo_cfg_sources!r}"
            )

    product_file_sources = {}
    for s in raw_file_sources:
        if s in cargo_cfg_sources:
            continue
        dest_name = s.get("dest-filename")
        if not isinstance(dest_name, str) or dest_name in product_file_sources:
            raise AssertionError(f"Duplicate or invalid manifest file source: {s!r}")
        if set(s) != {"type", "path", "dest-filename"}:
            raise AssertionError(f"Unexpected fields in manifest file source {dest_name!r}: {s!r}")
        product_file_sources[dest_name] = s.get("path")
    expected_files = {
        "flatpak-product.toml": norm_path(config),
        "flatpak-icon.png": norm_path(icon_path),
    }
    if metainfo_path is not None:
        expected_files["flatpak-metainfo.xml"] = norm_path(metainfo_path)
    if resolved_license_path is not None:
        expected_files["flatpak-license.txt"] = norm_path(resolved_license_path)
    if set(product_file_sources) != set(expected_files):
        raise AssertionError(
            f"Manifest file sources mismatch: actual={sorted(product_file_sources)!r}, "
            f"expected={sorted(expected_files)!r}"
        )
    for dest_name, want_path in expected_files.items():
        actual_path = product_file_sources.get(dest_name)
        if not actual_path or norm_path(actual_path) != want_path:
            raise AssertionError(
                f"Manifest file source {dest_name!r} path mismatch: "
                f"actual={actual_path!r}, expected={want_path!r}"
            )
    if resolved_license_path is not None:
        expected_lic = Path(resolved_license_path)
        if not expected_lic.is_file():
            raise AssertionError(f"Expected licence file does not exist: {expected_lic}")
        actual_lic_raw = product_file_sources["flatpak-license.txt"]
        actual_lic = Path(actual_lic_raw)
        if not actual_lic.is_file():
            raise AssertionError(
                f"Manifest flatpak-license.txt path is not an existing file: {actual_lic_raw!r}"
            )
        if norm_path(os.path.realpath(actual_lic)) != norm_path(os.path.realpath(expected_lic)):
            raise AssertionError(
                f"Manifest flatpak-license.txt resolved path mismatch: "
                f"actual={os.path.realpath(actual_lic)!r}, expected={os.path.realpath(expected_lic)!r}"
            )
        actual_bytes = actual_lic.read_bytes()
        want_bytes = (
            expected_lic.read_bytes()
            if expected_license_bytes is None
            else expected_license_bytes
        )
        if not actual_bytes or actual_bytes != want_bytes:
            raise AssertionError(
                f"Manifest flatpak-license.txt bytes mismatch against {expected_lic} "
                f"(actual={len(actual_bytes)} bytes, expected={len(want_bytes)} bytes)"
            )

    return manifest


def verify_vendor_archive(vendor_tar_path):
    path = Path(vendor_tar_path)
    if not path.is_file():
        raise AssertionError(f"Missing Flatpak vendor archive {path}")
    size = path.stat().st_size
    if size == 0:
        raise AssertionError(f"Flatpak vendor archive {path} is empty")
    with path.open("rb") as handle:
        header = handle.read(512)
    if len(header) < 265 or header[257:263] != b"ustar\x00":
        raise AssertionError(
            f"Flatpak vendor archive {path} must be an uncompressed POSIX ustar tar archive"
        )
    if size < 1024:
        raise AssertionError(f"Flatpak vendor archive {path} is unexpectedly small ({size} bytes)")
    digest = sha256_file(path)
    file_count = 0
    dir_count = 0
    try:
        with tarfile.open(path, "r:") as tar:
            for member in tar:
                if member.isfile():
                    file_count += 1
                elif member.isdir():
                    dir_count += 1
                else:
                    raise AssertionError(
                        f"Vendor archive {path} contains non-regular member {member.name!r} (type={member.type!r})"
                    )
    except tarfile.TarError as error:
        raise AssertionError(f"Vendor archive {path} is not a valid uncompressed tar: {error}") from error
    if file_count == 0:
        raise AssertionError(f"Vendor archive {path} contains no files")
    return digest, file_count, dir_count, size


def verify_vendor_cargo_config(cargo_config_path):
    path = Path(cargo_config_path)
    if not path.is_file():
        raise AssertionError(f"Missing Flatpak cargo-config.toml at {path}")
    text = path.read_text(encoding="utf-8")
    try:
        parsed = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise AssertionError(f"cargo-config.toml is not valid TOML: {error}") from error
    sources = parsed.get("source")
    if not isinstance(sources, dict) or not sources:
        raise AssertionError(f"cargo-config.toml missing non-empty [source] table: {parsed!r}")
    vendored = sources.get("vendored-sources")
    if not isinstance(vendored, dict) or vendored.get("directory") != "vendor":
        raise AssertionError(
            f"cargo-config.toml [source.vendored-sources] expected directory='vendor', got {vendored!r}"
        )
    if not any(
        isinstance(entry, dict) and entry.get("replace-with") == "vendored-sources"
        for key, entry in sources.items()
        if key != "vendored-sources"
    ):
        raise AssertionError(
            f"cargo-config.toml [source] has no replacement pointing to 'vendored-sources': {sources!r}"
        )
    return len(sources), text


def verify_flatpak_icons(
    share_dir,
    identifier,
    *,
    max_size=FLATPAK_MAX_ICON_SIZE,
    only_matching_identifier=False,
    label="Flatpak share/",
):
    share = Path(share_dir)
    icons_dir = share / "icons"
    if not icons_dir.is_dir():
        raise AssertionError(f"Missing icons directory in {label}: {icons_dir}")

    found = []
    candidates = sorted(
        item for item in icons_dir.rglob("*")
        if item.is_file() or item.is_symlink()
    )
    for item in candidates:
        if only_matching_identifier:
            if item.name != f"{identifier}.png" and not item.name.startswith(f"{identifier}."):
                continue
        rel = item.relative_to(share).as_posix()
        if item.is_symlink() and not item.is_file():
            raise AssertionError(f"Broken icon symlink in {label}: share/{rel}")
        match = HICOLOR_ICON_RE.match(rel)
        if not match:
            raise AssertionError(f"Unexpected icon path in {label}: share/{rel}")
        dir_w, dir_h, filename = int(match.group(1)), int(match.group(2)), match.group(3)
        if filename != f"{identifier}.png":
            raise AssertionError(
                f"Unexpected icon filename in {label}: share/{rel} (expected {identifier}.png)"
            )
        if dir_w > max_size or dir_h > max_size:
            raise AssertionError(
                f"{label} contains oversized icon share/{rel} ({dir_w}x{dir_h}; max {max_size}x{max_size})"
            )
        png_w, png_h = png_dimensions(item)
        if png_w > max_size or png_h > max_size:
            raise AssertionError(
                f"{label} icon share/{rel} image dimensions {png_w}x{png_h} exceed max {max_size}x{max_size}"
            )
        if png_w != dir_w or png_h != dir_h:
            raise AssertionError(
                f"{label} icon share/{rel} PNG dimensions {png_w}x{png_h} do not match directory {dir_w}x{dir_h}"
            )
        byte_size = item.stat().st_size
        found.append({
            "path": f"share/{rel}",
            "dir_size": f"{dir_w}x{dir_h}",
            "width": png_w,
            "height": png_h,
            "bytes": byte_size,
        })

    expected_512 = f"share/icons/hicolor/{max_size}x{max_size}/apps/{identifier}.png"
    if not any(entry["path"] == expected_512 for entry in found):
        raise AssertionError(
            f"{label} missing required {max_size}x{max_size} icon {expected_512}; "
            f"found {[entry['path'] for entry in found]!r}"
        )

    formatted = ", ".join(
        f"{entry['path']} ({entry['width']}x{entry['height']} px, {entry['bytes']} bytes)"
        for entry in found
    )
    summary = f"Verified {label} icons (max {max_size}x{max_size}, no larger icon): {formatted}."
    return summary, found


def verify_installed_flatpak_icons(
    identifier,
    *,
    exports_share=None,
    home=None,
    runner=_run_cmd,
    which=shutil.which,
):
    flatpak_bin = which("flatpak")
    if not flatpak_bin:
        raise AssertionError("Required tool `flatpak` is not installed on PATH")
    loc_code, loc_out, loc_err = runner(
        [flatpak_bin, "info", "--user", "--show-location", identifier],
        timeout=30,
    )
    if loc_code != 0 or not loc_out.strip():
        raise AssertionError(
            f"flatpak info --user --show-location {identifier} failed (exit {loc_code}): {loc_err.strip()}"
        )
    app_location = Path(loc_out.strip())
    if not app_location.is_dir():
        raise AssertionError(f"Installed Flatpak location does not exist: {app_location}")

    base_home = Path.home() if home is None else Path(home)
    resolved_exports = (
        Path(exports_share)
        if exports_share is not None
        else base_home / ".local/share/flatpak/exports/share"
    )

    app_summary, app_icons = verify_flatpak_icons(
        app_location / "files/share",
        identifier,
        label="installed Flatpak files/share/",
    )
    export_summary, export_icons = verify_flatpak_icons(
        app_location / "export/share",
        identifier,
        label="installed Flatpak export/share/",
    )
    user_export_summary, user_export_icons = verify_flatpak_icons(
        resolved_exports,
        identifier,
        only_matching_identifier=True,
        label="user Flatpak exports/share/",
    )
    report = {
        "identifier": identifier,
        "max_icon_size": FLATPAK_MAX_ICON_SIZE,
        "app_location": str(app_location),
        "files_share": app_icons,
        "export_share": export_icons,
        "user_exports_share": user_export_icons,
    }
    return [app_summary, export_summary, user_export_summary], report


def verify_flatpak_generation(
    result,
    *,
    product,
    source,
    commit,
    config,
    icon_path,
    metainfo_path,
    icon_width=None,
    out_dir,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
    license_path=None,
    expected_license_bytes=None,
    manifest_only=False,
    expect_network=False,
    expected_comment=EXPECTED_ESCAPED_COMMENT,
    expected_categories=FULL_CATEGORIES,
    expected_file_types=(),
    metainfo_expectations=None,
    validator_runner=run_validator,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"Expected `cargo xtask bundle linux --format flatpak` to succeed "
            f"(exit {returncode}): {stderr[-500:]}"
        )

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    expected_steps = FLATPAK_MANIFEST_ONLY_STEPS if manifest_only else FLATPAK_STEPS
    _check_step_order(stdout_lines, expected_steps)

    identifier = product["identifier"]
    name = product["name"]
    version = product["version"]
    url_scheme = product["url_scheme"]
    out_path = Path(out_dir)
    manifest_path = out_path / f"{identifier}.json"
    if not stdout_lines or norm_path(stdout_lines[-1]) != norm_path(manifest_path):
        raise AssertionError(
            f"Expected final stdout line to name {manifest_path}; saw {stdout_lines[-3:]!r}"
        )

    expected_entries = {f"{identifier}.json", "share"}
    if not manifest_only:
        expected_entries.update({FLATPAK_VENDOR_ARCHIVE, FLATPAK_VENDOR_CONFIG})
    actual_entries = {p.name for p in out_path.iterdir()}
    if "cargo-sources.json" in actual_entries:
        raise AssertionError(f"Legacy cargo-sources.json must not be emitted in {out_path}")
    if actual_entries != expected_entries:
        raise AssertionError(
            f"Unexpected entries in Flatpak output {out_path}: "
            f"{sorted(actual_entries)!r} != {sorted(expected_entries)!r}"
        )

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError("Expected xtask lifecycle.jsonl records for Flatpak generation")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    if (bundle_groups[0].get("fields") or {}).get("format") != "flatpak":
        raise AssertionError(
            f"Expected bundle-linux format='flatpak', got {bundle_groups[0].get('fields')!r}"
        )
    bundle_lines = _lines_for_group(records, bundle_groups[0]["id"])
    oversized_icon_events = [
        line for line in bundle_lines
        if line.get("level") == "DEBUG"
        and line.get("message") == "icon"
        and isinstance((line.get("fields") or {}).get("size"), int)
        and (line.get("fields") or {}).get("size", 0) > FLATPAK_MAX_ICON_SIZE
    ]
    if oversized_icon_events:
        raise AssertionError(
            f"Flatpak bundle-linux staged icon larger than {FLATPAK_MAX_ICON_SIZE}px: {oversized_icon_events!r}"
        )
    if not any(line.get("level") == "DEBUG" and line.get("message") == "published" for line in bundle_lines):
        raise AssertionError(f"Missing DEBUG 'published' event in bundle-linux: {bundle_lines!r}")
    if not manifest_only:
        vendor_lines = [
            line for line in bundle_lines
            if line.get("level") == "DEBUG" and line.get("message") == "dependency vendoring finished"
        ]
        if len(vendor_lines) != 1:
            raise AssertionError(
                f"Expected one 'dependency vendoring finished' event in bundle-linux; saw {vendor_lines!r}"
            )
        vendor_fields = vendor_lines[0].get("fields") or {}
        if vendor_fields.get("tool") != "cargo vendor" or vendor_fields.get("status") != 0:
            raise AssertionError(f"Unexpected cargo vendor event fields: {vendor_fields!r}")

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=True,
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        (*planted_content_markers, "flatpak-cargo-generator", "cargo-sources.json"),
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    vendor_sha = None
    vendor_file_count = 0
    vendor_source_count = 0
    vendor_size = 0
    if not manifest_only:
        vendor_sha, vendor_file_count, _vendor_dirs, vendor_size = verify_vendor_archive(
            out_path / FLATPAK_VENDOR_ARCHIVE
        )
        vendor_source_count, _cfg_text = verify_vendor_cargo_config(
            out_path / FLATPAK_VENDOR_CONFIG
        )

    manifest_text = manifest_path.read_text(encoding="utf-8")
    verify_flatpak_manifest(
        manifest_text,
        product=product,
        source=source,
        commit=commit,
        config=config,
        icon_path=icon_path,
        metainfo_path=metainfo_path,
        license_path=license_path,
        expected_license_bytes=expected_license_bytes,
        expect_network=expect_network,
        expect_vendor_sources=(not manifest_only),
        expected_vendor_sha256=vendor_sha,
    )

    share_dir = out_path / "share"
    desktop_path = share_dir / f"applications/{identifier}.desktop"
    mime_path = share_dir / f"mime/packages/{identifier}.xml"
    metainfo_staged = share_dir / f"metainfo/{identifier}.metainfo.xml"
    icon_summary, _staged_icons = verify_flatpak_icons(
        share_dir, identifier, label="staged Flatpak share/",
    )
    expected_non_icon_share = {
        f"applications/{identifier}.desktop",
    }
    if expected_file_types:
        expected_non_icon_share.add(f"mime/packages/{identifier}.xml")
    if metainfo_path is not None:
        expected_non_icon_share.add(f"metainfo/{identifier}.metainfo.xml")
    actual_non_icon_share = {
        item.relative_to(share_dir).as_posix()
        for item in share_dir.rglob("*")
        if item.is_file() and not item.relative_to(share_dir).as_posix().startswith("icons/")
    }
    if actual_non_icon_share != expected_non_icon_share:
        raise AssertionError(
            f"Unexpected staged Flatpak share/ layout: "
            f"{sorted(actual_non_icon_share)!r} != {sorted(expected_non_icon_share)!r}"
        )

    desktop_fields = parse_desktop_entry(desktop_path.read_text(encoding="utf-8"))
    mime_types = [f"x-scheme-handler/{url_scheme}", *(mime for _ext, mime in expected_file_types)]
    expected_categories_value = ";".join(expected_categories) + ";" if expected_categories else ""
    expected_desktop = {
        "Version": "1.0",
        "Type": "Application",
        "Name": name,
        "Exec": f"{name} %U",
        "TryExec": name,
        "Icon": identifier,
        "StartupNotify": "true",
        "StartupWMClass": identifier,
        "MimeType": ";".join(mime_types) + ";",
        "Comment": expected_comment,
        "Categories": expected_categories_value,
    }
    if desktop_fields != expected_desktop:
        raise AssertionError(
            f"Staged Flatpak desktop entry mismatch:\nactual:   {desktop_fields!r}\n"
            f"expected: {expected_desktop!r}"
        )

    if expected_file_types:
        mime_text = mime_path.read_text(encoding="utf-8")
        for ext, mime in expected_file_types:
            if mime not in mime_text or f"*.{ext}" not in mime_text:
                raise AssertionError(f"Staged Flatpak MIME XML missing {mime} / *.{ext}")

    vendor_note = (
        f"vendor.tar={vendor_file_count} files ({vendor_size / (1024 * 1024):.1f} MiB, sha256={vendor_sha[:12]}...), "
        f"cargo-config.toml={vendor_source_count} sources"
        if not manifest_only
        else "manifest-only (no vendor archive)"
    )
    evidence = [
        f"bundle-linux --format flatpak{' --manifest-only' if manifest_only else ''} exited 0 "
        f"(commit={commit[:12]}, network={expect_network}, {vendor_note}); "
        "manifest fields, finish-args, archive/file sources, PRODUCT_CONFIG, and trace verified.",
        icon_summary,
        verify_desktop_file_validate(desktop_path, runner=validator_runner),
    ]
    metainfo_bytes = None
    if metainfo_path is not None:
        metainfo_bytes = metainfo_staged.read_bytes()
        verify_metainfo_xml(
            metainfo_bytes.decode("utf-8"),
            expected_id=identifier,
            expected_name=name,
            expected_version=version,
            **(metainfo_expectations or {}),
        )
        evidence.append(verify_appstreamcli_validate(metainfo_staged, runner=validator_runner))

    return evidence, manifest_path, manifest_text, metainfo_bytes


def run_flatpak_builder_lint(manifest_path, work_dir, *, which=shutil.which):
    direct = which("flatpak-builder-lint")
    if direct:
        cmd = [direct, "manifest", str(manifest_path)]
    else:
        flatpak_bin = which("flatpak")
        if not flatpak_bin:
            raise AssertionError(
                "Neither `flatpak-builder-lint` nor `flatpak` (for org.flatpak.Builder) is installed on PATH"
            )
        cmd = [
            flatpak_bin, "run", "--user",
            f"--filesystem={Path(work_dir).resolve()}:ro",
            "--command=flatpak-builder-lint",
            FLATPAK_BUILDER_APP_ID,
            "manifest",
            str(manifest_path),
        ]
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return proc.returncode, proc.stdout, proc.stderr, cmd


def verify_flatpak_builder_lint(manifest_path, work_dir, *, runner=run_flatpak_builder_lint):
    code, stdout, stderr, cmd = runner(manifest_path, work_dir)
    raw = stdout.strip()
    if not raw:
        if code != 0:
            raise AssertionError(
                f"flatpak-builder-lint manifest exited {code} with empty JSON output "
                f"(cmd={cmd!r}): stderr={stderr.strip()!r}"
            )
        payload = {}
    else:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise AssertionError(
                f"flatpak-builder-lint manifest produced non-JSON output (exit {code}, cmd={cmd!r}): "
                f"{error}\nstdout: {stdout}\nstderr: {stderr}"
            ) from error
        if not isinstance(payload, dict):
            raise AssertionError(
                f"flatpak-builder-lint manifest JSON must be an object, got {type(payload).__name__}"
            )

    errors = list(payload.get("errors") or [])
    warnings = list(payload.get("warnings") or [])
    info = list(payload.get("info") or [])

    expected_errors = [err for err in errors if err in EXPECTED_NON_FLATHUB_LINT_ERRORS]
    unexpected_errors = [err for err in errors if err not in EXPECTED_NON_FLATHUB_LINT_ERRORS]

    if code != 0 and not errors:
        raise AssertionError(
            f"flatpak-builder-lint manifest failed (exit {code}) without structured errors: "
            f"stdout={stdout!r} stderr={stderr!r}"
        )
    if unexpected_errors:
        raise AssertionError(
            f"flatpak-builder-lint manifest reported unexpected error(s) {unexpected_errors!r} "
            f"(expected non-Flathub errors: {expected_errors!r}; warnings: {warnings!r}; info: {info!r})"
        )
    if warnings:
        raise AssertionError(
            f"flatpak-builder-lint manifest reported unexpected warning(s) {warnings!r} "
            f"(info: {info!r})"
        )

    lines = [
        f"flatpak-builder-lint manifest exited {code} (expected non-Flathub errors={expected_errors}, "
        f"unexpected errors=0, warnings=0, info={len(info)})."
    ]
    for err in expected_errors:
        lines.append(
            f"  expected non-Flathub finding: {err} ({EXPECTED_NON_FLATHUB_LINT_ERRORS[err]})"
        )
    for item in info:
        lines.append(f"  info: {item}")

    report_payload = {
        "command": cmd,
        "returncode": code,
        "errors": errors,
        "expected_non_flathub_errors": {
            err: EXPECTED_NON_FLATHUB_LINT_ERRORS[err] for err in expected_errors
        },
        "unexpected_errors": unexpected_errors,
        "warnings": warnings,
        "info": info,
        "stderr": stderr,
    }
    return lines, report_payload


def parse_flatpak_permissions(text):
    sections = {}
    current = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            sections.setdefault(current, {})
            continue
        if current is None or "=" not in line:
            raise AssertionError(f"Unexpected line in flatpak permissions output: {raw_line!r}")
        key, value = line.split("=", 1)
        sections[current][key.strip()] = value.strip()
    return sections


def _split_semicolon_set(raw):
    return {item.strip() for item in raw.split(";") if item.strip()}


def verify_flatpak_permissions(text, *, expect_network=False):
    sections = parse_flatpak_permissions(text)
    if "Context" not in sections:
        raise AssertionError(f"flatpak info --show-permissions missing [Context] section:\n{text}")

    allowed_sections = {"Context", "Session Bus Policy", "System Bus Policy", "Environment"}
    extra_sections = set(sections) - allowed_sections
    if extra_sections:
        raise AssertionError(
            f"Unexpected permission section(s) in flatpak info --show-permissions: "
            f"{sorted(extra_sections)!r}\n{text}"
        )

    for empty_section in ("Session Bus Policy", "System Bus Policy", "Environment"):
        if sections.get(empty_section):
            raise AssertionError(
                f"Expected empty/absent [{empty_section}] in flatpak permissions, "
                f"got {sections[empty_section]!r}"
            )

    context = sections["Context"]
    allowed_context_keys = {"shared", "sockets", "devices", "filesystems"}
    extra_keys = set(context) - allowed_context_keys
    if extra_keys:
        raise AssertionError(
            f"Unexpected [Context] permission key(s) {sorted(extra_keys)!r}: {context!r}"
        )

    actual_shared = _split_semicolon_set(context.get("shared", ""))
    expected_shared = {"ipc", "network"} if expect_network else {"ipc"}
    if actual_shared != expected_shared:
        raise AssertionError(
            f"flatpak permissions shared mismatch: actual={sorted(actual_shared)!r}, "
            f"expected={sorted(expected_shared)!r}"
        )

    actual_sockets = _split_semicolon_set(context.get("sockets", ""))
    expected_sockets = {"wayland", "fallback-x11"}
    backcompat_x11 = actual_sockets == (expected_sockets | {"x11"})
    if actual_sockets != expected_sockets and not backcompat_x11:
        raise AssertionError(
            f"flatpak permissions sockets mismatch: actual={sorted(actual_sockets)!r}, "
            f"expected={sorted(expected_sockets)!r} (or with backcompat 'x11' alongside 'fallback-x11')"
        )

    actual_devices = _split_semicolon_set(context.get("devices", ""))
    expected_devices = {"dri"}
    if actual_devices != expected_devices:
        raise AssertionError(
            f"flatpak permissions devices mismatch: actual={sorted(actual_devices)!r}, "
            f"expected={sorted(expected_devices)!r}"
        )

    actual_filesystems = _split_semicolon_set(context.get("filesystems", ""))
    if actual_filesystems:
        raise AssertionError(
            f"flatpak permissions granted unexpected filesystems: {sorted(actual_filesystems)!r}"
        )

    if backcompat_x11:
        return (
            f"flatpak info --show-permissions matches manifest: "
            f"shared={sorted(actual_shared)}, sockets={sorted(actual_sockets)} "
            "(accepted 'x11' alongside 'fallback-x11': Flatpak <=1.16 common/flatpak-context.c "
            "option_socket_cb ORs FLATPAK_CONTEXT_SOCKET_X11 when parsing --socket=fallback-x11 "
            "for pre-0.11.3 backcompat per flatpak-build-finish(1); at runtime fallback-x11 takes "
            "precedence so Wayland sessions get no X11 socket per common/flatpak-run.c "
            "flatpak_run_add_environment_args / common/flatpak-run-sockets.c "
            "flatpak_run_add_socket_args_environment and flatpak_run_add_x11_args), "
            f"devices={sorted(actual_devices)}, filesystems=[], bus policies=none."
        )

    return (
        f"flatpak info --show-permissions matches manifest exactly: "
        f"shared={sorted(actual_shared)}, sockets={sorted(actual_sockets)}, "
        f"devices={sorted(actual_devices)}, filesystems=[], bus policies=none."
    )


def _is_known_linux_env_error(target, message):
    return any(target == want_target and message == want_msg for want_target, want_msg in LINUX_ENV_ERROR_RULES)


def verify_flatpak_run_trace(
    lifecycle_text,
    diag_log_text,
    *,
    product,
    expected_logs_dir,
    update_url=FLATPAK_UPDATE_URL,
):
    records = parse_lifecycle(lifecycle_text)
    if not records:
        raise AssertionError("Flatpak app lifecycle.jsonl is empty")

    run_starts = [r for r in records if r.get("kind") == "run-start"]
    if not run_starts:
        raise AssertionError("Flatpak app lifecycle.jsonl missing run-start record")
    if run_starts[0].get("name") != product["name"] or run_starts[0].get("version") != product["version"]:
        raise AssertionError(
            f"Flatpak app run-start mismatch: {run_starts[0]!r} "
            f"(expected name={product['name']!r}, version={product['version']!r})"
        )

    window_opens = _find_groups(records, "window-open")
    if not window_opens:
        raise AssertionError("Flatpak app lifecycle.jsonl missing window-open group")

    paths_groups = _find_groups(records, "paths-resolve")
    if paths_groups:
        logs_lines = [
            line for line in _lines_for_group(records, paths_groups[0]["id"])
            if line.get("message") == "logs"
        ]
        if logs_lines:
            logged_dir = (logs_lines[0].get("fields") or {}).get("path", "")
            if os.path.realpath(logged_dir) != os.path.realpath(expected_logs_dir):
                raise AssertionError(
                    f"Flatpak app resolved logs directory {logged_dir!r}, "
                    f"expected {expected_logs_dir}"
                )

    update_groups = _find_groups(records, "update-check")
    if update_url:
        if len(update_groups) != 1:
            raise AssertionError(
                f"Expected one update-check group stopping on /.flatpak-info; found {len(update_groups)}"
            )
        update_group = update_groups[0]
        if (update_group.get("fields") or {}).get("current") != product["version"]:
            raise AssertionError(
                f"Unexpected update-check fields: {update_group.get('fields')!r}"
            )
        update_lines = _lines_for_group(records, update_group["id"])
        messages = [line.get("message", "") for line in update_lines]
        if not any(
            line.get("level") == "DEBUG" and line.get("message") == FLATPAK_SKIP_MESSAGE
            for line in update_lines
        ):
            raise AssertionError(
                f"Expected DEBUG {FLATPAK_SKIP_MESSAGE!r} in update-check group; saw {update_lines!r}"
            )
        if any(FLATPAK_NOT_ON_SYSTEM_MESSAGE in msg for msg in messages):
            raise AssertionError(
                f"Updater reached platform branch instead of stopping on /.flatpak-info: {update_lines!r}"
            )
    else:
        if update_groups:
            raise AssertionError(f"Unexpected update-check group without update_url: {update_groups!r}")

    http_groups = _find_groups(records, "http-request")
    if http_groups:
        raise AssertionError(f"Flatpak app unexpectedly made HTTP request(s): {http_groups!r}")

    for stream_name, text in (("lifecycle.jsonl", lifecycle_text), ("diagnostic log", diag_log_text)):
        for forbidden in ("/.flatpak-info", FLATPAK_UPDATE_HOST, "update check of"):
            if forbidden in text:
                raise AssertionError(f"Forbidden token {forbidden!r} appeared in Flatpak {stream_name}")

    unexpected_trace_errors = [
        r for r in records
        if r.get("kind") == "line"
        and r.get("level") == "ERROR"
        and not _is_known_linux_env_error(str(r.get("target", "")), str(r.get("message", "")))
    ]
    if unexpected_trace_errors:
        raise AssertionError(
            f"Unexpected ERROR line(s) in Flatpak app lifecycle.jsonl: {unexpected_trace_errors[:3]!r}"
        )

    unexpected_diag_errors = []
    for raw_line in diag_log_text.splitlines():
        match = DIAGNOSTIC_ERROR_LINE_RE.match(raw_line)
        if not match:
            continue
        target, message = match.group(1), match.group(2)
        if not _is_known_linux_env_error(target, message):
            unexpected_diag_errors.append(raw_line)
    if unexpected_diag_errors:
        raise AssertionError(
            f"Unexpected ERROR line(s) in Flatpak diagnostic log: {unexpected_diag_errors[:3]!r}"
        )

    update_summary = (
        "update-check skipped on /.flatpak-info (no HTTP requests, no marker path leak)"
        if update_url
        else "no update-check or HTTP requests"
    )
    return (
        f"Verified Flatpak lifecycle trace at {expected_logs_dir}: run-start={product['name']} "
        f"{product['version']}, window-open={len(window_opens)}, {update_summary}, "
        "zero unexpected ERROR lines."
    )


def find_flatpak_x11_window(identifier, app_name, *, runner=_run_cmd, which=shutil.which):
    if not which("xdotool"):
        raise AssertionError("xdotool is not installed on PATH")
    queries = (
        ["xdotool", "search", "--onlyvisible", "--class", f"^{re.escape(identifier)}$"],
        ["xdotool", "search", "--onlyvisible", "--classname", f"^{re.escape(identifier)}$"],
        ["xdotool", "search", "--onlyvisible", "--name", f"^{re.escape(app_name)}$"],
    )
    for cmd in queries:
        code, stdout, _stderr = runner(cmd, timeout=5)
        if code != 0 or not stdout.strip():
            continue
        for win_id in stdout.splitlines():
            win_id = win_id.strip()
            if not win_id:
                continue
            prop_code, prop_out, _prop_err = runner(
                ["xprop", "-id", win_id, "WM_CLASS", "WM_NAME"], timeout=5
            )
            if prop_code == 0 and (identifier in prop_out or app_name in prop_out):
                return win_id, prop_out.strip()
    return None, ""


def cleanup_flatpak_app(
    identifier,
    *,
    remote_name=FLATPAK_REMOTE_NAME,
    home=None,
    runner=_run_cmd,
    which=shutil.which,
):
    notes = []
    flatpak_bin = which("flatpak")
    if flatpak_bin:
        runner([flatpak_bin, "kill", identifier], timeout=15)
        code, _out, _err = runner(
            [flatpak_bin, "uninstall", "--user", "-y", "--noninteractive", "--delete-data", identifier],
            timeout=60,
        )
        if code != 0:
            runner(
                [flatpak_bin, "uninstall", "--user", "-y", "--noninteractive", identifier],
                timeout=60,
            )
        runner(
            [flatpak_bin, "remote-delete", "--user", "--force", remote_name],
            timeout=30,
        )

    data_dir = flatpak_app_data_dir(identifier, home=home)
    if data_dir.exists():
        shutil.rmtree(data_dir, ignore_errors=False)

    errors = []
    if flatpak_bin:
        info_code, _out, _err = runner([flatpak_bin, "info", "--user", identifier], timeout=15)
        if info_code == 0:
            errors.append(f"flatpak info --user {identifier} still succeeded after uninstall")
    if data_dir.exists():
        errors.append(f"user Flatpak data directory {data_dir} still exists after cleanup")
    if errors:
        raise AssertionError("; ".join(errors))
    notes.append(f"Removed user Flatpak app {identifier}, remote {remote_name}, and {data_dir}.")
    return notes


def _flatpak_extra_toml(*, include_network=False):
    network_line = "network = true\n" if include_network else ""
    return (
        f"update_url = {toml_basic_string(FLATPAK_UPDATE_URL)}\n\n"
        "[release.linux]\n"
        f"comment = {toml_basic_string(PLANTED_COMMENT)}\n"
        f"categories = [{', '.join(toml_basic_string(c) for c in FULL_CATEGORIES)}]\n"
        f"metainfo = {toml_basic_string(PLANTED_META_REL)}\n"
        f"{network_line}"
    )


def _flatpak_planted_content():
    return (
        PLANTED_COMMENT,
        PLANTED_COMMENT_TOKEN,
        EXPECTED_ESCAPED_COMMENT,
        PLANTED_META_SUMMARY,
        PLANTED_META_SUMMARY_TOKEN,
        PLANTED_META_DESC,
        PLANTED_META_DEV_NAME,
        PLANTED_META_CAPTION,
        FLATPAK_UPDATE_URL,
        FLATPAK_UPDATE_HOST,
        "<component",
        "<summary",
        "<description",
        "<launchable",
        "<content_rating",
    )


def run_flatpak_manifest_case(source, results, target_dir, work_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    extra_files = {}
    generated = None
    try:
        commit = verify_git_clean_at_pin(source)
        checks_lines.append(f"Verified clean YARD checkout at pinned commit {commit}.")

        fixture = fixture_paths(source)
        product = fixture["product"]
        identifier = product["identifier"]
        icon_width = png_width(fixture["icon_abs"])
        fixture_license_bytes = fixture["license_abs"].read_bytes()
        work_path = Path(work_dir).resolve()
        fixture_file_types = ((FIXTURE_FILE_TYPE_EXT, FIXTURE_FILE_TYPE_MIME),)
        allowed_fixture_cfg = (fixture["config_rel"], str(fixture["config_abs"]))

        # 1. Fixture README manifest-only preview.
        preview_out = work_path / "out-preview"
        preview_run = run_xtask_bundle_flatpak(
            source, preview_out, target_dir, config=fixture["config_rel"], manifest_only=True
        )
        stdout_parts.append(f"=== flatpak-fixture-manifest-only ===\n{preview_run['stdout']}")
        stderr_parts.append(f"=== flatpak-fixture-manifest-only ===\n{preview_run['stderr']}")
        if preview_run["lifecycle"]:
            lifecycle_parts.append(preview_run["lifecycle"].rstrip("\n"))
        if preview_run["xtask_log"]:
            xtask_log_parts.append(preview_run["xtask_log"].rstrip("\n"))
        preview_evidence, _prev_manifest, _prev_text, _prev_meta = verify_flatpak_generation(
            preview_run,
            product=product,
            source=source,
            commit=commit,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=fixture["license_abs"],
            expected_license_bytes=fixture_license_bytes,
            icon_width=icon_width,
            out_dir=preview_out,
            allowed_config_paths=allowed_fixture_cfg,
            disallowed_markers=(str(work_path), preview_out.name, "icon.png", "metainfo.xml", "LICENSE"),
            planted_content_markers=fixture_planted_content(),
            manifest_only=True,
            expect_network=False,
            expected_comment=FIXTURE_COMMENT,
            expected_categories=FIXTURE_CATEGORIES,
            expected_file_types=fixture_file_types,
            metainfo_expectations=FIXTURE_METAINFO_EXPECTATIONS,
        )
        checks_lines.extend(f"[fixture-preview] {line}" for line in preview_evidence)

        # 2. Full fixture Flatpak generation with cargo vendor.
        out_dir = work_path / "out"
        gen_started = time.monotonic()
        run = run_xtask_bundle_flatpak(
            source, out_dir, target_dir, config=fixture["config_rel"], manifest_only=False
        )
        gen_elapsed = time.monotonic() - gen_started
        stdout_parts.append(f"=== flatpak-fixture-full ===\n{run['stdout']}")
        stderr_parts.append(f"=== flatpak-fixture-full ===\n{run['stderr']}")
        if run["lifecycle"]:
            lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
        if run["xtask_log"]:
            xtask_log_parts.append(run["xtask_log"].rstrip("\n"))

        disallowed = (str(work_path), out_dir.name, "icon.png", "metainfo.xml", "LICENSE")
        evidence, manifest_path, manifest_text, metainfo_bytes = verify_flatpak_generation(
            run,
            product=product,
            source=source,
            commit=commit,
            config=fixture["config_abs"],
            icon_path=fixture["icon_abs"],
            metainfo_path=fixture["metainfo_abs"],
            license_path=fixture["license_abs"],
            expected_license_bytes=fixture_license_bytes,
            icon_width=icon_width,
            out_dir=out_dir,
            allowed_config_paths=allowed_fixture_cfg,
            disallowed_markers=disallowed,
            planted_content_markers=fixture_planted_content(),
            manifest_only=False,
            expect_network=False,
            expected_comment=FIXTURE_COMMENT,
            expected_categories=FIXTURE_CATEGORIES,
            expected_file_types=fixture_file_types,
            metainfo_expectations=FIXTURE_METAINFO_EXPECTATIONS,
        )
        checks_lines.append(f"[fixture] Generated manifest, vendor.tar, and cargo-config.toml in {gen_elapsed:.1f}s.")
        checks_lines.extend(f"[fixture] {line}" for line in evidence)
        extra_files[f"{identifier}.json"] = manifest_text
        cargo_cfg_path = out_dir / FLATPAK_VENDOR_CONFIG
        if cargo_cfg_path.is_file():
            extra_files[FLATPAK_VENDOR_CONFIG] = cargo_cfg_path.read_text(encoding="utf-8")
        if metainfo_bytes is not None:
            extra_files[f"{identifier}.metainfo.xml"] = metainfo_bytes

        generated = {
            "product": product,
            "manifest_path": manifest_path,
            "out_dir": out_dir,
            "commit": commit,
        }

        # 3. Confirm network = true adds only --share=network on a temporary copy of the fixture.
        cfg_net, net_product, icon_net, meta_net, lic_net = prepare_fixture_copy(
            source, work_path / "cfg-network", include_network=True,
        )
        out_net = work_path / "out-network"
        net_run = run_xtask_bundle_flatpak(
            source, out_net, target_dir, config=cfg_net, manifest_only=True
        )
        stdout_parts.append(f"=== flatpak-network-manifest-only ===\n{net_run['stdout']}")
        stderr_parts.append(f"=== flatpak-network-manifest-only ===\n{net_run['stderr']}")
        if net_run["lifecycle"]:
            lifecycle_parts.append(net_run["lifecycle"].rstrip("\n"))
        if net_run["xtask_log"]:
            xtask_log_parts.append(net_run["xtask_log"].rstrip("\n"))
        net_evidence, _net_manifest, _net_manifest_text, _net_meta = verify_flatpak_generation(
            net_run,
            product=net_product,
            source=source,
            commit=commit,
            config=cfg_net,
            icon_path=icon_net,
            metainfo_path=meta_net,
            license_path=lic_net,
            expected_license_bytes=fixture_license_bytes,
            icon_width=png_width(icon_net),
            out_dir=out_net,
            allowed_config_paths=(str(cfg_net), str(cfg_net.resolve())),
            disallowed_markers=(str(work_path), out_net.name, icon_net.name, meta_net.name, lic_net.name),
            planted_content_markers=fixture_planted_content(),
            manifest_only=True,
            expect_network=True,
            expected_comment=FIXTURE_COMMENT,
            expected_categories=FIXTURE_CATEGORIES,
            expected_file_types=fixture_file_types,
            metainfo_expectations=FIXTURE_METAINFO_EXPECTATIONS,
        )
        checks_lines.extend(f"[network=true] {line}" for line in net_evidence)

        lint_lines, lint_report = verify_flatpak_builder_lint(manifest_path, work_path)
        checks_lines.extend(lint_lines)
        extra_files["flatpak-builder-lint.json"] = json.dumps(lint_report, indent=2) + "\n"

        detail = (
            f"Verified examples/linux_packaging_fixture/product.toml manifest-only preview and full "
            f"Flatpak bundle (vendor.tar SHA-256 + cargo-config.toml) at clean commit {commit[:12]} in "
            f"{gen_elapsed:.1f}s; verified runtime 26.08, Rust extension, exact minimal finish-args "
            "(network gated on network = true), flatpak-license.txt source, 512x512 icons (no larger icon), "
            ".yardnote MIME data, desktop-file-validate, "
            "appstreamcli validate --no-net, and flatpak-builder-lint manifest."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "flatpak-manifest",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
        extra_files=extra_files,
    )
    return generated


FLATPAK_USER_CLOSE_TIMEOUT_SECONDS = 15.0
FLATPAK_USER_CLOSE_POLL_SECONDS = 0.2


def _stop_flatpak_process(proc, identifier):
    if proc is None:
        return
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            flatpak_bin = shutil.which("flatpak")
            if flatpak_bin:
                _run_cmd([flatpak_bin, "kill", identifier], timeout=15)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


def _trace_has_run_end(lifecycle_file):
    if lifecycle_file is None:
        return False
    path = Path(lifecycle_file)
    if not path.is_file():
        return False
    text = path.read_text(encoding="utf-8", errors="replace")
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw or "run-end" not in raw:
            continue
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and record.get("kind") == "run-end":
            return True
    return False


def _force_close_flatpak_app(
    proc,
    identifier,
    win_id,
    *,
    xdotool_bin=None,
    runner=None,
    stop_process=None,
):
    if runner is None:
        runner = _run_cmd
    if stop_process is None:
        stop_process = _stop_flatpak_process
    if proc is not None and proc.poll() is None and win_id is not None and xdotool_bin:
        runner([xdotool_bin, "windowclose", win_id], timeout=6)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
    stop_process(proc, identifier)


def close_flatpak_app_like_user(
    proc,
    identifier,
    win_id,
    lifecycle_file,
    *,
    timeout=None,
    poll_interval=None,
    xdotool_bin=None,
    runner=None,
    which=None,
    stop_process=None,
    monotonic=None,
    sleep=None,
):
    if proc is None:
        return True, f"Flatpak app {identifier} had no active process to close."

    if timeout is None:
        timeout = FLATPAK_USER_CLOSE_TIMEOUT_SECONDS
    if poll_interval is None:
        poll_interval = FLATPAK_USER_CLOSE_POLL_SECONDS
    if runner is None:
        runner = _run_cmd
    if which is None:
        which = shutil.which
    if stop_process is None:
        stop_process = _stop_flatpak_process
    if monotonic is None:
        monotonic = time.monotonic
    if sleep is None:
        sleep = time.sleep

    resolved_xdotool = xdotool_bin if xdotool_bin is not None else which("xdotool")

    if proc.poll() is not None:
        saw_run_end = _trace_has_run_end(lifecycle_file)
        if saw_run_end:
            return (
                True,
                f"Flatpak app {identifier} already exited (code {proc.returncode}) with trace run-end.",
            )
        stop_process(proc, identifier)
        return (
            False,
            f"Flatpak app {identifier} exited early (code {proc.returncode}) without trace run-end before user close.",
        )

    if win_id is None or not resolved_xdotool:
        reason = "no window id" if win_id is None else "xdotool not found on PATH"
        _force_close_flatpak_app(
            proc,
            identifier,
            win_id,
            xdotool_bin=resolved_xdotool,
            runner=runner,
            stop_process=stop_process,
        )
        return (
            False,
            f"Could not close Flatpak app {identifier} via user quit ({reason}); fell back to forced close.",
        )

    quit_cmd = [resolved_xdotool, "windowactivate", "--sync", win_id, "key", "--clearmodifiers", "ctrl+q"]
    q_code, _q_out, q_err = runner(quit_cmd, timeout=6)

    deadline = monotonic() + timeout
    exited = proc.poll() is not None
    saw_run_end = _trace_has_run_end(lifecycle_file)
    if q_code == 0 or exited:
        while not (exited and saw_run_end) and monotonic() < deadline:
            sleep(poll_interval)
            exited = proc.poll() is not None
            saw_run_end = _trace_has_run_end(lifecycle_file)

    if exited and saw_run_end:
        return (
            True,
            f"Closed Flatpak app {identifier} window {win_id} via xdotool ctrl+q; "
            f"process exited (code {proc.returncode}) with trace run-end.",
        )

    _force_close_flatpak_app(
        proc,
        identifier,
        win_id,
        xdotool_bin=resolved_xdotool,
        runner=runner,
        stop_process=stop_process,
    )
    if q_code != 0 and not exited:
        err_note = f" ({q_err.strip()})" if q_err and q_err.strip() else ""
        return (
            False,
            f"User-like close (`xdotool windowactivate --sync {win_id} key --clearmodifiers ctrl+q`) "
            f"failed with exit {q_code}{err_note} for Flatpak app {identifier}; "
            "fell back to forced close (`xdotool windowclose` / process termination).",
        )
    return (
        False,
        f"Flatpak app {identifier} window {win_id} did not exit cleanly with trace run-end within "
        f"{timeout:.1f}s after xdotool ctrl+q (exited={exited}, run_end={saw_run_end}); "
        "fell back to forced close (`xdotool windowclose` / process termination).",
    )


def run_flatpak_build_run_case(source, results, target_dir, work_dir, generated=None, *, cleanup_after=True):
    checks_lines = []
    extra_files = {}
    builder_stdout = ""
    builder_stderr = ""
    run_stdout = ""
    run_stderr = ""
    app_lifecycle_text = ""
    app_diag_text = ""
    status = "FAIL"
    detail = ""
    installed = False
    elapsed = 0.0
    work_path = Path(work_dir).resolve()
    build_dir = work_path / "flatpak-build"
    repo_dir = work_path / "flatpak-repo"
    proc = None
    if generated and generated.get("product"):
        product = generated["product"]
    else:
        fixture_cfg = Path(source) / FIXTURE_REL_CONFIG
        product = (
            read_product_toml(fixture_cfg)
            if fixture_cfg.is_file()
            else read_product_toml(Path(source) / "app/yard/product.toml")
        )
    identifier = product["identifier"]
    file_name = product_file_name(product["name"])
    update_url = product.get("update_url") or None
    case_dir = Path(results) / "flatpak-build-run"
    case_dir.mkdir(parents=True, exist_ok=True)

    try:
        flatpak_bin = shutil.which("flatpak")
        builder_bin = shutil.which("flatpak-builder")
        eu_strip_bin = shutil.which("eu-strip")
        if not flatpak_bin or not builder_bin:
            raise AssertionError("Required tools `flatpak` and `flatpak-builder` must be installed on PATH")
        if not eu_strip_bin:
            raise AssertionError(
                "Required host tool `eu-strip` (from `elfutils`) is not installed on PATH; "
                "flatpak-builder invokes eu-strip on the host during module post-processing"
            )
        checks_lines.append(f"Verified host tools: flatpak, flatpak-builder, eu-strip ({eu_strip_bin}).")

        # Ensure any previous run's installed app or data is removed before starting.
        cleanup_flatpak_app(identifier)

        if generated and Path(generated["manifest_path"]).is_file():
            manifest_path = Path(generated["manifest_path"])
            checks_lines.append(
                f"Reusing validated Flatpak manifest {manifest_path.name}, vendor.tar, and cargo-config.toml."
            )
        else:
            commit = verify_git_clean_at_pin(source)
            fixture = fixture_paths(source)
            product = fixture["product"]
            identifier = product["identifier"]
            file_name = product_file_name(product["name"])
            update_url = product.get("update_url") or None
            out_dir = work_path / "out-build"
            gen_run = run_xtask_bundle_flatpak(
                source, out_dir, target_dir, config=fixture["config_rel"], manifest_only=False
            )
            if gen_run["returncode"] != 0:
                raise AssertionError(
                    f"Generating Flatpak manifest failed (exit {gen_run['returncode']}): "
                    f"{gen_run['stderr'][-400:]}"
                )
            manifest_path = out_dir / f"{identifier}.json"
            checks_lines.append(f"Generated fixture Flatpak manifest {manifest_path.name} at {commit[:12]}.")

        staged_share = manifest_path.parent / "share"
        staged_icons = None
        if staged_share.is_dir():
            staged_icon_summary, staged_icons = verify_flatpak_icons(
                staged_share, identifier, label="staged Flatpak output share/",
            )
            checks_lines.append(staged_icon_summary)

        state_dir = flatpak_state_dir(work_path)
        shutil.rmtree(build_dir, ignore_errors=True)
        shutil.rmtree(repo_dir, ignore_errors=True)

        build_cmd = [
            builder_bin,
            "--user",
            "--install-deps-from=flathub",
            "--disable-rofiles-fuse",
            "--force-clean",
            f"--state-dir={state_dir}",
            f"--repo={repo_dir}",
            str(build_dir),
            str(manifest_path),
        ]
        started = time.monotonic()
        b_code, builder_stdout, builder_stderr = _run_cmd(build_cmd, cwd=manifest_path.parent)
        elapsed = time.monotonic() - started
        extra_files["flatpak-builder.log"] = (
            f"$ {' '.join(build_cmd)}\n"
            f"exit={b_code} elapsed={elapsed:.1f}s\n\n"
            f"--- stdout ---\n{builder_stdout}\n"
            f"--- stderr ---\n{builder_stderr}\n"
        )
        if b_code != 0:
            tail = (builder_stderr or builder_stdout)[-800:]
            raise AssertionError(
                f"flatpak-builder failed (exit {b_code} after {elapsed:.1f}s): {tail}"
            )
        checks_lines.append(
            f"flatpak-builder completed offline module build and host eu-strip post-processing in {elapsed:.1f}s "
            f"(state-dir={state_dir})."
        )

        # Install the exported repository for the current user.
        r_code, _r_out, r_err = _run_cmd(
            [flatpak_bin, "remote-add", "--user", "--no-gpg-verify", "--if-not-exists",
             FLATPAK_REMOTE_NAME, str(repo_dir)],
            timeout=30,
        )
        if r_code != 0:
            raise AssertionError(f"flatpak remote-add failed (exit {r_code}): {r_err.strip()}")
        i_code, i_out, i_err = _run_cmd(
            [flatpak_bin, "install", "--user", "-y", "--noninteractive", "--reinstall",
             FLATPAK_REMOTE_NAME, identifier],
            timeout=120,
        )
        if i_code != 0:
            raise AssertionError(
                f"flatpak install --user failed (exit {i_code}): {i_err.strip() or i_out.strip()}"
            )
        installed = True
        checks_lines.append(f"Installed {identifier} for --user from local OSTree repo.")

        # Inspect installed permissions and assert exact match with the manifest.
        p_code, perm_out, p_err = _run_cmd(
            [flatpak_bin, "info", "--user", "--show-permissions", identifier],
            timeout=30,
        )
        if p_code != 0:
            raise AssertionError(f"flatpak info --show-permissions failed (exit {p_code}): {p_err.strip()}")
        extra_files["flatpak-info-permissions.txt"] = perm_out
        perm_summary = verify_flatpak_permissions(perm_out, expect_network=False)
        checks_lines.append(perm_summary)

        installed_icon_lines, installed_icon_report = verify_installed_flatpak_icons(
            identifier,
            runner=_run_cmd,
            which=shutil.which,
        )
        if staged_icons is not None:
            installed_icon_report["staged_share"] = staged_icons
        checks_lines.extend(installed_icon_lines)
        extra_files["flatpak-icons.json"] = json.dumps(installed_icon_report, indent=2) + "\n"

        # Run the installed Flatpak app headless under the runner's X11/Wayland session.
        expected_logs_dir = flatpak_app_logs_dir(identifier, file_name)
        lifecycle_file = expected_logs_dir / "lifecycle.jsonl"
        diag_log_file = expected_logs_dir / f"{product['name']}.log"

        run_env = dict(os.environ)
        run_env.pop("YARD_HOME", None)
        run_cmd = [
            flatpak_bin, "run", "--user",
            f"--env=YARD_LIFECYCLE={FLATPAK_APP_LIFECYCLE}",
            identifier,
        ]
        run_stdout_path = case_dir / "flatpak-run-stdout.log"
        run_stderr_path = case_dir / "flatpak-run-stderr.log"
        with run_stdout_path.open("w", encoding="utf-8") as out_f, \
                run_stderr_path.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(run_cmd, env=run_env, stdout=out_f, stderr=err_f)
            deadline = time.monotonic() + 45.0
            win_id = None
            win_props = ""
            saw_trace = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if lifecycle_file.is_file():
                    text = lifecycle_file.read_text(encoding="utf-8", errors="replace")
                    if '"window-open"' in text and '"app-running"' in text:
                        saw_trace = True
                if win_id is None:
                    win_id, win_props = find_flatpak_x11_window(identifier, product["name"])
                if saw_trace and win_id is not None:
                    time.sleep(1.0)
                    break
                time.sleep(0.25)

            if win_id is not None and shutil.which("import"):
                _run_cmd(["import", "-window", "root", str(case_dir / "window.png")], timeout=10)
                _run_cmd(["import", "-window", win_id, str(case_dir / "app-window.png")], timeout=10)

            close_ok = True
            close_note = ""
            if win_id is not None:
                close_ok, close_note = close_flatpak_app_like_user(
                    proc,
                    identifier,
                    win_id,
                    lifecycle_file,
                )
            else:
                _stop_flatpak_process(proc, identifier)
            proc = None

        run_stdout = run_stdout_path.read_text(encoding="utf-8", errors="replace") if run_stdout_path.is_file() else ""
        run_stderr = run_stderr_path.read_text(encoding="utf-8", errors="replace") if run_stderr_path.is_file() else ""

        if win_id is None:
            raise AssertionError(
                f"Did not observe a visible X11 window for Flatpak app {identifier} within 45s. "
                f"stderr tail: {run_stderr[-400:]}"
            )
        checks_lines.append(f"Observed visible Flatpak X11 window id={win_id} ({win_props}).")

        if not lifecycle_file.is_file():
            if not close_ok:
                raise AssertionError(close_note)
            raise AssertionError(f"Flatpak app did not write lifecycle trace at {lifecycle_file}")
        app_lifecycle_text = lifecycle_file.read_text(encoding="utf-8", errors="replace")
        app_diag_text = (
            diag_log_file.read_text(encoding="utf-8", errors="replace")
            if diag_log_file.is_file()
            else ""
        )
        extra_files["home/logs/lifecycle.jsonl"] = app_lifecycle_text
        if app_diag_text:
            extra_files[f"home/logs/{product['name']}.log"] = app_diag_text

        if not close_ok:
            raise AssertionError(close_note)
        checks_lines.append(close_note)

        checks_lines.append(
            verify_flatpak_run_trace(
                app_lifecycle_text,
                app_diag_text,
                product=product,
                expected_logs_dir=expected_logs_dir,
                update_url=update_url,
            )
        )
        icon_sizes = ", ".join(
            f"{entry['width']}x{entry['height']} px ({entry['bytes']} bytes)"
            for entry in installed_icon_report["files_share"]
        )
        perm_detail = (
            "verified flatpak info --show-permissions matches the manifest "
            "(accepting Flatpak <=1.16 backcompat 'x11' alongside 'fallback-x11')"
            if "option_socket_cb" in perm_summary
            else "verified flatpak info --show-permissions matches the manifest"
        )
        status = "PASS"
        detail = (
            f"Built fixture {identifier} offline with flatpak-builder ({elapsed:.1f}s), installed for --user, "
            f"{perm_detail} and installed icons [{icon_sizes}] "
            "(max 512x512, no larger icon), observed a real visible "
            f"X11 window and lifecycle trace under ~/.var/app/{identifier}/data/{file_name}/logs/ "
            "with no update check or HTTP requests."
        )
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
    finally:
        _stop_flatpak_process(proc, identifier)
        if cleanup_after:
            try:
                checks_lines.extend(cleanup_flatpak_app(identifier))
            except Exception as cleanup_error:
                checks_lines.append(f"CLEANUP FAIL: {cleanup_error}")
                if status == "PASS":
                    status = "FAIL"
                    detail = f"Cleanup failed: {cleanup_error}"
            installed = False
        shutil.rmtree(build_dir, ignore_errors=True)
        shutil.rmtree(repo_dir, ignore_errors=True)

    write_case(
        results,
        "flatpak-build-run",
        status,
        detail,
        checks_lines,
        stdout=run_stdout or builder_stdout,
        stderr=run_stderr or builder_stderr,
        lifecycle=app_lifecycle_text,
        xtask_log="",
        extra_files=extra_files,
    )
    return {
        "installed": installed,
        "product": product,
        "identifier": identifier,
        "file_name": file_name,
        "elapsed": elapsed,
    }


def parse_exported_desktop_entry(text):
    fields = {}
    in_entry = False
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_entry = line == "[Desktop Entry]"
            continue
        if not in_entry:
            continue
        if "=" not in line:
            raise AssertionError(f"Expected Key=Value in exported desktop entry, got {raw_line!r}")
        key, value = line.split("=", 1)
        if key in fields:
            raise AssertionError(f"Duplicate key {key!r} in exported desktop entry")
        fields[key] = value
    if not fields:
        raise AssertionError("Exported desktop entry missing [Desktop Entry] section")
    return fields


def verify_exported_flatpak_desktop_and_mime(
    exports_share,
    *,
    identifier,
    url_scheme,
    mime_type=FIXTURE_FILE_TYPE_MIME,
    file_ext=FIXTURE_FILE_TYPE_EXT,
):
    share = Path(exports_share)
    desktop_path = share / f"applications/{identifier}.desktop"
    if not desktop_path.is_file():
        raise AssertionError(f"Missing Flatpak-exported desktop entry {desktop_path}")
    desktop_text = desktop_path.read_text(encoding="utf-8", errors="replace")
    fields = parse_exported_desktop_entry(desktop_text)
    mimes = _split_semicolon_set(fields.get("MimeType", ""))
    expected_scheme = f"x-scheme-handler/{url_scheme}"
    if mime_type not in mimes:
        raise AssertionError(
            f"Exported desktop entry MimeType missing {mime_type!r}: actual={fields.get('MimeType')!r}"
        )
    if expected_scheme not in mimes:
        raise AssertionError(
            f"Exported desktop entry MimeType missing {expected_scheme!r}: actual={fields.get('MimeType')!r}"
        )
    exec_line = fields.get("Exec", "")
    if "--file-forwarding" not in exec_line or identifier not in exec_line:
        raise AssertionError(
            f"Exported desktop entry Exec expected --file-forwarding and {identifier!r}, got {exec_line!r}"
        )

    mime_path = share / f"mime/packages/{identifier}.xml"
    if not mime_path.is_file():
        raise AssertionError(f"Missing Flatpak-exported MIME XML {mime_path}")
    mime_text = mime_path.read_text(encoding="utf-8", errors="replace")
    if mime_type not in mime_text or f"*.{file_ext}" not in mime_text:
        raise AssertionError(
            f"Exported MIME XML {mime_path} missing {mime_type!r} or '*.{file_ext}'"
        )
    return (
        f"Exported desktop entry ({desktop_path.name}) lists MimeType={fields.get('MimeType')!r} "
        f"with --file-forwarding; exported MIME XML registers {mime_type} (*.{file_ext}).",
        desktop_text,
        mime_text,
    )


def parse_dbus_portal_calls(traffic, interface):
    pattern = (
        rf"^method call .*?interface={re.escape(interface)}; member=(\w+)\n"
        r"((?:^[ \t]+.*\n)*)"
    )
    return re.findall(pattern, traffic, re.MULTILINE)


def _check_flatpak_portal_trace_common(records, diag_log_text):
    update_groups = _find_groups(records, "update-check")
    if update_groups:
        raise AssertionError(f"Flatpak app unexpectedly ran update-check: {update_groups!r}")
    http_groups = _find_groups(records, "http-request")
    if http_groups:
        raise AssertionError(f"Flatpak app unexpectedly made HTTP request(s): {http_groups!r}")

    unexpected_trace_errors = [
        r for r in records
        if r.get("kind") == "line"
        and r.get("level") == "ERROR"
        and not _is_known_linux_env_error(str(r.get("target", "")), str(r.get("message", "")))
    ]
    if unexpected_trace_errors:
        raise AssertionError(
            f"Unexpected ERROR line(s) in Flatpak portal trace: {unexpected_trace_errors[:3]!r}"
        )

    unexpected_diag_errors = []
    for raw_line in diag_log_text.splitlines():
        match = DIAGNOSTIC_ERROR_LINE_RE.match(raw_line)
        if not match:
            continue
        target, message = match.group(1), match.group(2)
        if not _is_known_linux_env_error(target, message):
            unexpected_diag_errors.append(raw_line)
    if unexpected_diag_errors:
        raise AssertionError(
            f"Unexpected ERROR line(s) in Flatpak diagnostic log: {unexpected_diag_errors[:3]!r}"
        )


def verify_flatpak_file_association_evidence(
    lifecycle_text,
    diag_log_text,
    dbus_text,
    *,
    host_forbidden_markers,
    require_documents_portal=True,
):
    records = parse_lifecycle(lifecycle_text)
    if not records:
        raise AssertionError("Flatpak file-association lifecycle.jsonl is empty")
    _check_flatpak_portal_trace_common(records, diag_log_text)

    check_no_text_leaks(
        {"lifecycle.jsonl": lifecycle_text, "diagnostic log": diag_log_text},
        host_forbidden_markers,
    )

    instance_groups = _find_groups(records, "instance-request")
    received_path = False
    for grp in instance_groups:
        for line in _lines_for_group(records, grp["id"]):
            fields = line.get("fields") or {}
            if (
                line.get("message") == "received"
                and fields.get("paths") == 1
                and fields.get("urls") == 0
            ):
                received_path = True
                break

    files_open_groups = [
        grp for grp in _find_groups(records, "files-open")
        if (grp.get("fields") or {}).get("count") == 1
    ]
    files_ready_groups = [
        grp for grp in _find_groups(records, "files-ready")
        if (grp.get("fields") or {}).get("count") == 1
    ]
    if not received_path and not files_ready_groups:
        raise AssertionError(
            "Flatpak trace missing forwarded instance-request (paths=1, urls=0) or startup files-ready (count=1)"
        )
    if not files_open_groups and not files_ready_groups:
        raise AssertionError("Flatpak trace missing files-open (count=1) / files-ready (count=1) group")

    file_open_groups = _find_groups(records, "file-open")
    saw_file_open_event = False
    for grp in file_open_groups:
        for line in _lines_for_group(records, grp["id"]):
            msg = line.get("message", "")
            reason = (line.get("fields") or {}).get("reason", "")
            if msg == "routed" or (msg == "refused" and reason == "no handler"):
                saw_file_open_event = True
                break
    if not saw_file_open_event:
        raise AssertionError(
            "Flatpak trace missing file-open event (`routed` or `refused` with `reason=no handler`)"
        )

    doc_calls = parse_dbus_portal_calls(dbus_text, "org.freedesktop.portal.Documents")
    add_calls = [
        member for member, _body in doc_calls
        if member in ("Add", "AddFull", "AddNamed", "AddNamedFull")
    ]
    if require_documents_portal and not add_calls:
        raise AssertionError(
            f"Session D-Bus trace did not observe org.freedesktop.portal.Documents Add* call; saw {doc_calls!r}"
        )

    delivery = "instance-request (paths=1, urls=0) -> files-open" if received_path else "files-ready -> file-open"
    return (
        f"File association delivered via document portal ({delivery}; "
        f"Documents calls={add_calls or ['none']}, host path absent from YARD logs, "
        "zero update checks / HTTP requests / unexpected errors)."
    )


def verify_flatpak_open_uri_evidence(
    lifecycle_text,
    diag_log_text,
    dbus_text,
    *,
    data_dir_inode=None,
):
    records = parse_lifecycle(lifecycle_text)
    if not records:
        raise AssertionError("Flatpak OpenURI lifecycle.jsonl is empty")
    toast_actions = [
        grp for grp in _find_groups(records, "toast-action")
        if (grp.get("fields") or {}).get("kind") == "warning"
    ]
    if not toast_actions:
        raise AssertionError("Flatpak OpenURI trace missing warning toast-action group")

    ext_open_groups = [
        grp for grp in _find_groups(records, "external-open")
        if (grp.get("fields") or {}).get("kind") == "reveal"
    ]
    reveal_ids = {grp["id"] for grp in ext_open_groups}
    handoff_index = next((
        i for i, line in enumerate(records)
        if line.get("kind") == "line" and line.get("group") in reveal_ids
        and line.get("level") == "DEBUG" and line.get("message") == "handed off"
    ), None)
    if handoff_index is None:
        raise AssertionError(
            f"Flatpak OpenURI trace missing external-open (kind=reveal) DEBUG 'handed off': {ext_open_groups!r}"
        )

    open_uri_calls = parse_dbus_portal_calls(dbus_text, "org.freedesktop.portal.OpenURI")
    open_dir_calls = [
        (member, body) for member, body in open_uri_calls
        if member in ("OpenDirectory", "OpenURI", "OpenFile")
    ]
    if not open_dir_calls:
        raise AssertionError(
            f"Session D-Bus trace did not observe org.freedesktop.portal.OpenURI call; saw {open_uri_calls!r}"
        )

    matched_member, matched_body = open_dir_calls[0]
    inode_note = ""
    inodes = re.findall(r"^[ \t]+inode:[ \t]+(\S+)[ \t]*$", matched_body, re.MULTILINE)
    if data_dir_inode is not None and inodes:
        signed_inode = ctypes.c_int(data_dir_inode).value
        if inodes != [str(signed_inode)]:
            raise AssertionError(
                f"org.freedesktop.portal.OpenURI.{matched_member} descriptor inode did not match "
                f"data_dir inode {signed_inode}:\n{matched_body}"
            )
        inode_note = f" (fd inode={signed_inode})"

    note = ""
    if matched_member == "OpenFile":
        descriptor_types = re.findall(r"^[ \t]+type:[ \t]+(.+?)\s*$", matched_body, re.MULTILINE)
        if data_dir_inode is None or not inodes or descriptor_types != ["directory"]:
            raise AssertionError("OpenFile fallback requires the data directory descriptor and matching inode")
        note = " OpenFile fallback used the data directory descriptor."

        # YARD#219. Only the lifecycle trace includes the DEBUG reveal handoff.
        # Match the subsequent error in both logs before excluding it from the shared checks.
        error = (
            "gpui_platform_linux::linux::platform",
            "Failed to open with dbus: ZBus Error: I/O error: failed to read from socket",
        )
        trace_hits = [
            i for i, record in enumerate(records)
            if record.get("kind") == "line" and record.get("level") == "ERROR"
            and (record.get("target"), record.get("message")) == error
        ]
        lines = diag_log_text.splitlines()
        diag_hits = [
            i for i, line in enumerate(lines)
            if (match := DIAGNOSTIC_ERROR_LINE_RE.match(line)) and match.groups() == error
        ]
        if len(trace_hits) == len(diag_hits) == 1 and handoff_index < trace_hits[0]:
            records.pop(trace_hits[0])
            lines.pop(diag_hits[0])
            diag_log_text = "\n".join(lines)
            note += (
                " The direct OpenDirectory request failed with the known D-Bus error "
                "([YARD#219](https://github.com/Riso-platform-factory/YARD/issues/219))."
            )
    _check_flatpak_portal_trace_common(records, diag_log_text)
    return matched_member, (
        f"App action reached org.freedesktop.portal.OpenURI.{matched_member}{inode_note} on session D-Bus."
        f"{note}"
    )


def _start_dbus_monitor(log_path, match_rules):
    dbus_monitor = shutil.which("dbus-monitor")
    if not dbus_monitor:
        raise AssertionError("Required tool `dbus-monitor` is not installed on PATH")
    log_file = Path(log_path)
    err_file = log_file.with_suffix(".err")
    out_h = log_file.open("w", encoding="utf-8")
    err_h = err_file.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [dbus_monitor, "--session", *match_rules],
        stdout=out_h,
        stderr=err_h,
    )
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        if log_file.is_file() and "member=NameAcquired" in log_file.read_text(encoding="utf-8", errors="replace"):
            break
        time.sleep(0.1)
    return proc, out_h, err_h


def _stop_dbus_monitor(proc, out_h, err_h):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    for handle in (out_h, err_h):
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass


def _wait_for_trace_token(lifecycle_file, token, timeout=15.0, *, proc=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            break
        if lifecycle_file.is_file():
            text = lifecycle_file.read_text(encoding="utf-8", errors="replace")
            if token in text:
                return True, text
        time.sleep(0.2)
    text = lifecycle_file.read_text(encoding="utf-8", errors="replace") if lifecycle_file.is_file() else ""
    return token in text, text


def run_flatpak_portals_case(source, results, work_dir, build_info=None):
    checks_lines = []
    extra_files = {}
    status = "FAIL"
    detail = ""
    case_started = time.monotonic()
    case_dir = Path(results) / "flatpak-portals"
    case_dir.mkdir(parents=True, exist_ok=True)
    proc = None
    monitor_state = (None, None, None)

    fixture_cfg = Path(source) / FIXTURE_REL_CONFIG
    product = (
        (build_info or {}).get("product")
        or (read_product_toml(fixture_cfg) if fixture_cfg.is_file() else read_product_toml(Path(source) / "app/yard/product.toml"))
    )
    identifier = product["identifier"]
    file_name = product_file_name(product["name"])
    url_scheme = product["url_scheme"]

    try:
        if not build_info or not build_info.get("installed"):
            raise AssertionError(
                f"Skipped: flatpak-build-run did not install {identifier} for --user."
            )

        flatpak_bin = shutil.which("flatpak")
        xdotool_bin = shutil.which("xdotool")
        if not flatpak_bin or not xdotool_bin:
            raise AssertionError("Required tools `flatpak` and `xdotool` must be installed on PATH")

        # 1. Confirm installed permissions still match the minimal manifest.
        p_code, perm_out, p_err = _run_cmd(
            [flatpak_bin, "info", "--user", "--show-permissions", identifier], timeout=30,
        )
        if p_code != 0:
            raise AssertionError(f"flatpak info --show-permissions failed (exit {p_code}): {p_err.strip()}")
        extra_files["flatpak-info-permissions.txt"] = perm_out
        perm_summary = verify_flatpak_permissions(perm_out, expect_network=False)
        checks_lines.append(perm_summary)

        # 2. Check session portal interfaces available on the runner.
        gdbus_bin = shutil.which("gdbus")
        portal_ifaces_text = ""
        if gdbus_bin:
            g_code, g_out, g_err = _run_cmd(
                [gdbus_bin, "introspect", "--session", "--dest", "org.freedesktop.portal.Desktop",
                 "--object-path", "/org/freedesktop/portal/desktop"],
                timeout=15,
            )
            if g_code != 0:
                raise AssertionError(f"gdbus introspect org.freedesktop.portal.Desktop failed: {g_err.strip()}")
            portal_ifaces_text = g_out
            extra_files["portal-interfaces.txt"] = portal_ifaces_text
            for iface in ("org.freedesktop.portal.FileChooser", "org.freedesktop.portal.OpenURI"):
                if f"interface {iface}" not in portal_ifaces_text:
                    raise AssertionError(f"Runner session portal missing {iface}")
            checks_lines.append(
                "Session portal org.freedesktop.portal.Desktop provides FileChooser and OpenURI."
            )

        # 3. Verify exported desktop entry and MIME package, plus gio MIME resolution.
        exports_share = Path.home() / ".local/share/flatpak/exports/share"
        export_note, exported_desktop, exported_mime = verify_exported_flatpak_desktop_and_mime(
            exports_share,
            identifier=identifier,
            url_scheme=url_scheme,
            mime_type=FIXTURE_FILE_TYPE_MIME,
            file_ext=FIXTURE_FILE_TYPE_EXT,
        )
        checks_lines.append(export_note)
        exported_icon_note, _exported_icons = verify_flatpak_icons(
            exports_share,
            identifier,
            only_matching_identifier=True,
            label="exported Flatpak share/",
        )
        checks_lines.append(exported_icon_note)
        extra_files[f"exported-{identifier}.desktop"] = exported_desktop
        extra_files[f"exported-{identifier}.xml"] = exported_mime

        work_path = Path(work_dir).resolve()
        host_secret_dir = work_path / HOST_PORTAL_SECRET_DIR
        host_secret_dir.mkdir(parents=True, exist_ok=True)
        host_note = host_secret_dir / HOST_PORTAL_SECRET_FILE
        host_note.write_text("YARD fixture note content for document portal test.\n", encoding="utf-8")

        gio_env = dict(os.environ)
        existing_data_dirs = gio_env.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
        gio_env["XDG_DATA_DIRS"] = f"{exports_share}:{existing_data_dirs}"
        gio_bin = shutil.which("gio")
        gio_mime_resolved = False
        if gio_bin:
            gi_code, gi_out, _gi_err = _run_cmd(
                [gio_bin, "info", "-a", "standard::content-type", str(host_note)],
                env=gio_env, timeout=15,
            )
            gm_code, gm_out, _gm_err = _run_cmd(
                [gio_bin, "mime", FIXTURE_FILE_TYPE_MIME],
                env=gio_env, timeout=15,
            )
            checks_lines.append(
                f"gio info content-type (exit {gi_code}): "
                + " ".join(line.strip() for line in gi_out.splitlines() if "content-type" in line)
            )
            checks_lines.append(
                f"gio mime {FIXTURE_FILE_TYPE_MIME} (exit {gm_code}): "
                + " | ".join(line.strip() for line in gm_out.splitlines()[:3])
            )
            if gi_code == 0 and FIXTURE_FILE_TYPE_MIME in gi_out and gm_code == 0 and f"{identifier}.desktop" in gm_out:
                gio_mime_resolved = True

        # 4. File association via Document Portal into the running Flatpak app.
        data_root = flatpak_app_data_dir(identifier)
        shutil.rmtree(data_root, ignore_errors=True)
        expected_logs_dir = flatpak_app_logs_dir(identifier, file_name)
        lifecycle_file = expected_logs_dir / "lifecycle.jsonl"
        diag_log_file = expected_logs_dir / f"{product['name']}.log"

        doc_dbus_log = case_dir / "dbus-file-assoc.log"
        monitor_state = _start_dbus_monitor(
            doc_dbus_log,
            [
                "type='method_call',interface='org.freedesktop.portal.Documents'",
                "type='signal',interface='org.freedesktop.portal.Request'",
            ],
        )

        run_env = dict(os.environ)
        run_env.pop("YARD_HOME", None)
        run_cmd = [
            flatpak_bin, "run", "--user",
            f"--env=YARD_LIFECYCLE={FLATPAK_APP_LIFECYCLE}",
            identifier,
        ]
        fa_stdout_path = case_dir / "file-assoc-stdout.log"
        fa_stderr_path = case_dir / "file-assoc-stderr.log"
        assoc_method = ""
        with fa_stdout_path.open("w", encoding="utf-8") as out_f, \
                fa_stderr_path.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(run_cmd, env=run_env, stdout=out_f, stderr=err_f)
            deadline = time.monotonic() + 45.0
            win_id = None
            saw_ready = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if lifecycle_file.is_file():
                    text = lifecycle_file.read_text(encoding="utf-8", errors="replace")
                    if '"window-open"' in text and '"app-running"' in text:
                        saw_ready = True
                if win_id is None:
                    win_id, _props = find_flatpak_x11_window(identifier, product["name"])
                if saw_ready and win_id is not None:
                    time.sleep(0.5)
                    break
                time.sleep(0.25)
            if win_id is None or not saw_ready:
                raise AssertionError(
                    f"Flatpak app did not reach ready window for file-association test (win_id={win_id})"
                )

            delivered = False
            if gio_bin and gio_mime_resolved:
                go_code, _go_out, go_err = _run_cmd([gio_bin, "open", str(host_note)], env=gio_env, timeout=15)
                if go_code == 0:
                    delivered, _ = _wait_for_trace_token(lifecycle_file, '"instance-request"', timeout=12.0, proc=proc)
                    if delivered:
                        assoc_method = "gio open"
                        checks_lines.append("Opened .yardnote via `gio open` and observed instance-request.")
                    else:
                        checks_lines.append(
                            "`gio open` returned 0 but instance-request was not observed within 12s; "
                            "falling back to `flatpak run --file-forwarding`."
                        )
                else:
                    checks_lines.append(
                        f"`gio open` exited {go_code} ({go_err.strip()}); "
                        "falling back to `flatpak run --file-forwarding`."
                    )

            if not delivered:
                ff_code, ff_out, ff_err = _run_cmd(
                    [flatpak_bin, "run", "--user", "--file-forwarding", identifier, "@@", str(host_note), "@@"],
                    env=run_env, timeout=30,
                )
                if ff_code != 0:
                    raise AssertionError(
                        f"`flatpak run --file-forwarding` failed (exit {ff_code}): {ff_err.strip() or ff_out.strip()}"
                    )
                delivered, _ = _wait_for_trace_token(lifecycle_file, '"instance-request"', timeout=15.0, proc=proc)
                assoc_method = "flatpak run --file-forwarding"
                checks_lines.append("Opened .yardnote via `flatpak run --file-forwarding @@ <file> @@`.")

            _wait_for_trace_token(lifecycle_file, '"file-open"', timeout=5.0, proc=proc)
            time.sleep(0.5)
            fa_close_ok, fa_close_note = close_flatpak_app_like_user(
                proc,
                identifier,
                win_id,
                lifecycle_file,
                xdotool_bin=xdotool_bin,
            )
            proc = None

        _stop_dbus_monitor(*monitor_state)
        monitor_state = (None, None, None)

        fa_lifecycle = lifecycle_file.read_text(encoding="utf-8", errors="replace") if lifecycle_file.is_file() else ""
        fa_diag = diag_log_file.read_text(encoding="utf-8", errors="replace") if diag_log_file.is_file() else ""
        fa_dbus = doc_dbus_log.read_text(encoding="utf-8", errors="replace") if doc_dbus_log.is_file() else ""
        extra_files["file-assoc-lifecycle.jsonl"] = fa_lifecycle
        if fa_diag:
            extra_files["file-assoc-yard.log"] = fa_diag
        if not fa_close_ok:
            raise AssertionError(f"File-association Flatpak run: {fa_close_note}")
        checks_lines.append(f"File-association close: {fa_close_note}")
        checks_lines.append(
            verify_flatpak_file_association_evidence(
                fa_lifecycle,
                fa_diag,
                fa_dbus,
                host_forbidden_markers=(
                    HOST_PORTAL_SECRET_DIR,
                    str(host_secret_dir),
                    str(host_note),
                ),
                require_documents_portal=True,
            )
        )

        # 5. OpenURI portal via real app action ("Show folder" toast button).
        shutil.rmtree(data_root, ignore_errors=True)
        app_data_dir = data_root / "data" / file_name
        app_data_dir.mkdir(parents=True, exist_ok=True)
        (app_data_dir / "window.json").write_text('{"version":99}\n', encoding="utf-8")
        data_dir_inode = app_data_dir.stat().st_ino

        open_uri_dbus_log = case_dir / "dbus-open-uri.log"
        monitor_state = _start_dbus_monitor(
            open_uri_dbus_log,
            [
                "type='method_call',interface='org.freedesktop.portal.OpenURI'",
                "type='method_call',interface='org.freedesktop.FileManager1'",
                "type='signal',interface='org.freedesktop.portal.Request'",
            ],
        )

        ou_stdout_path = case_dir / "open-uri-stdout.log"
        ou_stderr_path = case_dir / "open-uri-stderr.log"
        with ou_stdout_path.open("w", encoding="utf-8") as out_f, \
                ou_stderr_path.open("w", encoding="utf-8") as err_f:
            proc = subprocess.Popen(run_cmd, env=run_env, stdout=out_f, stderr=err_f)
            deadline = time.monotonic() + 45.0
            win_id = None
            saw_toast = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if lifecycle_file.is_file():
                    text = lifecycle_file.read_text(encoding="utf-8", errors="replace")
                    if '"toast-show"' in text and '"app-running"' in text:
                        saw_toast = True
                if win_id is None:
                    win_id, _props = find_flatpak_x11_window(identifier, product["name"])
                if saw_toast and win_id is not None:
                    time.sleep(0.4)
                    break
                time.sleep(0.25)
            if win_id is None or not saw_toast:
                raise AssertionError(
                    f"Flatpak app did not show saved-files warning toast for OpenURI test "
                    f"(win_id={win_id}, saw_toast={saw_toast})"
                )

            # Drive Command Palette -> yard: focus toast -> Return via xdotool (no AT-SPI).
            _run_cmd([xdotool_bin, "windowactivate", "--sync", win_id], timeout=6)
            time.sleep(0.2)
            _run_cmd([xdotool_bin, "key", "--clearmodifiers", "ctrl+shift+p"], timeout=6)
            _wait_for_trace_token(lifecycle_file, '"commands listed"', timeout=5.0, proc=proc)
            time.sleep(0.2)
            _run_cmd([xdotool_bin, "type", "--delay", "30", "--clearmodifiers", "focus toast"], timeout=8)
            time.sleep(0.25)
            _run_cmd([xdotool_bin, "key", "--clearmodifiers", "Return"], timeout=6)
            time.sleep(0.4)
            _run_cmd([xdotool_bin, "key", "--clearmodifiers", "Return"], timeout=6)

            _wait_for_trace_token(lifecycle_file, '"external-open"', timeout=10.0, proc=proc)
            # Allow async portal call to arrive on session bus.
            dbus_deadline = time.monotonic() + 8.0
            while time.monotonic() < dbus_deadline:
                if open_uri_dbus_log.is_file() and "interface=org.freedesktop.portal.OpenURI" in open_uri_dbus_log.read_text(encoding="utf-8", errors="replace"):
                    break
                time.sleep(0.2)
            time.sleep(0.5)
            if shutil.which("import"):
                _run_cmd(["import", "-window", "root", str(case_dir / "open-uri.png")], timeout=10)
            # Dismiss any GTK AppChooser popup before closing the Flatpak window.
            _run_cmd([xdotool_bin, "key", "--clearmodifiers", "Escape"], timeout=5)
            time.sleep(0.2)
            ou_close_ok, ou_close_note = close_flatpak_app_like_user(
                proc,
                identifier,
                win_id,
                lifecycle_file,
                xdotool_bin=xdotool_bin,
            )
            proc = None

        _stop_dbus_monitor(*monitor_state)
        monitor_state = (None, None, None)

        ou_lifecycle = lifecycle_file.read_text(encoding="utf-8", errors="replace") if lifecycle_file.is_file() else ""
        ou_diag = diag_log_file.read_text(encoding="utf-8", errors="replace") if diag_log_file.is_file() else ""
        ou_dbus = open_uri_dbus_log.read_text(encoding="utf-8", errors="replace") if open_uri_dbus_log.is_file() else ""
        extra_files["open-uri-lifecycle.jsonl"] = ou_lifecycle
        if ou_diag:
            extra_files["open-uri-yard.log"] = ou_diag
        if not ou_close_ok:
            raise AssertionError(f"OpenURI Flatpak run: {ou_close_note}")
        checks_lines.append(f"OpenURI close: {ou_close_note}")
        ou_method, ou_note = verify_flatpak_open_uri_evidence(
            ou_lifecycle, ou_diag, ou_dbus, data_dir_inode=data_dir_inode,
        )
        checks_lines.append(ou_note)

        # Record hand-test gaps transparently (app/yard --no-default-features has no file-dialog or web-link UI).
        checks_lines.append(
            "Hand test (coverage.md): app/yard built with --no-default-features (command_palette + "
            "settings_editor) exposes no UI action calling prompt_for_paths/prompt_for_new_path "
            "(org.freedesktop.portal.FileChooser) or Extension::open_url (org.freedesktop.portal.OpenURI.OpenURI "
            "for a web link); both stay hand tests / require an extension with those actions."
        )

        elapsed = time.monotonic() - case_started
        portal_summary = {
            "identifier": identifier,
            "elapsed_seconds": round(elapsed, 2),
            "permissions_minimal": True,
            "permissions_note": perm_summary,
            "exported_mime_type": FIXTURE_FILE_TYPE_MIME,
            "gio_mime_resolved": gio_mime_resolved,
            "file_association_method": assoc_method,
            "file_association_document_portal": True,
            "open_uri_open_directory_portal": ou_method == "OpenDirectory",
            "open_uri_method": ou_method,
            "hand_tests": [
                "file_chooser (prompt_for_paths/prompt_for_new_path not wired in app/yard --no-default-features)",
                "open_uri_web_link (Extension::open_url not wired in app/yard --no-default-features)",
            ],
        }
        extra_files["portal-summary.json"] = json.dumps(portal_summary, indent=2) + "\n"
        checks_lines.append(f"Completed flatpak-portals in {elapsed:.1f}s.")
        status = "PASS"
        detail = (
            f"Verified Flatpak sandbox portals in {elapsed:.1f}s: minimal permissions, exported "
            f"{FIXTURE_FILE_TYPE_MIME} desktop/MIME entry, .yardnote delivery via {assoc_method} "
            "through org.freedesktop.portal.Documents (host path absent from YARD logs), and "
            f"in-app 'Show folder' via xdotool. {ou_note} "
            "In-app FileChooser and web-link OpenURI stay hand tests (not exposed in app/yard --no-default-features)."
        )
    except Exception as error:
        elapsed = time.monotonic() - case_started
        detail = f"{error} (after {elapsed:.1f}s)"
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
    finally:
        _stop_flatpak_process(proc, identifier)
        _stop_dbus_monitor(*monitor_state)

    write_case(
        results,
        "flatpak-portals",
        status,
        detail,
        checks_lines,
        stdout="",
        stderr="",
        lifecycle=extra_files.get("file-assoc-lifecycle.jsonl", ""),
        xtask_log="",
        extra_files=extra_files,
    )


def _package_extra_toml():
    return (
        "[[file_types]]\n"
        f"name = {toml_basic_string(PACKAGE_FILE_TYPE_NAME)}\n"
        f"extensions = [{toml_basic_string(PACKAGE_FILE_TYPE_EXT)}]\n"
        f"mime_type = {toml_basic_string(PACKAGE_FILE_TYPE_MIME)}\n\n"
        "[release.linux]\n"
        f"comment = {toml_basic_string(PLANTED_COMMENT)}\n"
        f"categories = [{', '.join(toml_basic_string(c) for c in FULL_CATEGORIES)}]\n"
        f"metainfo = {toml_basic_string(PLANTED_META_REL)}\n"
        f"license = {toml_basic_string(PACKAGE_LICENSE)}\n"
        f"license_file = {toml_basic_string(PACKAGE_LICENSE_REL)}\n"
        f"description = {toml_basic_string(PACKAGE_DESCRIPTION)}\n"
        f"maintainer = {toml_basic_string(PACKAGE_MAINTAINER)}\n"
    )


def _package_planted_content():
    return (
        PLANTED_COMMENT,
        PLANTED_COMMENT_TOKEN,
        EXPECTED_ESCAPED_COMMENT,
        PLANTED_META_SUMMARY,
        PLANTED_META_SUMMARY_TOKEN,
        PLANTED_META_DESC,
        PLANTED_META_DEV_NAME,
        PLANTED_META_CAPTION,
        PACKAGE_DESCRIPTION,
        PACKAGE_DESCRIPTION_TOKEN,
        PACKAGE_MAINTAINER,
        PACKAGE_MAINTAINER_NAME,
        PACKAGE_MAINTAINER_EMAIL,
        PACKAGE_LICENSE_SENTINEL,
        "<component",
        "<summary",
        "<description",
        "<launchable",
        "<content_rating",
    )


def expected_package_filename(fmt, file_name, version, arch):
    if fmt == "deb":
        return f"{file_name}_{version}_{deb_arch_for(arch)}.deb"
    if fmt == "rpm":
        return f"{file_name}-{version}-1.{rpm_arch_for(arch)}.rpm"
    raise ValueError(f"Unsupported package format {fmt!r}")


def run_xtask_bundle_package(source, fmt, out_dir, target_dir, *, config):
    xtask_log_path = Path(target_dir) / "xtask.log"
    lifecycle_path = Path(target_dir) / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    cmd = [
        "cargo", "xtask", "bundle", "linux",
        "--format", fmt,
        "--config", str(config),
        "--out", str(out_dir),
    ]
    started = time.monotonic()
    proc = subprocess.run(
        cmd,
        cwd=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    elapsed = time.monotonic() - started
    lifecycle_text = (
        lifecycle_path.read_text(encoding="utf-8", errors="replace")
        if lifecycle_path.is_file()
        else ""
    )
    xtask_log_delta = read_log_delta(xtask_log_path, offset)
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "lifecycle": lifecycle_text,
        "xtask_log": xtask_log_delta,
        "elapsed": elapsed,
    }


def verify_package_bundle_run(
    result,
    *,
    fmt,
    arch,
    product,
    config,
    out_dir,
    allowed_config_paths,
    disallowed_markers,
    planted_content_markers,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"Expected `cargo xtask bundle linux --format {fmt}` to succeed "
            f"(exit {returncode}): {stderr[-500:]}"
        )

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    _check_step_order(stdout_lines, PACKAGE_STEPS)

    file_name = product_file_name(product["name"])
    version = product["version"]
    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"Expected package output directory {out_path}")
    expected_name = expected_package_filename(fmt, file_name, version, arch)
    actual_entries = sorted(p.name for p in out_path.iterdir())
    if actual_entries != [expected_name]:
        raise AssertionError(
            f"Unexpected entries in {fmt} output {out_path}: {actual_entries!r} != {[expected_name]!r}"
        )
    pkg_path = out_path / expected_name
    if not pkg_path.is_file():
        raise AssertionError(f"Missing expected {fmt} package {pkg_path}")

    printed = _extract_printed_digests(stdout_lines)
    if not printed or norm_path(printed[-1][1]) != norm_path(pkg_path):
        raise AssertionError(f"Expected sha256 + {pkg_path} in stdout; saw {printed!r}")
    actual_sha = sha256_file(pkg_path)
    if printed[-1][0] != actual_sha:
        raise AssertionError(f"{fmt} package sha256 mismatch: printed {printed[-1][0]} != actual {actual_sha}")

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError(f"Expected xtask lifecycle.jsonl records for {fmt} packaging")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-linux")
    if len(bundle_groups) != 1:
        raise AssertionError(f"Expected one bundle-linux group, found {len(bundle_groups)}")
    if (bundle_groups[0].get("fields") or {}).get("format") != fmt:
        raise AssertionError(
            f"Expected bundle-linux format={fmt!r}, got {bundle_groups[0].get('fields')!r}"
        )
    bundle_lines = _lines_for_group(records, bundle_groups[0]["id"])
    expected_tool = "cargo-deb" if fmt == "deb" else "cargo-generate-rpm"
    tool_lines = [
        line for line in bundle_lines
        if line.get("level") == "DEBUG"
        and (line.get("fields") or {}).get("tool") == expected_tool
        and (line.get("fields") or {}).get("status") == 0
    ]
    if len(tool_lines) != 1:
        raise AssertionError(
            f"Expected one DEBUG {expected_tool} status=0 event in bundle-linux; saw {bundle_lines!r}"
        )
    for expected_msg in ("metadata", "publish"):
        if not any(line.get("level") == "DEBUG" and line.get("message") == expected_msg for line in bundle_lines):
            raise AssertionError(f"Missing DEBUG {expected_msg!r} event in bundle-linux: {bundle_lines!r}")

    want_config = norm_path(config)
    config_groups = [
        g for g in _find_groups(records, "build-config-read")
        if norm_path(g.get("fields", {}).get("file", "")) == want_config
    ]
    if len(config_groups) != 1:
        raise AssertionError(
            f"Expected one build-config-read group for {config}, found {len(config_groups)}"
        )

    check_trace_no_extra_paths(
        records,
        allowed_config_paths=allowed_config_paths,
        disallowed_markers=(*disallowed_markers, *planted_content_markers),
        strict_extensions=True,
        extra_forbidden=(".deb", ".rpm"),
    )
    check_no_text_leaks(
        {
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
            "stdout": stdout,
            "stderr": stderr,
        },
        planted_content_markers,
    )
    check_no_text_leaks({"xtask.log": xtask_log}, disallowed_markers)

    elapsed = result.get("elapsed")
    timing = f" in {elapsed:.1f}s" if isinstance(elapsed, (int, float)) else ""
    evidence = [
        f"bundle-linux --format {fmt} (version={version}) exited 0{timing} with steps "
        f"{list(PACKAGE_STEPS)}, sha256={actual_sha[:12]}..., tool={expected_tool} status=0, "
        "zero WARN/ERROR, no extra paths or maintainer/licence leaks."
    ]
    return evidence, pkg_path, actual_sha


def parse_dpkg_deb_info(text):
    fields = {}
    current_key = None
    for raw in text.splitlines():
        if raw.startswith("  ") and current_key is not None:
            fields[current_key] = fields[current_key] + "\n" + raw[2:]
            continue
        match = re.match(r"^ ([A-Za-z][A-Za-z0-9-]*):\s*(.*)$", raw)
        if match:
            current_key = match.group(1)
            fields[current_key] = match.group(2).strip()
        else:
            current_key = None
    return fields


def parse_dpkg_deb_contents(text):
    files = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        match = re.match(r"^(\S+)\s+\S+\s+\S+\s+\S+\s+\S+\s+(.+)$", line)
        if not match:
            continue
        mode_str, path_str = match.group(1), match.group(2)
        if mode_str.startswith("d") or path_str.endswith("/"):
            continue
        # Handle symlink arrows if any appear.
        if " -> " in path_str:
            path_str = path_str.split(" -> ", 1)[0]
        rel = path_str.removeprefix("./").lstrip("/")
        if rel:
            files[rel] = mode_str
    return files


def parse_rpm_info(text):
    fields = {}
    lines = text.splitlines()
    idx = 0
    while idx < len(lines):
        raw = lines[idx]
        match = re.match(r"^([A-Za-z][A-Za-z0-9 _-]*?)\s*:\s*(.*)$", raw)
        if match:
            key = match.group(1).strip()
            value = match.group(2).strip()
            if key == "Description":
                body = [value] if value else []
                body.extend(lines[idx + 1:])
                fields["Description"] = "\n".join(body).strip()
                break
            fields[key] = value
        idx += 1
    return fields


def parse_rpm_contents(text):
    return {line.strip() for line in text.splitlines() if line.strip()}


def parse_rpm_requires(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def parse_readelf_needed(text):
    seen = []
    for match in READELF_NEEDED_RE.finditer(text):
        soname = match.group(1).strip()
        if soname and not soname.startswith(VDSO_SONAME_PREFIXES) and soname not in seen:
            seen.append(soname)
    return seen


def parse_objdump_needed(text):
    seen = []
    for match in OBJDUMP_NEEDED_RE.finditer(text):
        soname = match.group(1).strip()
        if soname and not soname.startswith(VDSO_SONAME_PREFIXES) and soname not in seen:
            seen.append(soname)
    return seen


def parse_ldd_libraries(text):
    seen = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("statically linked"):
            continue
        if " => " in line:
            soname = line.split(" => ", 1)[0].strip()
        else:
            token = line.split()[0]
            soname = Path(token).name if token.startswith("/") else token
        if soname and not soname.startswith(VDSO_SONAME_PREFIXES) and soname not in seen:
            seen.append(soname)
    return seen


def inspect_binary_needed_libraries(bin_path, *, runner=_run_cmd, which=shutil.which):
    readelf = which("readelf")
    if readelf:
        code, stdout, stderr = runner([readelf, "-d", str(bin_path)], timeout=60)
        if code != 0:
            raise AssertionError(f"readelf -d failed (exit {code}): {stderr.strip()}")
        needed = parse_readelf_needed(stdout)
        if not needed:
            raise AssertionError(f"readelf -d reported no DT_NEEDED libraries for {bin_path}")
        return {"tool": "readelf -d", "direct": True, "needed": needed, "raw": stdout}

    objdump = which("objdump")
    if objdump:
        code, stdout, stderr = runner([objdump, "-p", str(bin_path)], timeout=60)
        if code != 0:
            raise AssertionError(f"objdump -p failed (exit {code}): {stderr.strip()}")
        needed = parse_objdump_needed(stdout)
        if not needed:
            raise AssertionError(f"objdump -p reported no NEEDED libraries for {bin_path}")
        return {"tool": "objdump -p", "direct": True, "needed": needed, "raw": stdout}

    ldd = which("ldd")
    if ldd:
        code, stdout, stderr = runner([ldd, str(bin_path)], timeout=60)
        if code != 0:
            raise AssertionError(f"ldd failed (exit {code}): {stderr.strip()}")
        if "not found" in stdout:
            raise AssertionError(f"ldd reported missing libraries on built binary {bin_path}:\n{stdout}")
        needed = parse_ldd_libraries(stdout)
        if not needed:
            raise AssertionError(f"ldd reported no linked shared libraries for {bin_path}")
        return {"tool": "ldd", "direct": False, "needed": needed, "raw": stdout}

    raise AssertionError("Required ELF inspection tool (`readelf`, `objdump`, or `ldd`) is not installed on PATH")


def _deb_entry_package_names(entry):
    names = []
    for alt in entry.split("|"):
        token = alt.strip().split("(", 1)[0].strip().split(":", 1)[0].strip()
        if token:
            names.append(token.lower())
    return names


def _deb_candidate_package_names(soname):
    lowered = soname.lower()
    if lowered in DEB_SONAME_SPECIAL_PACKAGES:
        return set(DEB_SONAME_SPECIAL_PACKAGES[lowered])
    if ".so." not in lowered:
        stem = lowered[:-3] if lowered.endswith(".so") else lowered
        return {stem.replace("_", "-")}
    stem, soversion = lowered.split(".so.", 1)
    norm = stem.replace("_", "-")
    compact = re.sub(r"-(?=\d)", "", norm)
    ver_clean = soversion.replace("_", "-")
    major = ver_clean.split(".", 1)[0]
    candidates = set()
    for base in (norm, compact):
        if not base:
            continue
        for ver in (ver_clean, major):
            if not ver:
                continue
            if base[-1].isdigit():
                candidates.add(f"{base}-{ver}")
            else:
                candidates.add(f"{base}{ver}")
                candidates.add(f"{base}-{ver}")
    return candidates


def _match_soname_in_deb(soname, entries):
    lowered = soname.lower()
    parsed = [(entry, _deb_entry_package_names(entry)) for entry in entries]

    if lowered.startswith(GLIBC_SONAME_PREFIXES):
        return [entry for entry, pkgs in parsed if any(pkg in DEB_LIBC_PACKAGES for pkg in pkgs)]

    if lowered.startswith("libgcc_s.so."):
        direct = [entry for entry, pkgs in parsed if any(pkg in DEB_LIBGCC_PACKAGES for pkg in pkgs)]
        if direct:
            return direct
        # On Debian/Ubuntu, libc6 depends on libgcc-s1 and cargo-deb omits libgcc-s1 when libc6 is declared.
        libc_hits = [entry for entry, pkgs in parsed if any(pkg in DEB_LIBC_PACKAGES for pkg in pkgs)]
        return [f"{entry} (covers libgcc-s1)" for entry in libc_hits]

    candidates = _deb_candidate_package_names(soname)
    abi_suffixes = ("", "t64", "g", "a", "b", "v5")
    accepted = {f"{cand}{sfx}" for cand in candidates for sfx in abi_suffixes}
    return [entry for entry, pkgs in parsed if any(pkg in accepted for pkg in pkgs)]


def _match_soname_in_rpm(soname, entries):
    prefix = f"{soname}("
    return [entry for entry in entries if entry == soname or entry.startswith(prefix)]


def analyze_package_dependencies(fmt, raw_text, *, binary_needed, inspection_tool="readelf -d", direct=True):
    if fmt == "deb":
        entries = [item.strip() for item in raw_text.split(",") if item.strip()]
        field_name = "Depends"
        matcher = _match_soname_in_deb
    elif fmt == "rpm":
        entries = parse_rpm_requires(raw_text)
        field_name = "Requires"
        matcher = _match_soname_in_rpm
    else:
        raise ValueError(f"Unsupported package format {fmt!r}")

    needed_list = list(binary_needed)
    linked_matches = {}
    missing_linked = []
    for soname in needed_list:
        hits = matcher(soname, entries)
        linked_matches[soname] = hits
        if not hits:
            missing_linked.append(soname)

    lower_entries = [(entry, entry.lower()) for entry in entries]
    dlopen_matches = {}
    missing_dlopen = []
    for canonical, patterns in DLOPEN_RUNTIME_LIBRARIES:
        hits = [
            entry for entry, lowered in lower_entries
            if any(pat in lowered for pat in patterns)
        ]
        dlopen_matches[canonical] = hits
        if not hits:
            missing_dlopen.append(canonical)

    if missing_dlopen:
        yard_finding = (
            f"YARD finding: .{fmt} {field_name} does not declare dlopen-loaded runtime "
            f"libraries ({', '.join(missing_dlopen)}); automatic ELF dependency discovery "
            "records only DT_NEEDED links."
        )
    else:
        yard_finding = None

    return {
        "format": fmt,
        "field": field_name,
        "inspection_tool": inspection_tool,
        "direct_needed_only": direct,
        "binary_needed": needed_list,
        "entries": entries,
        "linked_libraries": linked_matches,
        "missing_linked": missing_linked,
        "dlopen_libraries": dlopen_matches,
        "missing_dlopen": missing_dlopen,
        "yard_finding": yard_finding,
    }


def verify_package_dependencies(fmt, raw_text, *, binary_needed, inspection_tool="readelf -d", direct=True):
    analysis = analyze_package_dependencies(
        fmt, raw_text, binary_needed=binary_needed, inspection_tool=inspection_tool, direct=direct,
    )
    if not analysis["entries"]:
        raise AssertionError(f".{fmt} {analysis['field']} is empty")
    if not analysis["binary_needed"]:
        raise AssertionError(f"No linked shared libraries recorded from {inspection_tool}")
    if direct:
        if analysis["missing_linked"]:
            raise AssertionError(
                f".{fmt} {analysis['field']} missing libraries linked by the built binary "
                f"({inspection_tool}): {analysis['missing_linked']!r}; "
                f"binary needed: {analysis['binary_needed']!r}; declared: {analysis['entries']!r}"
            )
    else:
        missing_core = [s for s in analysis["missing_linked"] if s.lower().startswith("libc.so.")]
        if missing_core:
            raise AssertionError(
                f".{fmt} {analysis['field']} missing core C library linked by the built binary "
                f"({inspection_tool}): {missing_core!r}; declared: {analysis['entries']!r}"
            )
    return analysis


def _verify_extracted_package_tree(
    extract_dir,
    *,
    fmt,
    product,
    license_rel,
    license_sentinel=PACKAGE_LICENSE_SENTINEL,
    forbid_gpl=True,
    expected_comment=EXPECTED_ESCAPED_COMMENT,
    expected_categories_value=EXPECTED_CATEGORIES_VALUE,
    file_type_ext=PACKAGE_FILE_TYPE_EXT,
    file_type_mime=PACKAGE_FILE_TYPE_MIME,
    metainfo_expectations=None,
    validator_runner=run_validator,
):
    root = Path(extract_dir)
    identifier = product["identifier"]
    name = product["name"]
    version = product["version"]
    url_scheme = product["url_scheme"]
    file_name = product_file_name(name)

    bin_path = root / f"usr/bin/{file_name}"
    if not bin_path.is_file() or not bin_path.read_bytes().startswith(b"\x7fELF"):
        raise AssertionError(f"Extracted {fmt} usr/bin/{file_name} is missing or not an ELF binary")

    lic_path = root / license_rel
    if not lic_path.is_file():
        raise AssertionError(f"Extracted {fmt} package missing licence file {license_rel}")
    lic_text = lic_path.read_text(encoding="utf-8", errors="replace")
    if license_sentinel not in lic_text:
        raise AssertionError(
            f"Extracted {fmt} {license_rel} missing expected licence text {license_sentinel!r}"
        )
    if forbid_gpl and "GNU GENERAL PUBLIC LICENSE" in lic_text:
        raise AssertionError(
            f"Extracted {fmt} {license_rel} unexpectedly contains workspace GPL licence text"
        )

    desktop_path = root / f"usr/share/applications/{identifier}.desktop"
    desktop_fields = parse_desktop_entry(desktop_path.read_text(encoding="utf-8"))
    expected_desktop = {
        "Version": "1.0",
        "Type": "Application",
        "Name": name,
        "Exec": f"{file_name} %U",
        "TryExec": file_name,
        "Icon": identifier,
        "StartupNotify": "true",
        "StartupWMClass": identifier,
        "MimeType": f"x-scheme-handler/{url_scheme};{file_type_mime};",
        "Comment": expected_comment,
        "Categories": expected_categories_value,
    }
    if desktop_fields != expected_desktop:
        raise AssertionError(
            f"Extracted {fmt} desktop entry mismatch:\nactual:   {desktop_fields!r}\n"
            f"expected: {expected_desktop!r}"
        )

    mime_path = root / f"usr/share/mime/packages/{identifier}.xml"
    mime_text = mime_path.read_text(encoding="utf-8")
    if file_type_mime not in mime_text or f"*.{file_type_ext}" not in mime_text:
        raise AssertionError(
            f"Extracted {fmt} MIME XML missing {file_type_mime} / *.{file_type_ext}"
        )

    metainfo_path = root / f"usr/share/metainfo/{identifier}.metainfo.xml"
    metainfo_text = metainfo_path.read_text(encoding="utf-8")
    verify_metainfo_xml(
        metainfo_text,
        expected_id=identifier,
        expected_name=name,
        expected_version=version,
        **(metainfo_expectations or {}),
    )

    gpl_note = " (no GPL substitution)" if forbid_gpl else ""
    return [
        verify_desktop_file_validate(desktop_path, runner=validator_runner),
        verify_appstreamcli_validate(metainfo_path, runner=validator_runner),
        f"Verified extracted {fmt} ELF binary, MIME XML ({file_type_mime}), and {license_rel}{gpl_note}.",
    ]


def verify_deb_package(
    deb_path,
    *,
    product,
    arch,
    icon_width,
    extract_dir,
    expected_maintainer=PACKAGE_MAINTAINER,
    expected_description=PACKAGE_DESCRIPTION,
    license_sentinel=PACKAGE_LICENSE_SENTINEL,
    forbid_gpl=True,
    expected_comment=EXPECTED_ESCAPED_COMMENT,
    expected_categories_value=EXPECTED_CATEGORIES_VALUE,
    file_type_ext=PACKAGE_FILE_TYPE_EXT,
    file_type_mime=PACKAGE_FILE_TYPE_MIME,
    metainfo_expectations=None,
    runner=_run_cmd,
    validator_runner=run_validator,
    which=shutil.which,
):
    dpkg_deb = which("dpkg-deb")
    if not dpkg_deb:
        raise AssertionError("Required tool `dpkg-deb` is not installed on PATH")

    i_code, info_out, i_err = runner([dpkg_deb, "-I", str(deb_path)], timeout=60)
    if i_code != 0:
        raise AssertionError(f"dpkg-deb -I failed (exit {i_code}): {i_err.strip()}")
    c_code, contents_out, c_err = runner([dpkg_deb, "-c", str(deb_path)], timeout=60)
    if c_code != 0:
        raise AssertionError(f"dpkg-deb -c failed (exit {c_code}): {c_err.strip()}")

    fields = parse_dpkg_deb_info(info_out)
    file_name = product_file_name(product["name"])
    identifier = product["identifier"]
    version = product["version"]
    expected_arch = deb_arch_for(arch)

    for key, want in (
        ("Package", file_name),
        ("Version", version),
        ("Architecture", expected_arch),
        ("Maintainer", expected_maintainer),
    ):
        if fields.get(key) != want:
            raise AssertionError(
                f"dpkg-deb -I {key!r} mismatch: actual={fields.get(key)!r}, expected={want!r}"
            )
    if expected_description not in fields.get("Description", ""):
        raise AssertionError(
            f"dpkg-deb -I Description missing expected text: {fields.get('Description')!r}"
        )

    depends_raw = fields.get("Depends", "")

    files = parse_dpkg_deb_contents(contents_out)
    if any("install.sh" in rel for rel in files):
        raise AssertionError(f"dpkg-deb -c unexpectedly contains install.sh: {sorted(files)!r}")
    expected_paths = {
        f"usr/bin/{file_name}",
        f"usr/share/applications/{identifier}.desktop",
        f"usr/share/icons/hicolor/512x512/apps/{identifier}.png",
        f"usr/share/mime/packages/{identifier}.xml",
        f"usr/share/metainfo/{identifier}.metainfo.xml",
        f"usr/share/doc/{file_name}/copyright",
        *(f"usr/share/doc/{file_name}/{notice}" for notice in NOTICES),
    }
    if icon_width >= 1024:
        expected_paths.add(f"usr/share/icons/hicolor/1024x1024/apps/{identifier}.png")
    missing_paths = sorted(expected_paths - set(files))
    if missing_paths:
        raise AssertionError(f"dpkg-deb -c missing expected paths {missing_paths!r}; saw {sorted(files)!r}")
    bin_mode = files[f"usr/bin/{file_name}"]
    if "x" not in bin_mode:
        raise AssertionError(f"dpkg-deb -c usr/bin/{file_name} is not executable (mode {bin_mode!r})")

    extract_path = Path(extract_dir)
    extract_path.mkdir(parents=True, exist_ok=True)
    x_code, _x_out, x_err = runner([dpkg_deb, "-x", str(deb_path), str(extract_path)], timeout=60)
    if x_code != 0:
        raise AssertionError(f"dpkg-deb -x failed (exit {x_code}): {x_err.strip()}")
    tree_evidence = _verify_extracted_package_tree(
        extract_path,
        fmt="deb",
        product=product,
        license_rel=f"usr/share/doc/{file_name}/copyright",
        license_sentinel=license_sentinel,
        forbid_gpl=forbid_gpl,
        expected_comment=expected_comment,
        expected_categories_value=expected_categories_value,
        file_type_ext=file_type_ext,
        file_type_mime=file_type_mime,
        metainfo_expectations=metainfo_expectations,
        validator_runner=validator_runner,
    )
    binary_inspection = inspect_binary_needed_libraries(
        extract_path / f"usr/bin/{file_name}", runner=runner, which=which,
    )
    dep_analysis = verify_package_dependencies(
        "deb",
        depends_raw,
        binary_needed=binary_inspection["needed"],
        inspection_tool=binary_inspection["tool"],
        direct=binary_inspection["direct"],
    )

    evidence = [
        f"dpkg-deb -I verified Package={file_name}, Version={version}, Architecture={expected_arch}, "
        "Maintainer, and Description.",
        f"dpkg-deb -c verified {len(expected_paths)} required files under /usr/bin and /usr/share (no install.sh).",
        f"Inspected usr/bin/{file_name} with {binary_inspection['tool']}: "
        f"{len(binary_inspection['needed'])} linked libraries ({', '.join(binary_inspection['needed'])}).",
        f"Recorded real .deb Depends ({len(dep_analysis['entries'])} entries): {depends_raw}",
        f"Verified binary-linked libraries in .deb Depends: {dep_analysis['linked_libraries']}.",
        f"Checked dlopen-loaded libraries in .deb Depends: {dep_analysis['dlopen_libraries']}.",
    ]
    if dep_analysis["yard_finding"]:
        evidence.append(dep_analysis["yard_finding"])
    evidence.extend(tree_evidence)

    artifacts = {
        "dpkg-deb-info.txt": info_out,
        "dpkg-deb-contents.txt": contents_out,
        "binary-needed.txt": binary_inspection["raw"],
        "depends.txt": depends_raw + "\n",
        "dependency-analysis.json": json.dumps(dep_analysis, indent=2) + "\n",
    }
    return evidence, dep_analysis, artifacts


def extract_rpm_archive(rpm_path, extract_dir, *, runner=_run_cmd, which=shutil.which):
    extract_path = Path(extract_dir).resolve()
    extract_path.mkdir(parents=True, exist_ok=True)
    rpm_file = Path(rpm_path).resolve()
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


def verify_rpm_package(
    rpm_path,
    *,
    product,
    arch,
    icon_width,
    extract_dir,
    expected_license=PACKAGE_LICENSE,
    expected_description=PACKAGE_DESCRIPTION,
    license_sentinel=PACKAGE_LICENSE_SENTINEL,
    forbid_gpl=True,
    expected_comment=EXPECTED_ESCAPED_COMMENT,
    expected_categories_value=EXPECTED_CATEGORIES_VALUE,
    file_type_ext=PACKAGE_FILE_TYPE_EXT,
    file_type_mime=PACKAGE_FILE_TYPE_MIME,
    metainfo_expectations=None,
    runner=_run_cmd,
    extractor=extract_rpm_archive,
    validator_runner=run_validator,
    which=shutil.which,
):
    rpm_bin = which("rpm")
    if not rpm_bin:
        raise AssertionError("Required tool `rpm` is not installed on PATH")

    i_code, info_out, i_err = runner([rpm_bin, "-qip", str(rpm_path)], timeout=60)
    if i_code != 0:
        raise AssertionError(f"rpm -qip failed (exit {i_code}): {i_err.strip()}")
    l_code, contents_out, l_err = runner([rpm_bin, "-qlp", str(rpm_path)], timeout=60)
    if l_code != 0:
        raise AssertionError(f"rpm -qlp failed (exit {l_code}): {l_err.strip()}")
    r_code, req_out, r_err = runner([rpm_bin, "-qRp", str(rpm_path)], timeout=60)
    if r_code != 0:
        raise AssertionError(f"rpm -qRp failed (exit {r_code}): {r_err.strip()}")

    fields = parse_rpm_info(info_out)
    file_name = product_file_name(product["name"])
    identifier = product["identifier"]
    version = product["version"]
    expected_arch = rpm_arch_for(arch)

    for key, want in (
        ("Name", file_name),
        ("Version", version),
        ("Architecture", expected_arch),
        ("License", expected_license),
    ):
        if fields.get(key) != want:
            raise AssertionError(
                f"rpm -qip {key!r} mismatch: actual={fields.get(key)!r}, expected={want!r}"
            )
    if expected_description not in fields.get("Summary", "") and expected_description not in fields.get("Description", ""):
        raise AssertionError(
            f"rpm -qip Summary/Description missing expected text: "
            f"Summary={fields.get('Summary')!r}, Description={fields.get('Description')!r}"
        )

    listed = parse_rpm_contents(contents_out)
    if any("install.sh" in item for item in listed):
        raise AssertionError(f"rpm -qlp unexpectedly contains install.sh: {sorted(listed)!r}")
    expected_paths = {
        f"/usr/bin/{file_name}",
        f"/usr/share/applications/{identifier}.desktop",
        f"/usr/share/icons/hicolor/512x512/apps/{identifier}.png",
        f"/usr/share/mime/packages/{identifier}.xml",
        f"/usr/share/metainfo/{identifier}.metainfo.xml",
        f"/usr/share/licenses/{file_name}/LICENSE",
        *(f"/usr/share/doc/{file_name}/{notice}" for notice in NOTICES),
    }
    if icon_width >= 1024:
        expected_paths.add(f"/usr/share/icons/hicolor/1024x1024/apps/{identifier}.png")
    missing_paths = sorted(expected_paths - listed)
    if missing_paths:
        raise AssertionError(f"rpm -qlp missing expected paths {missing_paths!r}; saw {sorted(listed)!r}")

    extractor_used = extractor(rpm_path, extract_dir) or "custom"
    tree_evidence = _verify_extracted_package_tree(
        extract_dir,
        fmt="rpm",
        product=product,
        license_rel=f"usr/share/licenses/{file_name}/LICENSE",
        license_sentinel=license_sentinel,
        forbid_gpl=forbid_gpl,
        expected_comment=expected_comment,
        expected_categories_value=expected_categories_value,
        file_type_ext=file_type_ext,
        file_type_mime=file_type_mime,
        metainfo_expectations=metainfo_expectations,
        validator_runner=validator_runner,
    )
    binary_inspection = inspect_binary_needed_libraries(
        Path(extract_dir) / f"usr/bin/{file_name}", runner=runner, which=which,
    )
    dep_analysis = verify_package_dependencies(
        "rpm",
        req_out,
        binary_needed=binary_inspection["needed"],
        inspection_tool=binary_inspection["tool"],
        direct=binary_inspection["direct"],
    )

    evidence = [
        f"rpm -qip verified Name={file_name}, Version={version}, Architecture={expected_arch}, "
        f"License={expected_license!r}, and Summary/Description.",
        f"rpm -qlp verified {len(expected_paths)} required files under /usr/bin and /usr/share (no install.sh).",
        f"Extracted RPM payload with {extractor_used}.",
        f"Inspected usr/bin/{file_name} with {binary_inspection['tool']}: "
        f"{len(binary_inspection['needed'])} linked libraries ({', '.join(binary_inspection['needed'])}).",
        f"Recorded real .rpm Requires ({len(dep_analysis['entries'])} entries): {', '.join(dep_analysis['entries'])}",
        f"Verified binary-linked libraries in .rpm Requires: {dep_analysis['linked_libraries']}.",
        f"Checked dlopen-loaded libraries in .rpm Requires: {dep_analysis['dlopen_libraries']}.",
    ]
    if dep_analysis["yard_finding"]:
        evidence.append(dep_analysis["yard_finding"])
    evidence.extend(tree_evidence)

    artifacts = {
        "rpm-info.txt": info_out,
        "rpm-contents.txt": contents_out,
        "binary-needed.txt": binary_inspection["raw"],
        "requires.txt": req_out,
        "dependency-analysis.json": json.dumps(dep_analysis, indent=2) + "\n",
    }
    return evidence, dep_analysis, artifacts


DPKG_DOC_EXCLUDE_ERE = (
    r"""^[[:space:]]*(--)?path-exclude([[:space:]]*=[[:space:]]*|[[:space:]]+)["']?/usr/share/doc(/|\*|["']?([[:space:]]|$))"""
)
DPKG_DOC_RULE_ERE = (
    r"""^[[:space:]]*(--)?path-(exclude|include)([[:space:]]*=[[:space:]]*|[[:space:]]+)["']?/usr/share/doc(/|\*|["']?([[:space:]]|$))"""
)
DNF_TSFLAGS_NODOCS_ERE = (
    r"^[[:space:]]*tsflags[[:space:]]*=([[:space:]]*|.*[[:space:],])nodocs([[:space:],]|$)"
)


def build_dpkg_doc_exclude_snippet(dpkg_dir="/etc/dpkg", out_dir="/out"):
    """Return a POSIX sh snippet that strips /usr/share/doc path-exclude rules from dpkg config.

    Matches dpkg.cfg(5) option/whitespace/value syntax (`path-exclude /usr/share/doc/*`),
    `=` syntax (`path-exclude=/usr/share/doc/*`), optional `--` prefix (`--path-exclude=...`),
    and optional quotes around the path, while leaving non-doc rules (man, locale, groff,
    info, lintian, linda, doc-base, comments) untouched and recording removed lines/files.
    """
    out_q = shlex.quote(str(out_dir))
    cfg_file_q = shlex.quote(f"{dpkg_dir}/dpkg.cfg")
    cfg_dir_q = shlex.quote(f"{dpkg_dir}/dpkg.cfg.d")
    return (
        'echo "=== phase: disable-dpkg-doc-excludes ==="\n'
        f': > {out_q}/dpkg-doc-excludes.txt\n'
        f': > {out_q}/dpkg-doc-excludes-removed.txt\n'
        f'dpkg_doc_exclude_re={shlex.quote(DPKG_DOC_EXCLUDE_ERE)}\n'
        f'dpkg_doc_rule_re={shlex.quote(DPKG_DOC_RULE_ERE)}\n'
        f'for cfg in {cfg_file_q} {cfg_dir_q}/*; do\n'
        '    [ -f "$cfg" ] || continue\n'
        '    if grep -Eq "$dpkg_doc_exclude_re" "$cfg"; then\n'
        '        grep -En "$dpkg_doc_rule_re" "$cfg" | while IFS= read -r match_line; do\n'
        '            printf \'%s:%s\\n\' "$cfg" "$match_line"\n'
        f'        done >> {out_q}/dpkg-doc-excludes.txt\n'
        '        grep -Ev "$dpkg_doc_rule_re" "$cfg" > "${cfg}.tmp" || [ $? -eq 1 ]\n'
        '        mv "${cfg}.tmp" "$cfg"\n'
        f'        printf \'%s\\n\' "$cfg" >> {out_q}/dpkg-doc-excludes-removed.txt\n'
        '    fi\n'
        'done\n'
        f'if [ -s {out_q}/dpkg-doc-excludes.txt ]; then\n'
        f'    cat {out_q}/dpkg-doc-excludes.txt\n'
        'fi\n'
    )


def build_dnf_nodocs_snippet(
    dnf_dir="/etc/dnf",
    share_dnf5_dir="/usr/share/dnf5/libdnf.conf.d",
    out_dir="/out",
):
    """Return a POSIX sh snippet that removes `nodocs` from `tsflags` in dnf/dnf5 config.

    Preserves other `tsflags` values (e.g. `tsflags=nodocs,nocrypto` -> `tsflags=nocrypto`),
    removes `tsflags=nodocs` lines when `nodocs` is the only flag, leaves comments and
    unrelated options untouched, and records removed lines and modified config paths.
    """
    out_q = shlex.quote(str(out_dir))
    dnf_conf_q = shlex.quote(f"{dnf_dir}/dnf.conf")
    etc_dropin_q = shlex.quote(f"{dnf_dir}/libdnf5.conf.d")
    share_dropin_q = shlex.quote(str(share_dnf5_dir))
    return (
        'echo "=== phase: disable-dnf-nodocs ==="\n'
        f': > {out_q}/dnf-nodocs.txt\n'
        f': > {out_q}/dnf-nodocs-removed.txt\n'
        f'dnf_nodocs_re={shlex.quote(DNF_TSFLAGS_NODOCS_ERE)}\n'
        f'for cfg in {dnf_conf_q} {etc_dropin_q}/*.conf {share_dropin_q}/*.conf; do\n'
        '    [ -f "$cfg" ] || continue\n'
        '    if grep -Eq "$dnf_nodocs_re" "$cfg"; then\n'
        '        line_no=0\n'
        '        : > "${cfg}.tmp"\n'
        '        while IFS= read -r line || [ -n "$line" ]; do\n'
        '            line_no=$((line_no + 1))\n'
        '            if printf \'%s\\n\' "$line" | grep -Eq "$dnf_nodocs_re"; then\n'
        f'                printf \'%s:%s:%s\\n\' "$cfg" "$line_no" "$line" >> {out_q}/dnf-nodocs.txt\n'
        '                lhs=${line%%=*}\n'
        '                rhs=${line#*=}\n'
        '                kept=""\n'
        '                old_ifs=$IFS\n'
        '                IFS=$(printf \' ,\\t\')\n'
        '                set -f\n'
        '                for flag in $rhs; do\n'
        '                    [ -n "$flag" ] || continue\n'
        '                    if [ "$flag" != "nodocs" ]; then\n'
        '                        kept="${kept:+${kept},}${flag}"\n'
        '                    fi\n'
        '                done\n'
        '                set +f\n'
        '                IFS=$old_ifs\n'
        '                if [ -n "$kept" ]; then\n'
        '                    printf \'%s=%s\\n\' "$lhs" "$kept" >> "${cfg}.tmp"\n'
        '                fi\n'
        '            else\n'
        '                printf \'%s\\n\' "$line" >> "${cfg}.tmp"\n'
        '            fi\n'
        '        done < "$cfg"\n'
        '        mv "${cfg}.tmp" "$cfg"\n'
        f'        printf \'%s\\n\' "$cfg" >> {out_q}/dnf-nodocs-removed.txt\n'
        '    fi\n'
        'done\n'
        f'if [ -s {out_q}/dnf-nodocs.txt ]; then\n'
        f'    cat {out_q}/dnf-nodocs.txt\n'
        'fi\n'
    )


def build_root_refusal_probe(binary='"/usr/bin/${APP_NAME}"', out_dir='/out', home='/tmp/yh-root-refused'):
    """No inherited root opt-in may bypass the negative container probe."""
    out = shlex.quote(str(out_dir))
    target = shlex.quote(str(home))
    return (
        '[ "$(id -u)" = 0 ]\n'
        f'rm -rf {target}\n'
        'root_exit=0\n'
        f'(unset YARD_ALLOW_ROOT; YARD_HOME={target} timeout 10s {binary}) '
        f'>{out}/root-refusal-stdout.log 2>{out}/root-refusal-stderr.log || root_exit=$?\n'
        f'printf \'%s\\n\' "$root_exit" >{out}/root-refusal-exit.txt\n'
        '[ "$root_exit" = 1 ]\n'
        f'[ "$(cat {out}/root-refusal-stderr.log)" = "${{APP_DISPLAY_NAME}} cannot run as root. Set YARD_ALLOW_ROOT=true to allow it." ]\n'
        f'[ ! -s {out}/root-refusal-stdout.log ]\n'
        f'[ ! -e {target} ]\n'
    )


def verify_root_refusal(out_dir, name):
    out = Path(out_dir)
    expected = f'{name} cannot run as root. Set YARD_ALLOW_ROOT=true to allow it.'
    code = _read_optional_text(out / 'root-refusal-exit.txt')
    stderr = _read_optional_text(out / 'root-refusal-stderr.log')
    if code != '1' or stderr != expected:
        raise AssertionError(f'Container root refusal mismatch: exit={code!r}, stderr={stderr!r}')
    if not (out / 'root-refusal-stdout.log').is_file() or (out / 'root-refusal-stdout.log').stat().st_size:
        raise AssertionError('Container root refusal must have empty stdout.')
    return dict(exit_code=1, message=expected)


def build_container_lifecycle_script(fmt):
    pre_install = ""
    if fmt == "deb":
        pre_install = build_dpkg_doc_exclude_snippet()
        install_v1 = 'apt-get update -q && (cd /tmp/pkgs && apt-get install -y -q "./${PKG_V1}")'
        query_v1 = (
            'v1_ver=$(dpkg-query -W -f=\'${Version}\\n\' "${APP_NAME}")\n'
            'v1_status=$(dpkg-query -W -f=\'${Status}\\n\' "${APP_NAME}")\n'
            'printf \'%s\\n\' "${v1_ver}" > /out/v1-installed-version.txt\n'
            'printf \'%s\\n\' "${v1_status}" > /out/v1-installed-status.txt\n'
            '[ "${v1_ver}" = "${VERSION_V1}" ]\n'
            '[ "${v1_status}" = "install ok installed" ]'
        )
        license_path = '/usr/share/doc/${APP_NAME}/copyright'
        extra_remove_paths = '"/usr/share/doc/${APP_NAME}/copyright" "/usr/share/licenses/${APP_NAME}/LICENSE"'
        install_xvfb = "apt-get install -y -q --no-install-recommends xvfb xauth xdotool"
        install_vulkan = "apt-get install -y -q --no-install-recommends libvulkan1 mesa-vulkan-drivers"
        upgrade_v2 = '(cd /tmp/pkgs && apt-get install -y -q "./${PKG_V2}")'
        query_v2 = (
            'v2_ver=$(dpkg-query -W -f=\'${Version}\\n\' "${APP_NAME}")\n'
            'printf \'%s\\n\' "${v2_ver}" > /out/v2-installed-version.txt\n'
            '[ "${v2_ver}" = "${VERSION_V2}" ]'
        )
        remove_pkg = (
            'apt-get remove -y -q "${APP_NAME}"\n'
            'post_status=$(dpkg-query -W -f=\'${Status}\\n\' "${APP_NAME}" 2>/dev/null || echo "not-installed")\n'
            'printf \'%s\\n\' "${post_status}" > /out/post-remove-status.txt\n'
            '[ "${post_status}" != "install ok installed" ]'
        )
    elif fmt == "rpm":
        pre_install = build_dnf_nodocs_snippet()
        install_v1 = '(cd /tmp/pkgs && dnf install -y -q "./${PKG_V1}")'
        query_v1 = (
            'v1_ver=$(rpm -q --qf \'%{VERSION}\\n\' "${APP_NAME}")\n'
            'printf \'%s\\n\' "${v1_ver}" > /out/v1-installed-version.txt\n'
            'printf \'installed\\n\' > /out/v1-installed-status.txt\n'
            '[ "${v1_ver}" = "${VERSION_V1}" ]'
        )
        license_path = '/usr/share/licenses/${APP_NAME}/LICENSE'
        extra_remove_paths = '"/usr/share/licenses/${APP_NAME}/LICENSE"'
        install_xvfb = "dnf install -y -q xorg-x11-server-Xvfb xorg-x11-xauth which xdotool"
        install_vulkan = "dnf install -y -q vulkan-loader mesa-vulkan-drivers"
        upgrade_v2 = '(cd /tmp/pkgs && dnf upgrade -y -q "./${PKG_V2}")'
        query_v2 = (
            'v2_ver=$(rpm -q --qf \'%{VERSION}\\n\' "${APP_NAME}")\n'
            'printf \'%s\\n\' "${v2_ver}" > /out/v2-installed-version.txt\n'
            '[ "${v2_ver}" = "${VERSION_V2}" ]'
        )
        remove_pkg = (
            'dnf remove -y -q "${APP_NAME}"\n'
            'if rpm -q "${APP_NAME}" >/dev/null 2>&1; then\n'
            '    echo "Package still installed after dnf remove" >&2\n'
            '    exit 1\n'
            'fi\n'
            'printf \'not-installed\\n\' > /out/post-remove-status.txt'
        )
    else:
        raise ValueError(f"Unsupported package format {fmt!r}")

    return f"""set -eu
trap 'chown -R "${{HOST_UID}}:${{HOST_GID}}" /out 2>/dev/null || true' EXIT

mkdir -p /tmp/pkgs
cp "/pkgs/${{PKG_V1}}" "/pkgs/${{PKG_V2}}" /tmp/pkgs/
chmod 0755 /tmp/pkgs
chmod 0644 /tmp/pkgs/*

{pre_install}echo "=== phase: install-v1 ==="
{install_v1}
{query_v1}

echo "=== phase: verify-v1-files ==="
for p in \
    "/usr/bin/${{APP_NAME}}" \
    "/usr/share/applications/${{APP_ID}}.desktop" \
    "/usr/share/icons/hicolor/512x512/apps/${{APP_ID}}.png" \
    "/usr/share/mime/packages/${{APP_ID}}.xml" \
    "/usr/share/metainfo/${{APP_ID}}.metainfo.xml" \
    "{license_path}" \
    "/usr/share/doc/${{APP_NAME}}/VSCode-NOTICE" \
    "/usr/share/doc/${{APP_NAME}}/Fonts-NOTICE" \
    "/usr/share/doc/${{APP_NAME}}/Lilex-OFL.txt" \
    "/usr/share/doc/${{APP_NAME}}/Lucide-NOTICE"; do
    [ -f "$p" ] || {{ echo "MISSING after install: $p" >&2; exit 1; }}
done
if [ "${{HAS_ICON_1024}}" = "1" ]; then
    [ -f "/usr/share/icons/hicolor/1024x1024/apps/${{APP_ID}}.png" ] || {{ echo "MISSING 1024 icon" >&2; exit 1; }}
fi
[ -x "/usr/bin/${{APP_NAME}}" ]
grep -Fq "${{LICENSE_SENTINEL}}" "{license_path}"
if [ "${{FORBID_GPL:-1}}" = "1" ]; then
    ! grep -Fq "GNU GENERAL PUBLIC LICENSE" "{license_path}"
fi
grep -Fq "version=\\"${{VERSION_V1}}\\"" "/usr/share/metainfo/${{APP_ID}}.metainfo.xml"

ldd "/usr/bin/${{APP_NAME}}" > /out/v1-ldd.txt 2>&1
if grep -Fq "not found" /out/v1-ldd.txt; then
    echo "Unresolved shared libraries after install:" >&2
    cat /out/v1-ldd.txt >&2
    exit 1
fi

echo "=== phase: root-refusal-without-opt-in ==="
{build_root_refusal_probe()}

run_app_probe() {{
    probe=$1
    home_dir="/tmp/yh-${{probe}}"
    rm -rf "${{home_dir}}"
    mkdir -p "${{home_dir}}"
    out_prefix="/out/${{probe}}"
    xvfb-run -a -s "-screen 0 1280x720x24" sh -c '
        export YARD_HOME="$1"
        export YARD_LIFECYCLE="info,yard_shell=debug,yard_ui=debug,yard_app=debug"
        export XDG_SESSION_TYPE="x11"
        unset WAYLAND_DISPLAY
        YARD_ALLOW_ROOT=true "/usr/bin/$2" >"$3-stdout.log" 2>"$3-stderr.log" &
        pid=$!
        win_id=""
        i=0
        while [ "$i" -lt 40 ]; do
            if [ -f "$YARD_HOME/logs/lifecycle.jsonl" ]; then
                if grep -Fq "\\"window-open\\"" "$YARD_HOME/logs/lifecycle.jsonl"; then
                    if command -v xdotool >/dev/null 2>&1; then
                        win_id=$(xdotool search --onlyvisible --pid "$pid" 2>/dev/null | head -n 1 || true)
                    fi
                    sleep 1
                    break
                fi
            fi
            if ! kill -0 "$pid" 2>/dev/null; then
                break
            fi
            sleep 0.25
            i=$((i + 1))
        done
        if [ -n "$win_id" ]; then
            printf "%s\\n" "$win_id" > "$3-window-id.txt"
        fi
        if kill -0 "$pid" 2>/dev/null; then
            kill -TERM "$pid" 2>/dev/null || true
            j=0
            while [ "$j" -lt 20 ] && kill -0 "$pid" 2>/dev/null; do
                sleep 0.2
                j=$((j + 1))
            done
            kill -KILL "$pid" 2>/dev/null || true
        fi
        if wait "$pid" 2>/dev/null; then
            printf "0\\n" > "$3-exit.txt"
        else
            printf "%s\\n" "$?" > "$3-exit.txt"
        fi
    ' _ "${{home_dir}}" "${{APP_NAME}}" "${{out_prefix}}" || true
    if [ -f "${{home_dir}}/logs/lifecycle.jsonl" ]; then
        cp "${{home_dir}}/logs/lifecycle.jsonl" "${{out_prefix}}-lifecycle.jsonl"
    fi
    if [ -f "${{home_dir}}/logs/${{APP_NAME}}.log" ]; then
        cp "${{home_dir}}/logs/${{APP_NAME}}.log" "${{out_prefix}}-diag.log"
    fi
}}

echo "=== phase: run-v1-declared-deps ==="
{install_xvfb}
run_app_probe "v1-declared-deps"

if [ ! -f /out/v1-declared-deps-lifecycle.jsonl ] || ! grep -Fq '"window-open"' /out/v1-declared-deps-lifecycle.jsonl; then
    echo "=== phase: run-v1-with-vulkan ==="
    {install_vulkan}
    run_app_probe "v1-with-vulkan"
fi

echo "=== phase: upgrade-v2 ==="
{upgrade_v2}
{query_v2}
grep -Fq "version=\\"${{VERSION_V2}}\\"" "/usr/share/metainfo/${{APP_ID}}.metainfo.xml"
run_app_probe "v2-upgraded"

echo "=== phase: remove ==="
{remove_pkg}
for p in \
    "/usr/bin/${{APP_NAME}}" \
    "/usr/share/applications/${{APP_ID}}.desktop" \
    "/usr/share/icons/hicolor/512x512/apps/${{APP_ID}}.png" \
    "/usr/share/icons/hicolor/1024x1024/apps/${{APP_ID}}.png" \
    "/usr/share/mime/packages/${{APP_ID}}.xml" \
    "/usr/share/metainfo/${{APP_ID}}.metainfo.xml" \
    {extra_remove_paths} \
    "/usr/share/doc/${{APP_NAME}}/VSCode-NOTICE" \
    "/usr/share/doc/${{APP_NAME}}/Fonts-NOTICE" \
    "/usr/share/doc/${{APP_NAME}}/Lilex-OFL.txt" \
    "/usr/share/doc/${{APP_NAME}}/Lucide-NOTICE"; do
    if [ -e "$p" ] || [ -L "$p" ]; then
        echo "LEFTOVER after remove: $p" >&2
        exit 1
    fi
done
printf 'all-files-gone\\n' > /out/post-remove-verified.txt
echo "=== done ==="
"""


def _read_optional_text(path):
    p = Path(path)
    return p.read_text(encoding="utf-8", errors="replace").strip() if p.is_file() else ""


def _inspect_probe_trace(out_dir, probe_name, *, expected_name, expected_version):
    out_path = Path(out_dir)
    trace_path = out_path / f"{probe_name}-lifecycle.jsonl"
    stderr_text = _read_optional_text(out_path / f"{probe_name}-stderr.log")
    win_id = _read_optional_text(out_path / f"{probe_name}-window-id.txt")
    exit_code = _read_optional_text(out_path / f"{probe_name}-exit.txt")
    if not trace_path.is_file():
        raise AssertionError(
            f"Container probe {probe_name!r} did not write lifecycle.jsonl "
            f"(exit={exit_code!r}, stderr={stderr_text[-400:]!r})"
        )
    trace_text = trace_path.read_text(encoding="utf-8", errors="replace")
    records = parse_lifecycle(trace_text)
    run_starts = [r for r in records if r.get("kind") == "run-start"]
    if not run_starts:
        raise AssertionError(f"Container probe {probe_name!r} lifecycle.jsonl missing run-start")
    actual_name = run_starts[0].get("name")
    actual_version = run_starts[0].get("version")
    if actual_name != expected_name or actual_version != expected_version:
        raise AssertionError(
            f"Container probe {probe_name!r} run-start mismatch: "
            f"actual=({actual_name!r}, {actual_version!r}), expected=({expected_name!r}, {expected_version!r})"
        )
    window_opens = _find_groups(records, "window-open")
    return {
        "probe": probe_name,
        "run_start_name": actual_name,
        "run_start_version": actual_version,
        "window_open": bool(window_opens),
        "window_id": win_id or None,
        "exit_code": exit_code or None,
        "stderr_tail": stderr_text[-300:] if stderr_text else "",
        "lifecycle_text": trace_text,
    }


def verify_container_lifecycle_outputs(out_dir, *, fmt, product, v1_version, v2_version):
    out_path = Path(out_dir)
    root_refusal = verify_root_refusal(out_path, product['name'])
    v1_ver = _read_optional_text(out_path / "v1-installed-version.txt")
    if v1_ver != v1_version:
        raise AssertionError(
            f"Container {fmt} v1 installed version mismatch: actual={v1_ver!r}, expected={v1_version!r}"
        )
    ldd_text = _read_optional_text(out_path / "v1-ldd.txt")
    if not ldd_text or "not found" in ldd_text:
        raise AssertionError(f"Container {fmt} ldd check failed:\n{ldd_text}")

    probe_v1_declared = _inspect_probe_trace(
        out_path, "v1-declared-deps",
        expected_name=product["name"], expected_version=v1_version,
    )
    probe_v1_vulkan = None
    if (out_path / "v1-with-vulkan-lifecycle.jsonl").is_file() or (out_path / "v1-with-vulkan-exit.txt").is_file():
        probe_v1_vulkan = _inspect_probe_trace(
            out_path, "v1-with-vulkan",
            expected_name=product["name"], expected_version=v1_version,
        )

    v2_ver = _read_optional_text(out_path / "v2-installed-version.txt")
    if v2_ver != v2_version:
        raise AssertionError(
            f"Container {fmt} v2 upgraded version mismatch: actual={v2_ver!r}, expected={v2_version!r}"
        )
    probe_v2 = _inspect_probe_trace(
        out_path, "v2-upgraded",
        expected_name=product["name"], expected_version=v2_version,
    )

    post_remove_status = _read_optional_text(out_path / "post-remove-status.txt")
    if not post_remove_status or post_remove_status == "install ok installed":
        raise AssertionError(f"Container {fmt} package still reported installed after remove: {post_remove_status!r}")
    post_remove_verified = _read_optional_text(out_path / "post-remove-verified.txt")
    if post_remove_verified != "all-files-gone":
        raise AssertionError(
            f"Container {fmt} post-remove file cleanup did not complete: {post_remove_verified!r}"
        )

    image = DEBIAN_CONTAINER_IMAGE if fmt == "deb" else FEDORA_CONTAINER_IMAGE
    if probe_v1_declared["window_open"]:
        run_note = (
            f"xvfb-run opened a window with declared deps alone "
            f"(window_id={probe_v1_declared['window_id'] or 'none'})."
        )
    elif probe_v1_vulkan and probe_v1_vulkan["window_open"]:
        run_note = (
            "xvfb-run logged run-start with declared deps alone but needed Vulkan/Mesa "
            f"installed to reach window-open (window_id={probe_v1_vulkan['window_id'] or 'none'})."
        )
    else:
        tail = (probe_v1_vulkan or probe_v1_declared)["stderr_tail"]
        run_note = (
            "xvfb-run verified binary execution and lifecycle run-start for v1 and v2; "
            f"no window opened under Xvfb (stderr={tail[:160]!r})."
        )

    evidence = [
        f"Container ({image}): verified root refusal without opt-in; installed v1={v1_version} resolving deps from archive; ldd reported zero missing libraries.",
        f"Container ({image}): v1 xvfb-run run-start={product['name']} {v1_version}; {run_note}",
        f"Container ({image}): upgraded to v2={v2_version}, verified metainfo and v2 xvfb-run run-start={v2_version}.",
        f"Container ({image}): removed package (status={post_remove_status!r}) and verified all /usr/bin and /usr/share files are gone.",
    ]
    dpkg_excludes_raw = _read_optional_text(out_path / "dpkg-doc-excludes.txt")
    dpkg_excludes_lines = [line.strip() for line in dpkg_excludes_raw.splitlines() if line.strip()]
    dpkg_excludes_removed = [
        line.strip()
        for line in _read_optional_text(out_path / "dpkg-doc-excludes-removed.txt").splitlines()
        if line.strip()
    ]
    dnf_nodocs_raw = _read_optional_text(out_path / "dnf-nodocs.txt")
    dnf_nodocs_lines = [line.strip() for line in dnf_nodocs_raw.splitlines() if line.strip()]
    dnf_nodocs_removed = [
        line.strip()
        for line in _read_optional_text(out_path / "dnf-nodocs-removed.txt").splitlines()
        if line.strip()
    ]
    if fmt == "deb" and dpkg_excludes_removed:
        detail_suffix = (
            f" ({len(dpkg_excludes_lines)} rule(s): {'; '.join(dpkg_excludes_lines)})"
            if dpkg_excludes_lines
            else ""
        )
        evidence.insert(
            0,
            f"Container ({image}): removed slim-image /usr/share/doc path-exclude from "
            f"{', '.join(dpkg_excludes_removed)}{detail_suffix} before install so all third-party notices in "
            f"/usr/share/doc/{product_file_name(product['name'])}/ are installed and verified.",
        )
    if fmt == "rpm" and dnf_nodocs_removed:
        detail_suffix = (
            f" ({len(dnf_nodocs_lines)} line(s): {'; '.join(dnf_nodocs_lines)})"
            if dnf_nodocs_lines
            else ""
        )
        evidence.insert(
            0,
            f"Container ({image}): removed container-image tsflags=nodocs from "
            f"{', '.join(dnf_nodocs_removed)}{detail_suffix} before install so documentation and third-party notices in "
            f"/usr/share/doc/{product_file_name(product['name'])}/ are installed and verified.",
        )
    summary = {
        "image": image,
        "root_refusal": root_refusal,
        "v1_installed_version": v1_ver,
        "v2_installed_version": v2_ver,
        "post_remove_status": post_remove_status,
        "dpkg_doc_excludes_removed": dpkg_excludes_removed,
        "dpkg_doc_excludes_removed_lines": dpkg_excludes_lines,
        "dnf_nodocs_removed": dnf_nodocs_removed,
        "dnf_nodocs_removed_lines": dnf_nodocs_lines,
        "v1_declared_deps": {k: v for k, v in probe_v1_declared.items() if k != "lifecycle_text"},
        "v1_with_vulkan": (
            {k: v for k, v in probe_v1_vulkan.items() if k != "lifecycle_text"}
            if probe_v1_vulkan is not None
            else None
        ),
        "v2_upgraded": {k: v for k, v in probe_v2.items() if k != "lifecycle_text"},
        "run_note": run_note,
    }
    artifacts = {
        "root-refusal-exit.txt": "1\n",
        "root-refusal-stderr.log": root_refusal['message'] + '\n',
        "root-refusal-stdout.log": "",
        "v1-ldd.txt": ldd_text + "\n",
        "v1-lifecycle.jsonl": (probe_v1_vulkan or probe_v1_declared)["lifecycle_text"],
        "v2-lifecycle.jsonl": probe_v2["lifecycle_text"],
        "container-summary.json": json.dumps(summary, indent=2) + "\n",
    }
    if dpkg_excludes_raw:
        artifacts["dpkg-doc-excludes.txt"] = dpkg_excludes_raw + "\n"
    if dnf_nodocs_raw:
        artifacts["dnf-nodocs.txt"] = dnf_nodocs_raw + "\n"
    return evidence, summary, artifacts


def run_package_container_test(
    fmt,
    v1_pkg,
    v2_pkg,
    *,
    product,
    v1_version,
    v2_version,
    has_icon_1024,
    work_dir,
    license_sentinel=PACKAGE_LICENSE_SENTINEL,
    forbid_gpl=True,
    runner=_run_cmd,
    which=shutil.which,
):
    docker_bin = which("docker")
    if not docker_bin:
        raise AssertionError("Required tool `docker` is not installed on PATH")
    image = DEBIAN_CONTAINER_IMAGE if fmt == "deb" else FEDORA_CONTAINER_IMAGE
    work_path = Path(work_dir).resolve()
    pkgs_dir = work_path / "pkgs"
    out_dir = work_path / "container-out"
    pkgs_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        os.chmod(pkgs_dir, 0o755)
        os.chmod(out_dir, 0o777)

    v1_dest = pkgs_dir / Path(v1_pkg).name
    v2_dest = pkgs_dir / Path(v2_pkg).name
    shutil.copy2(v1_pkg, v1_dest)
    shutil.copy2(v2_pkg, v2_dest)
    if os.name != "nt":
        os.chmod(v1_dest, 0o644)
        os.chmod(v2_dest, 0o644)

    script = build_container_lifecycle_script(fmt)
    uid = os.getuid() if hasattr(os, "getuid") else 0
    gid = os.getgid() if hasattr(os, "getgid") else 0
    cmd = [
        docker_bin, "run", "--rm",
        "-v", f"{pkgs_dir}:/pkgs:ro",
        "-v", f"{out_dir}:/out:rw",
        "-e", f"HOST_UID={uid}",
        "-e", f"HOST_GID={gid}",
        "-e", f"PKG_V1={v1_dest.name}",
        "-e", f"PKG_V2={v2_dest.name}",
        "-e", f"APP_NAME={product_file_name(product['name'])}",
        "-e", f"APP_DISPLAY_NAME={product['name']}",
        "-e", f"APP_ID={product['identifier']}",
        "-e", f"VERSION_V1={v1_version}",
        "-e", f"VERSION_V2={v2_version}",
        "-e", f"HAS_ICON_1024={'1' if has_icon_1024 else '0'}",
        "-e", f"LICENSE_SENTINEL={license_sentinel}",
        "-e", f"FORBID_GPL={'1' if forbid_gpl else '0'}",
    ]
    if fmt == "deb":
        cmd.extend(["-e", "DEBIAN_FRONTEND=noninteractive"])
    cmd.extend([image, "sh", "-c", script])

    started = time.monotonic()
    code, stdout, stderr = runner(cmd, timeout=600)
    elapsed = time.monotonic() - started
    container_log = (
        f"$ docker run --rm ... {image} sh -c <lifecycle-script>\n"
        f"exit={code} elapsed={elapsed:.1f}s\n\n"
        f"--- stdout ---\n{stdout}\n"
        f"--- stderr ---\n{stderr}\n"
    )
    if code != 0:
        tail = (stderr or stdout)[-800:]
        raise AssertionError(
            f"Container lifecycle test in {image} failed (exit {code} after {elapsed:.1f}s): {tail}"
        )
    evidence, summary, artifacts = verify_container_lifecycle_outputs(
        out_dir, fmt=fmt, product=product, v1_version=v1_version, v2_version=v2_version,
    )
    evidence.append(f"Container lifecycle test in {image} completed in {elapsed:.1f}s.")
    artifacts["container.log"] = container_log
    return evidence, summary, artifacts, elapsed


def run_linux_package_case(source, results, arch, target_dir, *, fmt):
    case_name = f"linux-package-{fmt}"
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    extra_files = {}
    status = "FAIL"
    detail = ""
    case_started = time.monotonic()
    try:
        fixture = fixture_paths(source)
        v1_product = fixture["product"]
        v1_version = v1_product["version"]
        v2_version = PACKAGE_UPGRADE_VERSION
        if v2_version == v1_version:
            v2_version = f"{v1_version}.1"
        icon_width = png_width(fixture["icon_abs"])

        with tempfile.TemporaryDirectory(prefix=f"yard-linux-pkg-{fmt}-") as tmp:
            tmp_path = Path(tmp).resolve()
            # v1 comes directly from examples/linux_packaging_fixture/product.toml.
            out_v1 = tmp_path / "out-v1"
            run_v1 = run_xtask_bundle_package(
                source, fmt, out_v1, target_dir, config=fixture["config_rel"]
            )
            stdout_parts.append(f"=== {fmt}-v1-fixture ({v1_version}) ===\n{run_v1['stdout']}")
            stderr_parts.append(f"=== {fmt}-v1-fixture ({v1_version}) ===\n{run_v1['stderr']}")
            if run_v1["lifecycle"]:
                lifecycle_parts.append(run_v1["lifecycle"].rstrip("\n"))
            if run_v1["xtask_log"]:
                xtask_log_parts.append(run_v1["xtask_log"].rstrip("\n"))

            disallowed_v1 = (str(tmp_path), out_v1.name, "icon.png", "metainfo.xml", "LICENSE")
            ev1, pkg_v1, _sha1 = verify_package_bundle_run(
                run_v1,
                fmt=fmt,
                arch=arch,
                product=v1_product,
                config=fixture["config_abs"],
                out_dir=out_v1,
                allowed_config_paths=(fixture["config_rel"], str(fixture["config_abs"])),
                disallowed_markers=disallowed_v1,
                planted_content_markers=fixture_planted_content(),
            )
            checks_lines.extend(f"[v1-fixture] {line}" for line in ev1)

            # v2 is a temporary higher-version copy of the fixture for upgrade verification.
            cfg_v2, v2_product, icon_v2, meta_v2, lic_v2 = prepare_fixture_copy(
                source, tmp_path / "cfg-v2", version_override=v2_version,
            )
            out_v2 = tmp_path / "out-v2"
            run_v2 = run_xtask_bundle_package(source, fmt, out_v2, target_dir, config=cfg_v2)
            stdout_parts.append(f"=== {fmt}-v2-upgrade ({v2_version}) ===\n{run_v2['stdout']}")
            stderr_parts.append(f"=== {fmt}-v2-upgrade ({v2_version}) ===\n{run_v2['stderr']}")
            if run_v2["lifecycle"]:
                lifecycle_parts.append(run_v2["lifecycle"].rstrip("\n"))
            if run_v2["xtask_log"]:
                xtask_log_parts.append(run_v2["xtask_log"].rstrip("\n"))

            disallowed_v2 = (str(tmp_path), out_v2.name, icon_v2.name, meta_v2.name, lic_v2.name)
            ev2, pkg_v2, _sha2 = verify_package_bundle_run(
                run_v2,
                fmt=fmt,
                arch=arch,
                product=v2_product,
                config=cfg_v2,
                out_dir=out_v2,
                allowed_config_paths=(str(cfg_v2), str(cfg_v2.resolve())),
                disallowed_markers=disallowed_v2,
                planted_content_markers=fixture_planted_content(),
            )
            checks_lines.extend(f"[v2-upgrade] {line}" for line in ev2)

            extract_dir = tmp_path / "extracted-v1"
            common_inspect = dict(
                product=v1_product,
                arch=arch,
                icon_width=icon_width,
                extract_dir=extract_dir,
                expected_description=FIXTURE_DESCRIPTION,
                license_sentinel=FIXTURE_LICENSE_SENTINEL,
                forbid_gpl=False,
                expected_comment=FIXTURE_COMMENT,
                expected_categories_value=FIXTURE_CATEGORIES_VALUE,
                file_type_ext=FIXTURE_FILE_TYPE_EXT,
                file_type_mime=FIXTURE_FILE_TYPE_MIME,
                metainfo_expectations=FIXTURE_METAINFO_EXPECTATIONS,
            )
            if fmt == "deb":
                inspect_ev, dep_analysis, inspect_artifacts = verify_deb_package(
                    pkg_v1, expected_maintainer=FIXTURE_MAINTAINER, **common_inspect,
                )
            else:
                inspect_ev, dep_analysis, inspect_artifacts = verify_rpm_package(
                    pkg_v1, expected_license=FIXTURE_LICENSE, **common_inspect,
                )
            checks_lines.extend(f"[inspect] {line}" for line in inspect_ev)
            extra_files.update(inspect_artifacts)

            container_ev, container_summary, container_artifacts, container_elapsed = run_package_container_test(
                fmt,
                pkg_v1,
                pkg_v2,
                product=v1_product,
                v1_version=v1_version,
                v2_version=v2_version,
                has_icon_1024=(icon_width >= 1024),
                work_dir=tmp_path / "container",
                license_sentinel=FIXTURE_LICENSE_SENTINEL,
                forbid_gpl=False,
            )
            checks_lines.extend(f"[container] {line}" for line in container_ev)
            extra_files.update(container_artifacts)

        total_elapsed = time.monotonic() - case_started
        finding_suffix = f" {dep_analysis['yard_finding']}" if dep_analysis["yard_finding"] else ""
        detail = (
            f"Built fixture .{fmt} v1 ({v1_version}, {run_v1['elapsed']:.1f}s) and upgrade v2 ({v2_version}, "
            f"{run_v2['elapsed']:.1f}s), inspected metadata/files/binary-linked deps, and verified "
            f"install/run/upgrade/remove in {container_summary['image']} ({container_elapsed:.1f}s, "
            f"total {total_elapsed:.1f}s): {container_summary['run_note']}{finding_suffix}"
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        case_name,
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
        extra_files=extra_files,
    )


def main(source, results):
    if not is_linux_host():
        print("linux-flatpak: no cases for this host OS; skipping.", flush=True)
        return
    source = Path(source).resolve()
    results = Path(results).resolve()
    results.mkdir(parents=True, exist_ok=True)
    arch = host_arch()
    target_dir = target_dir_for(source)

    build_code, _ = build_xtask(source, results)
    if build_code != 0:
        detail = f"Building xtask failed with exit {build_code}. See build-xtask.log."
        for case in LINUX_CASES:
            write_case(results, case, "FAIL", detail, [detail])
        return

    run_refused_case(source, results, target_dir)
    run_bundle_case(source, results, arch, target_dir)
    run_absent_case(source, results, arch, target_dir)

    work_dir = flatpak_work_base(results) / "yard-flatpak-work"
    shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    flatpak_identifier = "vn.risotech.yard"
    try:
        generated = run_flatpak_manifest_case(source, results, target_dir, work_dir)
        if generated and generated.get("product"):
            flatpak_identifier = generated["product"]["identifier"]
        build_info = run_flatpak_build_run_case(
            source, results, target_dir, work_dir, generated=generated, cleanup_after=False,
        )
        if build_info and build_info.get("identifier"):
            flatpak_identifier = build_info["identifier"]
        run_flatpak_portals_case(source, results, work_dir, build_info=build_info)
    finally:
        try:
            cleanup_flatpak_app(flatpak_identifier)
        except Exception as cleanup_error:
            print(f"linux-flatpak cleanup warning: {cleanup_error}", file=sys.stderr, flush=True)
        shutil.rmtree(work_dir, ignore_errors=True)

    run_linux_package_case(source, results, arch, target_dir, fmt="deb")
    run_linux_package_case(source, results, arch, target_dir, fmt="rpm")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: checks.py <yard-source> <results-dir>")
    main(sys.argv[1], sys.argv[2])

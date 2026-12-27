"""Verify `windows-msix` part A (preview/refusals), part B (pack/sign), and part D (install/run/open/uninstall) checks."""

import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib


XTASK_LIFECYCLE = "info,xtask=debug,yard_build_config=debug"
PACKAGED_APP_LIFECYCLE = "info,yard_app=debug,yard_shell=debug,yard_paths=debug"

NS_FOUNDATION = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
NS_UAP = "http://schemas.microsoft.com/appx/manifest/uap/windows10"
NS_UAP3 = "http://schemas.microsoft.com/appx/manifest/uap/windows10/3"
NS_UAP10 = "http://schemas.microsoft.com/appx/manifest/uap/windows10/10"
NS_RESCAP = (
    "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
)

PREVIEW_STEPS = ("manifest", "assets", "publish")
PACK_SIDELOAD_STEPS = ("build", "manifest", "assets", "pack", "sign", "verify", "publish")
PACK_STORE_STEPS = ("build", "manifest", "assets", "pack", "publish")
LINUX_CASES = ("msix-manifest-preview", "msix-refused")
WINDOWS_CASES = (
    "msix-manifest-preview",
    "msix-refused",
    "msix-pack-sideload",
    "msix-pack-store",
    "msix-altered-refused",
    "msix-install-run",
    "msix-open-url-and-file",
    "msix-uninstall",
)
SIGNING_ENV_VARS = ("WINDOWS_CERTIFICATE", "WINDOWS_CERTIFICATE_PASSWORD")
ALL_STEP_LINES = frozenset((
    *PREVIEW_STEPS,
    *PACK_SIDELOAD_STEPS,
    "stages",
    "icon",
    "bundle",
    "installer",
    "zip",
))
DIAGNOSTIC_ERROR_RE = re.compile(r"^\S+\s+ERROR\s+\[", re.MULTILINE)
DIAGNOSTIC_HEADER_RE = re.compile(
    r"^\S+\s+(?:TRACE|DEBUG|INFO|WARN|ERROR)\s+\[[^\]]*\]\s*"
)
COMPILING_LINE_RE = re.compile(r"^\s*Compiling\s+(\S+)", re.MULTILINE)
ICON_LINE_RE = re.compile(r'^icon\s*=\s*"([^"]+)"\s*$', re.MULTILINE)
FTA_NAME_RE = re.compile(r"^[a-z0-9._-]+$")
SHA256_LINE_RE = re.compile(r"^sha256 ([0-9a-f]{64})$")
THUMBPRINT_RE = re.compile(r"^[0-9A-Fa-f]{40}$")

PLANTED_ICON_NAME = "planted_msix_icon_41829.png"
TEST_IDENTITY = "Contoso.YardMsixPreview"
PLANTED_PUB_TOKEN = "PLANTED_MSIX_PUBLISHER_84721"
PLANTED_ORG_TOKEN = "PLANTED_MSIX_ORG_51903"
TEST_PUBLISHER = f"CN={PLANTED_PUB_TOKEN}, O={PLANTED_ORG_TOKEN}, C=US"
TEST_PUBLISHER_DISPLAY = "Planted Msix Display 73814"
TEST_VERSION = "1.2.3.0"
TEST_FILE_TYPE_NAME = "Yard Preview Note"
TEST_FILE_TYPE_EXTS = ("yardnote", "ynote")
TEST_FILE_TYPE_MIME = "application/x-yardnote"
TEST_URL_SCHEME = "yard"
TEST_URL_OPEN_HOST = "msix-test"
TEST_URL_OPEN_TARGET = f"{TEST_URL_SCHEME}://{TEST_URL_OPEN_HOST}"
PLANTED_FEED_TOKEN = "planted-msix-feed-92417"
COLD_FILE_NAME = "msix-cold-open-61832.yardnote"
WARM_FILE_NAME = "msix-warm-open-73941.yardnote"
UPDATE_CHECK_OBSERVE_SECONDS = 7.0
WINDOW_WAIT_TIMEOUT_SECONDS = 30.0
TRACE_WAIT_TIMEOUT_SECONDS = 25.0
PROCESS_EXIT_TIMEOUT_SECONDS = 15.0
REGISTRATION_WAIT_TIMEOUT_SECONDS = 10.0
UNINSTALL_WAIT_TIMEOUT_SECONDS = 10.0
PREVIEW_COMMENT = "windows-msix-preview-comment-64219"
ZERO_MAJOR_COMMENT = "windows-msix-zero-major-comment-75310"

# Known GPUI close-time errors tracked in scripts/diagnostics.json (YARD#2, YARD#3).
KNOWN_CLOSE_TRACE_ERRORS = (
    ("gpui::window", re.compile(r"handling active status change for window .+: window not found")),
    ("gpui::window", re.compile(r"handling hover status change for window .+: window not found")),
    ("gpui::window", re.compile(r"dispatching input for window .+: window not found")),
    ("gpui_platform_windows::window::registry", re.compile(r"Invalid window handle\. \(0x80070578\)")),
    ("gpui::app", re.compile(r"timed out waiting on app_will_quit")),
)
KNOWN_CLOSE_LOG_ERRORS = (
    (re.compile(r"gpui/src/window\.rs:"), re.compile(r"handling active status change for window .+: window not found")),
    (re.compile(r"gpui/src/window\.rs:"), re.compile(r"handling hover status change for window .+: window not found")),
    (re.compile(r"gpui/src/window\.rs:2518$"), re.compile(r"dispatching input for window .+: window not found")),
    (re.compile(r"gpui_platform_windows/src/window/registry\.rs:153$"), re.compile(r"Invalid window handle\. \(0x80070578\)")),
    (re.compile(r"^gpui::app$"), re.compile(r"timed out waiting on app_will_quit")),
)
DIAGNOSTIC_LOG_LINE_RE = re.compile(r"^\S+\s+(TRACE|DEBUG|INFO|WARN|ERROR)\s+\[([^\]]+)\]\s*(.*)$")

PREVIEW_EXTRA_TOML = (
    f"# {PREVIEW_COMMENT}\n"
    "[[file_types]]\n"
    f'name = "{TEST_FILE_TYPE_NAME}"\n'
    f'extensions = ["{TEST_FILE_TYPE_EXTS[0]}", "{TEST_FILE_TYPE_EXTS[1]}"]\n'
    f'mime_type = "{TEST_FILE_TYPE_MIME}"\n'
    "\n"
    "[release.windows.msix]\n"
    f'identity_name = "{TEST_IDENTITY}"\n'
    f'publisher = "{TEST_PUBLISHER}"\n'
    f'publisher_display_name = "{TEST_PUBLISHER_DISPLAY}"\n'
    f'version = "{TEST_VERSION}"\n'
)

ZERO_MAJOR_EXTRA_TOML = (
    f"# {ZERO_MAJOR_COMMENT}\n"
    "[release.windows.msix]\n"
    f'identity_name = "{TEST_IDENTITY}"\n'
    f'publisher = "{TEST_PUBLISHER}"\n'
    f'publisher_display_name = "{TEST_PUBLISHER_DISPLAY}"\n'
    'version = "0.1.0.0"\n'
)

MANIFEST_FORBIDDEN_TOKENS = (
    "<Package",
    "<Identity",
    "<Properties",
    "<Applications",
    "<Capabilities",
    "Windows.FullTrustApplication",
    "packagedClassicApp",
    "mediumIL",
    "runFullTrust",
    "windows.protocol",
    "windows.fileTypeAssociation",
    '"%1"',
    "&quot;%1&quot;",
)

PLANTED_SECRET_MARKERS = (
    TEST_PUBLISHER,
    PLANTED_PUB_TOKEN,
    PLANTED_ORG_TOKEN,
    TEST_PUBLISHER_DISPLAY,
    TEST_IDENTITY,
    PREVIEW_COMMENT,
    ZERO_MAJOR_COMMENT,
    *MANIFEST_FORBIDDEN_TOKENS,
)

PNG_COLOR_TYPES = {
    0: (1, {1, 2, 4, 8, 16}),
    2: (3, {8, 16}),
    3: (1, {1, 2, 4, 8}),
    4: (2, {8, 16}),
    6: (4, {8, 16}),
}
ADAM7_PASSES = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)


@dataclass(frozen=True)
class RefusalCase:
    label: str
    extra_toml: str
    args: tuple[str, ...]
    expected_format: str
    expected_step: str


COMMON_REFUSAL_CASES = (
    RefusalCase(
        label="missing-table",
        extra_toml="",
        args=(
            "--format", "msix",
            "--msix-profile", "store",
            "--manifest-only",
            "--arch", "x64",
        ),
        expected_format="msix",
        expected_step="config",
    ),
    RefusalCase(
        label="dev-flag",
        extra_toml=PREVIEW_EXTRA_TOML,
        args=(
            "--format", "msix",
            "--msix-profile", "store",
            "--manifest-only",
            "--arch", "x64",
            "--dev",
        ),
        expected_format="msix",
        expected_step="arguments",
    ),
    RefusalCase(
        label="arch-arm64",
        extra_toml=PREVIEW_EXTRA_TOML,
        args=(
            "--format", "msix",
            "--msix-profile", "store",
            "--manifest-only",
            "--arch", "arm64",
        ),
        expected_format="msix",
        expected_step="arguments",
    ),
    RefusalCase(
        label="profile-without-msix",
        extra_toml="",
        args=("--msix-profile", "store"),
        expected_format="inno",
        expected_step="arguments",
    ),
    RefusalCase(
        label="store-zero-major",
        extra_toml=ZERO_MAJOR_EXTRA_TOML,
        args=(
            "--format", "msix",
            "--msix-profile", "store",
            "--manifest-only",
            "--arch", "x64",
        ),
        expected_format="msix",
        expected_step="config",
    ),
)

LINUX_ONLY_REFUSAL_CASES = (
    RefusalCase(
        label="full-msix-without-manifest-only",
        extra_toml=PREVIEW_EXTRA_TOML,
        args=(
            "--format", "msix",
            "--msix-profile", "store",
            "--arch", "x64",
        ),
        expected_format="msix",
        expected_step="arguments",
    ),
)

WINDOWS_ONLY_REFUSAL_CASES = (
    RefusalCase(
        label="sideload-missing-secrets",
        extra_toml=PREVIEW_EXTRA_TOML,
        args=(
            "--format", "msix",
            "--msix-profile", "sideload",
            "--arch", "x64",
        ),
        expected_format="msix",
        expected_step="secrets",
    ),
)

REFUSAL_CASES = (*COMMON_REFUSAL_CASES, *LINUX_ONLY_REFUSAL_CASES)


def refusal_cases_for(system):
    if system == "windows":
        return (*COMMON_REFUSAL_CASES, *WINDOWS_ONLY_REFUSAL_CASES)
    return (*COMMON_REFUSAL_CASES, *LINUX_ONLY_REFUSAL_CASES)


def host_system():
    if os.name == "nt":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(
        f"windows-msix runner checks support Linux and Windows only (got {sys.platform})"
    )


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


def build_pack_extra_toml(update_url=None):
    """Build extra product.toml content with optional top-level `update_url` before any table."""
    if not update_url:
        return PREVIEW_EXTRA_TOML
    return f'update_url = "{update_url}"\n\n{PREVIEW_EXTRA_TOML}'


def prepare_config(source, temp_dir, extra_toml=""):
    yard_dir = Path(source) / "app/yard"
    base_text = (yard_dir / "product.toml").read_text(encoding="utf-8")
    match = ICON_LINE_RE.search(base_text)
    if not match:
        raise ValueError('app/yard/product.toml has no `icon = "..."` entry')
    source_icon = (yard_dir / match.group(1)).resolve()
    if not source_icon.is_file():
        raise FileNotFoundError(f"Missing product icon {source_icon}")
    temp_dir = Path(temp_dir)
    temp_dir.mkdir(parents=True, exist_ok=True)
    icon_copy = temp_dir / PLANTED_ICON_NAME
    shutil.copy2(source_icon, icon_copy)
    rewritten = ICON_LINE_RE.sub(f'icon = "{PLANTED_ICON_NAME}"', base_text, count=1)
    if extra_toml.strip():
        full_text = rewritten.rstrip("\n") + "\n\n" + extra_toml.lstrip("\n")
    else:
        full_text = rewritten.rstrip("\n") + "\n"
    config_path = temp_dir / "product.toml"
    config_path.write_text(full_text, encoding="utf-8")
    return config_path, full_text, icon_copy


def decode_png_dimensions(path):
    """Validate PNG framing, CRCs, zlib decompression, and scanline layout; return (w, h)."""
    data = Path(path).read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} does not start with a valid PNG signature")
    offset = 8
    ihdr = None
    idat_parts = []
    saw_iend = False
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError(f"{path} has a truncated PNG chunk at offset {offset}")
        length = struct.unpack(">I", data[offset : offset + 4])[0]
        chunk_type = data[offset + 4 : offset + 8]
        chunk_end = offset + 8 + length
        crc_end = chunk_end + 4
        if crc_end > len(data):
            raise ValueError(f"{path} has truncated {chunk_type!r} chunk payload")
        payload = data[offset + 8 : chunk_end]
        expected_crc = struct.unpack(">I", data[chunk_end:crc_end])[0]
        actual_crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError(
                f"{path} chunk {chunk_type!r} CRC mismatch ({actual_crc:#x} != {expected_crc:#x})"
            )
        if ihdr is None:
            if chunk_type != b"IHDR" or length != 13:
                raise ValueError(f"{path} first PNG chunk must be 13-byte IHDR")
            ihdr = struct.unpack(">IIBBBBB", payload)
        elif chunk_type == b"IDAT":
            idat_parts.append(payload)
        elif chunk_type == b"IEND":
            if length != 0:
                raise ValueError(f"{path} IEND chunk must be empty")
            saw_iend = True
            offset = crc_end
            break
        offset = crc_end

    if ihdr is None or not saw_iend or not idat_parts:
        raise ValueError(f"{path} is missing IHDR, IDAT, or IEND chunks")
    width, height, bit_depth, color_type, compression, filter_method, interlace = ihdr
    if width <= 0 or height <= 0:
        raise ValueError(f"{path} has invalid dimensions {width}x{height}")
    if compression != 0 or filter_method != 0 or interlace not in (0, 1):
        raise ValueError(f"{path} has unsupported PNG header flags")
    if color_type not in PNG_COLOR_TYPES:
        raise ValueError(f"{path} has unsupported PNG color type {color_type}")
    channels, valid_depths = PNG_COLOR_TYPES[color_type]
    if bit_depth not in valid_depths:
        raise ValueError(f"{path} has invalid bit depth {bit_depth} for color type {color_type}")

    try:
        raw = zlib.decompress(b"".join(idat_parts))
    except zlib.error as error:
        raise ValueError(f"{path} failed PNG zlib decode: {error}") from error

    if interlace == 0:
        stride = 1 + (width * channels * bit_depth + 7) // 8
        expected_len = height * stride
        if len(raw) != expected_len:
            raise ValueError(
                f"{path} decoded PNG length {len(raw)} != expected {expected_len} for {width}x{height}"
            )
        for row in range(height):
            if raw[row * stride] > 4:
                raise ValueError(f"{path} has invalid PNG filter byte on row {row}")
    else:
        expected_len = 0
        for x0, y0, dx, dy in ADAM7_PASSES:
            pw = (width - x0 + dx - 1) // dx if width > x0 else 0
            ph = (height - y0 + dy - 1) // dy if height > y0 else 0
            if pw and ph:
                expected_len += ph * (1 + (pw * channels * bit_depth + 7) // 8)
        if len(raw) != expected_len:
            raise ValueError(
                f"{path} decoded interlaced PNG length {len(raw)} != expected {expected_len}"
            )
    return width, height


def parse_version_quad(version):
    parts = (version or "").split(".")
    if len(parts) != 4:
        return None
    nums = []
    for part in parts:
        if not part.isdigit():
            return None
        value = int(part)
        if not (0 <= value <= 65535):
            return None
        nums.append(value)
    return tuple(nums)


def resolve_manifest_asset(out_dir, rel_path):
    if not rel_path or rel_path.startswith(("/", "\\")) or ":" in rel_path:
        raise AssertionError(f"Logo path must be clean and relative: {rel_path!r}")
    parts = re.split(r"[\\/]", rel_path)
    target = Path(out_dir)
    for part in parts:
        if not part or part in (".", ".."):
            raise AssertionError(f"Logo path must be clean and relative: {rel_path!r}")
        target = target / part
    return target


def _child_ns(node, ns, local):
    return node.find(f"{{{ns}}}{local}")


def _children_ns(node, namespaces, local):
    tags = {f"{{{ns}}}{local}" for ns in namespaces}
    return [child for child in node if child.tag in tags]


def _extension_parameters(ext_node, child_node):
    return ext_node.attrib.get(f"{{{NS_UAP10}}}Parameters") or child_node.attrib.get("Parameters")


def verify_manifest(
    manifest_path,
    out_dir,
    *,
    expected_identity=TEST_IDENTITY,
    expected_publisher=TEST_PUBLISHER,
    expected_publisher_display=TEST_PUBLISHER_DISPLAY,
    expected_version=TEST_VERSION,
    expected_app_name="yard",
    expected_url_scheme="yard",
    expected_file_types=((TEST_FILE_TYPE_NAME, (".yardnote", ".ynote")),),
):
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise AssertionError(f"Missing AppxManifest.xml at {manifest_path}")
    xml_text = manifest_path.read_text(encoding="utf-8-sig")
    if not xml_text.lstrip().lower().startswith('<?xml version="1.0" encoding="utf-8"?>'):
        raise AssertionError("AppxManifest.xml does not start with a UTF-8 XML declaration")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as error:
        raise AssertionError(f"AppxManifest.xml is not well-formed XML: {error}") from error

    if root.tag != f"{{{NS_FOUNDATION}}}Package":
        raise AssertionError(f"Unexpected root element {root.tag!r}")

    identity = _child_ns(root, NS_FOUNDATION, "Identity")
    if identity is None:
        raise AssertionError("Missing Identity element in AppxManifest.xml")
    expected_identity_attrs = {
        "Name": expected_identity,
        "Publisher": expected_publisher,
        "Version": expected_version,
        "ProcessorArchitecture": "x64",
    }
    for key, want in expected_identity_attrs.items():
        actual = identity.attrib.get(key)
        if actual != want:
            raise AssertionError(f"Identity/@{key} = {actual!r}; expected {want!r}")

    props = _child_ns(root, NS_FOUNDATION, "Properties")
    if props is None:
        raise AssertionError("Missing Properties element in AppxManifest.xml")
    display = _child_ns(props, NS_FOUNDATION, "DisplayName")
    if display is None or display.text != expected_app_name:
        raise AssertionError(
            f"Properties/DisplayName = {None if display is None else display.text!r}; "
            f"expected {expected_app_name!r}"
        )
    pub_display = _child_ns(props, NS_FOUNDATION, "PublisherDisplayName")
    if pub_display is None or pub_display.text != expected_publisher_display:
        raise AssertionError(
            f"Properties/PublisherDisplayName = {None if pub_display is None else pub_display.text!r}; "
            f"expected {expected_publisher_display!r}"
        )
    logo_50_node = _child_ns(props, NS_FOUNDATION, "Logo")
    logo_50 = (logo_50_node.text or "").strip() if logo_50_node is not None else ""
    if not logo_50.endswith(".png"):
        raise AssertionError(f"Properties/Logo must be a .png path, got {logo_50!r}")

    deps = _child_ns(root, NS_FOUNDATION, "Dependencies")
    tdf = _child_ns(deps, NS_FOUNDATION, "TargetDeviceFamily") if deps is not None else None
    if tdf is None:
        raise AssertionError("Missing Dependencies/TargetDeviceFamily element")
    if tdf.attrib.get("Name") != "Windows.Desktop":
        raise AssertionError(f"Unexpected TargetDeviceFamily/@Name: {tdf.attrib.get('Name')!r}")
    if tdf.attrib.get("MinVersion") != "10.0.19041.0":
        raise AssertionError(
            f"Unexpected TargetDeviceFamily/@MinVersion: {tdf.attrib.get('MinVersion')!r}"
        )
    max_tested = parse_version_quad(tdf.attrib.get("MaxVersionTested"))
    if max_tested is None or max_tested < (10, 0, 19041, 0):
        raise AssertionError(
            f"Unexpected TargetDeviceFamily/@MaxVersionTested: {tdf.attrib.get('MaxVersionTested')!r}"
        )

    resources = _child_ns(root, NS_FOUNDATION, "Resources")
    lang_nodes = _children_ns(resources, (NS_FOUNDATION,), "Resource") if resources is not None else []
    if len(lang_nodes) != 1 or not (lang_nodes[0].attrib.get("Language") or "").strip():
        raise AssertionError(f"Expected one Resource with Language attribute; got {len(lang_nodes)}")

    apps = _child_ns(root, NS_FOUNDATION, "Applications")
    app = _child_ns(apps, NS_FOUNDATION, "Application") if apps is not None else None
    if app is None:
        raise AssertionError("Missing Applications/Application element")
    if not (app.attrib.get("Id") or "").strip():
        raise AssertionError("Application/@Id must be non-empty")
    if app.attrib.get("Executable") != f"{expected_app_name}.exe":
        raise AssertionError(
            f"Application/@Executable = {app.attrib.get('Executable')!r}; "
            f"expected {expected_app_name + '.exe'!r}"
        )
    if app.attrib.get("EntryPoint") != "Windows.FullTrustApplication":
        raise AssertionError(f"Unexpected Application/@EntryPoint: {app.attrib.get('EntryPoint')!r}")
    if app.attrib.get(f"{{{NS_UAP10}}}RuntimeBehavior") != "packagedClassicApp":
        raise AssertionError(
            f"Unexpected uap10:RuntimeBehavior: {app.attrib.get(f'{{{NS_UAP10}}}RuntimeBehavior')!r}"
        )
    if app.attrib.get(f"{{{NS_UAP10}}}TrustLevel") != "mediumIL":
        raise AssertionError(
            f"Unexpected uap10:TrustLevel: {app.attrib.get(f'{{{NS_UAP10}}}TrustLevel')!r}"
        )

    visual = _child_ns(app, NS_UAP, "VisualElements")
    if visual is None:
        raise AssertionError("Missing uap:VisualElements element")
    if visual.attrib.get("DisplayName") != expected_app_name:
        raise AssertionError(f"Unexpected VisualElements/@DisplayName: {visual.attrib.get('DisplayName')!r}")
    if not (visual.attrib.get("Description") or "").strip():
        raise AssertionError("VisualElements/@Description must be non-empty")
    if not (visual.attrib.get("BackgroundColor") or "").strip():
        raise AssertionError("VisualElements/@BackgroundColor must be non-empty")
    logo_150 = visual.attrib.get("Square150x150Logo", "")
    logo_44 = visual.attrib.get("Square44x44Logo", "")
    if not logo_150.endswith(".png") or not logo_44.endswith(".png"):
        raise AssertionError(f"VisualElements logos must be .png paths: {logo_150!r}, {logo_44!r}")
    if len({logo_50, logo_150, logo_44}) != 3:
        raise AssertionError(f"Logo paths must be distinct: {logo_50!r}, {logo_150!r}, {logo_44!r}")

    for label, rel, expected_px in (
        ("Logo", logo_50, 50),
        ("Square150x150Logo", logo_150, 150),
        ("Square44x44Logo", logo_44, 44),
    ):
        asset_path = resolve_manifest_asset(out_dir, rel)
        if not asset_path.is_file():
            raise AssertionError(f"Missing {label} asset file {asset_path}")
        try:
            dims = decode_png_dimensions(asset_path)
        except ValueError as error:
            raise AssertionError(f"Failed to decode {label} PNG {asset_path}: {error}") from error
        if dims != (expected_px, expected_px):
            raise AssertionError(
                f"{label} ({rel}) decoded at {dims}; expected {(expected_px, expected_px)}"
            )

    extensions = _child_ns(app, NS_FOUNDATION, "Extensions")
    if extensions is None:
        raise AssertionError("Missing Application/Extensions element")
    ext_nodes = _children_ns(extensions, (NS_UAP, NS_UAP3), "Extension")

    proto_exts = [e for e in ext_nodes if e.attrib.get("Category") == "windows.protocol"]
    if len(proto_exts) != 1:
        raise AssertionError(f"Expected 1 windows.protocol extension, found {len(proto_exts)}")
    protos = _children_ns(proto_exts[0], (NS_UAP, NS_UAP3), "Protocol")
    if len(protos) != 1:
        raise AssertionError("Expected Protocol child inside windows.protocol extension")
    if protos[0].attrib.get("Name") != expected_url_scheme:
        raise AssertionError(
            f"Protocol/@Name = {protos[0].attrib.get('Name')!r}; expected {expected_url_scheme!r}"
        )
    proto_params = _extension_parameters(proto_exts[0], protos[0])
    if proto_params != '"%1"':
        raise AssertionError(f'Protocol parameters = {proto_params!r}; expected \'"%1"\'')

    fta_exts = [e for e in ext_nodes if e.attrib.get("Category") == "windows.fileTypeAssociation"]
    if len(fta_exts) != len(expected_file_types):
        raise AssertionError(
            f"Expected {len(expected_file_types)} windows.fileTypeAssociation extensions, found {len(fta_exts)}"
        )
    seen_fta_names = set()
    for ext_node, (want_display, want_exts) in zip(fta_exts, expected_file_types):
        ftas = _children_ns(ext_node, (NS_UAP, NS_UAP3), "FileTypeAssociation")
        if len(ftas) != 1:
            raise AssertionError("Expected FileTypeAssociation child inside extension")
        fta = ftas[0]
        fta_name = fta.attrib.get("Name", "")
        if not FTA_NAME_RE.fullmatch(fta_name) or fta_name in seen_fta_names:
            raise AssertionError(f"Invalid or duplicate FileTypeAssociation/@Name: {fta_name!r}")
        seen_fta_names.add(fta_name)
        fta_params = _extension_parameters(ext_node, fta)
        if fta_params != '"%1"':
            raise AssertionError(f'FileTypeAssociation parameters = {fta_params!r}; expected \'"%1"\'')
        fta_display = _child_ns(fta, NS_UAP, "DisplayName")
        if fta_display is None or fta_display.text != want_display:
            raise AssertionError(
                f"FileTypeAssociation DisplayName = {None if fta_display is None else fta_display.text!r}; "
                f"expected {want_display!r}"
            )
        supported = _child_ns(fta, NS_UAP, "SupportedFileTypes")
        if supported is None:
            raise AssertionError("Missing uap:SupportedFileTypes inside FileTypeAssociation")
        actual_exts = tuple(
            (node.text or "") for node in _children_ns(supported, (NS_UAP, NS_UAP10), "FileType")
        )
        if actual_exts != tuple(want_exts):
            raise AssertionError(
                f"SupportedFileTypes = {actual_exts!r}; expected {tuple(want_exts)!r}"
            )

    caps = _child_ns(root, NS_FOUNDATION, "Capabilities")
    if caps is None:
        raise AssertionError("Missing Capabilities element")
    has_full_trust = any(
        node.attrib.get("Name") == "runFullTrust"
        for node in _children_ns(caps, (NS_RESCAP,), "Capability")
    )
    if not has_full_trust:
        raise AssertionError("Capabilities must include rescap:Capability Name='runFullTrust'")

    return xml_text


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


def _scrub_config_path(text, config):
    result = text
    for candidate in (str(config), Path(config).as_posix()):
        if not candidate:
            continue
        if os.name == "nt":
            result = re.sub(re.escape(candidate), "", result, flags=re.IGNORECASE)
        else:
            result = result.replace(candidate, "")
    return result


def _in_subtree(parents, group_id, root_id):
    current = group_id
    seen = set()
    while current is not None and current not in seen:
        if current == root_id:
            return True
        seen.add(current)
        current = parents.get(current)
    return False


def _assert_no_disallowed_path_text(
    label, text, *, config, disallowed_markers, forbid_slashes=True
):
    scrubbed = _scrub_config_path(text, config)
    tokens = (
        ".toml",
        ".xml",
        ".png",
        ".msix",
        ".exe",
        ".pfx",
        ".bundle-",
        "AppxManifest",
        "xtask-signing-",
        "certificate.pfx",
    )
    if forbid_slashes:
        tokens = ("/", "\\", *tokens)
    for token in tokens:
        if token in scrubbed:
            raise AssertionError(
                f"{label} leaked disallowed path token {token!r} in {text!r}"
            )
    for marker in disallowed_markers:
        if marker and marker in scrubbed:
            raise AssertionError(
                f"{label} leaked disallowed path marker {marker!r} in {text!r}"
            )


def verify_no_disallowed_paths_in_logs(
    records, xtask_log, *, config, icon_path, out_dir, temp_root, bundle_group_id=None
):
    want_config = norm_path(config)
    disallowed_markers = (
        Path(icon_path).name,
        str(icon_path),
        Path(out_dir).name,
        str(out_dir),
        Path(temp_root).name,
        str(temp_root),
    )
    parents = {
        record["id"]: record.get("parent")
        for record in records
        if record.get("kind") == "group-start" and "id" in record
    }

    for record in records:
        kind = record.get("kind")
        if kind == "group-start":
            name = record.get("name", "")
            in_bundle = bundle_group_id is None or _in_subtree(
                parents, record.get("id"), bundle_group_id
            )
            for key, value in record.get("fields", {}).items():
                text = "" if value is None else str(value)
                if (name == "bundle-windows" and key == "config") or (
                    name == "build-config-read" and key == "file"
                ):
                    if norm_path(text) != want_config:
                        raise AssertionError(
                            f"{name}.{key} path {text!r} does not match config {config}"
                        )
                    continue
                _assert_no_disallowed_path_text(
                    f"lifecycle {name}.{key}",
                    text,
                    config=config,
                    disallowed_markers=disallowed_markers,
                    forbid_slashes=in_bundle,
                )
        elif kind == "line":
            in_bundle = bundle_group_id is None or _in_subtree(
                parents, record.get("group"), bundle_group_id
            )
            msg = record.get("message", "")
            if msg:
                _assert_no_disallowed_path_text(
                    "lifecycle event message",
                    str(msg),
                    config=config,
                    disallowed_markers=disallowed_markers,
                    forbid_slashes=in_bundle,
                )
            for key, value in record.get("fields", {}).items():
                if key == "log.file":
                    continue
                _assert_no_disallowed_path_text(
                    f"lifecycle event field {key}",
                    "" if value is None else str(value),
                    config=config,
                    disallowed_markers=disallowed_markers,
                    forbid_slashes=in_bundle,
                )

    for raw_line in xtask_log.splitlines():
        if not raw_line.strip():
            continue
        body = DIAGNOSTIC_HEADER_RE.sub("", raw_line, count=1)
        _assert_no_disallowed_path_text(
            "xtask.log",
            body,
            config=config,
            disallowed_markers=disallowed_markers,
            forbid_slashes=True,
        )


def check_no_text_leaks(streams, forbidden):
    for stream_name, text in streams.items():
        for needle in forbidden:
            if needle and needle in text:
                raise AssertionError(f"Forbidden text leaked into {stream_name}: {needle!r}")


def check_no_secret_leaks(streams, labeled_secrets):
    """Check sensitive values without echoing the secret value into error messages."""
    for stream_name, text in streams.items():
        for label, needle in labeled_secrets:
            if needle and needle in text:
                raise AssertionError(f"Sensitive value ({label}) leaked into {stream_name}")


def scrub_secrets(text, secret_values):
    cleaned = text
    for needle in secret_values:
        if needle:
            cleaned = cleaned.replace(needle, "[REDACTED]")
    return cleaned


def _find_groups(records, name):
    return [
        record
        for record in records
        if record.get("kind") == "group-start" and record.get("name") == name
    ]


def _lines_for_group(records, group_id):
    return [
        record
        for record in records
        if record.get("kind") == "line" and record.get("group") == group_id
    ]


def _lines_in_subtree(records, group_id):
    parents = {
        record["id"]: record.get("parent")
        for record in records
        if record.get("kind") == "group-start" and "id" in record
    }
    return [
        record
        for record in records
        if record.get("kind") == "line"
        and _in_subtree(parents, record.get("group"), group_id)
    ]


def _check_no_errors(records, xtask_log, *, forbid_warn=False):
    bad_levels = ("WARN", "ERROR") if forbid_warn else ("ERROR",)
    bad_lines = [
        record
        for record in records
        if record.get("kind") == "line" and record.get("level") in bad_levels
    ]
    if bad_lines:
        raise AssertionError(f"Unexpected {bad_levels} in xtask lifecycle.jsonl: {bad_lines[:3]}")
    if DIAGNOSTIC_ERROR_RE.search(xtask_log):
        raise AssertionError("Unexpected ERROR line in xtask.log")


def _check_step_order(lines, expected_steps, label):
    pos = -1
    for step in expected_steps:
        try:
            idx = lines.index(step, pos + 1)
        except ValueError as error:
            raise AssertionError(
                f"Expected step {step!r} in {label}; saw {lines!r}"
            ) from error
        pos = idx


def verify_preview(
    result,
    *,
    profile,
    config,
    icon_path,
    out_dir,
    temp_root,
    expected_identity=TEST_IDENTITY,
    expected_publisher=TEST_PUBLISHER,
    expected_publisher_display=TEST_PUBLISHER_DISPLAY,
    expected_version=TEST_VERSION,
    expected_file_types=((TEST_FILE_TYPE_NAME, (".yardnote", ".ynote")),),
    planted_markers=PLANTED_SECRET_MARKERS,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"[{profile}] Expected exit 0 for MSIX preview, got {returncode}: {stderr[-500:]}"
        )

    combined = f"{stdout}\n{stderr}"
    compiling = COMPILING_LINE_RE.findall(combined)
    if compiling:
        raise AssertionError(f"[{profile}] Preview compiled crate(s) {compiling!r}")

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    _check_step_order(stdout_lines, PREVIEW_STEPS, f"{profile} stdout")

    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"[{profile}] Missing preview output directory {out_path}")
    actual_entries = sorted(p.name for p in out_path.iterdir())
    if actual_entries != ["AppxManifest.xml", "Assets"]:
        raise AssertionError(
            f"[{profile}] Unexpected entries in {out_path}: {actual_entries!r}"
        )
    expected_manifest = out_path / "AppxManifest.xml"
    expected_assets = out_path / "Assets"
    if (
        len(stdout_lines) < 2
        or norm_path(stdout_lines[-2]) != norm_path(expected_manifest)
        or norm_path(stdout_lines[-1]) != norm_path(expected_assets)
    ):
        raise AssertionError(
            f"[{profile}] Expected manifest and assets paths at end of stdout; saw {stdout_lines[-4:]!r}"
        )

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError(f"[{profile}] Expected non-empty lifecycle.jsonl")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-windows")
    if len(bundle_groups) != 1:
        raise AssertionError(
            f"[{profile}] Expected one bundle-windows group, found {len(bundle_groups)}"
        )
    group = bundle_groups[0]
    group_fields = group.get("fields", {})
    if group_fields.get("format") != "msix":
        raise AssertionError(
            f"[{profile}] Expected bundle-windows format='msix', got {group_fields!r}"
        )
    if group_fields.get("dev") is not False:
        raise AssertionError(
            f"[{profile}] Expected bundle-windows dev=false, got {group_fields!r}"
        )

    debug_messages = [
        line.get("message", "")
        for line in _lines_for_group(records, group["id"])
        if line.get("level") == "DEBUG"
    ]
    _check_step_order(debug_messages, PREVIEW_STEPS, f"{profile} bundle-windows DEBUG steps")

    verify_no_disallowed_paths_in_logs(
        records,
        xtask_log,
        config=config,
        icon_path=icon_path,
        out_dir=out_dir,
        temp_root=temp_root,
        bundle_group_id=group["id"],
    )
    check_no_text_leaks(
        {
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
        },
        planted_markers,
    )

    xml_text = verify_manifest(
        expected_manifest,
        out_path,
        expected_identity=expected_identity,
        expected_publisher=expected_publisher,
        expected_publisher_display=expected_publisher_display,
        expected_version=expected_version,
        expected_file_types=expected_file_types,
    )
    return (
        xml_text,
        f"exit=0; no compile; manifest + 50/150/44 px logos verified; "
        f"bundle-windows{{format=msix}} steps {list(PREVIEW_STEPS)} logged; zero path or publisher leaks.",
    )


def verify_refusal(
    result,
    *,
    label,
    expected_format,
    expected_step,
    config,
    icon_path,
    out_dir,
    temp_root,
    planted_markers=PLANTED_SECRET_MARKERS,
):
    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode == 0:
        raise AssertionError(f"[{label}] Expected non-zero exit code for refused MSIX request")

    combined = f"{stdout}\n{stderr}"
    compiling = COMPILING_LINE_RE.findall(combined)
    if compiling:
        raise AssertionError(f"[{label}] Refused MSIX request compiled crate(s) {compiling!r}")

    stdout_lines = [line.strip() for line in stdout.splitlines()]
    ran_steps = [line for line in stdout_lines if line in ALL_STEP_LINES]
    if ran_steps:
        raise AssertionError(f"[{label}] Refused MSIX request reached step(s) {ran_steps!r}")

    out_path = Path(out_dir)
    if out_path.exists():
        entries = sorted(p.name for p in out_path.iterdir()) if out_path.is_dir() else ["<file>"]
        raise AssertionError(
            f"[{label}] Refused MSIX request touched output path {out_path} ({entries!r})"
        )

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError(f"[{label}] Expected lifecycle.jsonl records for refusal")
    _check_no_errors(records, xtask_log, forbid_warn=False)

    bundle_groups = _find_groups(records, "bundle-windows")
    if len(bundle_groups) != 1:
        raise AssertionError(
            f"[{label}] Expected one bundle-windows group, found {len(bundle_groups)}"
        )
    group = bundle_groups[0]
    group_fields = group.get("fields", {})
    if group_fields.get("format") != expected_format:
        raise AssertionError(
            f"[{label}] Expected bundle-windows format={expected_format!r}, got {group_fields!r}"
        )

    bundle_lines = _lines_for_group(records, group["id"])
    if not any(
        line.get("level") == "INFO"
        and line.get("fields", {}).get("step") == expected_step
        and line.get("message", "").startswith("refused: ")
        for line in bundle_lines
    ):
        raise AssertionError(
            f"[{label}] Expected INFO step={expected_step!r} `refused: ...` line in bundle-windows; "
            f"saw {bundle_lines!r}"
        )

    verify_no_disallowed_paths_in_logs(
        records,
        xtask_log,
        config=config,
        icon_path=icon_path,
        out_dir=out_dir,
        temp_root=temp_root,
        bundle_group_id=group["id"],
    )
    check_no_text_leaks(
        {
            "stdout": stdout,
            "stderr": stderr,
            "lifecycle.jsonl": lifecycle,
            "xtask.log": xtask_log,
        },
        planted_markers,
    )
    return (
        f"exit={returncode}; no compile; --out untouched; "
        f"bundle-windows{{format={expected_format}}} INFO step={expected_step} refusal (no ERROR); zero leaks."
    )


def find_sdk_tool(names, env=None):
    environ = os.environ if env is None else env
    for name in names:
        found = shutil.which(name, path=environ.get("PATH"))
        if found:
            return Path(found)
    pf86 = environ.get("ProgramFiles(x86)")
    if not pf86:
        return None
    kits_bin = Path(pf86) / "Windows Kits" / "10" / "bin"
    if not kits_bin.is_dir():
        return None
    candidates = []
    for entry in kits_bin.iterdir():
        if not entry.is_dir():
            continue
        parts = entry.name.split(".")
        if not all(part.isdigit() for part in parts):
            continue
        for exe_name in names:
            tool = entry / "x64" / exe_name
            if tool.is_file():
                candidates.append((tuple(int(part) for part in parts), tool))
                break
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[-1][1]


def find_makeappx(env=None):
    return find_sdk_tool(("MakeAppx.exe", "makeappx.exe"), env=env)


def find_signtool(env=None):
    return find_sdk_tool(("signtool.exe", "SignTool.exe"), env=env)


def find_windows_powershell(env=None):
    environ = os.environ if env is None else env
    sys_root = environ.get("SystemRoot")
    if sys_root:
        candidate = (
            Path(sys_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        )
        if candidate.is_file():
            return candidate
    found = shutil.which("powershell.exe", path=environ.get("PATH"))
    return Path(found) if found else None


def run_powershell(script, *, extra_env=None, env=None, json_input=None):
    base_env = dict(os.environ if env is None else env)
    powershell = find_windows_powershell(base_env)
    if powershell is None:
        raise RuntimeError("Windows PowerShell (powershell.exe) was not found")
    for key in list(base_env):
        if key.upper() in ("PSMODULEPATH", "MSIX_TEST_INPUT_JSON"):
            base_env.pop(key, None)
    if extra_env:
        base_env.update(extra_env)
    with tempfile.TemporaryDirectory(prefix="yard-msix-ps-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        script_path = tmp_path / "script.ps1"
        script_path.write_text(script.strip() + "\n", encoding="utf-8-sig")
        if json_input is not None:
            input_path = tmp_path / "input.json"
            input_path.write_text(json.dumps(json_input), encoding="utf-8")
            base_env["MSIX_TEST_INPUT_JSON"] = str(input_path)
        return subprocess.run(
            [
                str(powershell),
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env=base_env,
        )


CREATE_AND_TRUST_CERT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $env:MSIX_TEST_SUBJECT -CertStoreLocation 'Cert:\CurrentUser\My'
$thumb = $cert.Thumbprint
try {
    if ($cert.Subject -cne $env:MSIX_TEST_SUBJECT) {
        throw 'Created certificate subject did not match publisher'
    }
    $pw = ConvertTo-SecureString -String $env:MSIX_TEST_PASSWORD -AsPlainText -Force
    Export-PfxCertificate -Cert $cert -FilePath $env:MSIX_TEST_PFX -Password $pw | Out-Null
    Export-Certificate -Cert $cert -FilePath $env:MSIX_TEST_CER | Out-Null
    Import-Certificate -FilePath $env:MSIX_TEST_CER -CertStoreLocation 'Cert:\LocalMachine\TrustedPeople' | Out-Null
    Import-Certificate -FilePath $env:MSIX_TEST_CER -CertStoreLocation 'Cert:\LocalMachine\Root' | Out-Null
} catch {
    Remove-Item -Path ('Cert:\LocalMachine\TrustedPeople\' + $thumb) -ErrorAction SilentlyContinue
    Remove-Item -Path ('Cert:\LocalMachine\Root\' + $thumb) -ErrorAction SilentlyContinue
    throw
} finally {
    Remove-Item -Path ('Cert:\CurrentUser\My\' + $thumb) -DeleteKey -ErrorAction SilentlyContinue
}
Write-Output ('thumbprint=' + $thumb)
"""

TRUST_PUBLIC_CERT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
    Import-Certificate -FilePath $env:MSIX_TEST_CER -CertStoreLocation 'Cert:\LocalMachine\TrustedPeople' | Out-Null
    Import-Certificate -FilePath $env:MSIX_TEST_CER -CertStoreLocation 'Cert:\LocalMachine\Root' | Out-Null
} catch {
    Remove-Item -Path ('Cert:\LocalMachine\TrustedPeople\' + $env:MSIX_TEST_THUMBPRINT) -ErrorAction SilentlyContinue
    Remove-Item -Path ('Cert:\LocalMachine\Root\' + $env:MSIX_TEST_THUMBPRINT) -ErrorAction SilentlyContinue
    throw
}
"""

REMOVE_CERT_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$thumb = $env:MSIX_TEST_THUMBPRINT
foreach ($store in @('Cert:\CurrentUser\My', 'Cert:\LocalMachine\TrustedPeople', 'Cert:\LocalMachine\Root')) {
    $path = $store + '\' + $thumb
    if (Test-Path -Path $path) {
        if ($store -eq 'Cert:\CurrentUser\My') {
            Remove-Item -Path $path -DeleteKey
        } else {
            Remove-Item -Path $path
        }
    }
    if (Test-Path -Path $path) {
        throw ('Certificate still present in ' + $store)
    }
}
"""

READ_SIGNATURE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$sig = Get-AuthenticodeSignature -LiteralPath $env:MSIX_TEST_FILE
Write-Output ('status=' + $sig.Status)
Write-Output ('type=' + $sig.SignatureType)
$signer = ''
if ($sig.SignerCertificate) { $signer = $sig.SignerCertificate.Thumbprint }
Write-Output ('signer=' + $signer)
"""


def _parse_kv_output(text):
    values = {}
    for line in text.splitlines():
        if "=" in line:
            key, value = line.strip().split("=", 1)
            values[key.strip()] = value.strip()
    return values


def create_and_trust_test_cert(subject, pfx_path, cer_path, password):
    proc = run_powershell(
        CREATE_AND_TRUST_CERT_SCRIPT,
        extra_env={
            "MSIX_TEST_SUBJECT": subject,
            "MSIX_TEST_PASSWORD": password,
            "MSIX_TEST_PFX": str(pfx_path),
            "MSIX_TEST_CER": str(cer_path),
        },
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed to create and trust throwaway MSIX certificate (exit {proc.returncode})"
        )
    parsed = _parse_kv_output(proc.stdout)
    thumbprint = parsed.get("thumbprint", "")
    if not THUMBPRINT_RE.fullmatch(thumbprint):
        raise RuntimeError("PowerShell did not return a valid certificate thumbprint")
    return thumbprint.upper()


def trust_public_cert(cer_path, thumbprint):
    proc = run_powershell(
        TRUST_PUBLIC_CERT_SCRIPT,
        extra_env={
            "MSIX_TEST_CER": str(cer_path),
            "MSIX_TEST_THUMBPRINT": thumbprint,
        },
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed to trust public throwaway certificate (exit {proc.returncode})"
        )


def remove_cert_from_all_stores(thumbprint):
    proc = run_powershell(
        REMOVE_CERT_SCRIPT,
        extra_env={"MSIX_TEST_THUMBPRINT": thumbprint},
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Failed to remove throwaway certificate from runner stores (exit {proc.returncode})"
        )


def read_authenticode_signature(path):
    proc = run_powershell(
        READ_SIGNATURE_SCRIPT,
        extra_env={"MSIX_TEST_FILE": str(path)},
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Get-AuthenticodeSignature failed for {Path(path).name} (exit {proc.returncode})"
        )
    parsed = _parse_kv_output(proc.stdout)
    return {
        "status": parsed.get("status", ""),
        "type": parsed.get("type", ""),
        "signer": parsed.get("signer", "").upper(),
    }


def run_signtool_verify(signtool, path):
    proc = subprocess.run(
        [str(signtool), "verify", "/pa", str(path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode


def signing_folders_in_temp(temp_dir=None):
    root = Path(tempfile.gettempdir() if temp_dir is None else temp_dir)
    if not root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in root.iterdir()
        if entry.name.startswith("xtask-signing-")
    )


def assert_no_signing_temp_folders(temp_dir=None):
    leftover = signing_folders_in_temp(temp_dir)
    if leftover:
        raise AssertionError(
            f"Leftover xtask-signing-* folder(s) in temp directory: {leftover!r}"
        )


def verify_x64_pe(data, label="executable"):
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise AssertionError(f"{label} is not a PE executable (missing MZ header)")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 26 > len(data):
        raise AssertionError(f"{label} has invalid PE header offset {pe_offset:#x}")
    if data[pe_offset : pe_offset + 4] != b"PE\x00\x00":
        raise AssertionError(f"{label} is missing PE signature at {pe_offset:#x}")
    machine = struct.unpack_from("<H", data, pe_offset + 4)[0]
    if machine != 0x8664:
        raise AssertionError(
            f"{label} PE machine is {machine:#06x}; expected x64 (0x8664)"
        )
    opt_magic = struct.unpack_from("<H", data, pe_offset + 24)[0]
    if opt_magic != 0x020B:
        raise AssertionError(
            f"{label} PE optional header magic is {opt_magic:#06x}; expected PE32+ (0x020b)"
        )


def verify_msix_archive(
    msix_path,
    *,
    expect_signed,
    expected_identity=TEST_IDENTITY,
    expected_publisher=TEST_PUBLISHER,
    expected_publisher_display=TEST_PUBLISHER_DISPLAY,
    expected_version=TEST_VERSION,
    expected_app_name="yard",
    expected_url_scheme="yard",
    expected_file_types=((TEST_FILE_TYPE_NAME, (".yardnote", ".ynote")),),
):
    msix_path = Path(msix_path)
    if not msix_path.is_file():
        raise AssertionError(f"Missing MSIX package at {msix_path}")
    try:
        with zipfile.ZipFile(msix_path, "r") as zf:
            norm_map = {name.replace("\\", "/"): name for name in zf.namelist()}
            if any(name.lower().endswith(".pdb") for name in norm_map):
                raise AssertionError("MSIX payload contains a PDB")
            if "AppxManifest.xml" not in norm_map:
                raise AssertionError("MSIX archive is missing AppxManifest.xml")

            has_sig = any(name.lower() == "appxsignature.p7x" for name in norm_map)
            if expect_signed and not has_sig:
                raise AssertionError("Signed MSIX archive is missing AppxSignature.p7x")
            if not expect_signed and has_sig:
                raise AssertionError("Unsigned Store MSIX archive unexpectedly contains AppxSignature.p7x")

            manifest_bytes = zf.read(norm_map["AppxManifest.xml"])
            try:
                root = ET.fromstring(manifest_bytes.decode("utf-8"))
            except (UnicodeDecodeError, ET.ParseError) as error:
                raise AssertionError(
                    f"Packaged AppxManifest.xml is not valid UTF-8 XML: {error}"
                ) from error

            props = _child_ns(root, NS_FOUNDATION, "Properties")
            logo_50_node = _child_ns(props, NS_FOUNDATION, "Logo") if props is not None else None
            logo_50 = (logo_50_node.text or "").strip() if logo_50_node is not None else ""
            apps = _child_ns(root, NS_FOUNDATION, "Applications")
            app = _child_ns(apps, NS_FOUNDATION, "Application") if apps is not None else None
            visual = _child_ns(app, NS_UAP, "VisualElements") if app is not None else None
            logo_150 = (visual.attrib.get("Square150x150Logo", "") if visual is not None else "").strip()
            logo_44 = (visual.attrib.get("Square44x44Logo", "") if visual is not None else "").strip()
            executable = (app.attrib.get("Executable", "") if app is not None else "").strip()

            with tempfile.TemporaryDirectory(prefix="yard-msix-zip-") as tmp:
                tmp_path = Path(tmp)
                extracted_manifest = tmp_path / "AppxManifest.xml"
                extracted_manifest.write_bytes(manifest_bytes)
                for rel_logo in (logo_50, logo_150, logo_44):
                    if not rel_logo:
                        continue
                    target = resolve_manifest_asset(tmp_path, rel_logo)
                    zip_key = rel_logo.replace("\\", "/")
                    if zip_key not in norm_map:
                        raise AssertionError(f"MSIX archive is missing logo entry {zip_key!r}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(zf.read(norm_map[zip_key]))

                xml_text = verify_manifest(
                    extracted_manifest,
                    tmp_path,
                    expected_identity=expected_identity,
                    expected_publisher=expected_publisher,
                    expected_publisher_display=expected_publisher_display,
                    expected_version=expected_version,
                    expected_app_name=expected_app_name,
                    expected_url_scheme=expected_url_scheme,
                    expected_file_types=expected_file_types,
                )

            exe_key = executable.replace("\\", "/")
            if not exe_key or exe_key not in norm_map:
                raise AssertionError(
                    f"Manifest Executable {executable!r} not found in MSIX archive"
                )
            exe_bytes = zf.read(norm_map[exe_key])
            verify_x64_pe(exe_bytes, label=exe_key)
    except zipfile.BadZipFile as error:
        raise AssertionError(f"MSIX package is not a valid ZIP archive: {error}") from error
    return xml_text, executable


def flip_one_byte_in_zip_member(src_msix, dst_msix, member_name):
    raw = bytearray(Path(src_msix).read_bytes())
    target_norm = member_name.replace("\\", "/")
    with zipfile.ZipFile(src_msix, "r") as zf:
        info = next(
            (
                candidate
                for candidate in zf.infolist()
                if candidate.filename.replace("\\", "/") == target_norm
            ),
            None,
        )
        if info is None:
            raise AssertionError(f"Member {member_name!r} not found in {src_msix}")
        if info.compress_size <= 0:
            raise AssertionError(f"Member {member_name!r} has empty payload in {src_msix}")
        header_offset = info.header_offset
    if header_offset + 30 > len(raw) or raw[header_offset : header_offset + 4] != b"PK\x03\x04":
        raise AssertionError(f"Invalid ZIP local file header at offset {header_offset}")
    fname_len, extra_len = struct.unpack_from("<HH", raw, header_offset + 26)
    data_offset = header_offset + 30 + fname_len + extra_len
    if data_offset >= len(raw):
        raise AssertionError(f"Invalid member payload offset {data_offset}")
    raw[data_offset] ^= 0x01
    Path(dst_msix).write_bytes(raw)
    return data_offset


def verify_packed_msix(
    result,
    *,
    profile,
    config,
    icon_path,
    out_dir,
    temp_root,
    signature_info,
    expected_name="yard",
    expected_product_version="0.1.0",
    expected_identity=TEST_IDENTITY,
    expected_publisher=TEST_PUBLISHER,
    expected_publisher_display=TEST_PUBLISHER_DISPLAY,
    expected_version=TEST_VERSION,
    expected_url_scheme="yard",
    expected_file_types=((TEST_FILE_TYPE_NAME, (".yardnote", ".ynote")),),
    expected_thumbprint=None,
    labeled_secrets=(),
    signing_temp_dir=None,
    planted_markers=PLANTED_SECRET_MARKERS,
):
    if profile not in ("sideload", "store"):
        raise ValueError(f"Unsupported MSIX profile {profile!r}")

    stdout = result["stdout"]
    stderr = result["stderr"]
    lifecycle = result["lifecycle"]
    xtask_log = result["xtask_log"]
    returncode = result["returncode"]

    if returncode != 0:
        raise AssertionError(
            f"[{profile}] Expected exit 0 for MSIX pack, got {returncode}. See stderr.log."
        )

    out_path = Path(out_dir)
    if not out_path.is_dir():
        raise AssertionError(f"[{profile}] Missing MSIX output directory {out_path}")
    expected_msix_name = f"{expected_name}-{expected_product_version}-x64.msix"
    symbols = out_path / f"{expected_name}-{expected_product_version}-windows-x86_64-symbols"
    if {p.name for p in out_path.iterdir()} != {expected_msix_name, symbols.name}:
        raise AssertionError(f"[{profile}] Expected only the x64 MSIX and x86_64 symbols folder")
    pdb = symbols / "yard.pdb"
    if (not symbols.is_dir() or [p.name for p in symbols.iterdir()] != [pdb.name]
            or not pdb.is_file() or not pdb.stat().st_size):
        raise AssertionError(f"[{profile}] Expected only a nonempty yard.pdb in the symbols folder")
    msix_path = out_path / expected_msix_name

    stdout_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    expected_steps = PACK_SIDELOAD_STEPS if profile == "sideload" else PACK_STORE_STEPS
    _check_step_order(stdout_lines, expected_steps, f"{profile} stdout")
    if profile == "store":
        for forbidden_step in ("sign", "verify"):
            if forbidden_step in stdout_lines:
                raise AssertionError(
                    f"[store] Unexpected step {forbidden_step!r} in stdout: {stdout_lines!r}"
                )

    if len(stdout_lines) < 3 or norm_path(stdout_lines[-1]) != norm_path(symbols):
        raise AssertionError(f"[{profile}] Expected the symbols folder last in stdout")
    sha_match = SHA256_LINE_RE.fullmatch(stdout_lines[-3])
    if not sha_match:
        raise AssertionError(f"[{profile}] Expected `sha256 <64-hex>` before package path")
    printed_sha = sha_match.group(1)
    if norm_path(stdout_lines[-2]) != norm_path(msix_path):
        raise AssertionError(f"[{profile}] Incorrect printed package path")
    actual_sha = hashlib.sha256(msix_path.read_bytes()).hexdigest()
    if printed_sha != actual_sha:
        raise AssertionError(
            f"[{profile}] Printed SHA-256 {printed_sha} != actual file SHA-256 {actual_sha}"
        )

    records = parse_lifecycle(lifecycle)
    if not records:
        raise AssertionError(f"[{profile}] Expected non-empty lifecycle.jsonl")
    _check_no_errors(records, xtask_log, forbid_warn=True)

    bundle_groups = _find_groups(records, "bundle-windows")
    if len(bundle_groups) != 1:
        raise AssertionError(
            f"[{profile}] Expected one bundle-windows group, found {len(bundle_groups)}"
        )
    group = bundle_groups[0]
    group_fields = group.get("fields", {})
    if group_fields.get("format") != "msix":
        raise AssertionError(
            f"[{profile}] Expected bundle-windows format='msix', got {group_fields!r}"
        )
    if group_fields.get("dev") is not False:
        raise AssertionError(
            f"[{profile}] Expected bundle-windows dev=false, got {group_fields!r}"
        )

    debug_messages = [
        line.get("message", "")
        for line in _lines_in_subtree(records, group["id"])
        if line.get("level") == "DEBUG"
    ]
    _check_step_order(debug_messages, expected_steps, f"{profile} bundle-windows DEBUG steps")
    if profile == "store":
        for forbidden_step in ("sign", "verify"):
            if forbidden_step in debug_messages:
                raise AssertionError(
                    f"[store] Unexpected DEBUG step {forbidden_step!r} in trace: {debug_messages!r}"
                )

    verify_no_disallowed_paths_in_logs(
        records,
        xtask_log,
        config=config,
        icon_path=icon_path,
        out_dir=out_dir,
        temp_root=temp_root,
        bundle_group_id=group["id"],
    )

    streams = {
        "stdout": stdout,
        "stderr": stderr,
        "lifecycle.jsonl": lifecycle,
        "xtask.log": xtask_log,
    }
    check_no_text_leaks(
        streams,
        (*planted_markers, "xtask-signing-", "certificate.pfx", ".pfx"),
    )
    if labeled_secrets:
        check_no_secret_leaks(streams, labeled_secrets)

    assert_no_signing_temp_folders(signing_temp_dir)

    xml_text, executable = verify_msix_archive(
        msix_path,
        expect_signed=(profile == "sideload"),
        expected_identity=expected_identity,
        expected_publisher=expected_publisher,
        expected_publisher_display=expected_publisher_display,
        expected_version=expected_version,
        expected_app_name=expected_name,
        expected_url_scheme=expected_url_scheme,
        expected_file_types=expected_file_types,
    )

    sig_status = signature_info.get("status", "")
    sig_signer = signature_info.get("signer", "").upper()
    if profile == "sideload":
        if not expected_thumbprint:
            raise AssertionError("[sideload] expected_thumbprint is required")
        if sig_status != "Valid":
            raise AssertionError(
                f"[sideload] Expected Get-AuthenticodeSignature status 'Valid', got {sig_status!r}"
            )
        if sig_signer != expected_thumbprint.upper():
            raise AssertionError(
                "[sideload] Get-AuthenticodeSignature signer thumbprint does not match throwaway certificate"
            )
        sig_note = "Authenticode=Valid (thumbprint matched)"
    else:
        if sig_status != "NotSigned":
            raise AssertionError(
                f"[store] Expected Get-AuthenticodeSignature status 'NotSigned', got {sig_status!r}"
            )
        if sig_signer:
            raise AssertionError("[store] Expected no signer certificate on unsigned Store package")
        sig_note = "Authenticode=NotSigned"

    summary = (
        f"exit=0; published {expected_msix_name} ({msix_path.stat().st_size} bytes); "
        f"{symbols.name}/yard.pdb published separately, no PDB in MSIX; "
        f"sha256 verified; {sig_note}; ZIP manifest + x64 PE {executable} + 50/150/44 px logos verified; "
        f"bundle-windows{{format=msix}} steps {list(expected_steps)} logged; "
        "zero secret/path/publisher leaks; no xtask-signing-* temp folder left."
    )
    return xml_text, executable, msix_path, summary


def verify_altered_msix(
    *,
    unaltered_sig,
    unaltered_verify_code,
    altered_sig,
    altered_verify_code,
    expected_thumbprint,
):
    if unaltered_sig.get("status") != "Valid":
        raise AssertionError(
            f"Unaltered signed package is not Valid (got {unaltered_sig.get('status')!r})"
        )
    if unaltered_sig.get("signer", "").upper() != expected_thumbprint.upper():
        raise AssertionError(
            "Unaltered signed package signer thumbprint does not match throwaway certificate"
        )
    if unaltered_verify_code != 0:
        raise AssertionError(
            f"signtool verify /pa failed on unaltered signed package (exit {unaltered_verify_code})"
        )
    if altered_verify_code == 0:
        raise AssertionError("signtool verify /pa accepted 1-byte altered MSIX package")
    altered_status = altered_sig.get("status", "")
    if altered_status in ("", "Valid", "NotSigned"):
        raise AssertionError(
            f"Get-AuthenticodeSignature did not report altered package invalid (status={altered_status!r})"
        )
    return (
        f"Unaltered signed copy passed signtool verify /pa (exit 0) and Get-AuthenticodeSignature (Valid); "
        f"1-byte altered copy rejected by signtool verify /pa (exit {altered_verify_code}) and "
        f"Get-AuthenticodeSignature (status={altered_status})."
    )


def find_x64_pe_for_makeappx(target_dir, env=None):
    environ = os.environ if env is None else env
    xtask_exe = Path(target_dir) / "debug" / "xtask.exe"
    if xtask_exe.is_file():
        return xtask_exe
    sys_root = environ.get("SystemRoot")
    if sys_root:
        fallback = Path(sys_root) / "System32" / "where.exe"
        if fallback.is_file():
            return fallback
    return None


def validate_with_makeappx(makeappx, preview_dir, pe_source, *, executable_name="yard.exe"):
    """Validate AppxManifest.xml and logos using Windows SDK MakeAppx.exe pack (without /nv)."""
    with tempfile.TemporaryDirectory(prefix="yard-msix-makeappx-") as tmp:
        tmp_path = Path(tmp).resolve()
        stage = tmp_path / "stage"
        shutil.copytree(preview_dir, stage)
        shutil.copy2(pe_source, stage / executable_name)
        msix_out = tmp_path / "validated.msix"
        proc = subprocess.run(
            [str(makeappx), "pack", "/o", "/d", str(stage), "/p", str(msix_out)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0 or not msix_out.is_file() or msix_out.stat().st_size == 0:
            raise AssertionError(
                f"MakeAppx.exe pack validation failed (exit {proc.returncode}): {proc.stdout[-800:]}"
            )
        return (
            f"MakeAppx.exe ({makeappx.parent.parent.name}) pack validation (no /nv) passed "
            f"({msix_out.stat().st_size} bytes)."
        )


def validate_with_xmllint(source, manifest_path):
    xmllint = shutil.which("xmllint")
    schema = Path(source) / "tooling/xtask/tests/msix-schemas/AppxManifestSchema.xsd"
    if not xmllint or not schema.is_file():
        return "xmllint or pinned MSIX schemas not available on host; skipped external XSD check."
    proc = subprocess.run(
        [xmllint, "--noout", "--schema", str(schema), str(manifest_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"xmllint schema validation failed (exit {proc.returncode}): {proc.stdout[-800:]}"
        )
    return "xmllint validated AppxManifest.xml against YARD's pinned MSIX XSD schemas."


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
    (results / "build-windows-msix-xtask.log").write_text(proc.stdout, encoding="utf-8")
    return proc.returncode, proc.stdout


def run_xtask_windows(
    source, extra_args, config, out_dir, target_dir, *, extra_env=None, unset_env=()
):
    xtask_log_path = target_dir / "xtask.log"
    lifecycle_path = target_dir / "lifecycle.jsonl"
    offset = xtask_log_path.stat().st_size if xtask_log_path.is_file() else 0
    if lifecycle_path.is_file():
        lifecycle_path.unlink()
    env = {
        **os.environ,
        "CARGO_TERM_COLOR": "never",
        "XTASK_LIFECYCLE": XTASK_LIFECYCLE,
    }
    unset_upper = {key.upper() for key in unset_env}
    for key in list(env):
        if key.upper() in unset_upper:
            env.pop(key, None)
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [
            "cargo",
            "xtask",
            "bundle",
            "windows",
            *extra_args,
            "--config",
            str(config),
            "--out",
            str(out_dir),
        ],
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
    redact_values=(),
):
    directory = Path(results) / name
    directory.mkdir(parents=True, exist_ok=True)
    scrub = lambda text: scrub_secrets(text, redact_values) if redact_values else text
    safe_detail = scrub(detail)
    safe_checks = "\n".join(scrub(line) for line in checks_lines) + "\n"
    (directory / "result.txt").write_text(f"{status}\n{safe_detail}\n", encoding="utf-8")
    (directory / "checks.txt").write_text(safe_checks, encoding="utf-8")
    (directory / "stdout.log").write_text(scrub(stdout), encoding="utf-8")
    (directory / "stderr.log").write_text(scrub(stderr), encoding="utf-8")
    (directory / "lifecycle.jsonl").write_text(scrub(lifecycle), encoding="utf-8")
    (directory / "xtask.log").write_text(scrub(xtask_log), encoding="utf-8")
    for rel_name, content in (extra_files or {}).items():
        (directory / rel_name).write_text(scrub(content), encoding="utf-8")
    print(f"{name}: {status} - {safe_detail}", flush=True)


def run_preview_case(source, results, system, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    extra_files = {}
    try:
        with tempfile.TemporaryDirectory(prefix="yard-msix-preview-") as tmp:
            tmp_path = Path(tmp).resolve()
            config, _, icon_copy = prepare_config(source, tmp_path / "cfg", PREVIEW_EXTRA_TOML)
            makeappx = find_makeappx() if system == "windows" else None
            pe_source = find_x64_pe_for_makeappx(target_dir) if makeappx else None

            for profile in ("store", "sideload"):
                out_dir = tmp_path / f"out-{profile}"
                run = run_xtask_windows(
                    source,
                    (
                        "--format", "msix",
                        "--msix-profile", profile,
                        "--manifest-only",
                        "--arch", "x64",
                    ),
                    config,
                    out_dir,
                    target_dir,
                )
                stdout_parts.append(f"=== {profile} ===\n{run['stdout']}")
                stderr_parts.append(f"=== {profile} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))

                xml_text, summary = verify_preview(
                    run,
                    profile=profile,
                    config=config,
                    icon_path=icon_copy,
                    out_dir=out_dir,
                    temp_root=tmp_path,
                )
                extra_files[f"{profile}-AppxManifest.xml"] = xml_text
                checks_lines.append(f"[{profile}] {summary}")

                if system == "windows":
                    if makeappx and pe_source:
                        note = validate_with_makeappx(makeappx, out_dir, pe_source)
                        checks_lines.append(f"[{profile}] {note}")
                    else:
                        checks_lines.append(
                            f"[{profile}] MakeAppx.exe or x64 PE binary not available on runner image; "
                            "SDK manifest validation left to part B."
                        )
                else:
                    note = validate_with_xmllint(source, out_dir / "AppxManifest.xml")
                    checks_lines.append(f"[{profile}] {note}")

        detail = (
            f"MSIX manifest preview (`store` and `sideload`) passed on {system}: "
            "no compile, valid XML and required fields, 50/150/44 px logos decoded, "
            "bundle-windows{format=msix} steps verified, zero path or publisher leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "msix-manifest-preview",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
        extra_files=extra_files,
    )


def run_refused_case(source, results, system, target_dir):
    stdout_parts, stderr_parts, lifecycle_parts, xtask_log_parts, checks_lines = [], [], [], [], []
    cases = refusal_cases_for(system)
    try:
        for case in cases:
            with tempfile.TemporaryDirectory(prefix=f"yard-msix-refused-{case.label}-") as tmp:
                tmp_path = Path(tmp).resolve()
                config, _, icon_copy = prepare_config(source, tmp_path / "cfg", case.extra_toml)
                out_dir = tmp_path / f"out-{case.label}"
                run = run_xtask_windows(
                    source,
                    case.args,
                    config,
                    out_dir,
                    target_dir,
                    unset_env=SIGNING_ENV_VARS,
                )
                stdout_parts.append(f"=== {case.label} ===\n{run['stdout']}")
                stderr_parts.append(f"=== {case.label} ===\n{run['stderr']}")
                if run["lifecycle"]:
                    lifecycle_parts.append(run["lifecycle"].rstrip("\n"))
                if run["xtask_log"]:
                    xtask_log_parts.append(run["xtask_log"].rstrip("\n"))
                summary = verify_refusal(
                    run,
                    label=case.label,
                    expected_format=case.expected_format,
                    expected_step=case.expected_step,
                    config=config,
                    icon_path=icon_copy,
                    out_dir=out_dir,
                    temp_root=tmp_path,
                )
                checks_lines.append(f"[{case.label}] {summary}")

        detail = (
            f"Refused all {len(cases)} invalid MSIX requests before compiling on {system}, "
            "with --out untouched, INFO refusals only (no ERROR), and zero leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "msix-refused",
        status,
        detail,
        checks_lines,
        stdout="\n".join(stdout_parts),
        stderr="\n".join(stderr_parts),
        lifecycle="\n".join(lifecycle_parts) + ("\n" if lifecycle_parts else ""),
        xtask_log="\n".join(xtask_log_parts) + ("\n" if xtask_log_parts else ""),
    )


def run_pack_sideload_case(
    source,
    results,
    target_dir,
    *,
    shared_tmp,
    config,
    icon_copy,
    extra_planted=(),
):
    checks_lines = []
    extra_files = {}
    run = {"stdout": "", "stderr": "", "lifecycle": "", "xtask_log": ""}
    password = secrets.token_hex(24)
    pfx_b64 = ""
    thumbprint = None
    signed_copy = None
    executable_name = None
    cer_path = shared_tmp / "throwaway-msix.cer"
    pfx_path = shared_tmp / "throwaway-msix.pfx"
    out_dir = shared_tmp / "out-sideload"
    status = "FAIL"
    detail = ""

    try:
        thumbprint = create_and_trust_test_cert(
            TEST_PUBLISHER, pfx_path, cer_path, password
        )
        pfx_b64 = base64.b64encode(pfx_path.read_bytes()).decode("ascii")
        pfx_path.unlink(missing_ok=True)
        checks_lines.append(
            "Created throwaway self-signed code-signing certificate, exported PFX, "
            "trusted public cert in LocalMachine\\TrustedPeople and LocalMachine\\Root, "
            "and removed private cert from CurrentUser\\My."
        )

        run = run_xtask_windows(
            source,
            (
                "--format", "msix",
                "--msix-profile", "sideload",
                "--arch", "x64",
            ),
            config,
            out_dir,
            target_dir,
            extra_env={
                "WINDOWS_CERTIFICATE": pfx_b64,
                "WINDOWS_CERTIFICATE_PASSWORD": password,
            },
        )
        msix_candidate = out_dir / "yard-0.1.0-x64.msix"
        signature_info = (
            read_authenticode_signature(msix_candidate)
            if msix_candidate.is_file()
            else {"status": "", "type": "", "signer": ""}
        )
        labeled_secrets = (
            ("signing password", password),
            ("base64 PFX", pfx_b64),
            ("certificate thumbprint", thumbprint),
            ("certificate thumbprint (lower)", thumbprint.lower()),
        )
        xml_text, executable_name, msix_path, summary = verify_packed_msix(
            run,
            profile="sideload",
            config=config,
            icon_path=icon_copy,
            out_dir=out_dir,
            temp_root=shared_tmp,
            signature_info=signature_info,
            expected_thumbprint=thumbprint,
            labeled_secrets=labeled_secrets,
            planted_markers=(*PLANTED_SECRET_MARKERS, *extra_planted),
        )
        extra_files["AppxManifest.xml"] = xml_text
        checks_lines.append(summary)

        signed_copy = shared_tmp / "signed-package.msix"
        shutil.copy2(msix_path, signed_copy)

        detail = (
            "Packed and signed x64 sideload MSIX: exit 0, one .msix matching printed SHA-256, "
            "Get-AuthenticodeSignature Valid with throwaway thumbprint, ZIP manifest + x64 PE "
            "verified, bundle-windows{format=msix} steps verified, zero leaks, no xtask-signing-* "
            "temp folder left, throwaway cert cleaned up."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
    finally:
        pfx_path.unlink(missing_ok=True)
        if thumbprint:
            try:
                remove_cert_from_all_stores(thumbprint)
                checks_lines.append(
                    "Removed throwaway certificate from CurrentUser\\My, "
                    "LocalMachine\\TrustedPeople, and LocalMachine\\Root (verified absent)."
                )
            except Exception as cleanup_error:
                cleanup_msg = f"Certificate cleanup failed: {cleanup_error}"
                checks_lines.append(f"FAIL: {cleanup_msg}")
                if status == "PASS":
                    status = "FAIL"
                    detail = cleanup_msg
                else:
                    detail = f"{detail}; {cleanup_msg}"

    redact = [password, pfx_b64]
    if thumbprint:
        redact.extend((thumbprint, thumbprint.lower()))
    write_case(
        results,
        "msix-pack-sideload",
        status,
        detail,
        checks_lines,
        stdout=run["stdout"],
        stderr=run["stderr"],
        lifecycle=run["lifecycle"],
        xtask_log=run["xtask_log"],
        extra_files=extra_files,
        redact_values=redact,
    )
    return {
        "signed_msix": signed_copy,
        "cer_path": cer_path if cer_path.is_file() else None,
        "thumbprint": thumbprint,
        "executable": executable_name,
    }


def run_pack_store_case(
    source,
    results,
    target_dir,
    *,
    shared_tmp,
    config,
    icon_copy,
    extra_planted=(),
):
    checks_lines = []
    extra_files = {}
    run = {"stdout": "", "stderr": "", "lifecycle": "", "xtask_log": ""}
    out_dir = shared_tmp / "out-store"

    try:
        run = run_xtask_windows(
            source,
            (
                "--format", "msix",
                "--msix-profile", "store",
                "--arch", "x64",
            ),
            config,
            out_dir,
            target_dir,
            unset_env=SIGNING_ENV_VARS,
        )
        msix_candidate = out_dir / "yard-0.1.0-x64.msix"
        signature_info = (
            read_authenticode_signature(msix_candidate)
            if msix_candidate.is_file()
            else {"status": "", "type": "", "signer": ""}
        )
        xml_text, _, _, summary = verify_packed_msix(
            run,
            profile="store",
            config=config,
            icon_path=icon_copy,
            out_dir=out_dir,
            temp_root=shared_tmp,
            signature_info=signature_info,
            planted_markers=(*PLANTED_SECRET_MARKERS, *extra_planted),
        )
        extra_files["AppxManifest.xml"] = xml_text
        checks_lines.append(summary)
        detail = (
            "Packed x64 Store MSIX with signing secrets unset: exit 0, one unsigned (NotSigned) "
            ".msix matching printed SHA-256, ZIP manifest + x64 PE verified, "
            "bundle-windows{format=msix} steps without sign/verify, zero leaks."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    write_case(
        results,
        "msix-pack-store",
        status,
        detail,
        checks_lines,
        stdout=run["stdout"],
        stderr=run["stderr"],
        lifecycle=run["lifecycle"],
        xtask_log=run["xtask_log"],
        extra_files=extra_files,
    )


def run_altered_refused_case(results, *, shared_tmp, sideload_artifact):
    checks_lines = []
    signed_msix = sideload_artifact.get("signed_msix")
    cer_path = sideload_artifact.get("cer_path")
    thumbprint = sideload_artifact.get("thumbprint")
    executable = sideload_artifact.get("executable")
    trusted = False
    status = "FAIL"
    detail = ""

    try:
        if not (signed_msix and Path(signed_msix).is_file() and cer_path and Path(cer_path).is_file() and thumbprint and executable):
            raise AssertionError(
                "Signed MSIX package unavailable because msix-pack-sideload did not produce one."
            )
        signtool = find_signtool()
        if signtool is None:
            raise AssertionError("signtool.exe was not found on PATH or in Windows Kits SDK")

        trust_public_cert(cer_path, thumbprint)
        trusted = True
        checks_lines.append(
            "Temporarily trusted throwaway public certificate in LocalMachine\\TrustedPeople and LocalMachine\\Root."
        )

        unaltered_copy = shared_tmp / "unaltered-copy.msix"
        altered_copy = shared_tmp / "altered-copy.msix"
        shutil.copy2(signed_msix, unaltered_copy)

        unaltered_sig = read_authenticode_signature(unaltered_copy)
        unaltered_verify_code = run_signtool_verify(signtool, unaltered_copy)

        offset = flip_one_byte_in_zip_member(unaltered_copy, altered_copy, executable)
        orig_bytes = unaltered_copy.read_bytes()
        mod_bytes = altered_copy.read_bytes()
        diff_count = sum(a != b for a, b in zip(orig_bytes, mod_bytes))
        if len(orig_bytes) != len(mod_bytes) or diff_count != 1:
            raise AssertionError(
                f"Expected exact 1-byte tamper in altered copy, observed {diff_count} differing bytes"
            )
        checks_lines.append(
            f"Flipped 1 byte at offset {offset} inside packaged {executable}."
        )

        altered_verify_code = run_signtool_verify(signtool, altered_copy)
        altered_sig = read_authenticode_signature(altered_copy)

        summary = verify_altered_msix(
            unaltered_sig=unaltered_sig,
            unaltered_verify_code=unaltered_verify_code,
            altered_sig=altered_sig,
            altered_verify_code=altered_verify_code,
            expected_thumbprint=thumbprint,
        )
        checks_lines.append(summary)
        detail = summary
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
    finally:
        if trusted and thumbprint:
            try:
                remove_cert_from_all_stores(thumbprint)
                checks_lines.append(
                    "Removed throwaway certificate from CurrentUser\\My, "
                    "LocalMachine\\TrustedPeople, and LocalMachine\\Root (verified absent)."
                )
            except Exception as cleanup_error:
                cleanup_msg = f"Certificate cleanup failed: {cleanup_error}"
                checks_lines.append(f"FAIL: {cleanup_msg}")
                if status == "PASS":
                    status = "FAIL"
                    detail = cleanup_msg
                else:
                    detail = f"{detail}; {cleanup_msg}"

    redact = [thumbprint, thumbprint.lower()] if thumbprint else ()
    write_case(
        results,
        "msix-altered-refused",
        status,
        detail,
        checks_lines,
        redact_values=redact,
    )


class LocalFeedServer:
    """Loopback TCP listener backing an https:// update_url to detect any updater request."""

    def __init__(self, *, host="127.0.0.1", token=PLANTED_FEED_TOKEN):
        self.host = host
        self.token = token
        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._connections = []
        self.port = None

    @property
    def url(self):
        if self.port is None:
            raise RuntimeError("LocalFeedServer has not been started")
        return f"https://{self.host}:{self.port}/{self.token}/latest.json"

    def start(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, 0))
        sock.listen(8)
        sock.settimeout(0.2)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._serve, name="msix-feed-server", daemon=True
        )
        self._thread.start()
        return self

    def _serve(self):
        while not self._stop.is_set():
            try:
                conn, addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(0.5)
                try:
                    peek = conn.recv(64)
                except OSError:
                    peek = b""
                with self._lock:
                    self._connections.append((addr[0], addr[1], len(peek)))
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    def snapshot(self):
        with self._lock:
            return list(self._connections)

    def stop(self):
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, tb):
        self.stop()
        return False


GET_USER_ENV_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$val = [Environment]::GetEnvironmentVariable($env:MSIX_TEST_ENV_NAME, 'User')
$obj = [pscustomobject]@{
    present = ($null -ne $val)
    value = if ($null -ne $val) { [string]$val } else { '' }
}
ConvertTo-Json -InputObject $obj -Compress
"""

SET_USER_ENV_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
if ($env:MSIX_TEST_ENV_REMOVE -eq '1') {
    [Environment]::SetEnvironmentVariable($env:MSIX_TEST_ENV_NAME, $null, 'User')
} else {
    [Environment]::SetEnvironmentVariable($env:MSIX_TEST_ENV_NAME, $env:MSIX_TEST_ENV_VALUE, 'User')
}
"""

ADD_APPX_PACKAGE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-AppxPackage -Path $env:MSIX_TEST_PACKAGE
"""

GET_APPX_PACKAGE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$pkgs = @(Get-AppxPackage -Name $env:MSIX_TEST_IDENTITY)
$rows = @(foreach ($pkg in $pkgs) {
    [pscustomobject]@{
        Name = [string]$pkg.Name
        Version = [string]$pkg.Version
        Architecture = [string]$pkg.Architecture
        PackageFullName = [string]$pkg.PackageFullName
        PackageFamilyName = [string]$pkg.PackageFamilyName
        InstallLocation = [string]$pkg.InstallLocation
        Publisher = [string]$pkg.Publisher
        Status = [string]$pkg.Status
    }
})
ConvertTo-Json -InputObject $rows -Compress -Depth 4
"""

REMOVE_APPX_PACKAGE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$pkgs = @(Get-AppxPackage -Name $env:MSIX_TEST_IDENTITY)
foreach ($pkg in $pkgs) {
    Remove-AppxPackage -Package $pkg.PackageFullName
}
"""

LAUNCH_BY_PACKAGE_ID_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$target = 'shell:AppsFolder\' + $env:MSIX_TEST_PFN + '!App'
Start-Process -FilePath 'explorer.exe' -ArgumentList $target
"""

OPEN_SHELL_TARGET_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Start-Process -FilePath $env:MSIX_TEST_TARGET
"""

INSPECT_PACKAGED_WINDOWS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class MsixWindowProbe {
    delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumWindowsProc proc, IntPtr lParam);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetClassName(IntPtr hWnd, StringBuilder sb, int cap);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int cap);

    public sealed class WindowInfo {
        public long Handle;
        public int ProcessId;
        public string ClassName;
        public string Title;
    }

    public static WindowInfo[] VisibleWindowsForPids(int[] pids) {
        var set = new HashSet<int>(pids);
        var found = new List<WindowInfo>();
        EnumWindows(delegate(IntPtr hWnd, IntPtr lParam) {
            uint owner;
            GetWindowThreadProcessId(hWnd, out owner);
            if (!set.Contains((int)owner) || !IsWindowVisible(hWnd)) return true;
            var cls = new StringBuilder(256);
            GetClassName(hWnd, cls, cls.Capacity);
            var title = new StringBuilder(512);
            GetWindowText(hWnd, title, title.Capacity);
            found.Add(new WindowInfo {
                Handle = hWnd.ToInt64(),
                ProcessId = (int)owner,
                ClassName = cls.ToString(),
                Title = title.ToString()
            });
            return true;
        }, IntPtr.Zero);
        return found.ToArray();
    }
}
'@
$installPrefix = $env:MSIX_TEST_INSTALL_DIR.TrimEnd('\') + '\'
$procRows = @()
$pids = @()
$cimProcs = @(Get-CimInstance Win32_Process -Filter "Name = 'yard.exe'" -ErrorAction SilentlyContinue)
foreach ($p in $cimProcs) {
    $exePath = [string]$p.ExecutablePath
    if ($exePath -and $exePath.StartsWith($installPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        $pidVal = [int]$p.ProcessId
        $pids += $pidVal
        $procRows += [pscustomobject]@{
            pid = $pidVal
            in_install_dir = $true
        }
    }
}
$winRows = @()
if ($pids.Count -gt 0) {
    $visible = [MsixWindowProbe]::VisibleWindowsForPids([int[]]$pids)
    foreach ($w in $visible) {
        $uiaName = ''
        $uiaType = ''
        $uiaWidth = 0
        $uiaHeight = 0
        $uiaOffscreen = $true
        try {
            $el = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$w.Handle)
            if ($null -ne $el) {
                $cur = $el.Current
                $uiaName = [string]$cur.Name
                $uiaType = [string]$cur.ControlType.ProgrammaticName
                $uiaOffscreen = [bool]$cur.IsOffscreen
                $rect = $cur.BoundingRectangle
                if (-not $rect.IsEmpty -and
                    -not [double]::IsNaN($rect.Width) -and -not [double]::IsInfinity($rect.Width) -and
                    -not [double]::IsNaN($rect.Height) -and -not [double]::IsInfinity($rect.Height)) {
                    $uiaWidth = [int]$rect.Width
                    $uiaHeight = [int]$rect.Height
                }
            }
        } catch {
            # Window may still be initializing its UIA provider.
        }
        $winRows += [pscustomobject]@{
            handle = [long]$w.Handle
            pid = [int]$w.ProcessId
            class_name = [string]$w.ClassName
            title = [string]$w.Title
            uia_name = $uiaName
            uia_control_type = $uiaType
            uia_width = $uiaWidth
            uia_height = $uiaHeight
            uia_offscreen = $uiaOffscreen
        }
    }
}
ConvertTo-Json -InputObject ([pscustomobject]@{
    processes = $procRows
    windows = $winRows
}) -Compress -Depth 5
"""

CLOSE_PACKAGED_PROCESSES_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$installPrefix = $env:MSIX_TEST_INSTALL_DIR.TrimEnd('\') + '\'
$cimProcs = @(Get-CimInstance Win32_Process -Filter "Name = 'yard.exe'" -ErrorAction SilentlyContinue)
$closed = @()
foreach ($p in $cimProcs) {
    $exePath = [string]$p.ExecutablePath
    if (-not $exePath -or -not $exePath.StartsWith($installPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        continue
    }
    $pidVal = [int]$p.ProcessId
    $forced = $false
    $exited = $true
    $proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
    if ($null -ne $proc) {
        try {
            if (-not $proc.HasExited) {
                [void]$proc.CloseMainWindow()
                if (-not $proc.WaitForExit(10000)) {
                    $forced = $true
                    $proc.Kill()
                    $exited = [bool]$proc.WaitForExit(5000)
                }
            }
        } finally {
            $proc.Dispose()
        }
    }
    $closed += [pscustomobject]@{
        pid = $pidVal
        forced = $forced
        exited = $exited
    }
}
ConvertTo-Json -InputObject $closed -Compress -Depth 4
"""

INSPECT_REGISTRATIONS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$inputPath = $env:MSIX_TEST_INPUT_JSON
if (-not $inputPath -or -not (Test-Path -LiteralPath $inputPath -PathType Leaf)) {
    throw 'MSIX_TEST_INPUT_JSON input file was not provided'
}
$inputData = ConvertFrom-Json -InputObject ([System.IO.File]::ReadAllText($inputPath, [System.Text.Encoding]::UTF8))
$identity = [string]$inputData.identity
$scheme = [string]$inputData.scheme
$exts = @($inputData.extensions | Where-Object { $_ } | ForEach-Object { [string]$_ })
$fullName = [string]$inputData.package_full_name
$familyName = [string]$inputData.package_family_name
$expectedKeys = @($inputData.expected_keys | Where-Object { $_ } | ForEach-Object { [string]$_ })
$expectedProgids = @($inputData.expected_progids | Where-Object { $_ } | ForEach-Object { [string]$_ })
$expectedProgidSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($ep in $expectedProgids) { [void]$expectedProgidSet.Add($ep) }

$tokens = @($fullName, $familyName, $identity | Where-Object { $_ }) + $expectedProgids
$psMeta = @('PSPath', 'PSParentPath', 'PSChildName', 'PSDrive', 'PSProvider')

function Format-RegPath([string]$Path) {
    $p = $Path -replace '^Microsoft\.PowerShell\.Core\\Registry::', ''
    $p = $p -replace '^Registry::', ''
    $p = $p -replace '^HKEY_CURRENT_USER\\', 'HKCU\'
    $p = $p -replace '^HKCU:\\', 'HKCU\'
    $p = $p -replace '^HKEY_CLASSES_ROOT\\', 'HKCR\'
    $p = $p -replace '^HKCR:\\', 'HKCR\'
    $p = $p -replace '^HKEY_LOCAL_MACHINE\\', 'HKLM\'
    $p = $p -replace '^HKLM:\\', 'HKLM\'
    return $p
}

function To-PsRegPath([string]$DisplayPath) {
    if ($DisplayPath -match '^HKCU\\(.*)$') { return 'Registry::HKEY_CURRENT_USER\' + $Matches[1] }
    if ($DisplayPath -match '^HKCR\\(.*)$') { return 'Registry::HKEY_CLASSES_ROOT\' + $Matches[1] }
    if ($DisplayPath -match '^HKLM\\(.*)$') { return 'Registry::HKEY_LOCAL_MACHINE\' + $Matches[1] }
    return $DisplayPath
}

function Inspect-RegistryKey([string]$RootPath, [string[]]$MatchTokens) {
    $result = [pscustomobject]@{
        exists = $false
        matches = $false
        matched_keys = @()
        appx_progids = @()
        progid_sources = @{}
    }
    if (-not (Test-Path -LiteralPath $RootPath -ErrorAction SilentlyContinue)) { return $result }
    $result.exists = $true
    $progids = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $matchedSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $progidSources = @{}
    $paths = @($RootPath)
    $subkeys = @(Get-ChildItem -LiteralPath $RootPath -Recurse -ErrorAction SilentlyContinue)
    foreach ($sub in $subkeys) {
        if ($null -ne $sub -and $sub.PSPath) { $paths += $sub.PSPath }
    }
    foreach ($k in $paths) {
        $displayKey = Format-RegPath $k
        $leafName = ($displayKey -split '\\')[-1]
        if ($leafName -match '^AppX[0-9a-zA-Z]+$') {
            [void]$progids.Add($leafName)
            if (-not $progidSources.ContainsKey($leafName)) {
                $progidSources[$leafName] = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
            }
            [void]$progidSources[$leafName].Add($displayKey)
        }
        foreach ($tok in $MatchTokens) {
            if ($tok -and $displayKey.IndexOf($tok, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                $result.matches = $true
                [void]$matchedSet.Add($displayKey)
            }
        }
        $props = Get-ItemProperty -LiteralPath $k -ErrorAction SilentlyContinue
        if ($null -eq $props) { continue }
        foreach ($prop in $props.PSObject.Properties) {
            if ($psMeta -contains $prop.Name) { continue }
            $candidates = @([string]$prop.Name)
            if ($prop.Value -is [byte[]]) {
                # Skip binary blobs when scanning for string tokens or ProgIDs.
            } elseif ($prop.Value -is [System.Array]) {
                foreach ($item in $prop.Value) { $candidates += [string]$item }
            } else {
                $candidates += [string]$prop.Value
            }
            foreach ($text in $candidates) {
                if (-not $text) { continue }
                if ($text -match '^AppX[0-9a-zA-Z]+$') {
                    [void]$progids.Add($text)
                    if (-not $progidSources.ContainsKey($text)) {
                        $progidSources[$text] = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
                    }
                    [void]$progidSources[$text].Add($displayKey)
                }
                foreach ($tok in $MatchTokens) {
                    if ($tok -and $text.IndexOf($tok, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                        $result.matches = $true
                        [void]$matchedSet.Add($displayKey)
                    }
                }
            }
        }
    }
    $result.matched_keys = @($matchedSet | Where-Object { $_ } | Sort-Object)
    $result.appx_progids = @($progids | Where-Object { $_ } | Sort-Object)
    $srcOut = @{}
    foreach ($pk in $progidSources.Keys) {
        $srcOut[$pk] = @($progidSources[$pk] | Where-Object { $_ } | Sort-Object)
    }
    $result.progid_sources = $srcOut
    return $result
}

$progidCache = @{}
function Resolve-AppXProgid([string]$ProgidName, [string[]]$MatchTokens) {
    $cacheKey = $ProgidName.ToLowerInvariant()
    if ($progidCache.ContainsKey($cacheKey)) { return $progidCache[$cacheKey] }
    $matched = $expectedProgidSet.Contains($ProgidName)
    $keys = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($displayPath in @('HKCU\Software\Classes\' + $ProgidName, 'HKCR\' + $ProgidName)) {
        $info = Inspect-RegistryKey (To-PsRegPath $displayPath) $MatchTokens
        if ($info.matches) {
            $matched = $true
            [void]$keys.Add($displayPath)
        } elseif ($expectedProgidSet.Contains($ProgidName) -and $info.exists) {
            [void]$keys.Add($displayPath)
        }
    }
    $entry = [pscustomobject]@{
        matches = [bool]$matched
        keys = @($keys | Where-Object { $_ } | Sort-Object)
    }
    $progidCache[$cacheKey] = $entry
    return $entry
}

function Inspect-AssociationLocations([string[]]$CandidatePaths, [string[]]$MatchTokens) {
    $keyExists = $false
    $registered = $false
    $existingSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $matchedKeySet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $matchedProgidSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($displayPath in $CandidatePaths) {
        $base = Inspect-RegistryKey (To-PsRegPath $displayPath) $MatchTokens
        if (-not $base.exists) { continue }
        $keyExists = $true
        [void]$existingSet.Add($displayPath)
        if ($base.matches) {
            $registered = $true
            foreach ($mk in $base.matched_keys) { [void]$matchedKeySet.Add($mk) }
        }
        foreach ($pidName in $base.appx_progids) {
            $progInfo = Resolve-AppXProgid $pidName $MatchTokens
            if ($progInfo.matches) {
                $registered = $true
                [void]$matchedProgidSet.Add($pidName)
                if ($base.progid_sources.ContainsKey($pidName)) {
                    foreach ($src in $base.progid_sources[$pidName]) { [void]$matchedKeySet.Add($src) }
                } else {
                    [void]$matchedKeySet.Add($displayPath)
                }
                foreach ($pk in $progInfo.keys) { [void]$matchedKeySet.Add($pk) }
            }
        }
    }
    return [pscustomobject]@{
        key_exists = [bool]$keyExists
        registered_to_package = [bool]$registered
        existing_keys = @($existingSet | Where-Object { $_ } | Sort-Object)
        matched_keys = @($matchedKeySet | Where-Object { $_ } | Sort-Object)
        matched_progids = @($matchedProgidSet | Where-Object { $_ } | Sort-Object)
    }
}

$pkgObjs = @(Get-AppxPackage -Name $identity)
$pkgs = @($pkgObjs | ForEach-Object { [string]$_.PackageFullName })
$manifestProtoSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$manifestFileTypeSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($pkgObj in $pkgObjs) {
    try {
        $m = $pkgObj | Get-AppxPackageManifest
        if ($null -ne $m) {
            $protoNodes = $m.SelectNodes("//*[local-name()='Extension' and @Category='windows.protocol']//*[local-name()='Protocol']")
            if ($null -ne $protoNodes) {
                foreach ($node in $protoNodes) {
                    if ($null -eq $node) { continue }
                    $nameAttr = $node.GetAttribute('Name')
                    if ($nameAttr) { [void]$manifestProtoSet.Add([string]$nameAttr) }
                }
            }
            $ftNodes = $m.SelectNodes("//*[local-name()='Extension' and @Category='windows.fileTypeAssociation']//*[local-name()='FileType']")
            if ($null -ne $ftNodes) {
                foreach ($node in $ftNodes) {
                    if ($null -eq $node) { continue }
                    $ftVal = ([string]$node.InnerText).Trim()
                    if ($ftVal) { [void]$manifestFileTypeSet.Add($ftVal) }
                }
            }
        }
    } catch {
        # Manifest query can fail while package is being added or removed.
    }
}

$protocolContractKeys = @()
$fileContractKeys = @()
$repoPackageKeys = @()
if ($fullName) {
    foreach ($candidate in @(
        'HKCU\Software\Classes\Extensions\ContractId\Windows.Protocol\PackageId\' + $fullName,
        'HKCR\Extensions\ContractId\Windows.Protocol\PackageId\' + $fullName
    )) {
        if (Test-Path -LiteralPath (To-PsRegPath $candidate) -ErrorAction SilentlyContinue) {
            $protocolContractKeys += $candidate
        }
    }
    foreach ($candidate in @(
        'HKCU\Software\Classes\Extensions\ContractId\Windows.File\PackageId\' + $fullName,
        'HKCR\Extensions\ContractId\Windows.File\PackageId\' + $fullName
    )) {
        if (Test-Path -LiteralPath (To-PsRegPath $candidate) -ErrorAction SilentlyContinue) {
            $fileContractKeys += $candidate
        }
    }
    foreach ($candidate in @(
        'HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages\' + $fullName,
        'HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Packages\' + $fullName,
        'HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Packages\' + $fullName
    )) {
        if (Test-Path -LiteralPath (To-PsRegPath $candidate) -ErrorAction SilentlyContinue) {
            $repoPackageKeys += $candidate
        }
    }
}

$schemeCandidates = @(
    'HKCU\Software\Classes\' + $scheme,
    'HKCR\' + $scheme,
    'HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Extensions\windows.protocol\' + $scheme,
    'HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Extensions\windows.protocol\' + $scheme,
    'HKCU\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\' + $scheme
)
$schemeInfo = Inspect-AssociationLocations $schemeCandidates $tokens

$extMap = @{}
foreach ($ext in $exts) {
    $extCandidates = @(
        'HKCU\Software\Classes\' + $ext,
        'HKCR\' + $ext,
        'HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Extensions\windows.fileTypeAssociation\' + $ext,
        'HKCR\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\PackageRepository\Extensions\windows.fileTypeAssociation\' + $ext,
        'HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\' + $ext
    )
    $extMap[$ext] = Inspect-AssociationLocations $extCandidates $tokens
}

$staleProgidSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$staleProgidKeySet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$appxTokens = @($fullName, $familyName | Where-Object { $_ }) + $expectedProgids
if ($appxTokens.Count -gt 0 -and (Test-Path -LiteralPath 'HKCU:\Software\Classes' -ErrorAction SilentlyContinue)) {
    $appxKeys = @(Get-ChildItem -LiteralPath 'HKCU:\Software\Classes' -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -like 'AppX*' })
    foreach ($k in $appxKeys) {
        $pidName = [string]$k.PSChildName
        $displayKey = 'HKCU\Software\Classes\' + $pidName
        if ($expectedProgidSet.Contains($pidName)) {
            [void]$staleProgidSet.Add($pidName)
            [void]$staleProgidKeySet.Add($displayKey)
            continue
        }
        $info = Inspect-RegistryKey $k.PSPath $appxTokens
        if ($info.matches) {
            [void]$staleProgidSet.Add($pidName)
            [void]$staleProgidKeySet.Add($displayKey)
        }
    }
}
foreach ($ep in $expectedProgids) {
    foreach ($displayKey in @('HKCU\Software\Classes\' + $ep, 'HKCR\' + $ep)) {
        if (Test-Path -LiteralPath (To-PsRegPath $displayKey) -ErrorAction SilentlyContinue) {
            [void]$staleProgidSet.Add($ep)
            [void]$staleProgidKeySet.Add($displayKey)
        }
    }
}

$reprobed = @(foreach ($ek in $expectedKeys) {
    $info = Inspect-RegistryKey (To-PsRegPath $ek) $tokens
    $reprobedProgids = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($pidName in $info.appx_progids) {
        $progInfo = Resolve-AppXProgid $pidName $tokens
        if ($progInfo.matches) {
            [void]$reprobedProgids.Add($pidName)
        }
    }
    [pscustomobject]@{
        key = $ek
        exists = [bool]$info.exists
        matches = [bool]$info.matches
        matched_progids = @($reprobedProgids | Where-Object { $_ } | Sort-Object)
    }
})

ConvertTo-Json -InputObject ([pscustomobject]@{
    packages = $pkgs
    manifest_protocols = @($manifestProtoSet | Where-Object { $_ } | Sort-Object)
    manifest_file_types = @($manifestFileTypeSet | Where-Object { $_ } | Sort-Object)
    protocol_contract_exists = ($protocolContractKeys.Count -gt 0)
    protocol_contract_keys = @($protocolContractKeys | Sort-Object)
    file_contract_exists = ($fileContractKeys.Count -gt 0)
    file_contract_keys = @($fileContractKeys | Sort-Object)
    repo_package_key_exists = ($repoPackageKeys.Count -gt 0)
    repo_package_keys = @($repoPackageKeys | Sort-Object)
    scheme = $schemeInfo
    extensions = $extMap
    appx_progids_for_package = @($staleProgidSet | Where-Object { $_ } | Sort-Object)
    appx_progid_keys = @($staleProgidKeySet | Where-Object { $_ } | Sort-Object)
    reprobed_keys = $reprobed
}) -Compress -Depth 8
"""


def _parse_json_output(text, label):
    cleaned = (text or "").strip()
    if not cleaned:
        raise RuntimeError(f"{label} returned empty output")
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"{label} returned invalid JSON: {error}") from error


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def get_user_env(name):
    proc = run_powershell(GET_USER_ENV_SCRIPT, extra_env={"MSIX_TEST_ENV_NAME": name})
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to read User environment variable {name} (exit {proc.returncode})")
    data = _parse_json_output(proc.stdout, f"get_user_env({name})")
    return data["value"] if data.get("present") else None


def set_user_env(name, value):
    extra_env = {
        "MSIX_TEST_ENV_NAME": name,
        "MSIX_TEST_ENV_REMOVE": "1" if value is None else "0",
        "MSIX_TEST_ENV_VALUE": "" if value is None else str(value),
    }
    proc = run_powershell(SET_USER_ENV_SCRIPT, extra_env=extra_env)
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to update User environment variable {name} (exit {proc.returncode})")


def add_appx_package(msix_path):
    proc = run_powershell(
        ADD_APPX_PACKAGE_SCRIPT,
        extra_env={"MSIX_TEST_PACKAGE": str(msix_path)},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-600:]
        raise RuntimeError(f"Add-AppxPackage failed (exit {proc.returncode}): {detail}")


def get_appx_packages(identity_name=TEST_IDENTITY):
    proc = run_powershell(
        GET_APPX_PACKAGE_SCRIPT,
        extra_env={"MSIX_TEST_IDENTITY": identity_name},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Get-AppxPackage failed (exit {proc.returncode}): {detail}")
    return _as_list(_parse_json_output(proc.stdout, "Get-AppxPackage"))


def remove_appx_packages(identity_name=TEST_IDENTITY):
    proc = run_powershell(
        REMOVE_APPX_PACKAGE_SCRIPT,
        extra_env={"MSIX_TEST_IDENTITY": identity_name},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Remove-AppxPackage failed (exit {proc.returncode}): {detail}")


def launch_packaged_app(package_family_name):
    proc = run_powershell(
        LAUNCH_BY_PACKAGE_ID_SCRIPT,
        extra_env={"MSIX_TEST_PFN": package_family_name},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(
            f"Launching shell:AppsFolder\\{package_family_name}!App failed (exit {proc.returncode}): {detail}"
        )


def open_shell_target(target):
    proc = run_powershell(
        OPEN_SHELL_TARGET_SCRIPT,
        extra_env={"MSIX_TEST_TARGET": str(target)},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Shell open failed (exit {proc.returncode}): {detail}")


def inspect_packaged_windows(install_location):
    proc = run_powershell(
        INSPECT_PACKAGED_WINDOWS_SCRIPT,
        extra_env={"MSIX_TEST_INSTALL_DIR": str(install_location)},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Packaged window inspection failed (exit {proc.returncode}): {detail}")
    data = _parse_json_output(proc.stdout, "inspect_packaged_windows")
    return {
        "processes": _as_list(data.get("processes")),
        "windows": _as_list(data.get("windows")),
    }


def close_packaged_processes(install_location):
    proc = run_powershell(
        CLOSE_PACKAGED_PROCESSES_SCRIPT,
        extra_env={"MSIX_TEST_INSTALL_DIR": str(install_location)},
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Closing packaged process(es) failed (exit {proc.returncode}): {detail}")
    return _as_list(_parse_json_output(proc.stdout, "close_packaged_processes"))


def _normalize_association_entry(entry):
    if not isinstance(entry, dict):
        return {
            "key_exists": False,
            "registered_to_package": False,
            "existing_keys": [],
            "matched_keys": [],
            "matched_progids": [],
        }
    return {
        "key_exists": bool(entry.get("key_exists")),
        "registered_to_package": bool(entry.get("registered_to_package")),
        "existing_keys": [str(k) for k in _as_list(entry.get("existing_keys")) if k],
        "matched_keys": [str(k) for k in _as_list(entry.get("matched_keys")) if k],
        "matched_progids": [str(p) for p in _as_list(entry.get("matched_progids")) if p],
    }


def _normalize_registration_data(data):
    data = dict(data or {})
    for field in (
        "packages",
        "manifest_protocols",
        "manifest_file_types",
        "protocol_contract_keys",
        "file_contract_keys",
        "repo_package_keys",
        "appx_progids_for_package",
        "appx_progid_keys",
    ):
        data[field] = [str(v) for v in _as_list(data.get(field)) if v]
    data["protocol_contract_exists"] = bool(
        data.get("protocol_contract_exists") or data["protocol_contract_keys"]
    )
    data["file_contract_exists"] = bool(
        data.get("file_contract_exists") or data["file_contract_keys"]
    )
    data["repo_package_key_exists"] = bool(
        data.get("repo_package_key_exists") or data["repo_package_keys"]
    )
    data["scheme"] = _normalize_association_entry(data.get("scheme"))
    raw_exts = data.get("extensions")
    if isinstance(raw_exts, dict):
        data["extensions"] = {
            str(ext): _normalize_association_entry(info) for ext, info in raw_exts.items()
        }
    else:
        data["extensions"] = {}
    reprobed = []
    for entry in _as_list(data.get("reprobed_keys")):
        if not isinstance(entry, dict):
            continue
        reprobed.append({
            "key": str(entry.get("key", "")),
            "exists": bool(entry.get("exists")),
            "matches": bool(entry.get("matches")),
            "matched_progids": [str(p) for p in _as_list(entry.get("matched_progids")) if p],
        })
    data["reprobed_keys"] = reprobed
    return data


def inspect_registrations(
    identity_name=TEST_IDENTITY,
    *,
    scheme=TEST_URL_SCHEME,
    extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
    package_full_name="",
    package_family_name="",
    expected_keys=(),
    expected_progids=(),
):
    payload = {
        "identity": identity_name,
        "scheme": scheme,
        "extensions": list(extensions),
        "package_full_name": package_full_name or "",
        "package_family_name": package_family_name or "",
        "expected_keys": list(expected_keys),
        "expected_progids": list(expected_progids),
    }
    proc = run_powershell(INSPECT_REGISTRATIONS_SCRIPT, json_input=payload)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        raise RuntimeError(f"Registration inspection failed (exit {proc.returncode}): {detail}")
    return _normalize_registration_data(_parse_json_output(proc.stdout, "inspect_registrations"))


def verify_installed_package(
    packages,
    *,
    expected_identity=TEST_IDENTITY,
    expected_version=TEST_VERSION,
    expected_publisher=TEST_PUBLISHER,
):
    if len(packages) != 1:
        raise AssertionError(
            f"Expected 1 installed AppxPackage for {expected_identity!r}, found {len(packages)}"
        )
    pkg = packages[0]
    if pkg.get("Name") != expected_identity:
        raise AssertionError(
            f"Installed package Name = {pkg.get('Name')!r}; expected {expected_identity!r}"
        )
    if pkg.get("Version") != expected_version:
        raise AssertionError(
            f"Installed package Version = {pkg.get('Version')!r}; expected {expected_version!r}"
        )
    arch = str(pkg.get("Architecture", "")).lower()
    if arch != "x64":
        raise AssertionError(f"Installed package Architecture = {pkg.get('Architecture')!r}; expected 'X64'")
    if pkg.get("Publisher") and pkg.get("Publisher") != expected_publisher:
        raise AssertionError("Installed package Publisher does not match expected test publisher")
    for field in ("PackageFullName", "PackageFamilyName", "InstallLocation"):
        if not (pkg.get(field) or "").strip():
            raise AssertionError(f"Installed package is missing {field}")
    return {
        "name": pkg["Name"],
        "version": pkg["Version"],
        "architecture": pkg["Architecture"],
        "package_full_name": pkg["PackageFullName"],
        "package_family_name": pkg["PackageFamilyName"],
        "install_location": pkg["InstallLocation"],
    }


def snapshot_directory(root):
    root = Path(root)
    if not root.is_dir():
        raise AssertionError(f"Expected directory to snapshot at {root}")
    entries = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        stat = path.stat()
        if path.is_dir():
            entries[rel] = ("dir", 0, 0)
        else:
            entries[rel] = ("file", stat.st_size, stat.st_mtime_ns)
    return entries


def verify_install_location_unchanged(before, after):
    if before == after:
        return len(after)
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(
        key for key in (set(before) & set(after)) if before[key] != after[key]
    )
    raise AssertionError(
        "InstallLocation changed during packaged run: "
        f"added={added[:5]!r}, removed={removed[:5]!r}, changed={changed[:5]!r}"
    )


def package_local_cache_dir(package_family_name, env=None):
    environ = os.environ if env is None else env
    local_app_data = (environ.get("LOCALAPPDATA") or "").strip()
    if not local_app_data:
        raise RuntimeError("LOCALAPPDATA environment variable is not set")
    return Path(local_app_data) / "Packages" / package_family_name / "LocalCache"


def verify_redirected_package_data(local_cache, install_location, *, app_name="yard"):
    local_cache = Path(local_cache)
    install_norm = norm_path(install_location)
    cache_norm = norm_path(local_cache)
    if cache_norm == install_norm or cache_norm.startswith(install_norm + os.sep):
        raise AssertionError("Redirected package LocalCache is unexpectedly inside InstallLocation")
    if not local_cache.is_dir():
        raise AssertionError("Packaged app did not create its redirected LocalCache directory")

    local_app = local_cache / "Local" / app_name
    roaming_app = local_cache / "Roaming" / app_name
    lifecycle_path = local_app / "logs" / "lifecycle.jsonl"
    diagnostic_path = local_app / "logs" / f"{app_name}.log"
    if not lifecycle_path.is_file() or lifecycle_path.stat().st_size == 0:
        raise AssertionError("Missing non-empty lifecycle.jsonl in redirected LocalCache\\Local\\yard\\logs")
    if not diagnostic_path.is_file() or diagnostic_path.stat().st_size == 0:
        raise AssertionError("Missing non-empty yard.log in redirected LocalCache\\Local\\yard\\logs")

    data_files = []
    for sub in (local_app, roaming_app):
        if not sub.is_dir():
            continue
        for entry in sorted(sub.rglob("*")):
            if not entry.is_file():
                continue
            rel = entry.relative_to(local_cache).as_posix()
            if rel.startswith(f"Local/{app_name}/logs/"):
                continue
            data_files.append(rel)
    if not data_files:
        raise AssertionError(
            "Expected settings/data files in redirected package LocalCache (Local\\yard or Roaming\\yard), found none"
        )
    return {
        "lifecycle_path": lifecycle_path,
        "diagnostic_path": diagnostic_path,
        "data_files": data_files,
    }


def _is_known_close_trace_error(target, message, *, after_close):
    if not after_close:
        return False
    return any(
        target == known_target and pattern.fullmatch(message)
        for known_target, pattern in KNOWN_CLOSE_TRACE_ERRORS
    )


def _is_known_close_log_error(source_target, message, *, has_close_phase):
    if not has_close_phase:
        return False
    return any(
        source_pat.search(source_target) and msg_pat.fullmatch(message)
        for source_pat, msg_pat in KNOWN_CLOSE_LOG_ERRORS
    )


def check_packaged_run_errors(records, yard_log_text, *, label="packaged run"):
    saw_close = False
    unexpected_trace = []
    for record in records:
        kind = record.get("kind")
        if kind == "group-start" and record.get("name") in ("window-close", "app-shutdown"):
            saw_close = True
        elif kind == "line" and record.get("level") == "ERROR":
            target = str(record.get("target", ""))
            message = str(record.get("message", ""))
            if not _is_known_close_trace_error(target, message, after_close=saw_close):
                unexpected_trace.append(f"[{target}] {message}")
    if unexpected_trace:
        raise AssertionError(
            f"[{label}] Unexpected ERROR line(s) in lifecycle.jsonl: {unexpected_trace[:3]}"
        )

    unexpected_log = []
    for raw in yard_log_text.splitlines():
        match = DIAGNOSTIC_LOG_LINE_RE.match(raw)
        if not match or match.group(1) != "ERROR":
            continue
        source_target, message = match.group(2), match.group(3)
        if not _is_known_close_log_error(source_target, message, has_close_phase=saw_close):
            unexpected_log.append(f"[{source_target}] {message}")
    if unexpected_log:
        raise AssertionError(
            f"[{label}] Unexpected ERROR line(s) in yard.log: {unexpected_log[:3]}"
        )


def verify_packaged_startup_trace(
    lifecycle_text,
    yard_log_text,
    *,
    forbidden_markers=(),
    require_platform_paths=True,
    label="msix-install-run",
):
    records = parse_lifecycle(lifecycle_text)
    if not records:
        raise AssertionError(f"[{label}] Expected non-empty lifecycle.jsonl from packaged app")

    check_packaged_run_errors(records, yard_log_text, label=label)

    app_init_groups = _find_groups(records, "app-init")
    if len(app_init_groups) != 1:
        raise AssertionError(
            f"[{label}] Expected 1 app-init group, found {len(app_init_groups)}"
        )
    app_init_id = app_init_groups[0]["id"]
    init_lines = _lines_for_group(records, app_init_id)

    startup_lines = [
        line
        for line in init_lines
        if str(line.get("target", "")).startswith("yard_app")
        and isinstance(line.get("fields"), dict)
        and "packaged" in line["fields"]
        and "updates" in line["fields"]
    ]
    if len(startup_lines) != 1:
        raise AssertionError(
            f"[{label}] Expected 1 yard_app startup line with packaged & updates in app-init; found {len(startup_lines)}"
        )
    startup_fields = startup_lines[0]["fields"]
    if startup_fields.get("packaged") is not True or startup_fields.get("updates") != "off":
        raise AssertionError(
            f"[{label}] Expected packaged=true and updates='off', got {startup_fields!r}"
        )
    extra_keys = set(startup_fields) - {"packaged", "updates"}
    if extra_keys:
        raise AssertionError(
            f"[{label}] Unexpected extra fields on packaged startup line: {sorted(extra_keys)!r}"
        )

    if _find_groups(records, "update-check"):
        raise AssertionError(f"[{label}] Unexpected update-check group in packaged app trace")

    init_messages = [str(line.get("message", "")) for line in init_lines]
    if "app identity set" in init_messages:
        raise AssertionError(f"[{label}] Packaged app unexpectedly called set_app_identity")
    if "set the system autostart backend" in init_messages:
        raise AssertionError(f"[{label}] Packaged app unexpectedly set the system autostart backend")
    if "set the unavailable autostart backend" not in init_messages:
        raise AssertionError(f"[{label}] Expected unavailable autostart backend line in app-init")

    if not _find_groups(records, "window-open"):
        raise AssertionError(f"[{label}] Expected window-open group in packaged app trace")

    if require_platform_paths:
        paths_groups = _find_groups(records, "paths-resolve")
        if not paths_groups:
            raise AssertionError(f"[{label}] Expected paths-resolve group in packaged app trace")
        resolved = [
            line
            for line in _lines_for_group(records, paths_groups[0]["id"])
            if line.get("message") == "resolved"
        ]
        if not resolved or resolved[0].get("fields", {}).get("origin") != "Platform":
            raise AssertionError(
                f"[{label}] Expected paths-resolve origin='Platform' (redirected LocalAppData); saw {resolved!r}"
            )

    if forbidden_markers:
        check_no_text_leaks(
            {"lifecycle.jsonl": lifecycle_text, "yard.log": yard_log_text},
            forbidden_markers,
        )

    return records


def _groups_in_subtree(records, root_id, name=None):
    parents = {
        record["id"]: record.get("parent")
        for record in records
        if record.get("kind") == "group-start" and "id" in record
    }
    return [
        record
        for record in records
        if record.get("kind") == "group-start"
        and _in_subtree(parents, record.get("id"), root_id)
        and (name is None or record.get("name") == name)
    ]


def verify_open_url_and_file_traces(
    session1_trace,
    session1_log,
    session2_trace,
    session2_log,
    *,
    expected_scheme=TEST_URL_SCHEME,
    cold_url_host=TEST_URL_OPEN_HOST,
    cold_file_name=COLD_FILE_NAME,
    warm_file_name=WARM_FILE_NAME,
    forbidden_markers=(),
):
    """Verify cold URL + warm URL + warm file (session 1) and cold file (session 2) traces."""
    leak_markers = (
        cold_url_host,
        cold_file_name,
        warm_file_name,
        Path(cold_file_name).stem,
        Path(warm_file_name).stem,
        *forbidden_markers,
    )
    records1 = verify_packaged_startup_trace(
        session1_trace,
        session1_log,
        forbidden_markers=leak_markers,
        label="msix-open-url-and-file(session1)",
    )
    records2 = verify_packaged_startup_trace(
        session2_trace,
        session2_log,
        forbidden_markers=leak_markers,
        label="msix-open-url-and-file(session2)",
    )

    # Session 1: cold URL handled on startup via urls-handover, before any instance-request.
    handovers = _find_groups(records1, "urls-handover")
    if len(handovers) != 1:
        raise AssertionError(
            f"[session1] Expected 1 urls-handover group for cold URL open; found {len(handovers)}"
        )
    cold_url_groups = _groups_in_subtree(records1, handovers[0]["id"], "url-open")
    if not any(g.get("fields", {}).get("scheme") == expected_scheme for g in cold_url_groups):
        raise AssertionError(
            f"[session1] Expected url-open{{scheme={expected_scheme!r}}} inside urls-handover; "
            f"saw {cold_url_groups!r}"
        )
    if any("host" in g.get("fields", {}) for g in cold_url_groups):
        raise AssertionError(
            f"[session1] Cold url-open unexpectedly logged unknown host field: {cold_url_groups!r}"
        )

    # Session 1: warm URL and warm file delivered via instance-request to the running instance.
    requests1 = _find_groups(records1, "instance-request")
    if len(requests1) < 2:
        raise AssertionError(
            f"[session1] Expected at least 2 instance-request groups (warm URL + warm file); found {len(requests1)}"
        )
    warm_url_ok = False
    warm_file_ok = False
    for req in requests1:
        req_lines = _lines_for_group(records1, req["id"])
        received = [line for line in req_lines if line.get("message") == "received"]
        if not received:
            continue
        fields = received[0].get("fields", {})
        if fields.get("urls") == 1 and fields.get("paths") == 0:
            sub_urls = _groups_in_subtree(records1, req["id"], "url-open")
            if any(g.get("fields", {}).get("scheme") == expected_scheme for g in sub_urls):
                warm_url_ok = True
        elif fields.get("urls") == 0 and fields.get("paths") == 1:
            sub_files = _groups_in_subtree(records1, req["id"], "file-open")
            if sub_files:
                warm_file_ok = True
    if not warm_url_ok:
        raise AssertionError(
            f"[session1] Missing warm URL instance-request(urls=1, paths=0) -> url-open{{scheme={expected_scheme!r}}}"
        )
    if not warm_file_ok:
        raise AssertionError(
            "[session1] Missing warm file instance-request(urls=0, paths=1) -> file-open"
        )

    # Session 2: cold file open starts a fresh instance (no instance-request) and delivers via files-ready.
    requests2 = _find_groups(records2, "instance-request")
    if requests2:
        raise AssertionError(
            f"[session2] Expected 0 instance-request groups on cold file launch; found {len(requests2)}"
        )
    files_ready = _find_groups(records2, "files-ready")
    if len(files_ready) != 1 or files_ready[0].get("fields", {}).get("count") != 1:
        raise AssertionError(
            f"[session2] Expected 1 files-ready{{count=1}} group for cold file open; saw {files_ready!r}"
        )
    cold_file_groups = _groups_in_subtree(records2, files_ready[0]["id"], "file-open")
    if not cold_file_groups:
        raise AssertionError("[session2] Expected file-open group inside files-ready subtree")
    win_indices = [
        idx
        for idx, rec in enumerate(records2)
        if rec.get("kind") == "group-start" and rec.get("name") == "window-open"
    ]
    ready_indices = [
        idx
        for idx, rec in enumerate(records2)
        if rec.get("kind") == "group-start" and rec.get("name") == "files-ready"
    ]
    if not win_indices or win_indices[0] >= ready_indices[0]:
        raise AssertionError("[session2] Expected window-open before files-ready on cold file open")

    return (
        f"Cold URL ({expected_scheme}:// -> urls-handover/url-open), warm URL "
        "(instance-request urls=1 -> url-open), warm file (instance-request paths=1 -> file-open), "
        "and cold file (files-ready -> file-open after window-open) verified with zero path/host leaks."
    )


def collect_observed_registration_keys(reg_info):
    reg = _normalize_registration_data(reg_info)
    keys = set()
    keys.update(reg["protocol_contract_keys"])
    keys.update(reg["file_contract_keys"])
    keys.update(reg["repo_package_keys"])
    keys.update(reg["scheme"]["matched_keys"])
    for ext_info in reg["extensions"].values():
        keys.update(ext_info["matched_keys"])
    keys.update(reg["appx_progid_keys"])
    return sorted(k for k in keys if k)


def collect_observed_progids(reg_info):
    reg = _normalize_registration_data(reg_info)
    progids = set(reg["appx_progids_for_package"])
    progids.update(reg["scheme"]["matched_progids"])
    for ext_info in reg["extensions"].values():
        progids.update(ext_info["matched_progids"])
    return sorted(p for p in progids if p)


def summarize_installed_registrations(
    reg_info,
    *,
    expected_identity=TEST_IDENTITY,
    expected_scheme=TEST_URL_SCHEME,
    expected_extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
):
    """Analyze a registration snapshot after install without failing on registry heuristics."""
    reg = _normalize_registration_data(reg_info)
    scheme_info = reg["scheme"]
    scheme_keys = sorted(set(scheme_info["matched_keys"] + reg["protocol_contract_keys"]))
    scheme_observed = bool(
        scheme_keys or scheme_info["registered_to_package"] or reg["protocol_contract_exists"]
    )

    ext_keys_map = {}
    ext_observed_map = {}
    for ext in expected_extensions:
        ext_info = reg["extensions"].get(ext) or _normalize_association_entry(None)
        keys = sorted(set(ext_info["matched_keys"] + reg["file_contract_keys"]))
        ext_keys_map[ext] = keys
        ext_observed_map[ext] = bool(
            keys or ext_info["registered_to_package"] or reg["file_contract_exists"]
        )

    all_registry_observed = bool(scheme_observed and all(ext_observed_map.values()))
    manifest_protocols = reg["manifest_protocols"]
    manifest_file_types = reg["manifest_file_types"]
    manifest_scheme_ok = expected_scheme.lower() in {p.lower() for p in manifest_protocols}
    manifest_ft_lower = {ft.lower() for ft in manifest_file_types}
    manifest_extensions_ok = all(ext.lower() in manifest_ft_lower for ext in expected_extensions)
    observed_keys = collect_observed_registration_keys(reg)
    observed_progids = collect_observed_progids(reg)

    def _fmt_keys(keys):
        return ", ".join(keys) if keys else "none"

    ext_summary = "; ".join(f"{ext}=[{_fmt_keys(ext_keys_map[ext])}]" for ext in expected_extensions)
    if all_registry_observed:
        summary = (
            f"Observed registry registrations for {expected_scheme}: [{_fmt_keys(scheme_keys)}] "
            f"and {ext_summary} "
            f"(manifest protocols={manifest_protocols!r}, file_types={manifest_file_types!r}, "
            f"progids={observed_progids!r})."
        )
    else:
        summary = (
            f"Observed post-install registrations for {expected_identity}: "
            f"scheme {expected_scheme}: [{_fmt_keys(scheme_keys)}], "
            f"extensions {ext_summary}, "
            f"manifest protocols={manifest_protocols!r}, file_types={manifest_file_types!r}, "
            f"progids={observed_progids!r}; continuing because msix-open-url-and-file verifies "
            "URL and file opens functionally."
        )

    return {
        "package_listed": bool(reg["packages"]),
        "manifest_protocols": manifest_protocols,
        "manifest_file_types": manifest_file_types,
        "manifest_scheme_ok": manifest_scheme_ok,
        "manifest_extensions_ok": manifest_extensions_ok,
        "scheme_registry_keys": scheme_keys,
        "extension_registry_keys": ext_keys_map,
        "scheme_observed": scheme_observed,
        "extensions_observed": all(ext_observed_map.values()),
        "all_registry_observed": all_registry_observed,
        "observed_keys": observed_keys,
        "observed_progids": observed_progids,
        "summary": summary,
    }


def wait_for_installed_registrations(
    identity_name=TEST_IDENTITY,
    *,
    scheme=TEST_URL_SCHEME,
    extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
    package_full_name="",
    package_family_name="",
    timeout=REGISTRATION_WAIT_TIMEOUT_SECONDS,
    poll_interval=0.5,
    probe_fn=None,
    sleep_fn=time.sleep,
    clock_fn=time.monotonic,
):
    """Poll post-install registrations with a bounded wait; never fail on a registry heuristic."""
    probe = inspect_registrations if probe_fn is None else probe_fn
    started = clock_fn()
    deadline = started + timeout
    attempts = 0
    last_reg = None
    last_obs = None
    while True:
        attempts += 1
        last_reg = probe(
            identity_name,
            scheme=scheme,
            extensions=extensions,
            package_full_name=package_full_name,
            package_family_name=package_family_name,
        )
        last_obs = summarize_installed_registrations(
            last_reg,
            expected_identity=identity_name,
            expected_scheme=scheme,
            expected_extensions=extensions,
        )
        if last_obs["all_registry_observed"]:
            break
        if clock_fn() >= deadline:
            break
        sleep_fn(poll_interval)
    elapsed = max(0.0, clock_fn() - started)
    last_obs["attempts"] = attempts
    last_obs["elapsed_seconds"] = round(elapsed, 2)
    last_obs["summary"] = (
        f"{last_obs['summary']} [attempts={attempts}, elapsed={last_obs['elapsed_seconds']:.2f}s]"
    )
    return last_reg, last_obs


def _is_package_specific_registry_key(
    key,
    *,
    expected_identity=TEST_IDENTITY,
    package_full_name="",
    package_family_name="",
    expected_progids=(),
):
    key_lower = str(key).lower()
    tokens = [
        tok.lower()
        for tok in (package_full_name, package_family_name, expected_identity, *expected_progids)
        if tok
    ]
    return any(tok in key_lower for tok in tokens)


def verify_uninstalled_state(
    reg_info,
    *,
    expected_identity=TEST_IDENTITY,
    expected_scheme=TEST_URL_SCHEME,
    expected_extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
    package_full_name="",
    package_family_name="",
    expected_progids=(),
):
    reg = _normalize_registration_data(reg_info)
    if reg["packages"]:
        raise AssertionError(
            f"Get-AppxPackage still lists {expected_identity!r} after Remove-AppxPackage: "
            f"{reg['packages']!r}"
        )
    if reg["protocol_contract_exists"] or reg["protocol_contract_keys"]:
        raise AssertionError(
            "Windows.Protocol contract key still exists after Remove-AppxPackage: "
            f"{reg['protocol_contract_keys']!r}"
        )
    if reg["file_contract_exists"] or reg["file_contract_keys"]:
        raise AssertionError(
            "Windows.File contract key still exists after Remove-AppxPackage: "
            f"{reg['file_contract_keys']!r}"
        )
    if reg["repo_package_key_exists"] or reg["repo_package_keys"]:
        raise AssertionError(
            "AppModel Repository\\Packages key still exists after Remove-AppxPackage: "
            f"{reg['repo_package_keys']!r}"
        )
    scheme_info = reg["scheme"]
    if scheme_info["registered_to_package"]:
        raise AssertionError(
            f"URL scheme {expected_scheme!r} still points to removed package "
            f"(keys={scheme_info['matched_keys']!r}, progids={scheme_info['matched_progids']!r})"
        )
    for ext in expected_extensions:
        ext_info = reg["extensions"].get(ext) or _normalize_association_entry(None)
        if ext_info["registered_to_package"]:
            raise AssertionError(
                f"File extension {ext!r} still points to removed package "
                f"(keys={ext_info['matched_keys']!r}, progids={ext_info['matched_progids']!r})"
            )
    stale_progids = reg["appx_progids_for_package"]
    if stale_progids:
        raise AssertionError(
            "Stale AppX* ProgID(s) still reference removed package: "
            f"progids={stale_progids!r}, keys={reg['appx_progid_keys']!r}"
        )
    reprobed = reg["reprobed_keys"]
    for entry in reprobed:
        key = entry["key"]
        exists = entry["exists"]
        matches = entry["matches"]
        progids = entry["matched_progids"]
        if matches or progids:
            raise AssertionError(
                f"Previously observed registration key {key!r} still references removed package "
                f"(matches={matches}, progids={progids!r})"
            )
        if exists and _is_package_specific_registry_key(
            key,
            expected_identity=expected_identity,
            package_full_name=package_full_name,
            package_family_name=package_family_name,
            expected_progids=expected_progids,
        ):
            raise AssertionError(
                f"Previously observed package registration key {key!r} still exists after Remove-AppxPackage"
            )
    reprobed_note = (
        f"; re-probed {len(reprobed)} install-observed key(s), all clean"
        if reprobed
        else ""
    )
    return (
        f"Get-AppxPackage returned 0 packages; {expected_scheme}:, "
        f"{list(expected_extensions)}, AppModel PackageRepository/contracts, and AppX ProgIDs "
        f"hold no remaining registration{reprobed_note}."
    )


def wait_for_uninstalled_registrations(
    identity_name=TEST_IDENTITY,
    *,
    scheme=TEST_URL_SCHEME,
    extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
    package_full_name="",
    package_family_name="",
    expected_keys=(),
    expected_progids=(),
    timeout=UNINSTALL_WAIT_TIMEOUT_SECONDS,
    poll_interval=0.5,
    probe_fn=None,
    sleep_fn=time.sleep,
    clock_fn=time.monotonic,
):
    """Poll after Remove-AppxPackage with a bounded wait, then fail strictly if anything remains."""
    probe = inspect_registrations if probe_fn is None else probe_fn
    deadline = clock_fn() + timeout
    last_reg = None
    last_error = None
    while True:
        last_reg = probe(
            identity_name,
            scheme=scheme,
            extensions=extensions,
            package_full_name=package_full_name,
            package_family_name=package_family_name,
            expected_keys=expected_keys,
            expected_progids=expected_progids,
        )
        try:
            summary = verify_uninstalled_state(
                last_reg,
                expected_identity=identity_name,
                expected_scheme=scheme,
                expected_extensions=extensions,
                package_full_name=package_full_name,
                package_family_name=package_family_name,
                expected_progids=expected_progids,
            )
            return last_reg, summary
        except AssertionError as error:
            last_error = error
        if clock_fn() >= deadline:
            break
        sleep_fn(poll_interval)
    return last_reg, last_error


def find_real_packaged_window(probe_result, *, expected_name="yard", exclude_pids=()):
    excluded = set(exclude_pids)
    procs = {
        int(p["pid"])
        for p in (probe_result.get("processes") or [])
        if p.get("in_install_dir") and int(p["pid"]) not in excluded
    }
    if not procs:
        return None
    for win in probe_result.get("windows") or []:
        pid = int(win.get("pid", -1))
        if pid not in procs:
            continue
        cls = str(win.get("class_name", ""))
        title = str(win.get("title", ""))
        uia_name = str(win.get("uia_name", ""))
        width = int(win.get("uia_width", 0))
        height = int(win.get("uia_height", 0))
        offscreen = bool(win.get("uia_offscreen", False))
        name_matches = (
            cls == "Zed::Window"
            or expected_name.lower() in title.lower()
            or expected_name.lower() in uia_name.lower()
        )
        if name_matches and width > 0 and height > 0 and not offscreen:
            return win
    return None


def wait_for_packaged_window(
    install_location,
    *,
    timeout=WINDOW_WAIT_TIMEOUT_SECONDS,
    expected_name="yard",
    exclude_pids=(),
    probe_fn=inspect_packaged_windows,
):
    deadline = time.monotonic() + timeout
    last_probe = {"processes": [], "windows": []}
    while time.monotonic() < deadline:
        last_probe = probe_fn(install_location)
        win = find_real_packaged_window(
            last_probe, expected_name=expected_name, exclude_pids=exclude_pids
        )
        if win is not None:
            return win
        time.sleep(0.3)
    raise AssertionError(
        f"Timed out after {timeout:.0f}s waiting for a real packaged window; "
        f"last probe saw {len(last_probe.get('processes') or [])} process(es) and "
        f"{len(last_probe.get('windows') or [])} visible window(s)."
    )


def wait_for_no_packaged_processes(
    install_location,
    *,
    timeout=PROCESS_EXIT_TIMEOUT_SECONDS,
    probe_fn=inspect_packaged_windows,
):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        probe = probe_fn(install_location)
        if not (probe.get("processes") or []):
            return
        time.sleep(0.25)
    raise AssertionError(f"Packaged yard.exe process(es) still running after {timeout:.0f}s")


def wait_for_trace_condition(
    lifecycle_path,
    predicate,
    *,
    timeout=TRACE_WAIT_TIMEOUT_SECONDS,
    description="expected lifecycle event",
):
    lifecycle_path = Path(lifecycle_path)
    deadline = time.monotonic() + timeout
    last_records = []
    while time.monotonic() < deadline:
        if lifecycle_path.is_file():
            text = lifecycle_path.read_text(encoding="utf-8", errors="replace")
            records = []
            for raw in text.splitlines():
                if not raw.strip():
                    continue
                try:
                    records.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
            last_records = records
            if predicate(records):
                return records
        time.sleep(0.25)
    groups = [
        r.get("name") for r in last_records if r.get("kind") == "group-start"
    ][-10:]
    raise AssertionError(
        f"Timed out after {timeout:.0f}s waiting for {description}; "
        f"lifecycle exists={lifecycle_path.is_file()}, recent groups={groups!r}"
    )


def _trace_has_group(records, name):
    return any(r.get("kind") == "group-start" and r.get("name") == name for r in records)


def _trace_has_instance_request(records, *, urls, paths):
    for req in _find_groups(records, "instance-request"):
        for line in _lines_for_group(records, req["id"]):
            fields = line.get("fields", {})
            if (
                line.get("message") == "received"
                and fields.get("urls") == urls
                and fields.get("paths") == paths
            ):
                return True
    return False


def _strip_extended_prefix(path):
    text = str(path)
    if text.startswith("\\\\?\\"):
        return text[4:]
    return text


def _ensure_packaged_user_env(env_state, checks_lines):
    if env_state is None or env_state.get("env_modified"):
        return
    env_state["saved_lifecycle"] = get_user_env("YARD_LIFECYCLE")
    env_state["saved_home"] = get_user_env("YARD_HOME")
    env_state["env_modified"] = True
    set_user_env("YARD_LIFECYCLE", PACKAGED_APP_LIFECYCLE)
    set_user_env("YARD_HOME", None)
    time.sleep(1.0)
    checks_lines.append(
        f"Set User HKCU\\Environment YARD_LIFECYCLE={PACKAGED_APP_LIFECYCLE!r} and unset User YARD_HOME "
        "(packaged app writes to redirected LocalAppData under Packages\\<PFN>\\LocalCache)."
    )


def run_install_run_case(
    results,
    *,
    sideload_artifact,
    feed_server,
    env_state,
):
    checks_lines = []
    extra_files = {}
    lifecycle_text = ""
    yard_log_text = ""
    signed_msix = sideload_artifact.get("signed_msix")
    cer_path = sideload_artifact.get("cer_path")
    thumbprint = sideload_artifact.get("thumbprint")
    installed_info = None
    status = "FAIL"
    detail = ""

    try:
        if not (signed_msix and Path(signed_msix).is_file() and cer_path and Path(cer_path).is_file() and thumbprint):
            raise AssertionError(
                "Signed sideload MSIX package unavailable because msix-pack-sideload did not produce one."
            )

        trust_public_cert(cer_path, thumbprint)
        checks_lines.append(
            "Trusted throwaway public certificate in LocalMachine\\TrustedPeople and LocalMachine\\Root."
        )

        # Clean any stale leftover package of the same test identity before installing.
        remove_appx_packages(TEST_IDENTITY)
        add_appx_package(signed_msix)
        checks_lines.append("Add-AppxPackage succeeded for the signed sideload MSIX.")

        packages = get_appx_packages(TEST_IDENTITY)
        installed_info = verify_installed_package(packages)
        install_location = Path(installed_info["install_location"])
        pfn = installed_info["package_family_name"]
        checks_lines.append(
            f"Get-AppxPackage listed {installed_info['name']} version {installed_info['version']} "
            f"({installed_info['architecture']})."
        )

        installed_manifest_path = install_location / "AppxManifest.xml"
        installed_xml = verify_manifest(installed_manifest_path, install_location)
        extra_files["installed-AppxManifest.xml"] = installed_xml
        checks_lines.append(
            "Verified installed AppxManifest.xml (identity, publisher, version, x64, full trust, "
            "URL scheme, file type association, and 50/150/44 px PNG logos)."
        )

        try:
            reg_after_install, reg_obs = wait_for_installed_registrations(
                TEST_IDENTITY,
                scheme=TEST_URL_SCHEME,
                extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
                package_full_name=installed_info["package_full_name"],
                package_family_name=pfn,
            )
            installed_info["observed_registration_keys"] = list(reg_obs["observed_keys"])
            installed_info["observed_progids"] = list(reg_obs["observed_progids"])
            extra_files["registrations-after-install.json"] = (
                json.dumps(reg_after_install, indent=2, sort_keys=True) + "\n"
            )
            checks_lines.append(reg_obs["summary"])
        except Exception as reg_error:
            installed_info["observed_registration_keys"] = []
            installed_info["observed_progids"] = []
            checks_lines.append(
                "Registry observation error (non-blocking; msix-open-url-and-file verifies "
                f"URL and file opens functionally): {reg_error}"
            )

        before_install_snapshot = snapshot_directory(install_location)
        checks_lines.append(
            f"Captured pre-launch snapshot of InstallLocation ({len(before_install_snapshot)} entries)."
        )

        # Set User-level YARD_LIFECYCLE (and ensure User-level YARD_HOME is unset) so Explorer/AppModel
        # activation passes the trace filter to the packaged app while keeping Windows-redirected LocalAppData.
        _ensure_packaged_user_env(env_state, checks_lines)

        local_cache = package_local_cache_dir(pfn)
        lifecycle_path = local_cache / "Local" / "yard" / "logs" / "lifecycle.jsonl"
        diagnostic_path = local_cache / "Local" / "yard" / "logs" / "yard.log"
        if lifecycle_path.is_file():
            lifecycle_path.unlink()
        log_offset = diagnostic_path.stat().st_size if diagnostic_path.is_file() else 0

        feed_before = len(feed_server.snapshot())
        launch_started = time.monotonic()
        launch_packaged_app(pfn)
        checks_lines.append(f"Launched packaged app via shell:AppsFolder\\{pfn}!App.")

        win = wait_for_packaged_window(install_location)
        checks_lines.append(
            f"Observed real packaged window (PID {win['pid']}, class={win['class_name']!r}, "
            f"title={win['title']!r}, uia={win['uia_name']!r} {win['uia_width']}x{win['uia_height']})."
        )

        wait_for_trace_condition(
            lifecycle_path,
            lambda recs: _trace_has_group(recs, "window-open"),
            description="window-open in redirected lifecycle.jsonl",
        )

        # Stay running past FIRST_UPDATE_CHECK (5s) to prove no updater reaches the configured https:// feed.
        remaining = UPDATE_CHECK_OBSERVE_SECONDS - (time.monotonic() - launch_started)
        if remaining > 0:
            time.sleep(remaining)

        closed = close_packaged_processes(install_location)
        wait_for_no_packaged_processes(install_location)
        checks_lines.append(f"Closed packaged app cleanly: {closed!r}.")

        feed_hits = feed_server.snapshot()[feed_before:]
        if feed_hits:
            raise AssertionError(
                f"Configured local https:// feed server received {len(feed_hits)} unexpected connection(s)"
            )
        checks_lines.append(
            f"Local https:// feed server (127.0.0.1:{feed_server.port}) received 0 requests over "
            f"{UPDATE_CHECK_OBSERVE_SECONDS:.1f}s."
        )

        after_install_snapshot = snapshot_directory(install_location)
        entry_count = verify_install_location_unchanged(
            before_install_snapshot, after_install_snapshot
        )
        checks_lines.append(
            f"Verified InstallLocation completely unchanged after run ({entry_count} entries)."
        )

        redirected = verify_redirected_package_data(local_cache, install_location)
        checks_lines.append(
            "Verified logs and settings/data in redirected package LocalCache: "
            f"{redirected['data_files']!r}."
        )

        lifecycle_text = lifecycle_path.read_text(encoding="utf-8", errors="replace")
        yard_log_text = read_log_delta(diagnostic_path, log_offset)
        extra_files["yard.log"] = yard_log_text

        verify_packaged_startup_trace(
            lifecycle_text,
            yard_log_text,
            forbidden_markers=(
                PLANTED_FEED_TOKEN,
                feed_server.url,
                PLANTED_PUB_TOKEN,
                PLANTED_ORG_TOKEN,
                thumbprint,
                thumbprint.lower(),
            ),
            require_platform_paths=True,
            label="msix-install-run",
        )
        checks_lines.append(
            "Verified lifecycle.jsonl startup line (packaged=true, updates=off, no update-check, "
            "no AppUserModelID override, autostart unavailable, Platform paths, zero errors/leaks)."
        )

        detail = (
            "Installed signed MSIX with Add-AppxPackage, verified Get-AppxPackage and installed "
            "AppxManifest.xml, launched via shell:AppsFolder\\<PFN>!App with a real UIA window, "
            "confirmed packaged=true and updates=off in redirected LocalCache lifecycle.jsonl, "
            "0 requests to local https:// feed server, InstallLocation unchanged, and data/settings "
            "written in redirected LocalCache."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
        if installed_info is not None:
            try:
                close_packaged_processes(installed_info["install_location"])
            except Exception:
                pass

    redact = [thumbprint, thumbprint.lower()] if thumbprint else ()
    write_case(
        results,
        "msix-install-run",
        status,
        detail,
        checks_lines,
        lifecycle=lifecycle_text,
        extra_files=extra_files,
        redact_values=redact,
    )
    if installed_info is not None:
        installed_info.setdefault("observed_registration_keys", [])
        installed_info.setdefault("observed_progids", [])
        installed_info["install_run_status"] = status
    return installed_info


def run_open_url_and_file_case(
    results,
    *,
    shared_tmp,
    installed_info,
    feed_server,
    thumbprint,
    env_state=None,
):
    checks_lines = []
    extra_files = {}
    combined_lifecycle = ""
    combined_log = ""
    status = "FAIL"
    detail = ""

    try:
        if not installed_info:
            raise AssertionError(
                "Installed MSIX package unavailable because msix-install-run did not install one."
            )
        if installed_info.get("install_run_status") == "FAIL":
            checks_lines.append(
                "Note: msix-install-run reported FAIL after package installation; "
                "continuing functional URL and file open checks on the installed package."
            )
        _ensure_packaged_user_env(env_state, checks_lines)
        install_location = Path(installed_info["install_location"])
        pfn = installed_info["package_family_name"]
        local_cache = package_local_cache_dir(pfn)
        lifecycle_path = local_cache / "Local" / "yard" / "logs" / "lifecycle.jsonl"
        diagnostic_path = local_cache / "Local" / "yard" / "logs" / "yard.log"

        close_packaged_processes(install_location)
        wait_for_no_packaged_processes(install_location)

        warm_file = Path(_strip_extended_prefix(shared_tmp / WARM_FILE_NAME))
        cold_file = Path(_strip_extended_prefix(shared_tmp / COLD_FILE_NAME))
        warm_file.write_text("msix warm open probe\n", encoding="utf-8")
        cold_file.write_text("msix cold open probe\n", encoding="utf-8")

        # Session 1: cold URL -> warm URL -> warm file in one running packaged instance.
        if lifecycle_path.is_file():
            lifecycle_path.unlink()
        log_offset1 = diagnostic_path.stat().st_size if diagnostic_path.is_file() else 0

        open_shell_target(TEST_URL_OPEN_TARGET)
        checks_lines.append(f"Opened {TEST_URL_OPEN_TARGET} with app closed (cold launch).")

        win1 = wait_for_packaged_window(install_location)
        pid_a = int(win1["pid"])
        checks_lines.append(
            f"Cold URL started packaged app PID {pid_a} with visible window "
            f"({win1['class_name']}, {win1['uia_width']}x{win1['uia_height']})."
        )
        wait_for_trace_condition(
            lifecycle_path,
            lambda recs: _trace_has_group(recs, "window-open") and _trace_has_group(recs, "urls-handover"),
            description="cold URL urls-handover + window-open",
        )

        # Warm URL to running instance PID A.
        open_shell_target(TEST_URL_OPEN_TARGET)
        checks_lines.append(f"Opened {TEST_URL_OPEN_TARGET} while PID {pid_a} was running (warm URL).")
        wait_for_trace_condition(
            lifecycle_path,
            lambda recs: _trace_has_instance_request(recs, urls=1, paths=0),
            description="warm URL instance-request(urls=1, paths=0)",
        )
        probe_after_warm_url = inspect_packaged_windows(install_location)
        running_pids = [int(p["pid"]) for p in probe_after_warm_url["processes"]]
        if pid_a not in running_pids:
            raise AssertionError(f"Original packaged PID {pid_a} exited during warm URL open (saw {running_pids!r})")
        checks_lines.append(f"Warm URL reached running PID {pid_a} (active packaged PIDs: {running_pids!r}).")

        # Warm file to running instance PID A.
        open_shell_target(str(warm_file))
        checks_lines.append("Opened .yardnote file while app was running (warm file).")
        wait_for_trace_condition(
            lifecycle_path,
            lambda recs: _trace_has_instance_request(recs, urls=0, paths=1),
            description="warm file instance-request(urls=0, paths=1)",
        )
        probe_after_warm_file = inspect_packaged_windows(install_location)
        running_pids = [int(p["pid"]) for p in probe_after_warm_file["processes"]]
        if pid_a not in running_pids:
            raise AssertionError(f"Original packaged PID {pid_a} exited during warm file open (saw {running_pids!r})")
        checks_lines.append(f"Warm file reached running PID {pid_a} (active packaged PIDs: {running_pids!r}).")

        close_packaged_processes(install_location)
        wait_for_no_packaged_processes(install_location)
        time.sleep(0.5)

        session1_trace = lifecycle_path.read_text(encoding="utf-8", errors="replace")
        session1_log = read_log_delta(diagnostic_path, log_offset1)
        extra_files["session1-lifecycle.jsonl"] = session1_trace

        # Session 2: cold file open in a fresh packaged instance.
        if lifecycle_path.is_file():
            lifecycle_path.unlink()
        log_offset2 = diagnostic_path.stat().st_size if diagnostic_path.is_file() else 0

        open_shell_target(str(cold_file))
        checks_lines.append("Opened .yardnote file with app closed (cold file launch).")

        win2 = wait_for_packaged_window(install_location, exclude_pids=(pid_a,))
        pid_b = int(win2["pid"])
        checks_lines.append(
            f"Cold file started fresh packaged app PID {pid_b} with visible window "
            f"({win2['class_name']}, {win2['uia_width']}x{win2['uia_height']})."
        )
        wait_for_trace_condition(
            lifecycle_path,
            lambda recs: _trace_has_group(recs, "window-open") and _trace_has_group(recs, "files-ready"),
            description="cold file files-ready + window-open",
        )

        close_packaged_processes(install_location)
        wait_for_no_packaged_processes(install_location)

        session2_trace = lifecycle_path.read_text(encoding="utf-8", errors="replace")
        session2_log = read_log_delta(diagnostic_path, log_offset2)
        extra_files["session2-lifecycle.jsonl"] = session2_trace

        combined_lifecycle = session1_trace.rstrip("\n") + "\n" + session2_trace
        combined_log = (
            "=== session 1 (cold URL + warm URL + warm file) ===\n"
            + session1_log
            + "\n=== session 2 (cold file) ===\n"
            + session2_log
        )
        extra_files["yard.log"] = combined_log

        summary = verify_open_url_and_file_traces(
            session1_trace,
            session1_log,
            session2_trace,
            session2_log,
            expected_scheme=TEST_URL_SCHEME,
            cold_url_host=TEST_URL_OPEN_HOST,
            cold_file_name=COLD_FILE_NAME,
            warm_file_name=WARM_FILE_NAME,
            forbidden_markers=(
                str(warm_file),
                str(cold_file),
                PLANTED_FEED_TOKEN,
                feed_server.url,
                PLANTED_PUB_TOKEN,
                PLANTED_ORG_TOKEN,
                thumbprint or "",
                (thumbprint or "").lower(),
            ),
        )
        checks_lines.append(summary)
        detail = summary
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"
        if installed_info:
            try:
                close_packaged_processes(installed_info["install_location"])
            except Exception:
                pass

    redact = [thumbprint, thumbprint.lower()] if thumbprint else ()
    write_case(
        results,
        "msix-open-url-and-file",
        status,
        detail,
        checks_lines,
        lifecycle=combined_lifecycle,
        extra_files=extra_files,
        redact_values=redact,
    )


def _restore_user_env_state(env_state, checks_lines=None):
    if not env_state.get("env_modified"):
        return
    set_user_env("YARD_LIFECYCLE", env_state.get("saved_lifecycle"))
    set_user_env("YARD_HOME", env_state.get("saved_home"))
    env_state["env_modified"] = False
    if checks_lines is not None:
        checks_lines.append("Restored User HKCU\\Environment YARD_LIFECYCLE and YARD_HOME.")


def run_uninstall_case(results, *, installed_info, thumbprint, env_state):
    checks_lines = []
    extra_files = {}
    status = "FAIL"
    detail = ""
    full_name = installed_info["package_full_name"] if installed_info else ""
    family_name = installed_info["package_family_name"] if installed_info else ""
    expected_keys = tuple(installed_info.get("observed_registration_keys") or ()) if installed_info else ()
    expected_progids = tuple(installed_info.get("observed_progids") or ()) if installed_info else ()

    try:
        if not installed_info:
            raise AssertionError(
                "Installed MSIX package unavailable because msix-install-run did not install one."
            )
        if not thumbprint:
            raise AssertionError("Throwaway certificate thumbprint unavailable for uninstall check.")

        close_packaged_processes(installed_info["install_location"])
        wait_for_no_packaged_processes(installed_info["install_location"])

        remove_appx_packages(TEST_IDENTITY)
        checks_lines.append(f"Remove-AppxPackage removed {TEST_IDENTITY}.")

        reg_after, uninstall_outcome = wait_for_uninstalled_registrations(
            TEST_IDENTITY,
            scheme=TEST_URL_SCHEME,
            extensions=tuple(f".{ext}" for ext in TEST_FILE_TYPE_EXTS),
            package_full_name=full_name,
            package_family_name=family_name,
            expected_keys=expected_keys,
            expected_progids=expected_progids,
        )
        if reg_after is not None:
            extra_files["registrations-after-uninstall.json"] = (
                json.dumps(reg_after, indent=2, sort_keys=True) + "\n"
            )
        if isinstance(uninstall_outcome, Exception):
            raise uninstall_outcome
        uninstall_summary = uninstall_outcome
        checks_lines.append(uninstall_summary)

        remove_cert_from_all_stores(thumbprint)
        checks_lines.append(
            "Removed throwaway certificate from CurrentUser\\My, "
            "LocalMachine\\TrustedPeople, and LocalMachine\\Root (verified absent)."
        )

        _restore_user_env_state(env_state, checks_lines)

        detail = (
            f"{uninstall_summary} Throwaway certificate removed from CurrentUser\\My, "
            "LocalMachine\\TrustedPeople, and LocalMachine\\Root."
        )
        status = "PASS"
    except Exception as error:
        detail = str(error)
        checks_lines.append(f"FAIL: {detail}")
        status = "FAIL"

    redact = [thumbprint, thumbprint.lower()] if thumbprint else ()
    write_case(
        results,
        "msix-uninstall",
        status,
        detail,
        checks_lines,
        extra_files=extra_files,
        redact_values=redact,
    )


def main(source, results):
    source = Path(source).resolve()
    results = Path(results).resolve()
    results.mkdir(parents=True, exist_ok=True)
    system = host_system()
    target_dir = target_dir_for(source)

    build_code, _ = build_xtask(source, results)
    if build_code != 0:
        detail = f"Building xtask failed with exit {build_code}. See build-windows-msix-xtask.log."
        for case in (WINDOWS_CASES if system == "windows" else LINUX_CASES):
            write_case(results, case, "FAIL", detail, [detail])
        return

    run_preview_case(source, results, system, target_dir)
    run_refused_case(source, results, system, target_dir)

    if system == "windows":
        with tempfile.TemporaryDirectory(prefix="yard-msix-pack-") as tmp, LocalFeedServer() as feed_server:
            shared_tmp = Path(tmp).resolve()
            extra_planted = (PLANTED_FEED_TOKEN, feed_server.url)
            config, _, icon_copy = prepare_config(
                source,
                shared_tmp / "cfg",
                build_pack_extra_toml(feed_server.url),
            )
            sideload_artifact = run_pack_sideload_case(
                source,
                results,
                target_dir,
                shared_tmp=shared_tmp,
                config=config,
                icon_copy=icon_copy,
                extra_planted=extra_planted,
            )
            run_pack_store_case(
                source,
                results,
                target_dir,
                shared_tmp=shared_tmp,
                config=config,
                icon_copy=icon_copy,
                extra_planted=extra_planted,
            )
            run_altered_refused_case(
                results,
                shared_tmp=shared_tmp,
                sideload_artifact=sideload_artifact,
            )

            env_state = {"env_modified": False, "saved_lifecycle": None, "saved_home": None}
            installed_info = None
            thumbprint = sideload_artifact.get("thumbprint")
            try:
                installed_info = run_install_run_case(
                    results,
                    sideload_artifact=sideload_artifact,
                    feed_server=feed_server,
                    env_state=env_state,
                )
                run_open_url_and_file_case(
                    results,
                    shared_tmp=shared_tmp,
                    installed_info=installed_info,
                    feed_server=feed_server,
                    thumbprint=thumbprint,
                    env_state=env_state,
                )
                run_uninstall_case(
                    results,
                    installed_info=installed_info,
                    thumbprint=thumbprint,
                    env_state=env_state,
                )
            finally:
                if installed_info is not None:
                    try:
                        close_packaged_processes(installed_info["install_location"])
                    except Exception:
                        pass
                try:
                    _restore_user_env_state(env_state)
                except Exception:
                    pass
                try:
                    remove_appx_packages(TEST_IDENTITY)
                except Exception:
                    pass
                if thumbprint:
                    try:
                        remove_cert_from_all_stores(thumbprint)
                    except Exception:
                        pass


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

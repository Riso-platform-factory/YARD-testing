"""Verify `windows-msix` part A (preview/refusals) and part B (pack/sign) checks."""

import base64
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib


XTASK_LIFECYCLE = "info,xtask=debug,yard_build_config=debug"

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
PREVIEW_COMMENT = "windows-msix-preview-comment-64219"
ZERO_MAJOR_COMMENT = "windows-msix-zero-major-comment-75310"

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
    xml_text = manifest_path.read_text(encoding="utf-8")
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


def run_powershell(script, *, extra_env=None, env=None):
    base_env = dict(os.environ if env is None else env)
    powershell = find_windows_powershell(base_env)
    if powershell is None:
        raise RuntimeError("Windows PowerShell (powershell.exe) was not found")
    for key in list(base_env):
        if key.upper() == "PSMODULEPATH":
            base_env.pop(key, None)
    if extra_env:
        base_env.update(extra_env)
    encoded = base64.b64encode(script.strip().encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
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
    actual_entries = sorted(p.name for p in out_path.iterdir())
    if actual_entries != [expected_msix_name]:
        raise AssertionError(
            f"[{profile}] Expected only [{expected_msix_name!r}] in {out_path}; saw {actual_entries!r}"
        )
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

    if len(stdout_lines) < 2:
        raise AssertionError(
            f"[{profile}] Expected sha256 and package path at end of stdout; saw {stdout_lines!r}"
        )
    sha_match = SHA256_LINE_RE.fullmatch(stdout_lines[-2])
    if not sha_match:
        raise AssertionError(
            f"[{profile}] Expected `sha256 <64-hex>` before package path; saw {stdout_lines[-2]!r}"
        )
    printed_sha = sha_match.group(1)
    if norm_path(stdout_lines[-1]) != norm_path(msix_path):
        raise AssertionError(
            f"[{profile}] Printed package path {stdout_lines[-1]!r} != {msix_path}"
        )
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


def run_pack_sideload_case(source, results, target_dir, *, shared_tmp, config, icon_copy):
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


def run_pack_store_case(source, results, target_dir, *, shared_tmp, config, icon_copy):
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
        with tempfile.TemporaryDirectory(prefix="yard-msix-pack-") as tmp:
            shared_tmp = Path(tmp).resolve()
            config, _, icon_copy = prepare_config(
                source, shared_tmp / "cfg", PREVIEW_EXTRA_TOML
            )
            sideload_artifact = run_pack_sideload_case(
                source,
                results,
                target_dir,
                shared_tmp=shared_tmp,
                config=config,
                icon_copy=icon_copy,
            )
            run_pack_store_case(
                source,
                results,
                target_dir,
                shared_tmp=shared_tmp,
                config=config,
                icon_copy=icon_copy,
            )
            run_altered_refused_case(
                results,
                shared_tmp=shared_tmp,
                sideload_artifact=sideload_artifact,
            )


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

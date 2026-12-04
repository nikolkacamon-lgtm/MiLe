"""macOS terminal auto-detection and cover-art / 3D spinning disc rendering.

Supports:
- ASCII 3D ray-traced rotating disc with full cover artwork
- chafa (ANSI symbols for Terminal.app and fallback terminals)
- Unicode half-block ('▀') truecolor rendering
- Kitty Graphics Protocol and iTerm2 Inline Image Protocol
"""

from __future__ import annotations

import base64
import hashlib
import math
import os
import shutil
import subprocess
import sys
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from io import BytesIO

from rich.style import Style
from rich.text import Text

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]


class TerminalProtocol(str, Enum):
    """Terminal graphics rendering protocols."""

    ASCII = "ascii"
    KITTY = "kitty"
    ITERM2 = "iterm2"
    CHAFA = "chafa"
    HALFBLOCK = "halfblock"

    @property
    def is_native_graphic(self) -> bool:
        """True if the protocol renders out-of-band via terminal escape sequences."""
        return self in (TerminalProtocol.KITTY, TerminalProtocol.ITERM2)


def _find_chafa_binary() -> str | None:
    """Locates chafa on PATH or in standard install dirs (Homebrew on macOS, scoop/winget on Windows)."""
    found = shutil.which("chafa")
    if found:
        return found

    candidates: list[str] = ["/opt/homebrew/bin/chafa", "/usr/local/bin/chafa"]
    if sys.platform == "win32":
        home = os.path.expanduser("~")
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            os.path.join(home, "scoop", "shims", "chafa.exe"),
            os.path.join(local_app, "Microsoft", "WinGet", "Links", "chafa.exe"),
        ]
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


@dataclass(slots=True)
class CoverRenderResult:
    """Prepared cover render output for the disc widget."""

    protocol: TerminalProtocol
    renderable: Text | None = None
    escape_sequence: str | None = None
    has_image: bool = False


def detect_terminal_protocol(
    preferred: str = "auto",
    environ: Mapping[str, str] | None = None,
) -> TerminalProtocol:
    """Auto-detects the best cover rendering protocol from terminal environment variables."""
    env = environ if environ is not None else os.environ
    pref = preferred.strip().lower()

    if pref in ("kitty", "iterm2"):
        # Windows Terminal supports neither the kitty nor the iTerm2 image protocol:
        # fall back to half-block rendering instead of printing garbage escape codes.
        if env.get("WT_SESSION") and env.get("TERM_PROGRAM", "").strip().lower() != "wezterm":
            return TerminalProtocol.HALFBLOCK
        return TerminalProtocol(pref)
    if pref in ("ascii", "halfblock"):
        return TerminalProtocol(pref)
    if pref == "chafa":
        return TerminalProtocol.CHAFA if _find_chafa_binary() else TerminalProtocol.HALFBLOCK

    term_program = env.get("TERM_PROGRAM", "").strip().lower()
    kitty_window_id = env.get("KITTY_WINDOW_ID", "").strip()
    lc_terminal = env.get("LC_TERMINAL", "").strip().lower()
    term = env.get("TERM", "").strip().lower()

    # Inside tmux/screen, native image protocols often fail without passthrough
    in_multiplexer = bool(env.get("TMUX") or env.get("STY"))

    if not in_multiplexer:
        if kitty_window_id or "kitty" in term or term_program in {"kitty", "ghostty", "wezterm"}:
            return TerminalProtocol.KITTY
        if term_program == "iterm.app" or lc_terminal == "iterm2":
            return TerminalProtocol.ITERM2

    if _find_chafa_binary():
        return TerminalProtocol.CHAFA
    return TerminalProtocol.HALFBLOCK


def compute_fitted_box(
    img_width: int,
    img_height: int,
    box_width: int,
    box_height: int,
    cell_aspect: float = 2.0,
) -> tuple[int, int, int, int]:
    """Computes aspect-fitted (draw_cols, draw_rows, offset_x, offset_y).

    Accounts for terminal character cell aspect ratio (typically ~1:2).
    """
    if img_width <= 0 or img_height <= 0 or box_width <= 0 or box_height <= 0:
        return 1, 1, 0, 0

    aspect = img_width / img_height

    # Candidate 1: fit to width
    c1 = box_width
    r1 = max(1, round(c1 / (cell_aspect * aspect)))

    # Candidate 2: fit to height
    r2 = box_height
    c2 = max(1, round(r2 * cell_aspect * aspect))

    if r1 <= box_height:
        draw_cols, draw_rows = c1, r1
    elif c2 <= box_width:
        draw_cols, draw_rows = c2, r2
    else:
        draw_cols = min(c1, c2, box_width)
        draw_rows = min(r1, r2, box_height)

    draw_cols = max(1, min(box_width, draw_cols))
    draw_rows = max(1, min(box_height, draw_rows))
    offset_x = max(0, (box_width - draw_cols) // 2)
    offset_y = max(0, (box_height - draw_rows) // 2)
    return draw_cols, draw_rows, offset_x, offset_y


def build_kitty_sequence(
    png_bytes: bytes,
    col_1based: int,
    row_1based: int,
    draw_cols: int,
    draw_rows: int,
    image_id: int = 1,
) -> str:
    """Builds a Kitty Graphics Protocol escape payload split into 4096-byte chunks."""
    b64_data = base64.b64encode(png_bytes).decode("ascii")
    chunk_size = 4096
    chunks = [b64_data[i : i + chunk_size] for i in range(0, len(b64_data), chunk_size)] or [""]

    parts: list[str] = [
        # Delete previous image with the same ID first (q=2 suppresses stdin responses)
        f"\x1b_Ga=d,d=I,i={image_id},q=2\x1b\\",
        # Save cursor position (DECSC) and move into widget region
        f"\x1b7\x1b[{row_1based};{col_1based}H",
    ]

    for idx, chunk in enumerate(chunks):
        more = 1 if idx < len(chunks) - 1 else 0
        if idx == 0:
            parts.append(
                f"\x1b_Ga=T,f=100,t=d,i={image_id},p=1,"
                f"c={draw_cols},r={draw_rows},C=1,q=2,m={more};{chunk}\x1b\\"
            )
        else:
            parts.append(f"\x1b_Gm={more};{chunk}\x1b\\")

    parts.append("\x1b8")  # Restore cursor (DECRC)
    return "".join(parts)


def build_iterm2_sequence(
    png_bytes: bytes,
    col_1based: int,
    row_1based: int,
    draw_cols: int,
    draw_rows: int,
    clear_box: tuple[int, int, int, int] | None = None,
) -> str:
    """Builds an OSC 1337 escape sequence for iTerm2 Inline Image Protocol."""
    b64_data = base64.b64encode(png_bytes).decode("ascii")
    parts: list[str] = ["\x1b7"]

    if clear_box is not None:
        bx, by, bw, bh = clear_box
        blank = " " * max(0, bw)
        for r in range(max(0, bh)):
            parts.append(f"\x1b[{by + 1 + r};{bx + 1}H{blank}")

    parts.append(
        f"\x1b[{row_1based};{col_1based}H"
        f"\x1b]1337;File=inline=1;width={draw_cols};height={draw_rows};"
        f"preserveAspectRatio=1;size={len(png_bytes)}:{b64_data}\x07"
        "\x1b8"
    )
    return "".join(parts)


def render_placeholder(box_width: int, box_height: int) -> Text:
    """Generates a monochrome ASCII placeholder on black background when cover art is missing."""
    art = [
        "+-------------+",
        "|    .---.    |",
        "|   /  o  \\   |",
        "|   \\  _  /   |",
        "|    '---'    |",
        "|  [ NO ART ] |",
        "+-------------+",
    ]
    if box_height < len(art) or box_width < len(art[0]):
        art = ["[ NO ART ]" if box_width >= 10 else "[*]"]

    top_pad = max(0, (box_height - len(art)) // 2)
    text = Text()
    for _ in range(top_pad):
        text.append("\n")

    for idx, line in enumerate(art):
        if idx > 0:
            text.append("\n")
        left_pad = max(0, (box_width - len(line)) // 2)
        text.append(" " * left_pad)
        is_accent = ("o" in line) or ("NO ART" in line) or ("*" in line)
        style = Style(color="#ffffff", bgcolor="#000000", bold=True) if is_accent else Style(
            color="#666666", bgcolor="#000000"
        )
        text.append(line[:box_width], style=style)

    return text


_DISC_RAMP = " .,:;-~=+*!ir7jvcuxzLYO0Qmwpdk#MW&8%B@"
_GAMMA_LUT = bytes(min(255, int(((i / 255.0) ** 0.76) * 255.0 + 0.5)) for i in range(256)) * 3
_GRAY_STYLES: dict[int, Style] = {}
_RGB_STYLES: dict[tuple[int, int, int, bool], Style] = {}
_HALF_STYLES: dict[tuple[int, int, int, int, int, int], Style] = {}


def _gray_style(shade: int, bold: bool = False) -> Style:
    s = max(0, min(255, shade))
    key = (s << 1) | int(bold)
    style = _GRAY_STYLES.get(key)
    if style is None:
        style = Style(color=f"#{s:02x}{s:02x}{s:02x}", bgcolor="#000000", bold=bold)
        _GRAY_STYLES[key] = style
    return style


def _rgb_style(r: int, g: int, b: int, bold: bool = False) -> Style:
    rq = min(255, max(0, r) & ~3)
    gq = min(255, max(0, g) & ~3)
    bq = min(255, max(0, b) & ~3)
    key = (rq, gq, bq, bold)
    style = _RGB_STYLES.get(key)
    if style is None:
        style = Style(color=f"#{rq:02x}{gq:02x}{bq:02x}", bgcolor="#000000", bold=bold)
        _RGB_STYLES[key] = style
    return style


def _halfblock_style(tr: int, tg: int, tb: int, br: int, bg_g: int, bb: int) -> Style:
    key = (tr & ~3, tg & ~3, tb & ~3, br & ~3, bg_g & ~3, bb & ~3)
    style = _HALF_STYLES.get(key)
    if style is None:
        style = Style(
            color=f"#{key[0]:02x}{key[1]:02x}{key[2]:02x}",
            bgcolor=f"#{key[3]:02x}{key[4]:02x}{key[5]:02x}",
        )
        _HALF_STYLES[key] = style
    return style


@dataclass(frozen=True, slots=True)
class PreparedCover:
    """Pre-processed square cover texture for fast 3D disc rendering."""

    size: int
    rgb_bytes: bytes
    lum_bytes: bytes


def prepare_disc_cover(image_bytes: bytes | None, size: int = 128) -> PreparedCover | None:
    """Prepares a crisp, contrast-enhanced cover texture for the 3D rotating disc."""
    if not image_bytes or Image is None:
        return None
    try:
        with Image.open(BytesIO(image_bytes)) as opened:
            img = ImageOps.exif_transpose(opened)
            if img.mode == "RGBA":
                bg = Image.new("RGBA", img.size, (0, 0, 0, 255))
                img = Image.alpha_composite(bg, img).convert("RGB")
            elif img.mode != "RGB":
                img = img.convert("RGB")

            resampling = getattr(Image, "Resampling", Image).LANCZOS
            fitted = ImageOps.fit(img, (size, size), method=resampling)
            enhanced = ImageOps.autocontrast(fitted, cutoff=1)
            if ImageFilter is not None:
                enhanced = enhanced.filter(ImageFilter.UnsharpMask(radius=1.0, percent=125, threshold=2))
            if ImageEnhance is not None:
                enhanced = ImageEnhance.Sharpness(enhanced).enhance(1.55)
                enhanced = ImageEnhance.Color(enhanced).enhance(1.15)
            enhanced = enhanced.point(_GAMMA_LUT)
            gray = ImageOps.autocontrast(enhanced.convert("L"), cutoff=1)
            return PreparedCover(
                size=size,
                rgb_bytes=enhanced.tobytes(),
                lum_bytes=gray.tobytes(),
            )
    except Exception:
        return None


def _tangent_glyph(theta: float) -> str:
    """Returns an ASCII tangent character around a circle at angle theta."""
    a = (theta + math.pi * 0.5) % math.pi
    if a < math.pi * 0.125 or a >= math.pi * 0.875:
        return "-"
    if a < math.pi * 0.375:
        return "\\"
    if a < math.pi * 0.625:
        return "|"
    return "/"


def render_3d_disc_frame(
    prepared: PreparedCover | None,
    box_width: int,
    box_height: int,
    ax: float = 0.22,
    ay: float = -0.18,
    az: float = 0.0,
    cell_aspect: float = 2.0,
    colored: bool = True,
    halfblock: bool = False,
) -> Text:
    """Renders one frame of the 3-axis (X, Y, Z) rotating 3D disc filled with cover art."""
    if box_width < 8 or box_height < 5:
        return render_placeholder(max(1, box_width), max(1, box_height))

    radius_y = max(3.0, (min(float(box_height), float(box_width) / cell_aspect) - 0.8) * 0.485)
    radius_x = radius_y * cell_aspect
    cx = (box_width - 1) * 0.5
    cy = (box_height - 1) * 0.5

    # 3x3 rotation matrix R = Rz(az) @ Ry(ay) @ Rx(ax)
    cos_x, sin_x = math.cos(ax), math.sin(ax)
    cos_y, sin_y = math.cos(ay), math.sin(ay)
    cos_z, sin_z = math.cos(az), math.sin(az)

    m00 = cos_z * cos_y
    m10 = sin_z * cos_y
    m20 = -sin_y

    m01 = cos_z * sin_y * sin_x - sin_z * cos_x
    m11 = sin_z * sin_y * sin_x + cos_z * cos_x
    m21 = cos_y * sin_x

    m02 = cos_z * sin_y * cos_x + sin_z * sin_x
    m12 = sin_z * sin_y * cos_x - cos_z * sin_x
    m22 = cos_y * cos_x

    half_t = 0.055
    face_sign = 1.0 if m22 >= 0.0 else -1.0
    h_face = face_sign * half_t
    abs_m22 = abs(m22)
    face_valid = abs_m22 > 1e-4
    inv_m22 = (1.0 / m22) if face_valid else 0.0

    cyl_a = max(0.0, 1.0 - m22 * m22)
    cyl_valid = cyl_a > 1e-5
    inv_cyl_a = (1.0 / cyl_a) if cyl_valid else 0.0

    # Surface lighting for visible 3D depth across arbitrary tilt angles
    face_light = (0.64 + 0.36 * abs_m22) * (1.0 if face_sign > 0.0 else 0.90)
    cover_limit = 0.955
    cover_limit_inv = 1.0 / cover_limit
    spindle_outer = 0.068
    spindle_hole = 0.040

    if prepared is not None:
        tex_size = prepared.size
        tex_max = tex_size - 1
        rgb_bytes = prepared.rgb_bytes
        lum_bytes = prepared.lum_bytes
    else:
        tex_size = 0
        tex_max = 0
        rgb_bytes = b""
        lum_bytes = b""

    ramp = _DISC_RAMP
    ramp_len = len(ramp) - 1
    black_bg = Style(color="#000000", bgcolor="#000000")

    # Tight bounding box for unit-radius 3D disc to skip empty background rows
    min_row = max(0, int(math.floor(cy - radius_y * 1.08)))
    max_row = min(box_height - 1, int(math.ceil(cy + radius_y * 1.08)))
    min_col = max(0, int(math.floor(cx - radius_x * 1.08)))
    max_col = min(box_width - 1, int(math.ceil(cx + radius_x * 1.08)))

    def _sample_point(sx: float, sy: float) -> tuple[str, int, int, int, int, bool]:
        """Returns (ascii_char, r, g, b, lum, bold) or blank background tuple."""
        if sx * sx + sy * sy > 1.04:
            return (" ", 0, 0, 0, 0, False)

        z_face = -1e9
        u_face = 0.0
        v_face = 0.0
        r2_face = 9.0
        hit_face = False
        dot_n = sx * m02 + sy * m12

        if face_valid:
            z_f = (h_face - dot_n) * inv_m22
            u_f = sx * m00 + sy * m10 + z_f * m20
            v_f = sx * m01 + sy * m11 + z_f * m21
            r2 = u_f * u_f + v_f * v_f
            if r2 <= 1.0:
                hit_face = True
                z_face = z_f
                u_face = u_f
                v_face = v_f
                r2_face = r2

        hit_rim = False
        z_cyl = -1e9
        if cyl_valid:
            u0 = sx * m00 + sy * m10
            v0 = sx * m01 + sy * m11
            b_val = u0 * m20 + v0 * m21
            c_val = u0 * u0 + v0 * v0 - 1.0
            disc = b_val * b_val - cyl_a * c_val
            if disc >= 0.0:
                z_c = (-b_val + math.sqrt(disc)) * inv_cyl_a
                h_c = dot_n + z_c * m22
                if -half_t <= h_c <= half_t:
                    hit_rim = True
                    z_cyl = z_c

        if not hit_face and not hit_rim:
            return (" ", 0, 0, 0, 0, False)

        # Cylindrical disc edge (visible 3D thickness when tilted along X/Y)
        if hit_rim and (not hit_face or z_cyl >= z_face):
            u_r = sx * m00 + sy * m10 + z_cyl * m20
            v_r = sx * m01 + sy * m11 + z_cyl * m21
            # Rim normal view-projection: u_r*m20 + v_r*m21 = B + A*z_cyl = sqrt(disc)
            nz_rim = max(0.15, min(1.0, abs(u_r * m20 + v_r * m21)))
            shade = int(95 + 150 * nz_rim)
            ang = math.atan2(sy, sx)
            ch = "=" if abs(m12) > abs(m02) else _tangent_glyph(ang)
            if nz_rim > 0.72:
                ch = "#"
            return (ch, shade, shade, shade, shade, nz_rim > 0.65)

        r = math.sqrt(r2_face)
        if r <= spindle_hole:
            return (" ", 0, 0, 0, 0, False)

        if r <= spindle_outer:
            shade = int(235 * face_light)
            return ("o", shade, shade, shade, shade, True)

        if r > cover_limit:
            theta = math.atan2(v_face, u_face)
            highlight = abs(math.cos(2.0 * theta)) > 0.88
            ch = "@" if highlight else _tangent_glyph(math.atan2(sy, sx))
            shade = int((248 if highlight else 165) * face_light)
            return (ch, shade, shade, shade, shade, highlight)

        # Cover artwork fills almost the entire disc face
        if tex_size > 0:
            u_tex = u_face if face_sign > 0.0 else -u_face
            px = min(tex_max, max(0, int(((u_tex * cover_limit_inv) * 0.5 + 0.5) * tex_max + 0.5)))
            py = min(tex_max, max(0, int(((v_face * cover_limit_inv) * 0.5 + 0.5) * tex_max + 0.5)))
            idx = py * tex_size + px
            lum = int(lum_bytes[idx] * face_light)
            idx3 = idx * 3
            rc = min(255, int(rgb_bytes[idx3] * face_light))
            gc = min(255, int(rgb_bytes[idx3 + 1] * face_light))
            bc = min(255, int(rgb_bytes[idx3 + 2] * face_light))

            ch = ramp[(max(0, min(255, lum)) * ramp_len) // 255]
            if ch == " ":
                ch = "."
                lum_out = max(36, lum)
                rc = max(36, rc)
                gc = max(36, gc)
                bc = max(36, bc)
            else:
                lum_out = max(62, lum)
                rc = max(44, rc)
                gc = max(44, gc)
                bc = max(44, bc)
            return (ch, rc, gc, bc, lum_out, lum_out > 210)

        # Fallback 3D disc pattern when track has no cover art
        theta = math.atan2(v_face, u_face)
        spoke = abs(math.cos(2.0 * theta))
        ring = int(r * 24.0) % 2
        if spoke > 0.90:
            shade = int(215 * face_light)
            return ("*", shade, shade, shade, shade, True)
        ch = _tangent_glyph(math.atan2(sy, sx)) if ring == 0 else "."
        shade = int((115 if ring == 0 else 72) * face_light)
        return (ch, shade, shade, shade, shade, False)

    canvas = Text()
    blank_row = " " * box_width

    for row in range(box_height):
        if row > 0:
            canvas.append("\n")
        if row < min_row or row > max_row:
            canvas.append(blank_row, style=black_bg)
            continue

        if min_col > 0:
            canvas.append(" " * min_col, style=black_bg)

        run_chars: list[str] = []
        run_style: Style | None = None

        def _flush() -> None:
            nonlocal run_chars, run_style
            if run_chars and run_style is not None:
                canvas.append("".join(run_chars), style=run_style)
                run_chars = []

        if halfblock:
            sy_top = (row - 0.25 - cy) / radius_y
            sy_bot = (row + 0.25 - cy) / radius_y
            for col in range(min_col, max_col + 1):
                sx = (col - cx) / radius_x
                t_ch, tr, tg, tb, _, _ = _sample_point(sx, sy_top)
                b_ch, br, bg_g, bb, _, _ = _sample_point(sx, sy_bot)
                if t_ch == " " and b_ch == " ":
                    ch = " "
                    st = black_bg
                else:
                    ch = "▀"
                    st = _halfblock_style(tr, tg, tb, br, bg_g, bb)
                if st != run_style:
                    _flush()
                    run_style = st
                run_chars.append(ch)
        else:
            sy = (row - cy) / radius_y
            for col in range(min_col, max_col + 1):
                sx = (col - cx) / radius_x
                ch, rc, gc, bc, lum, bold = _sample_point(sx, sy)
                if ch == " ":
                    st = black_bg
                elif colored:
                    st = _rgb_style(rc, gc, bc, bold=bold)
                else:
                    st = _gray_style(lum, bold=bold)
                if st != run_style:
                    _flush()
                    run_style = st
                run_chars.append(ch)

        _flush()
        if max_col < box_width - 1:
            canvas.append(" " * (box_width - 1 - max_col), style=black_bg)

    return canvas


def render_vinyl_disc_frames(
    image_bytes: bytes | None,
    box_width: int,
    box_height: int,
    num_frames: int = 24,
    cell_aspect: float = 2.0,
    colored: bool = True,
) -> list[Text]:
    """Generates a sequence of 3-axis spinning 3D disc frames filled with cover art."""
    if box_width < 8 or box_height < 5:
        return [render_placeholder(max(1, box_width), max(1, box_height))]

    prepared = prepare_disc_cover(image_bytes)
    count = max(1, num_frames)
    frames: list[Text] = []
    for frame_idx in range(count):
        t = frame_idx * (2.0 * math.pi / count)
        ax = 0.35 * math.sin(t)
        ay = 0.42 * math.cos(t)
        az = t
        frames.append(
            render_3d_disc_frame(
                prepared=prepared,
                box_width=box_width,
                box_height=box_height,
                ax=ax,
                ay=ay,
                az=az,
                cell_aspect=cell_aspect,
                colored=colored,
                halfblock=False,
            )
        )
    return frames


class CoverRenderer:
    """Converts cover bytes into terminal graphics with size- and hash-keyed caching."""

    def __init__(
        self,
        preferred_backend: str = "auto",
        cell_aspect_ratio: float = 2.0,
        max_cache_entries: int = 24,
    ) -> None:
        self.protocol = detect_terminal_protocol(preferred_backend)
        self.cell_aspect_ratio = cell_aspect_ratio
        self._max_cache_entries = max_cache_entries
        self._cache: OrderedDict[tuple[Any, ...], CoverRenderResult] = OrderedDict()
        self._disc_cache: OrderedDict[tuple[Any, ...], list[Text]] = OrderedDict()
        self._prepared_cache: OrderedDict[str, PreparedCover | None] = OrderedDict()

    def set_backend(self, preferred_backend: str) -> TerminalProtocol:
        """Updates the active rendering protocol and clears cached renders."""
        self.protocol = detect_terminal_protocol(preferred_backend)
        self._cache.clear()
        return self.protocol

    def prepare_cover(self, image_bytes: bytes | None) -> PreparedCover | None:
        """Prepares and caches cover artwork texture for fast 3D disc rendering."""
        if not image_bytes:
            return None
        img_hash = hashlib.blake2b(image_bytes, digest_size=12).hexdigest()
        if img_hash in self._prepared_cache:
            self._prepared_cache.move_to_end(img_hash)
            return self._prepared_cache[img_hash]
        prepared = prepare_disc_cover(image_bytes)
        self._prepared_cache[img_hash] = prepared
        if len(self._prepared_cache) > self._max_cache_entries:
            self._prepared_cache.popitem(last=False)
        return prepared

    def render_3d_disc(
        self,
        prepared: PreparedCover | None,
        box_width: int,
        box_height: int,
        ax: float = 0.22,
        ay: float = -0.18,
        az: float = 0.0,
        colored: bool = True,
        halfblock: bool = False,
    ) -> Text:
        """Renders one 3D disc frame at the given 3-axis angles."""
        return render_3d_disc_frame(
            prepared=prepared,
            box_width=box_width,
            box_height=box_height,
            ax=ax,
            ay=ay,
            az=az,
            cell_aspect=self.cell_aspect_ratio,
            colored=colored,
            halfblock=halfblock,
        )

    def render_disc_frames(
        self,
        image_bytes: bytes | None,
        box_width: int,
        box_height: int,
        num_frames: int = 24,
        colored: bool = True,
    ) -> list[Text]:
        """Returns a cached sequence of spinning 3D disc frames."""
        img_hash = hashlib.blake2b(image_bytes, digest_size=12).hexdigest() if image_bytes else "none"
        key = (img_hash, box_width, box_height, num_frames, colored)
        if key in self._disc_cache:
            self._disc_cache.move_to_end(key)
            return self._disc_cache[key]

        frames = render_vinyl_disc_frames(
            image_bytes=image_bytes,
            box_width=box_width,
            box_height=box_height,
            num_frames=num_frames,
            cell_aspect=self.cell_aspect_ratio,
            colored=colored,
        )
        self._disc_cache[key] = frames
        if len(self._disc_cache) > 8:
            self._disc_cache.popitem(last=False)
        return frames

    def clear_sequence(self, box_region: tuple[int, int, int, int] | None = None) -> str:
        """Returns the escape sequence required to clear previously drawn native images."""
        if self.protocol == TerminalProtocol.KITTY:
            return "\x1b_Ga=d,d=I,i=1,q=2\x1b\\"
        if self.protocol == TerminalProtocol.ITERM2 and box_region is not None:
            bx, by, bw, bh = box_region
            if bw <= 0 or bh <= 0:
                return ""
            blank = " " * bw
            lines = "".join(f"\x1b[{by + 1 + r};{bx + 1}H{blank}" for r in range(bh))
            return f"\x1b7{lines}\x1b8"
        return ""

    def render(
        self,
        image_bytes: bytes | None,
        box_width: int,
        box_height: int,
        region_x: int = 0,
        region_y: int = 0,
    ) -> CoverRenderResult:
        """Renders cover artwork fitted to the requested terminal widget bounds."""
        if box_width < 2 or box_height < 1:
            return CoverRenderResult(protocol=self.protocol, renderable=Text(""), has_image=False)

        if not image_bytes or Image is None:
            return CoverRenderResult(
                protocol=self.protocol,
                renderable=render_placeholder(box_width, box_height),
                escape_sequence=self.clear_sequence((region_x, region_y, box_width, box_height)),
                has_image=False,
            )

        img_hash = hashlib.blake2b(image_bytes, digest_size=12).hexdigest()
        cache_key = (
            img_hash,
            self.protocol.value,
            box_width,
            box_height,
            region_x if self.protocol.is_native_graphic else 0,
            region_y if self.protocol.is_native_graphic else 0,
        )
        if cache_key in self._cache:
            self._cache.move_to_end(cache_key)
            return self._cache[cache_key]

        try:
            with Image.open(BytesIO(image_bytes)) as opened:
                img = ImageOps.exif_transpose(opened)
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGBA")
                else:
                    img = img.copy()
        except Exception:
            return CoverRenderResult(
                protocol=self.protocol,
                renderable=render_placeholder(box_width, box_height),
                escape_sequence=self.clear_sequence((region_x, region_y, box_width, box_height)),
                has_image=False,
            )

        draw_cols, draw_rows, off_x, off_y = compute_fitted_box(
            img.width,
            img.height,
            box_width,
            box_height,
            cell_aspect=self.cell_aspect_ratio,
        )

        if self.protocol == TerminalProtocol.ASCII:
            result = self._render_ascii(img, draw_cols, draw_rows, off_x, off_y)
        elif self.protocol == TerminalProtocol.KITTY:
            result = self._render_kitty(img, draw_cols, draw_rows, region_x + off_x, region_y + off_y)
        elif self.protocol == TerminalProtocol.ITERM2:
            result = self._render_iterm2(
                img,
                draw_cols,
                draw_rows,
                region_x + off_x,
                region_y + off_y,
                clear_box=(region_x, region_y, box_width, box_height),
            )
        elif self.protocol == TerminalProtocol.CHAFA:
            result = self._render_chafa(img, draw_cols, draw_rows, box_width, box_height, off_x, off_y)
        else:
            result = self._render_halfblock(img, draw_cols, draw_rows, box_width, box_height, off_x, off_y)

        self._cache[cache_key] = result
        if len(self._cache) > self._max_cache_entries:
            self._cache.popitem(last=False)
        return result

    def _encode_png(self, img: Image.Image, max_px_w: int, max_px_h: int) -> bytes:
        """Resizes the image preserving aspect ratio and encodes it as PNG."""
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        resized = ImageOps.contain(img, (max(16, max_px_w), max(16, max_px_h)), method=resampling)
        buf = BytesIO()
        resized.save(buf, format="PNG", optimize=False)
        return buf.getvalue()

    def _render_kitty(
        self,
        img: Image.Image,
        draw_cols: int,
        draw_rows: int,
        abs_x: int,
        abs_y: int,
    ) -> CoverRenderResult:
        png_bytes = self._encode_png(img, min(800, draw_cols * 20), min(800, draw_rows * 40))
        seq = build_kitty_sequence(
            png_bytes=png_bytes,
            col_1based=abs_x + 1,
            row_1based=abs_y + 1,
            draw_cols=draw_cols,
            draw_rows=draw_rows,
        )
        return CoverRenderResult(
            protocol=TerminalProtocol.KITTY,
            renderable=Text(""),
            escape_sequence=seq,
            has_image=True,
        )

    def _render_iterm2(
        self,
        img: Image.Image,
        draw_cols: int,
        draw_rows: int,
        abs_x: int,
        abs_y: int,
        clear_box: tuple[int, int, int, int],
    ) -> CoverRenderResult:
        png_bytes = self._encode_png(img, min(640, draw_cols * 18), min(640, draw_rows * 36))
        seq = build_iterm2_sequence(
            png_bytes=png_bytes,
            col_1based=abs_x + 1,
            row_1based=abs_y + 1,
            draw_cols=draw_cols,
            draw_rows=draw_rows,
            clear_box=clear_box,
        )
        return CoverRenderResult(
            protocol=TerminalProtocol.ITERM2,
            renderable=Text(""),
            escape_sequence=seq,
            has_image=True,
        )

    def _render_ascii(
        self,
        img: Image.Image,
        draw_cols: int,
        draw_rows: int,
        off_x: int,
        off_y: int,
    ) -> CoverRenderResult:
        """Renders monochrome ASCII artwork on a pure black (#000000) background."""
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        work = img
        if work.mode == "RGBA":
            bg = Image.new("RGBA", work.size, (0, 0, 0, 255))
            work = Image.alpha_composite(bg, work).convert("L")
        else:
            work = work.convert("L")

        work = ImageOps.autocontrast(work, cutoff=2)
        scaled = work.resize((draw_cols, draw_rows), resample=resampling)
        pixels = scaled.load()
        ramp = " .:-=+*#%@"
        ramp_len = len(ramp) - 1

        canvas = Text()
        for _ in range(off_y):
            canvas.append("\n")

        left_pad = " " * off_x
        for row in range(draw_rows):
            if row > 0:
                canvas.append("\n")
            if left_pad:
                canvas.append(left_pad, style=Style(bgcolor="#000000"))
            for col in range(draw_cols):
                lum = int(pixels[col, row])
                ch = ramp[(lum * ramp_len) // 255]
                # Lift darker shades so subtle artwork contours stay legible on #000000
                shade = max(48, lum) if ch != " " else 0
                style = Style(color=f"#{shade:02x}{shade:02x}{shade:02x}", bgcolor="#000000")
                canvas.append(ch, style=style)

        return CoverRenderResult(protocol=TerminalProtocol.ASCII, renderable=canvas, has_image=True)

    def _render_chafa(
        self,
        img: Image.Image,
        draw_cols: int,
        draw_rows: int,
        box_width: int,
        box_height: int,
        off_x: int,
        off_y: int,
    ) -> CoverRenderResult:
        chafa_bin = _find_chafa_binary()
        if not chafa_bin:
            return self._render_halfblock(img, draw_cols, draw_rows, box_width, box_height, off_x, off_y)

        term_program = os.environ.get("TERM_PROGRAM", "").lower()
        colorterm = os.environ.get("COLORTERM", "").lower()
        color_mode = "240" if (term_program == "apple_terminal" and "truecolor" not in colorterm) else "full"

        png_bytes = self._encode_png(img, draw_cols * 8, draw_rows * 16)
        cmd = [
            chafa_bin,
            "-f",
            "symbols",
            f"--size={draw_cols}x{draw_rows}",
            "-c",
            color_mode,
            "--symbols=half+block",
            "-",
        ]
        try:
            proc = subprocess.run(cmd, input=png_bytes, capture_output=True, timeout=2.0, check=True)
            ansi_out = proc.stdout.decode("utf-8", errors="replace").rstrip("\r\n")
            parsed = Text.from_ansi(ansi_out)
            lines = parsed.split("\n")

            centered = Text()
            for _ in range(off_y):
                centered.append("\n")
            for idx, line in enumerate(lines[:box_height]):
                if idx > 0:
                    centered.append("\n")
                if off_x > 0:
                    centered.append(" " * off_x)
                centered.append_text(line)
            return CoverRenderResult(protocol=TerminalProtocol.CHAFA, renderable=centered, has_image=True)
        except Exception:
            return self._render_halfblock(img, draw_cols, draw_rows, box_width, box_height, off_x, off_y)

    def _render_halfblock(
        self,
        img: Image.Image,
        draw_cols: int,
        draw_rows: int,
        box_width: int,
        box_height: int,
        off_x: int,
        off_y: int,
    ) -> CoverRenderResult:
        """Renders color cover artwork using Unicode '▀' half-blocks (2 vertical pixels/cell)."""
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        rgb_img = img
        if rgb_img.mode == "RGBA":
            bg = Image.new("RGBA", rgb_img.size, (0, 0, 0, 255))
            rgb_img = Image.alpha_composite(bg, rgb_img).convert("RGB")
        elif rgb_img.mode != "RGB":
            rgb_img = rgb_img.convert("RGB")

        scaled = rgb_img.resize((draw_cols, draw_rows * 2), resample=resampling)
        pixels = scaled.load()

        canvas = Text()
        for _ in range(off_y):
            canvas.append("\n")

        left_pad = " " * off_x
        for row in range(draw_rows):
            if row > 0:
                canvas.append("\n")
            if left_pad:
                canvas.append(left_pad)
            y_top = row * 2
            y_bot = y_top + 1
            for col in range(draw_cols):
                r1, g1, b1 = pixels[col, y_top]
                r2, g2, b2 = pixels[col, y_bot]
                style = Style(
                    color=f"#{r1:02x}{g1:02x}{b1:02x}",
                    bgcolor=f"#{r2:02x}{g2:02x}{b2:02x}",
                )
                canvas.append("▀", style=style)

        return CoverRenderResult(protocol=TerminalProtocol.HALFBLOCK, renderable=canvas, has_image=True)

"""Zero-dependency PDF 1.4 generator for Basic Fantasy Folio character sheets and party packets."""

from __future__ import annotations

import zlib
from typing import Any

from .data_loader import GameData
from .rules import ABILITY_KEYS, compute_sheet, fmt_mod

PAGE_WIDTH = 612.0   # US Letter width in points (8.5 in)
PAGE_HEIGHT = 792.0  # US Letter height in points (11 in)
MARGIN_X = 36.0      # 0.5 in horizontal margin
MARGIN_TOP = 36.0
MARGIN_BOTTOM = 36.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X

# Archival ink & paper palette (RGB 0..1)
CLR_INK = (0.12, 0.11, 0.10)
CLR_INK_2 = (0.28, 0.25, 0.22)
CLR_MUTED = (0.44, 0.41, 0.37)
CLR_ACCENT = (0.55, 0.16, 0.14)
CLR_RULE = (0.76, 0.72, 0.65)
CLR_RULE_LIGHT = (0.88, 0.85, 0.80)
CLR_BG_BOX = (0.96, 0.94, 0.90)
CLR_BG_ALT = (0.98, 0.97, 0.95)
CLR_WHITE = (1.0, 1.0, 1.0)

FONT_MAP = {
    "sans": "F1",        # Helvetica
    "sans_bold": "F2",   # Helvetica-Bold
    "serif": "F3",       # Times-Roman
    "serif_bold": "F4",  # Times-Bold
    "mono": "F5",        # Courier
    "mono_bold": "F6",   # Courier-Bold
}

_UNICODE_ASCII_SUBS = str.maketrans(
    {
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2192": "->",
        "\u2190": "<-",
        "\u2212": "-",
        "\u2026": "...",
        "\u2022": "*",
        "\u2605": "*",
        "\u00a0": " ",
    }
)


def _to_winansi_bytes(text: str) -> bytes:
    cleaned = ("" if text is None else str(text)).translate(_UNICODE_ASCII_SUBS)
    return cleaned.encode("cp1252", errors="replace")


def _pdf_escape(raw: bytes) -> bytes:
    out = bytearray()
    for b in raw:
        if b in (0x5C, 0x28, 0x29):  # \, (, )
            out.append(0x5C)
            out.append(b)
        elif 0x20 <= b <= 0xFF and b != 0x7F:
            out.append(b)
        else:
            out.append(0x20)
    return bytes(out)


def _approx_text_width(text: str, font_key: str, size: float) -> float:
    """Estimate PDF string width in points for standard Base-14 fonts."""
    if not text:
        return 0.0
    if font_key.startswith("mono"):
        return len(text) * size * 0.60
    narrow = set("iIljtf.,;:'!|[]() ")
    wide = set("MWmw@%&#")
    units = 0.0
    for ch in text:
        if ch in narrow:
            units += 0.29
        elif ch in wide:
            units += 0.78
        elif ch.isupper():
            units += 0.64
        elif ch.isdigit():
            units += 0.54
        else:
            units += 0.49
    scale = 1.04 if font_key.endswith("_bold") else 0.98
    return units * size * scale


def _wrap_text(text: str, max_width: float, font_key: str, size: float) -> list[str]:
    """Word-wrap text within max_width points, preserving explicit newlines."""
    paragraphs = ("" if text is None else str(text)).split("\n")
    lines: list[str] = []
    for para in paragraphs:
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            cand = f"{cur} {w}"
            if _approx_text_width(cand, font_key, size) <= max_width:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines or [""]


def _truncate_text(text: str, max_width: float, font_key: str, size: float) -> str:
    s = "" if text is None else str(text)
    if _approx_text_width(s, font_key, size) <= max_width:
        return s
    ellipsis = "..."
    while len(s) > 1 and _approx_text_width(s + ellipsis, font_key, size) > max_width:
        s = s[:-1]
    return s.rstrip() + ellipsis


class _PdfCanvas:
    """Simple multi-page US Letter PDF 1.4 vector & text builder."""

    def __init__(self, title: str = "Basic Fantasy Folio", ink_saver: bool = False) -> None:
        self.title = title
        self.ink_saver = bool(ink_saver)
        if self.ink_saver:
            self.clr_ink = (0.0, 0.0, 0.0)
            self.clr_ink_2 = (0.12, 0.12, 0.12)
            self.clr_muted = (0.28, 0.28, 0.28)
            self.clr_accent = (0.0, 0.0, 0.0)
            self.clr_rule = (0.25, 0.25, 0.25)
            self.clr_rule_light = (0.62, 0.62, 0.62)
            self.clr_bg_box: tuple[float, float, float] | None = None
            self.clr_bg_alt: tuple[float, float, float] | None = None
            self.clr_white: tuple[float, float, float] | None = None
        else:
            self.clr_ink = CLR_INK
            self.clr_ink_2 = CLR_INK_2
            self.clr_muted = CLR_MUTED
            self.clr_accent = CLR_ACCENT
            self.clr_rule = CLR_RULE
            self.clr_rule_light = CLR_RULE_LIGHT
            self.clr_bg_box = CLR_BG_BOX
            self.clr_bg_alt = CLR_BG_ALT
            self.clr_white = CLR_WHITE
        self.pages: list[list[bytes]] = []
        self._cur: list[bytes] = []
        self.new_page()

    def new_page(self) -> None:
        self._cur = []
        self.pages.append(self._cur)

    def _emit(self, cmd: str) -> None:
        self._cur.append(cmd.encode("ascii"))

    def rect(
        self,
        x: float,
        y_top: float,
        w: float,
        h: float,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_width: float = 0.6,
    ) -> None:
        if self.ink_saver:
            fill = None
        y_bottom = PAGE_HEIGHT - y_top - h
        parts: list[str] = ["q"]
        if fill is not None:
            parts.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke is not None:
            parts.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {line_width:.2f} w")
        parts.append(f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re")
        if fill is not None and stroke is not None:
            parts.append("B")
        elif fill is not None:
            parts.append("f")
        elif stroke is not None:
            parts.append("S")
        else:
            parts.append("n")
        parts.append("Q")
        self._emit(" ".join(parts))

    def line(
        self,
        x1: float,
        y1_top: float,
        x2: float,
        y2_top: float,
        color: tuple[float, float, float] | None = None,
        width: float = 0.6,
    ) -> None:
        col = color if color is not None else self.clr_rule
        yb1 = PAGE_HEIGHT - y1_top
        yb2 = PAGE_HEIGHT - y2_top
        self._emit(
            f"q {col[0]:.3f} {col[1]:.3f} {col[2]:.3f} RG {width:.2f} w "
            f"{x1:.2f} {yb1:.2f} m {x2:.2f} {yb2:.2f} l S Q"
        )

    def text(
        self,
        x: float,
        y_top: float,
        txt: str,
        font_key: str = "sans",
        size: float = 9.0,
        color: tuple[float, float, float] | None = None,
        align: str = "left",
    ) -> None:
        s = "" if txt is None else str(txt)
        if not s:
            return
        col = color if color is not None else self.clr_ink
        draw_x = x
        if align == "right":
            draw_x = x - _approx_text_width(s, font_key, size)
        elif align == "center":
            draw_x = x - (_approx_text_width(s, font_key, size) / 2.0)
        yb = PAGE_HEIGHT - y_top - (size * 0.78)
        font_id = FONT_MAP.get(font_key, "F1")
        escaped = _pdf_escape(_to_winansi_bytes(s))
        prefix = (
            f"q BT /{font_id} {size:.2f} Tf "
            f"{col[0]:.3f} {col[1]:.3f} {col[2]:.3f} rg "
            f"1 0 0 1 {draw_x:.2f} {yb:.2f} Tm ("
        ).encode("ascii")
        self._cur.append(prefix + escaped + b") Tj ET Q")

    def wrapped_block(
        self,
        x: float,
        y_top: float,
        max_width: float,
        txt: str,
        font_key: str = "sans",
        size: float = 8.5,
        leading: float = 11.0,
        color: tuple[float, float, float] | None = None,
        max_lines: int | None = None,
    ) -> float:
        col = color if color is not None else self.clr_ink_2
        lines = _wrap_text(txt, max_width, font_key, size)
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = _truncate_text(lines[-1], max_width, font_key, size)
        y = y_top
        for line in lines:
            if line:
                self.text(x, y, line, font_key=font_key, size=size, color=col)
            y += leading
        return y

    def section_title(self, x: float, y_top: float, w: float, title: str) -> float:
        self.text(x, y_top, title.upper(), font_key="mono_bold", size=7.8, color=self.clr_accent)
        self.line(x, y_top + 11.0, x + w, y_top + 11.0, color=self.clr_rule, width=0.7)
        return y_top + 15.0

    def to_bytes(self) -> bytes:
        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog_id = add_obj(b"")  # placeholder 1
        pages_id = add_obj(b"")    # placeholder 2
        info_id = add_obj(
            b"<< /Title ("
            + _pdf_escape(_to_winansi_bytes(self.title))
            + b") /Creator (Basic Fantasy Folio) /Producer (Basic Fantasy Folio Pure Python PDF) >>"
        )

        font_specs = [
            ("F1", "Helvetica"),
            ("F2", "Helvetica-Bold"),
            ("F3", "Times-Roman"),
            ("F4", "Times-Bold"),
            ("F5", "Courier"),
            ("F6", "Courier-Bold"),
        ]
        font_entries: list[str] = []
        for alias, base_font in font_specs:
            fid = add_obj(
                f"<< /Type /Font /Subtype /Type1 /BaseFont /{base_font} /Encoding /WinAnsiEncoding >>".encode(
                    "ascii"
                )
            )
            font_entries.append(f"/{alias} {fid} 0 R")
        resources_dict = f"<< /Font << {' '.join(font_entries)} >> >>".encode("ascii")

        page_ids: list[int] = []
        for cmds in self.pages:
            raw_stream = b"\n".join(cmds)
            compressed = zlib.compress(raw_stream, level=6)
            stream_id = add_obj(
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            )
            page_id = add_obj(
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {int(PAGE_WIDTH)} {int(PAGE_HEIGHT)}] "
                f"/Resources ".encode("ascii")
                + resources_dict
                + f" /Contents {stream_id} 0 R >>".encode("ascii")
            )
            page_ids.append(page_id)

        kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [ {kids_str} ] /Count {len(page_ids)} >>".encode(
            "ascii"
        )

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(body)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def _draw_character_sheet_on_canvas(c: _PdfCanvas, char: dict[str, Any], game: GameData) -> None:
    s = compute_sheet(char, game)
    x0 = MARGIN_X
    y = MARGIN_TOP

    # ── Header Band ──
    xp_box_w = 152.0
    title_w = CONTENT_WIDTH - xp_box_w - 12.0
    name = char.get("name") or "Unnamed Adventurer"
    c.text(x0, y, _truncate_text(name, title_w, "serif_bold", 20.0), font_key="serif_bold", size=20.0, color=c.clr_ink)
    meta_line1 = f"{s['race']['name']} {s.get('class_display_name', s['cls']['name'])}  |  Level {s['level']}  |  {char.get('alignment') or 'Neutral'}"
    meta_line2 = f"Player: {char.get('player') or '____________'}   Deity: {char.get('deity') or '____________'}"
    c.text(x0, y + 25.0, _truncate_text(meta_line1, title_w, "sans_bold", 9.5), font_key="sans_bold", size=9.5, color=c.clr_ink_2)
    c.text(x0, y + 38.0, _truncate_text(meta_line2, title_w, "sans", 8.5), font_key="sans", size=8.5, color=c.clr_muted)

    xp_x = x0 + CONTENT_WIDTH - xp_box_w
    c.rect(xp_x, y, xp_box_w, 50.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.7)
    next_xp = f"{s['xp_next']:,}" if s["xp_next"] is not None else "Max"
    if s.get("xp_surcharge_pct") and s["xp_next"] is not None:
        next_xp += f" (+{int(s['xp_surcharge_pct'])}% QC)"
    c.text(xp_x + 8, y + 5, f"XP:     {char.get('xp', 0):,}", font_key="mono", size=8.0, color=c.clr_ink)
    c.text(xp_x + 8, y + 16, f"Next:   {next_xp}", font_key="mono", size=7.6 if s.get("xp_surcharge_pct") else 8.0, color=c.clr_ink)
    c.text(xp_x + 8, y + 27, f"XP Adj: {fmt_mod(s['xp_pct'])}%", font_key="mono", size=8.0, color=c.clr_ink)
    c.text(xp_x + 8, y + 38, f"HD:     {s['hd_label']}", font_key="mono_bold", size=8.0, color=c.clr_accent)

    y += 56.0
    c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_accent, width=1.4)
    y += 10.0

    # ── Vital Stat Strip (5 boxes) ──
    ac_disp = f"{s['ac']} [{s['ac_desc']}]" if s.get("show_descending_ac") else str(s["ac"])
    if s["ac_vs_large"] != s["ac"]:
        ac_disp += f" ({s['ac_vs_large']} lg)"
    vitals = [
        ("HIT POINTS", str(s["hp"])),
        ("ARMOR CLASS", ac_disp),
        ("MELEE AB", fmt_mod(s["melee_ab"])),
        ("RANGED AB", fmt_mod(s["ranged_ab"])),
        ("MOVE / RND", f"{s['move_ft']}'"),
    ]
    gap = 6.0
    box_w = (CONTENT_WIDTH - gap * 4) / 5.0
    for idx, (lbl, val) in enumerate(vitals):
        bx = x0 + idx * (box_w + gap)
        c.rect(bx, y, box_w, 36.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.6)
        v_size = 12.0 if len(val) > 7 else 14.0
        c.text(bx + box_w / 2.0, y + 6.5, val, font_key="serif_bold", size=v_size, color=c.clr_ink, align="center")
        c.text(bx + box_w / 2.0, y + 24.0, lbl, font_key="mono", size=6.8, color=c.clr_muted, align="center")
    y += 46.0

    # ── Main Two-Column Section ──
    left_w = 176.0
    col_gap = 14.0
    right_x = x0 + left_w + col_gap
    right_w = CONTENT_WIDTH - left_w - col_gap

    yl = y
    yr = y

    # Left Col: Ability Scores
    yl = c.section_title(x0, yl, left_w, "Ability Scores")
    for idx, k in enumerate(ABILITY_KEYS):
        bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
        c.rect(x0, yl, left_w, 17.0, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
        c.text(x0 + 6, yl + 4.0, k, font_key="sans_bold", size=8.5, color=c.clr_ink)
        c.text(x0 + 106, yl + 4.0, str(s["scores"][k]), font_key="mono_bold", size=9.5, color=c.clr_ink, align="right")
        c.text(x0 + left_w - 8, yl + 4.0, f"({fmt_mod(s['mods'][k])})", font_key="mono", size=8.5, color=c.clr_ink_2, align="right")
        yl += 17.0
    yl += 10.0

    # Left Col: Saving Throws
    yl = c.section_title(x0, yl, left_w, "Saving Throws (d20 >= Target)")
    for idx, sv in enumerate(s["saves"]):
        bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
        c.rect(x0, yl, left_w, 17.0, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
        b_parts: list[str] = []
        if sv.get("bonus"):
            b_parts.append(f"+{sv['bonus']}R")
        if sv.get("wis_bonus"):
            b_parts.append(f"{fmt_mod(sv['wis_bonus'])}W")
        bonus_txt = f" ({' '.join(b_parts)})" if b_parts else ""
        c.text(x0 + 6, yl + 4.0, _truncate_text(sv["label"] + bonus_txt, left_w - 36, "sans", 8.0), font_key="sans", size=8.0, color=c.clr_ink)
        c.text(x0 + left_w - 8, yl + 4.0, str(sv["target"]), font_key="mono_bold", size=9.0, color=c.clr_accent, align="right")
        yl += 17.0
    yl += 10.0

    # Left Col: Character Details & Languages
    yl = c.section_title(x0, yl, left_w, "Details & Languages")
    detail_lines = [
        f"Age: {char.get('age') or '-'}  |  Ht: {char.get('height') or '-'}",
        f"Wt: {char.get('weight') or '-'}  |  Init: {fmt_mod(s['initiative_mod'])}",
        f"Max Retainers: {s['retainers']} (Loyalty {s['loyalty']})",
        f"Languages: {', '.join(s['languages'])}",
    ]
    for dl in detail_lines:
        yl = c.wrapped_block(x0, yl, left_w, dl, font_key="sans", size=8.0, leading=10.5, color=c.clr_ink_2)
    yl += 8.0

    # Right Col: Armor & Weapons
    yr = c.section_title(right_x, yr, right_w, "Armor & Weapons")
    armor_line = f"Armor: {s['armor']['name']} (AC {s['armor']['ac']})  |  Shield: {s['shield']['name']} (+{s['shield']['ac_bonus']} AC)"
    yr = c.wrapped_block(right_x, yr, right_w, armor_line, font_key="sans", size=8.3, leading=11.0, color=c.clr_ink)
    yr += 3.0

    # Weapons Table Header
    c.rect(right_x, yr, right_w, 15.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
    c.text(right_x + 5, yr + 3.5, "Weapon", font_key="sans_bold", size=7.8, color=c.clr_ink)
    c.text(right_x + 175, yr + 3.5, "AB", font_key="sans_bold", size=7.8, color=c.clr_ink, align="right")
    c.text(right_x + 255, yr + 3.5, "Damage", font_key="sans_bold", size=7.8, color=c.clr_ink, align="right")
    c.text(right_x + right_w - 6, yr + 3.5, "Range", font_key="sans_bold", size=7.8, color=c.clr_ink, align="right")
    yr += 15.0

    weapons_list = s["weapons"] or [{"name": "Unarmed", "type": "melee", "damage": "1d2", "range": "Melee"}]
    for idx, w in enumerate(weapons_list[:8]):
        ab = s["ranged_ab"] if w.get("type") == "ranged" else s["melee_ab"]
        dmg_mod = fmt_mod(s["mods"]["STR"]) if w.get("type") == "melee" and s["mods"]["STR"] != 0 else ""
        bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
        c.rect(right_x, yr, right_w, 15.5, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
        c.text(right_x + 5, yr + 3.5, _truncate_text(w["name"], 135, "sans_bold", 8.0), font_key="sans_bold", size=8.0, color=c.clr_ink)
        c.text(right_x + 175, yr + 3.5, fmt_mod(ab), font_key="mono", size=8.0, color=c.clr_ink, align="right")
        c.text(right_x + 255, yr + 3.5, f"{w['damage']}{dmg_mod}", font_key="mono", size=8.0, color=c.clr_ink, align="right")
        c.text(right_x + right_w - 6, yr + 3.5, _truncate_text(str(w.get("range") or "Melee"), 80, "sans", 7.8), font_key="sans", size=7.8, color=c.clr_muted, align="right")
        yr += 15.5
    yr += 10.0

    # Right Col: Equipment & Treasure
    yr = c.section_title(right_x, yr, right_w, "Equipment & Treasure")
    if s.get("encumbrance_mode") == "slots":
        coin_note = f" [incl. {s['coin_slots']} coin slots]" if s.get("include_coin_weight") and s.get("coin_slots") else ""
        load_line = f"Gold: {s['remaining_gp']} gp  |  Slots: {s['total_slots']}/{s['slots_light']} ({s['enc_tier']}, heavy {s['slots_heavy']}){coin_note}"
        gear_txt = ", ".join(f"{g['name']} ({g.get('slots', 1)}s)" for g in s["gear"]) or "None carried."
    else:
        coin_note = f" [incl. {s['coin_weight']} lb coins]" if s.get("include_coin_weight") and s.get("coin_weight") else ""
        load_line = f"Gold: {s['remaining_gp']} gp  |  Load: {s['total_weight']} lbs ({s['enc_tier']}, light <= {s['light_limit']} lb){coin_note}"
        gear_txt = ", ".join(f"{g['name']} ({g['weight']} lb)" for g in s["gear"]) or "None carried."
    c.text(right_x, yr, _truncate_text(load_line, right_w, "sans_bold", 7.8), font_key="sans_bold", size=7.8, color=c.clr_ink)
    yr += 11.5
    yr = c.wrapped_block(right_x, yr, right_w, gear_txt, font_key="sans", size=8.0, leading=10.5, color=c.clr_ink_2, max_lines=5)
    yr += 8.0

    # Right Col: Magic Items
    if s["magic_items"]:
        yr = c.section_title(right_x, yr, right_w, f"Magic Items ({s['magic_item_chance_pct']}%/slot at Level {s['level']})")
        for mi in s["magic_items"][:6]:
            desc = f" -- {mi['desc']}" if mi.get("desc") else ""
            yr = c.wrapped_block(right_x + 4, yr, right_w - 4, f"* {mi['name']}{desc}", font_key="sans", size=8.0, leading=10.5, color=c.clr_ink_2, max_lines=2)
        yr += 6.0

    # Bottom Full-Width Abilities / Spells / Notes (below max(yl, yr))
    yb = max(yl, yr) + 4.0
    bottom_blocks: list[tuple[str, str]] = []

    traits = list(s["race"].get("traits", [])) + list(s["cls"].get("features", []))
    traits.extend(f"[{s['quasi_class_name']}] {qf}" for qf in (s.get("quasi_class_features") or []))
    if traits:
        bottom_blocks.append(("Racial & Class Abilities", "\n".join(f"* {t}" for t in traits)))
    if s["thief_skills"]:
        sk = "  |  ".join(f"{k}: {v}%" for k, v in s["thief_skills"].items())
        bottom_blocks.append(("Thief Abilities (d% <= target)", sk))
    if s["turn_undead"]:
        tu = "  |  ".join(f"{k}: {v}" for k, v in s["turn_undead"].items())
        bottom_blocks.append((f"Turn Undead -- Level {s['level']} (d20 >= target)", tu))
    if s["spell_slots"] or s.get("cantrips_known") or char.get("spells_known"):
        slot_hdr = ", ".join(
            f"L0:{v}" if k == "0" else f"L{k}:{v}"
            for k, v in s["spell_slots"].items()
        ) if s["spell_slots"] else "None"
        sp_lines: list[str] = []
        if s.get("cantrips_known"):
            sp_lines.append("Cantrips/Orisons (L0): " + ", ".join(s["cantrips_known"]))
        if char.get("spells_known"):
            sp_lines.append("Spells: " + ", ".join(char["spells_known"]))
        known_txt = "\n".join(sp_lines) if sp_lines else "None prepared"
        bottom_blocks.append((f"Cantrips & Spells ({slot_hdr})" if s.get("cantrip_slots") or s.get("cantrips_known") else f"Spells ({slot_hdr})", known_txt))
    if s.get("secondary_skills"):
        sk_lines = [
            f"* {sk['text']} -- {sk['skill_bonus']}" if sk.get("skill_bonus") else f"* {sk['text']}"
            for sk in s["secondary_skills"]
        ]
        bottom_blocks.append(("Secondary Skills & Specialties (Ref.)", "\n".join(sk_lines)))
    if s["retinue_retainers"]:
        ret_lines = [
            f"* {r.get('name', 'Retainer')} ({r.get('race_name', '')} {r.get('class_name', '')} L{r.get('level', 1)}) -- "
            f"HP {r.get('hp', 1)}, AC {r.get('ac', 11)}, AB {fmt_mod(int(r.get('melee_ab', 0)))}, {r.get('primary_weapon', '')}, Loyalty {r.get('loyalty', s['loyalty'])}"
            for r in s["retinue_retainers"]
        ]
        bottom_blocks.append((f"Retainers ({len(s['retinue_retainers'])}/{s['retainers']} -- 1/2 XP & 15% Share)", "\n".join(ret_lines)))
    if s["retinue_followers"]:
        fb = s["retinue_followers"]
        f_lines = []
        lt = fb.get("lieutenant") or {}
        if lt:
            f_lines.append(
                f"* {lt.get('title', 'Lieutenant')}: {lt.get('name', '')} "
                f"({lt.get('race_class', '')} L{lt.get('level', 2)}, HP {lt.get('hp', 10)}, AC {lt.get('ac', 14)}, ML {lt.get('morale', 8)})"
            )
        for u in fb.get("units") or []:
            f_lines.append(
                f"* {u.get('count', 1)}x {u.get('role', '')} (HD {u.get('hd', '1d6')}, AC {u.get('ac', 14)}, {u.get('attack', '')}, ML {u.get('morale', 8)})"
            )
        bottom_blocks.append((f"Stronghold Followers -- {fb.get('stronghold', 'Stronghold')} ({fb.get('total_count', 0)} Total)", "\n".join(f_lines)))

    notes_parts = list(s["plugin_notes"])
    if char.get("notes"):
        notes_parts.append(str(char["notes"]))
    if notes_parts:
        bottom_blocks.append(("Background & Notes", "\n".join(notes_parts)))

    footer_y = PAGE_HEIGHT - MARGIN_BOTTOM - 12.0
    for hdr, content in bottom_blocks:
        lines = _wrap_text(content, CONTENT_WIDTH, "sans", 8.0)
        needed = 18.0 + len(lines) * 10.5
        if yb + needed > footer_y - 6.0 and yb > MARGIN_TOP + 60.0:
            c.text(x0, footer_y, "Basic Fantasy RPG · Character Sheet (continued on next page)", font_key="mono", size=7.2, color=c.clr_muted)
            c.new_page()
            yb = MARGIN_TOP
            c.text(x0, yb, f"{name} — Abilities & Notes (continued)", font_key="serif_bold", size=12.0, color=c.clr_ink)
            yb += 20.0
        yb = c.section_title(x0, yb, CONTENT_WIDTH, hdr)
        yb = c.wrapped_block(x0, yb, CONTENT_WIDTH, content, font_key="sans", size=8.0, leading=10.5, color=c.clr_ink_2)
        yb += 7.0

    # Footer
    c.line(x0, footer_y - 5.0, x0 + CONTENT_WIDTH, footer_y - 5.0, color=c.clr_rule, width=0.5)
    c.text(x0, footer_y, "Basic Fantasy RPG · Character Sheet", font_key="mono", size=7.5, color=c.clr_muted)
    c.text(x0 + CONTENT_WIDTH, footer_y, "Current HP: ______   GP: ______   SP: ______   CP: ______", font_key="mono", size=7.5, color=c.clr_muted, align="right")


def _draw_party_overview_on_canvas(c: _PdfCanvas, party: dict[str, Any], game: GameData) -> None:
    members = party.get("members", [])
    sheets = [(m, compute_sheet(m, game)) for m in members]
    size = len(sheets)
    counts = party.get("counts", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    pcts = party.get("percentages", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    min_lv = int(party.get("min_level", 1))
    max_lv = int(party.get("max_level", min_lv))
    lvl_label = f"Level {min_lv}" if min_lv == max_lv else f"Levels {min_lv}-{max_lv}"
    title = party.get("name") or "Basic Fantasy RPG Party Packet"

    total_hp = sum(s["hp"] for _, s in sheets)
    avg_hp = f"{(total_hp / size):.1f}" if size else "0"
    avg_ac = f"{(sum(s['ac'] for _, s in sheets) / size):.1f}" if size else "0"
    total_gp = round(sum(s["remaining_gp"] for _, s in sheets), 1)
    total_wt = round(sum(s["total_weight"] for _, s in sheets), 1)
    all_langs = sorted({lang for _, s in sheets for lang in s["languages"]})

    x0 = MARGIN_X
    y = MARGIN_TOP

    # Header
    box_w = 160.0
    c.text(x0, y, _truncate_text(title, CONTENT_WIDTH - box_w - 12, "serif_bold", 19.0), font_key="serif_bold", size=19.0, color=c.clr_ink)
    c.text(x0, y + 24.0, f"Party Overview & Summary Sheet  |  {size} Adventurers  |  {lvl_label}", font_key="sans_bold", size=9.5, color=c.clr_ink_2)
    c.text(
        x0,
        y + 37.0,
        f"Mix: {counts.get('fighter', 0)} Fighters ({pcts.get('fighter', 0)}%)  |  "
        f"{counts.get('spellcaster', 0)} Spellcasters ({pcts.get('spellcaster', 0)}%)  |  "
        f"{counts.get('specialist', 0)} Specialists ({pcts.get('specialist', 0)}%)",
        font_key="sans",
        size=8.3,
        color=c.clr_muted,
    )
    rx = x0 + CONTENT_WIDTH - box_w
    c.rect(rx, y, box_w, 48.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.7)
    c.text(rx + 8, y + 5, f"Date:    {(party.get('generated_at') or '')[:10] or '-'}", font_key="mono", size=7.8, color=c.clr_ink)
    c.text(rx + 8, y + 16, f"Members: {size} ({lvl_label})", font_key="mono", size=7.8, color=c.clr_ink)
    c.text(rx + 8, y + 27, f"Sheets:  {size} following", font_key="mono", size=7.8, color=c.clr_ink)
    c.text(rx + 8, y + 38, f"Gold:    {total_gp} gp", font_key="mono_bold", size=7.8, color=c.clr_accent)

    y += 54.0
    c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_accent, width=1.4)
    y += 10.0

    # 6 Summary Stat Boxes
    stats = [
        ("PARTY SIZE", str(size)),
        ("TOTAL HP", str(total_hp)),
        ("AVG HP", avg_hp),
        ("AVG AC", avg_ac),
        ("TOTAL GP", str(total_gp)),
        ("LOAD LBS", str(total_wt)),
    ]
    sgap = 6.0
    sw = (CONTENT_WIDTH - sgap * 5) / 6.0
    for idx, (lbl, val) in enumerate(stats):
        bx = x0 + idx * (sw + sgap)
        c.rect(bx, y, sw, 33.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
        c.text(bx + sw / 2.0, y + 5.0, val, font_key="serif_bold", size=12.5, color=c.clr_ink, align="center")
        c.text(bx + sw / 2.0, y + 21.5, lbl, font_key="mono", size=6.5, color=c.clr_muted, align="center")
    y += 42.0

    # Company Manifest Table
    y = c.section_title(x0, y, CONTENT_WIDTH, "Company Manifest & Combat Summary")
    cols = [
        ("#", 18.0, "right"),
        ("Name", 112.0, "left"),
        ("Race & Class", 136.0, "left"),
        ("Lvl", 24.0, "right"),
        ("HP", 42.0, "right"),
        ("AC", 26.0, "right"),
        ("M/R AB", 46.0, "right"),
        ("Move", 34.0, "right"),
        ("STR/INT/WIS/DEX/CON/CHA", CONTENT_WIDTH - 438.0, "right"),
    ]
    c.rect(x0, y, CONTENT_WIDTH, 15.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
    cx = x0
    for label, cw, align in cols:
        tx = (cx + cw - 4) if align == "right" else (cx + 4)
        c.text(tx, y + 3.5, label, font_key="sans_bold", size=7.4, color=c.clr_ink, align=align)
        cx += cw
    y += 15.0

    for idx, (m, s) in enumerate(sheets, start=1):
        nm = m.get("name") or f"Member {idx}"
        row_vals = [
            str(idx),
            _truncate_text(nm, 104, "sans_bold", 7.6),
            _truncate_text(f"{s['race']['name']} {s.get('class_display_name', s['cls']['name'])}", 128, "sans", 7.5),
            str(s["level"]),
            f"{s['hp']} ({s['hd_label']})",
            str(s["ac"]),
            f"{fmt_mod(s['melee_ab'])}/{fmt_mod(s['ranged_ab'])}",
            f"{s['move_ft']}'",
            f"{s['scores']['STR']}/{s['scores']['INT']}/{s['scores']['WIS']}/{s['scores']['DEX']}/{s['scores']['CON']}/{s['scores']['CHA']}",
        ]
        bg = c.clr_bg_alt if idx % 2 == 1 else c.clr_white
        c.rect(x0, y, CONTENT_WIDTH, 15.5, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
        cx = x0
        for c_i, (val, (_, cw, align)) in enumerate(zip(row_vals, cols)):
            fk = "sans_bold" if c_i == 1 else ("mono" if c_i >= 3 else "sans")
            tx = (cx + cw - 4) if align == "right" else (cx + 4)
            c.text(tx, y + 3.8, val, font_key=fk, size=7.4, color=c.clr_ink, align=align)
            cx += cw
        y += 15.5
    y += 10.0

    # Saving Throws Table
    if y + 18.0 + len(sheets) * 14.5 < PAGE_HEIGHT - 140.0:
        y = c.section_title(x0, y, CONTENT_WIDTH, "Saving Throws Quick Reference (d20 >= target)")
        sv_cols = [
            ("Character", 160.0, "left"),
            ("Death / Poison", 76.0, "right"),
            ("Magic Wands", 76.0, "right"),
            ("Paralysis / Petrify", 82.0, "right"),
            ("Dragon Breath", 76.0, "right"),
            ("Spells", CONTENT_WIDTH - 470.0, "right"),
        ]
        c.rect(x0, y, CONTENT_WIDTH, 14.5, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
        cx = x0
        for label, cw, align in sv_cols:
            tx = (cx + cw - 4) if align == "right" else (cx + 4)
            c.text(tx, y + 3.2, label, font_key="sans_bold", size=7.4, color=c.clr_ink, align=align)
            cx += cw
        y += 14.5

        for idx, (m, s) in enumerate(sheets, start=1):
            nm = m.get("name") or f"Member {idx}"
            bg = c.clr_bg_alt if idx % 2 == 1 else c.clr_white
            c.rect(x0, y, CONTENT_WIDTH, 14.5, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
            vals = [_truncate_text(nm, 150, "sans_bold", 7.6)] + [str(sv["target"]) for sv in s["saves"][:5]]
            cx = x0
            for c_i, (val, (_, cw, align)) in enumerate(zip(vals, sv_cols)):
                fk = "sans_bold" if c_i == 0 else "mono_bold"
                tx = (cx + cw - 4) if align == "right" else (cx + 4)
                c.text(tx, y + 3.5, val, font_key=fk, size=7.6, color=c.clr_ink, align=align)
                cx += cw
            y += 14.5
        y += 10.0

    # Two-Column Footer Notes: Capabilities + Marching Order & Languages
    half_w = (CONTENT_WIDTH - 14.0) / 2.0
    rx2 = x0 + half_w + 14.0
    y_left = y
    y_right = y

    front_rank = [m.get("name") or "Fighter" for m, _ in sheets if m.get("party_role") == "fighter"]
    mid_rank = [m.get("name") or "Specialist" for m, _ in sheets if m.get("party_role") == "specialist"]
    rear_rank = [m.get("name") or "Caster" for m, _ in sheets if m.get("party_role") not in ("fighter", "specialist")]

    caps: list[str] = []
    for m, s in sheets:
        nm = m.get("name") or "Member"
        if s["spell_slots"]:
            slots = "/".join(f"L{k}:{v}" for k, v in s["spell_slots"].items())
            caps.append(f"* {nm} ({s['cls']['name']} {s['level']}): Spells {slots}")
        if s["magic_items"]:
            caps.append(f"* {nm}: Magic {', '.join(mi['name'] for mi in s['magic_items'])}")
    if not caps:
        caps.append("Martial company -- no spell slots or magic items recorded.")

    y_left = c.section_title(x0, y_left, half_w, "Special Capabilities & Magic")
    y_left = c.wrapped_block(x0, y_left, half_w, "\n".join(caps), font_key="sans", size=7.8, leading=10.2, color=c.clr_ink_2, max_lines=10)

    y_right = c.section_title(rx2, y_right, half_w, "Marching Order & Languages")
    order_txt = (
        f"Front Rank: {', '.join(front_rank) or '-'}\n"
        f"Middle Rank: {', '.join(mid_rank) or '-'}\n"
        f"Rear Rank: {', '.join(rear_rank) or '-'}\n"
        f"Languages: {', '.join(all_langs) if all_langs else 'Common'}"
    )
    c.wrapped_block(rx2, y_right, half_w, order_txt, font_key="sans", size=7.8, leading=10.5, color=c.clr_ink_2, max_lines=10)

    footer_y = PAGE_HEIGHT - MARGIN_BOTTOM - 12.0
    c.line(x0, footer_y - 5.0, x0 + CONTENT_WIDTH, footer_y - 5.0, color=c.clr_rule, width=0.5)
    c.text(x0, footer_y, "Basic Fantasy RPG · Party Overview & Summary Sheet", font_key="mono", size=7.5, color=c.clr_muted)
    c.text(x0 + CONTENT_WIDTH, footer_y, "Light: ______   Rations: ______   Treasure Share: ______", font_key="mono", size=7.5, color=c.clr_muted, align="right")


def _draw_retinue_sheet_on_canvas(c: _PdfCanvas, char: dict[str, Any], game: GameData) -> None:
    """Render a dedicated US Letter Retinue & Stronghold Followers companion sheet."""
    s = compute_sheet(char, game)
    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")
    if not ret_list and not fol_bundle:
        return

    x0 = MARGIN_X
    y = MARGIN_TOP
    footer_y = PAGE_HEIGHT - MARGIN_BOTTOM - 12.0
    name = char.get("name") or "Unnamed Adventurer"

    # ── Header Band ──
    box_w = 166.0
    title_w = CONTENT_WIDTH - box_w - 12.0
    c.text(
        x0,
        y,
        _truncate_text(f"{name} - Retinue & Followers", title_w, "serif_bold", 17.5),
        font_key="serif_bold",
        size=17.5,
        color=c.clr_ink,
    )
    meta1 = f"Employer: Level {s['level']} {s['race']['name']} {s['cls']['name']}  |  {char.get('alignment') or 'Neutral'}"
    meta2 = f"CHA: {s['scores']['CHA']} ({fmt_mod(s['mods']['CHA'])})  |  Retainer Share: 1/2 XP & 15% Treasure"
    c.text(x0, y + 23.0, _truncate_text(meta1, title_w, "sans_bold", 9.0), font_key="sans_bold", size=9.0, color=c.clr_ink_2)
    c.text(x0, y + 36.0, _truncate_text(meta2, title_w, "sans", 8.2), font_key="sans", size=8.2, color=c.clr_muted)

    rx = x0 + CONTENT_WIDTH - box_w
    c.rect(rx, y, box_w, 48.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.7)
    c.text(rx + 8, y + 5, f"Max Retainers: {s['retainers']} (Lvl <= {s['max_retainer_level']})", font_key="mono", size=7.6, color=c.clr_ink)
    c.text(rx + 8, y + 16, f"Hired:         {len(ret_list)}", font_key="mono", size=7.6, color=c.clr_ink)
    c.text(rx + 8, y + 27, f"Base Loyalty:  {s['loyalty']} (2d6 <=)", font_key="mono", size=7.6, color=c.clr_ink)
    fol_tot = (fol_bundle or {}).get("total_count", 0)
    c.text(rx + 8, y + 38, f"Followers:     {fol_tot}", font_key="mono_bold", size=7.6, color=c.clr_accent)

    y += 54.0
    c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_accent, width=1.4)
    y += 10.0

    # ── Vital Summary Strip (5 boxes) ──
    vitals = [
        ("HIRED RETAINERS", f"{len(ret_list)} / {s['retainers']}"),
        ("MAX RET. LVL", f"Lvl {s['max_retainer_level']}" if s["max_retainer_level"] else "-"),
        ("BASE LOYALTY", str(s["loyalty"])),
        ("XP / SHARE", "1/2 & 15%"),
        ("FOLLOWERS", str(fol_tot)),
    ]
    gap = 6.0
    bw = (CONTENT_WIDTH - gap * 4) / 5.0
    for idx, (lbl, val) in enumerate(vitals):
        bx = x0 + idx * (bw + gap)
        c.rect(bx, y, bw, 34.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
        c.text(bx + bw / 2.0, y + 5.5, val, font_key="serif_bold", size=12.5, color=c.clr_ink, align="center")
        c.text(bx + bw / 2.0, y + 22.0, lbl, font_key="mono", size=6.6, color=c.clr_muted, align="center")
    y += 44.0

    def ensure_space(needed_h: float) -> None:
        nonlocal y
        if y + needed_h > footer_y - 8.0 and y > MARGIN_TOP + 60.0:
            c.text(x0, footer_y, "Basic Fantasy RPG · Retinue & Followers Sheet (continued)", font_key="mono", size=7.2, color=c.clr_muted)
            c.new_page()
            y = MARGIN_TOP
            c.text(x0, y, f"{name} - Retinue & Followers (continued)", font_key="serif_bold", size=12.0, color=c.clr_ink)
            y += 20.0

    # ── Hired Retainers Roster ──
    if ret_list:
        y = c.section_title(x0, y, CONTENT_WIDTH, f"Hired Retainers ({len(ret_list)}/{s['retainers']} Max -- Loyalty {s['loyalty']})")
        ret_cols = [
            ("Name & Demeanor", 118.0, "left"),
            ("Race & Class", 104.0, "left"),
            ("Lvl", 22.0, "right"),
            ("HP (HD)", 48.0, "right"),
            ("AC", 24.0, "right"),
            ("M/R AB", 40.0, "right"),
            ("Weapon & Armor", 114.0, "left"),
            ("Loy", 24.0, "right"),
            ("Cur HP", 46.0, "right"),
        ]
        c.rect(x0, y, CONTENT_WIDTH, 15.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
        cx = x0
        for label, cw, align in ret_cols:
            tx = (cx + cw - 4) if align == "right" else (cx + 4)
            c.text(tx, y + 3.5, label, font_key="sans_bold", size=7.3, color=c.clr_ink, align=align)
            cx += cw
        y += 15.0

        for idx, r in enumerate(ret_list):
            ensure_space(26.0)
            row_h = 24.0
            bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
            c.rect(x0, y, CONTENT_WIDTH, row_h, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
            nm = _truncate_text(str(r.get("name", "Retainer")), 110.0, "sans_bold", 7.8)
            dem = _truncate_text(str(r.get("demeanor", "")), 110.0, "sans", 6.8)
            rc = _truncate_text(f"{r.get('race_name', '')} {r.get('class_name', '')}", 96.0, "sans", 7.6)
            mv_txt = f"Move {r.get('move_ft', 30)}'"
            wpn = _truncate_text(str(r.get("primary_weapon", "")), 106.0, "sans", 7.4)
            arm = _truncate_text(str(r.get("armor", "")), 106.0, "sans", 6.7)
            ab_txt = f"{fmt_mod(int(r.get('melee_ab', 0)))}/{fmt_mod(int(r.get('ranged_ab', 0)))}"
            hp_txt = f"{r.get('hp', 1)} ({r.get('hd_label', '1d6')})"

            c.text(x0 + 4, y + 3.2, nm, font_key="sans_bold", size=7.8, color=c.clr_ink)
            if dem:
                c.text(x0 + 4, y + 13.5, dem, font_key="sans", size=6.7, color=c.clr_muted)
            c.text(x0 + 122, y + 3.2, rc, font_key="sans", size=7.6, color=c.clr_ink)
            c.text(x0 + 122, y + 13.5, mv_txt, font_key="mono", size=6.6, color=c.clr_muted)
            c.text(x0 + 240, y + 5.0, str(r.get("level", 1)), font_key="mono", size=7.6, color=c.clr_ink, align="right")
            c.text(x0 + 288, y + 5.0, _truncate_text(hp_txt, 44.0, "mono", 7.2), font_key="mono", size=7.2, color=c.clr_ink, align="right")
            c.text(x0 + 312, y + 5.0, str(r.get("ac", 11)), font_key="mono_bold", size=7.8, color=c.clr_ink, align="right")
            c.text(x0 + 352, y + 5.0, ab_txt, font_key="mono", size=7.4, color=c.clr_ink, align="right")
            c.text(x0 + 360, y + 3.2, wpn, font_key="sans", size=7.4, color=c.clr_ink)
            if arm:
                c.text(x0 + 360, y + 13.5, arm, font_key="sans", size=6.7, color=c.clr_muted)
            c.text(x0 + 490, y + 5.0, str(r.get("loyalty", s["loyalty"])), font_key="mono_bold", size=7.8, color=c.clr_accent, align="right")
            c.text(x0 + CONTENT_WIDTH - 4, y + 5.5, "____", font_key="mono", size=7.5, color=c.clr_muted, align="right")
            y += row_h
        y += 12.0

    # ── Stronghold Followers & Garrison Roster ──
    if fol_bundle:
        fb = fol_bundle
        units = fb.get("units") or []
        ensure_space(68.0 + len(units) * 18.0)
        dice_txt = " + ".join(str(d) for d in (fb.get("dice") or []))
        y = c.section_title(
            x0,
            y,
            CONTENT_WIDTH,
            f"Stronghold Followers -- {fb.get('stronghold', 'Stronghold')} ({fb.get('formula', '')}: [{dice_txt}] = {fb.get('total_count', 0)} Total)",
        )
        lt = fb.get("lieutenant") or {}
        if lt:
            c.rect(x0, y, CONTENT_WIDTH, 26.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
            lt_line = (
                f"{lt.get('title', 'Lieutenant')}: {lt.get('name', '')} "
                f"({lt.get('race_class', '')} Lvl {lt.get('level', 2)}) -- "
                f"HP {lt.get('hp', 10)}, AC {lt.get('ac', 14)}, Attack {lt.get('attack', '+1')}, ML {lt.get('morale', 8)}"
            )
            c.text(x0 + 6, y + 4.0, _truncate_text(lt_line, CONTENT_WIDTH - 12, "sans_bold", 8.2), font_key="sans_bold", size=8.2, color=c.clr_ink)
            c.text(x0 + 6, y + 15.0, f"Stronghold Garrison Commander  |  Roll {fb.get('formula', '')} = {fb.get('total_count', 0)} followers", font_key="sans", size=7.2, color=c.clr_muted)
            y += 30.0

        if units:
            fol_cols = [
                ("Squad / Unit", 122.0, "left"),
                ("HD / HP", 58.0, "right"),
                ("AC", 26.0, "right"),
                ("Attack", 112.0, "left"),
                ("ML", 24.0, "right"),
                ("Equipment", 142.0, "left"),
                ("Active", 56.0, "right"),
            ]
            c.rect(x0, y, CONTENT_WIDTH, 15.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
            cx = x0
            for label, cw, align in fol_cols:
                tx = (cx + cw - 4) if align == "right" else (cx + 4)
                c.text(tx, y + 3.5, label, font_key="sans_bold", size=7.3, color=c.clr_ink, align=align)
                cx += cw
            y += 15.0

            for idx, u in enumerate(units):
                ensure_space(20.0)
                row_h = 17.0
                bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
                c.rect(x0, y, CONTENT_WIDTH, row_h, fill=bg, stroke=c.clr_rule_light, line_width=0.4)
                vals = [
                    _truncate_text(f"{u.get('count', 1)}x {u.get('role', 'Follower')}", 114.0, "sans_bold", 7.6),
                    f"{u.get('hd', '1d6')} ({u.get('hp_each', 4)})",
                    str(u.get("ac", 14)),
                    _truncate_text(str(u.get("attack", "+0")), 104.0, "sans", 7.4),
                    str(u.get("morale", 8)),
                    _truncate_text(str(u.get("equipment", "")), 134.0, "sans", 7.2),
                    f"___/{u.get('count', 1)}",
                ]
                cx = x0
                for c_i, (val, (_, cw, align)) in enumerate(zip(vals, fol_cols)):
                    fk = "sans_bold" if c_i == 0 else ("mono" if c_i in (1, 2, 4, 6) else "sans")
                    tx = (cx + cw - 4) if align == "right" else (cx + 4)
                    c.text(tx, y + 4.2, val, font_key=fk, size=7.4, color=c.clr_ink, align=align)
                    cx += cw
                y += row_h

        if fb.get("upkeep"):
            y += 5.0
            y = c.wrapped_block(x0, y, CONTENT_WIDTH, f"Upkeep: {fb['upkeep']}", font_key="sans", size=7.6, leading=10.0, color=c.clr_muted)
        y += 8.0

    # ── Wages, Morale & Stronghold Ledger Lines ──
    if y + 44.0 < footer_y - 10.0:
        y = c.section_title(x0, y, CONTENT_WIDTH, "Wages, Loyalty Checks & Stronghold Ledger")
        while y + 16.0 < footer_y - 10.0:
            y += 15.0
            c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_rule_light, width=0.5)

    # Footer
    c.line(x0, footer_y - 5.0, x0 + CONTENT_WIDTH, footer_y - 5.0, color=c.clr_rule, width=0.5)
    c.text(x0, footer_y, "Basic Fantasy RPG · Retinue & Followers Companion Sheet", font_key="mono", size=7.5, color=c.clr_muted)
    c.text(x0 + CONTENT_WIDTH, footer_y, "Monthly Upkeep: ______ gp   Morale Checks: ______   Share: ______", font_key="mono", size=7.5, color=c.clr_muted, align="right")


def export_character_pdf(
    char: dict[str, Any],
    game: GameData,
    include_retinue_sheet: bool = True,
    ink_saver: bool = False,
) -> bytes:
    """Render a standalone printable US Letter PDF character sheet (plus optional Retinue & Followers sheet)."""
    name = char.get("name") or "Character Sheet"
    canvas = _PdfCanvas(title=f"{name} - Basic Fantasy Character Sheet", ink_saver=ink_saver)
    _draw_character_sheet_on_canvas(canvas, char, game)
    if include_retinue_sheet:
        s = compute_sheet(char, game)
        if s.get("retinue_retainers") or s.get("retinue_followers"):
            canvas.new_page()
            _draw_retinue_sheet_on_canvas(canvas, char, game)
    return canvas.to_bytes()


def export_party_pdf(
    party: dict[str, Any],
    game: GameData,
    include_retinue_sheet: bool = True,
    ink_saver: bool = False,
) -> bytes:
    """Render a multi-page US Letter PDF party packet (Overview + 1+ pages per member, plus optional retinue sheets)."""
    title = party.get("name") or "Basic Fantasy RPG Party Packet"
    canvas = _PdfCanvas(title=title, ink_saver=ink_saver)
    _draw_party_overview_on_canvas(canvas, party, game)
    for member in party.get("members", []):
        canvas.new_page()
        _draw_character_sheet_on_canvas(canvas, member, game)
        if include_retinue_sheet:
            ms = compute_sheet(member, game)
            if ms.get("retinue_retainers") or ms.get("retinue_followers"):
                canvas.new_page()
                _draw_retinue_sheet_on_canvas(canvas, member, game)
    return canvas.to_bytes()


def _draw_peon_card_on_canvas(
    canvas: _PdfCanvas,
    x: float,
    y: float,
    w: float,
    h: float,
    char: dict[str, Any],
    game: GameData,
    card_num: int = 1,
) -> None:
    """Draw a compact, table-ready Level-0 Peon quarter-page card (or graduated L1 survivor card)."""
    s = compute_sheet(char, game)
    c = canvas
    is_peon = bool(s.get("is_peon"))

    c.rect(x, y, w, h, fill=c.clr_white, stroke=c.clr_ink, line_width=0.9)
    # Header bar
    c.rect(x, y, w, 34.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
    c.text(x + 8, y + 5.0, _truncate_text(str(char.get("name") or s["name"]), w - 46, "serif_bold", 11.5), font_key="serif_bold", size=11.5, color=c.clr_ink)
    badge = f"#{card_num} · L{s['level']}"
    c.text(x + w - 8, y + 6.5, badge, font_key="mono_bold", size=8.0, color=c.clr_accent, align="right")
    sub = f"{s['race']['name']} · {s['cls']['name']} · {char.get('alignment') or 'Neutral'}"
    c.text(x + 8, y + 20.5, _truncate_text(sub, w - 16, "sans", 7.6), font_key="sans", size=7.6, color=c.clr_ink_2)

    cy = y + 40.0
    # Vitals row: HP, AC, Init/AB, Move
    vitals = [
        ("HP", f"{s['hp']}", f"HD {s['hd_label']}" if is_peon else s["hd_label"]),
        ("AC", f"{s['ac']}", f"[DAC {s['ac_desc']}]" if s["show_descending_ac"] else "Ascending"),
        ("MELEE/RNG", f"{fmt_mod(s['melee_ab'])}/{fmt_mod(s['ranged_ab'])}", f"Init {fmt_mod(s['initiative_mod'])}"),
        ("MOVE", f"{s['move_ft']}'", "Normal Man" if is_peon else s["enc_tier"]),
    ]
    vw = (w - 16.0 - 9.0) / 4.0
    for i, (lbl, val, note) in enumerate(vitals):
        vx = x + 8.0 + i * (vw + 3.0)
        c.rect(vx, cy, vw, 34.0, fill=c.clr_bg_alt, stroke=c.clr_rule, line_width=0.5)
        c.text(vx + vw / 2.0, cy + 3.0, lbl, font_key="mono", size=5.7, color=c.clr_muted, align="center")
        c.text(vx + vw / 2.0, cy + 11.5, val, font_key="serif_bold", size=11.0, color=c.clr_ink, align="center")
        c.text(vx + vw / 2.0, cy + 24.5, _truncate_text(note, vw - 4, "mono", 5.6), font_key="mono", size=5.6, color=c.clr_muted, align="center")
    cy += 41.0

    # 6 Ability scores strip
    aw = (w - 16.0 - 10.0) / 6.0
    for i, k in enumerate(ABILITY_KEYS):
        ax = x + 8.0 + i * (aw + 2.0)
        c.rect(ax, cy, aw, 29.0, fill=c.clr_white, stroke=c.clr_rule_light, line_width=0.5)
        c.text(ax + aw / 2.0, cy + 2.5, k, font_key="mono_bold", size=6.0, color=c.clr_muted, align="center")
        c.text(ax + aw / 2.0, cy + 10.0, str(s["scores"][k]), font_key="sans_bold", size=9.2, color=c.clr_ink, align="center")
        c.text(ax + aw / 2.0, cy + 20.5, fmt_mod(s["mods"][k]), font_key="mono", size=6.2, color=c.clr_ink_2, align="center")
    cy += 36.0

    # Saving throws row
    c.text(x + 8, cy, "SAVING THROWS" + (" (Normal Man)" if is_peon else ""), font_key="mono_bold", size=6.4, color=c.clr_ink)
    cy += 9.5
    saves = s.get("saves") or []
    if saves:
        sw = (w - 16.0 - (len(saves) - 1) * 2.0) / len(saves)
        for i, sv in enumerate(saves):
            sx = x + 8.0 + i * (sw + 2.0)
            c.rect(sx, cy, sw, 23.0, fill=c.clr_bg_alt, stroke=c.clr_rule_light, line_width=0.4)
            c.text(sx + sw / 2.0, cy + 2.5, _truncate_text(sv["short"], sw - 2, "mono", 5.5), font_key="mono", size=5.5, color=c.clr_muted, align="center")
            c.text(sx + sw / 2.0, cy + 10.5, str(sv["target"]), font_key="sans_bold", size=9.0, color=c.clr_ink, align="center")
        cy += 30.0

    # Occupation & Gear block
    pdata = (char.get("plugin_data") or {}).get("funnel_occupations") or {}
    occ = pdata.get("occupation_and_weapon") or "Peasant Laborer (Club 1d4)"
    gear = pdata.get("trade_gear") or "Simple trade tools"
    coins = pdata.get("pocket_change") or "Few copper coins"

    c.line(x + 8, cy, x + w - 8, cy, color=c.clr_rule, width=0.5)
    cy += 5.0
    c.text(x + 8, cy, "OCCUPATION & IMPROVISED WEAPON", font_key="mono_bold", size=6.4, color=c.clr_ink)
    cy += 9.5
    cy = c.wrapped_block(x + 8, cy, w - 16, occ, font_key="sans_bold", size=8.0, leading=10.2, color=c.clr_ink, max_lines=2)
    cy += 4.0

    c.text(x + 8, cy, "TRADE GEAR & POSSESSIONS", font_key="mono_bold", size=6.4, color=c.clr_ink)
    cy += 9.5
    cy = c.wrapped_block(x + 8, cy, w - 16, gear, font_key="sans", size=7.6, leading=9.8, color=c.clr_ink_2, max_lines=3)
    cy += 3.0

    c.text(x + 8, cy, "POCKET CHANGE", font_key="mono_bold", size=6.4, color=c.clr_ink)
    cy += 9.5
    cy = c.wrapped_block(x + 8, cy, w - 16, coins, font_key="sans", size=7.6, leading=9.8, color=c.clr_ink_2, max_lines=1)
    cy += 4.0

    # Languages & traits compact line
    langs_str = ", ".join(s.get("languages") or ["Common"])
    c.text(x + 8, cy, _truncate_text(f"Languages: {langs_str}", w - 16, "sans", 6.8), font_key="sans", size=6.8, color=c.clr_muted)
    cy += 11.0

    # Current HP / Notes scratch box above footer
    bottom_bar_y = y + h - 22.0
    if cy + 28.0 < bottom_bar_y:
        box_h = bottom_bar_y - cy - 5.0
        c.rect(x + 8, cy, w - 16, box_h, fill=c.clr_white, stroke=c.clr_rule_light, line_width=0.5)
        c.text(x + 12, cy + 3.0, "CUR HP / LOOT / NOTES:", font_key="mono", size=5.8, color=c.clr_muted)
        c.text(x + w - 12, cy + 3.0, f"Max {s['hp']} HP  |  XP: ____", font_key="mono", size=5.8, color=c.clr_muted, align="right")

    # Footer graduation checklist (or survivor status)
    c.rect(x, bottom_bar_y, w, 22.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
    if is_peon:
        c.text(x + 8, bottom_bar_y + 7.0, "Graduate: [ ] Ftr  [ ] Clr  [ ] Thf  [ ] MU  [ ] ____", font_key="mono", size=6.5, color=c.clr_accent)
    else:
        c.text(x + 8, bottom_bar_y + 7.0, f"SURVIVOR -> Level {s['level']} {s['cls']['name']} (HP {s['hp']})", font_key="mono_bold", size=6.6, color=c.clr_ink)


def export_funnel_squad_pdf(
    squad: list[dict[str, Any]],
    game: GameData,
    title: str = "Basic Fantasy Funnel Squad (4-Up Peon Grid)",
    ink_saver: bool = False,
) -> bytes:
    """Render a 4-Up Compact Grid PDF for Level-0 Funnel Peons (2x2 quarter-page cards per US Letter page)."""
    canvas = _PdfCanvas(title=title, ink_saver=ink_saver)
    card_w = 264.0
    card_h = 348.0
    margin_left = 36.0
    margin_top = 36.0
    col_gap = 12.0
    row_gap = 12.0

    for idx, peon in enumerate(squad):
        pos_in_page = idx % 4
        if idx > 0 and pos_in_page == 0:
            canvas.new_page()
        col = pos_in_page % 2
        row = pos_in_page // 2
        x = margin_left + col * (card_w + col_gap)
        y = margin_top + row * (card_h + row_gap)
        _draw_peon_card_on_canvas(canvas, x, y, card_w, card_h, peon, game, card_num=idx + 1)

    return canvas.to_bytes()


def _draw_spell_list_on_canvas(
    c: _PdfCanvas,
    game: GameData,
    list_id: str,
    page_footer_label: str = "Basic Fantasy RPG · Spell Lists Grimoire",
) -> None:
    """Render one spell list (levels sorted numerically) onto the PDF canvas with pagination."""
    meta = game.spell_list_meta.get(list_id) or {}
    lname = str(meta.get("name") or list_id.replace("_", " ").title())
    ldesc = str(meta.get("description") or "")
    lsource = str(meta.get("source") or "")
    levels = game.spells.get(list_id) or {}
    lv_keys = sorted(levels.keys(), key=lambda x: int(x) if str(x).isdigit() else 999)
    total_sp = sum(len(levels[k]) for k in lv_keys if isinstance(levels.get(k), list))

    x0 = MARGIN_X
    y = MARGIN_TOP
    footer_y = PAGE_HEIGHT - MARGIN_BOTTOM - 12.0

    def draw_footer(cont: bool = False) -> None:
        c.line(x0, footer_y - 5.0, x0 + CONTENT_WIDTH, footer_y - 5.0, color=c.clr_rule, width=0.5)
        lbl = f"{page_footer_label} (continued)" if cont else page_footer_label
        c.text(x0, footer_y, lbl, font_key="mono", size=7.2, color=c.clr_muted)
        c.text(x0 + CONTENT_WIDTH, footer_y, f"{lname}  ·  {total_sp} spells", font_key="mono", size=7.2, color=c.clr_muted, align="right")

    # Header band
    box_w = 148.0
    title_w = CONTENT_WIDTH - box_w - 12.0
    c.text(
        x0,
        y,
        _truncate_text(f"{lname} Spell List", title_w, "serif_bold", 18.0),
        font_key="serif_bold",
        size=18.0,
        color=c.clr_ink,
    )
    meta_line = f"ID: {list_id}" + (f"  |  {lsource}" if lsource else "")
    c.text(x0, y + 23.0, _truncate_text(meta_line, title_w, "sans_bold", 8.2), font_key="sans_bold", size=8.2, color=c.clr_ink_2)
    if ldesc:
        c.text(x0, y + 34.5, _truncate_text(ldesc, title_w, "sans", 7.8), font_key="sans", size=7.8, color=c.clr_muted)

    rx = x0 + CONTENT_WIDTH - box_w
    lv_summary = ", ".join(f"L{k}:{len(levels[k])}" for k in lv_keys if levels.get(k)) or "Empty"
    c.rect(rx, y, box_w, 44.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.7)
    c.text(rx + 8, y + 5.5, f"Total Spells: {total_sp}", font_key="mono_bold", size=7.8, color=c.clr_accent)
    c.text(rx + 8, y + 17.5, _truncate_text(f"Levels: {lv_summary}", box_w - 16, "mono", 6.8), font_key="mono", size=6.8, color=c.clr_ink)
    c.text(rx + 8, y + 29.5, f"Origin: {str(meta.get('origin', 'custom')).title()}", font_key="mono", size=6.8, color=c.clr_muted)

    y += 50.0
    c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_accent, width=1.4)
    y += 10.0

    cols = [
        ("Spell", 118.0),
        ("Range", 66.0),
        ("Duration", 74.0),
        ("Description", CONTENT_WIDTH - 258.0),
    ]

    def draw_table_header() -> None:
        nonlocal y
        c.rect(x0, y, CONTENT_WIDTH, 14.0, fill=c.clr_bg_box, stroke=c.clr_rule, line_width=0.5)
        cx = x0
        for label, cw in cols:
            c.text(cx + 4, y + 3.2, label, font_key="sans_bold", size=7.2, color=c.clr_ink)
            cx += cw
        y += 14.0

    def ensure_space(needed_h: float, repeat_header: bool = True) -> None:
        nonlocal y
        if y + needed_h > footer_y - 10.0 and y > MARGIN_TOP + 40.0:
            draw_footer(cont=True)
            c.new_page()
            y = MARGIN_TOP
            c.text(x0, y, f"{lname} Spell List (continued)", font_key="serif_bold", size=11.5, color=c.clr_ink)
            y += 15.0
            c.line(x0, y, x0 + CONTENT_WIDTH, y, color=c.clr_rule, width=0.7)
            y += 7.0
            if repeat_header:
                draw_table_header()

    if not lv_keys:
        c.text(x0 + 4, y + 6.0, "No spells recorded in this spell list.", font_key="sans", size=8.5, color=c.clr_muted)
        draw_footer(cont=False)
        return

    for lv_k in lv_keys:
        sp_list = levels.get(lv_k) or []
        if not sp_list:
            continue
        heading = (
            f"Level 0 -- Cantrips & Orisons ({len(sp_list)})"
            if str(lv_k) == "0"
            else f"Level {lv_k} Spells ({len(sp_list)})"
        )
        ensure_space(46.0, repeat_header=False)
        y = c.section_title(x0, y, CONTENT_WIDTH, heading)
        draw_table_header()

        for idx, sp in enumerate(sp_list):
            sp_name = str(sp.get("name") or "")
            sp_range = str(sp.get("range") or "-")
            sp_dur = str(sp.get("duration") or "-")
            sp_desc = str(sp.get("desc") or "")

            name_lines = _wrap_text(sp_name, cols[0][1] - 8.0, "sans_bold", 7.3)
            range_lines = _wrap_text(sp_range, cols[1][1] - 8.0, "mono", 6.6)
            dur_lines = _wrap_text(sp_dur, cols[2][1] - 8.0, "mono", 6.6)
            desc_lines = _wrap_text(sp_desc, cols[3][1] - 8.0, "sans", 7.0)
            max_lines = max(len(name_lines), len(range_lines), len(dur_lines), len(desc_lines), 1)
            row_h = max(14.0, max_lines * 9.0 + 5.0)

            ensure_space(row_h, repeat_header=True)
            bg = c.clr_bg_alt if idx % 2 == 0 else c.clr_white
            c.rect(x0, y, CONTENT_WIDTH, row_h, fill=bg, stroke=c.clr_rule_light, line_width=0.35)

            cx = x0
            for ln_i, ln in enumerate(name_lines):
                c.text(cx + 4, y + 3.0 + ln_i * 9.0, ln, font_key="sans_bold", size=7.3, color=c.clr_ink)
            cx += cols[0][1]
            for ln_i, ln in enumerate(range_lines):
                c.text(cx + 4, y + 3.3 + ln_i * 9.0, ln, font_key="mono", size=6.6, color=c.clr_ink_2)
            cx += cols[1][1]
            for ln_i, ln in enumerate(dur_lines):
                c.text(cx + 4, y + 3.3 + ln_i * 9.0, ln, font_key="mono", size=6.6, color=c.clr_ink_2)
            cx += cols[2][1]
            for ln_i, ln in enumerate(desc_lines):
                c.text(cx + 4, y + 3.2 + ln_i * 9.0, ln, font_key="sans", size=7.0, color=c.clr_ink_2)
            y += row_h
        y += 8.0

    draw_footer(cont=False)


def export_spells_pdf(
    game: GameData,
    list_id: str = "",
    ink_saver: bool = False,
) -> bytes:
    """Render one spell list (or all loaded spell lists) as a printable US Letter PDF."""
    target_id = list_id.strip().lower()
    if target_id:
        meta = game.spell_list_meta.get(target_id) or {}
        lname = str(meta.get("name") or target_id.replace("_", " ").title())
        canvas = _PdfCanvas(title=f"{lname} Spell List - Basic Fantasy RPG", ink_saver=ink_saver)
        _draw_spell_list_on_canvas(canvas, game, target_id)
        return canvas.to_bytes()

    all_ids = sorted(
        game.spells.keys(),
        key=lambda lid: (
            {"core": 0, "plugin": 1, "custom": 2}.get(str((game.spell_list_meta.get(lid) or {}).get("origin", "custom")), 3),
            str((game.spell_list_meta.get(lid) or {}).get("name", lid)).lower(),
        ),
    )
    canvas = _PdfCanvas(title="Basic Fantasy RPG - All Spell Lists", ink_saver=ink_saver)
    if not all_ids:
        canvas.text(MARGIN_X, MARGIN_TOP, "No spell lists loaded.", font_key="serif_bold", size=14.0, color=canvas.clr_ink)
        return canvas.to_bytes()
    for idx, lid in enumerate(all_ids):
        if idx > 0:
            canvas.new_page()
        _draw_spell_list_on_canvas(canvas, game, lid, page_footer_label="Basic Fantasy RPG · Complete Spell Lists Grimoire")
    return canvas.to_bytes()


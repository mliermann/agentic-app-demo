"""Pure Python HTML templates (zero JavaScript) for Basic Fantasy Folio."""

from __future__ import annotations

import html
import json
import os
from typing import Any
from urllib.parse import parse_qs, quote

from .data_loader import GameData
from .encounters import CATEGORY_LABELS, SCALE_LABELS, TERRAIN_LABELS
from .plugins import is_roller_eligible
from .rules import ABILITY_KEYS, compute_sheet, fmt_mod, validate_race_class
from .styles import CSS

BANNER_IMG = "/assets/bfrpg_banner_1798054798690.jpg"
CREST_IMG = "/assets/emblem_crest_1798054800542.jpg"
GEAR_IMG = "/assets/equipment_sketch_1798054800100.jpg"


def e(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def mod_class(val: int) -> str:
    if val > 0:
        return "pos"
    if val < 0:
        return "neg"
    return ""


def _web_fonts_links() -> str:
    if os.environ.get("BFRPG_ENABLE_WEB_FONTS", "0").strip().lower() in ("1", "true", "yes", "on"):
        return (
            '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
            '  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
            '  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Playfair+Display:wght@600;700&family=Source+Serif+4:ital,wght@0,400;0,500;0,600;1,400&display=swap" rel="stylesheet">'
        )
    return ""


def layout(
    title: str,
    active_tab: str,
    sid: str,
    body_html: str,
    notice: tuple[str, str] | None = None,
    inline_css: bool = False,
    body_class: str = "",
) -> str:
    sid_q = f"?sid={quote(sid)}" if sid else ""
    if inline_css:
        style_tag = f"<style>{CSS}</style>"
    else:
        style_tag = '<link rel="stylesheet" href="/static/style.css">'

    notice_html = ""
    if notice:
        kind, msg = notice
        notice_html = f'<div class="notice {e(kind)}" role="status"><span>{e(msg)}</span></div>'

    def nav_cls(tab: str) -> str:
        return ' class="active"' if active_tab == tab else ""

    fonts_html = _web_fonts_links()
    body_cls_attr = f' class="{e(body_class)}"' if body_class else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)} — Basic Fantasy Folio</title>
  {fonts_html}
  {style_tag}
</head>
<body{body_cls_attr}>
  <header class="site-header">
    <div class="header-inner">
      <a href="/{sid_q}" class="brand">Basic Fantasy Folio</a>
      <nav class="site-nav" aria-label="Primary navigation">
        <a href="/{sid_q}"{nav_cls('generator')}>Generator</a>
        <a href="/party{sid_q}"{nav_cls('party')}>Party</a>
        <a href="/encounters{sid_q}"{nav_cls('encounters')}>Encounters</a>
        <a href="/sheet{sid_q}"{nav_cls('sheet')}>Character Sheet</a>
        <a href="/roster{sid_q}"{nav_cls('roster')}>Saved Roster</a>
        <a href="/spells{sid_q}"{nav_cls('spells')}>Spell Lists</a>
        <a href="/extensions{sid_q}"{nav_cls('extensions')}>Data &amp; Plugins</a>
      </nav>
      <div class="header-action">
        <a href="/sheet{sid_q}" class="btn btn-primary btn-sm">Print Sheet</a>
      </div>
    </div>
  </header>
  <main class="page-shell">
    {notice_html}
    {body_html}
  </main>
  <footer class="site-footer">
    <span>Basic Fantasy Folio · Native Python Web UI (zero JavaScript)</span>
    <span><a href="/api">JSON API</a> · Rules reference: <a href="https://bfsrd.opengamingnetwork.com/" target="_blank" rel="noreferrer">Basic Fantasy SRD</a></span>
  </footer>
</body>
</html>
"""


def _render_dice_breakdown(info: dict[str, Any] | None) -> str:
    if not info:
        return "&nbsp;"
    dice = info.get("dice") or []
    dropped = info.get("dropped_index")
    bonus = int(info.get("bonus", 0))
    if not dice:
        return e(info.get("formula", ""))
    parts = []
    for i, d in enumerate(dice):
        if dropped is not None and i == dropped:
            parts.append(f'<span class="die-dropped">[{d}]</span>')
        else:
            parts.append(f"[{d}]")
    suffix = f" +{bonus}" if bonus else ""
    return f"Dice: {' '.join(parts)}{suffix}"


def _render_preview_languages_line(s: dict[str, Any]) -> str:
    """Render languages with explicit bonus language selection, open slot, and inactive status."""
    bonus_active = list(s.get("bonus_languages_active") or [])
    bonus_inactive = list(s.get("bonus_languages_inactive") or [])
    bonus_slots = int(s.get("bonus_lang_slots", 0))
    open_slots = max(0, bonus_slots - len(bonus_active))

    parts = [f'<strong>Languages:</strong> {e(", ".join(s["languages"]))}']
    if bonus_active:
        parts.append(
            f'<span style="color:var(--ink-muted);">(bonus: {e(", ".join(bonus_active))}, '
            f'{len(bonus_active)}/{bonus_slots})</span>'
        )
        if open_slots > 0:
            parts.append(
                f'<a href="#bonus-languages" style="color:var(--accent);text-decoration:none;font-weight:600;">'
                f'· {open_slots} open</a>'
            )
    elif bonus_slots > 0:
        parts.append(
            f'<a href="#bonus-languages" style="color:var(--accent);text-decoration:none;font-weight:600;">'
            f'({open_slots} bonus slot{"s" if open_slots != 1 else ""} open)</a>'
        )
    if bonus_inactive:
        parts.append(
            f'<span style="color:var(--warn);">· {len(bonus_inactive)} saved inactive '
            f'(INT {s["scores"]["INT"]})</span>'
        )
    return " ".join(parts)


def _format_qc_ability_reqs(qc: dict[str, Any]) -> str:
    parts: list[str] = []
    for ab, val in (qc.get("ability_min") or {}).items():
        parts.append(f"{ab} {val}+")
    for ab, val in (qc.get("ability_max") or {}).items():
        parts.append(f"{ab} ≤{val}")
    return ", ".join(parts)


def _render_quasi_class_selector(char: dict[str, Any], s: dict[str, Any], game: GameData) -> str:
    """Render optional quasi-class overlay selector when plugins load overlays or a char retains one."""
    raw_qcid = str(char.get("quasi_class_id") or "").strip().lower()
    if not game.quasi_classes and not raw_qcid:
        return ""

    is_peon = bool(s.get("is_peon"))
    options: list[str] = [
        f'<option value=""{" selected" if not raw_qcid else ""}>None (Standard Base Class)</option>'
    ]
    if raw_qcid and raw_qcid not in game.quasi_classes:
        options.append(
            f'<option value="{e(raw_qcid)}" selected>'
            f'{e(raw_qcid)} (plugin disabled — showing base class)</option>'
        )

    for qc in sorted(game.quasi_classes.values(), key=lambda x: str(x.get("name", "")).casefold()):
        qcid = str(qc["id"])
        surcharge = int(qc.get("xp_surcharge_pct", 0))
        meta_bits: list[str] = [f"+{surcharge}% XP req." if surcharge > 0 else "No XP surcharge"]
        allowed = [str(c).replace("_", " ").title() for c in (qc.get("allowed_base_classes") or [])]
        if allowed:
            meta_bits.append("/".join(allowed))
        reqs = _format_qc_ability_reqs(qc)
        if reqs:
            meta_bits.append(reqs)
        sel = " selected" if raw_qcid == qcid else ""
        options.append(
            f'<option value="{e(qcid)}"{sel}>{e(qc["name"])} ({e(" · ".join(meta_bits))})</option>'
        )

    disabled_attr = " disabled" if is_peon else ""
    peon_note = (
        '<div class="field-hint" style="margin-top:6px;color:var(--ink-muted);">'
        'Quasi-class overlays can be selected here after graduating to Level 1.'
        '</div>'
        if is_peon
        else '<div class="field-hint" style="margin-top:6px;color:var(--ink-muted);">'
        'Optional overlay: keeps base class Hit Dice, saves, and attack bonuses while inflating '
        'XP required per level by the flat surcharge.'
        '</div>'
    )

    detail_html = ""
    active_qc = s.get("quasi_class")
    missing_qcid = s.get("quasi_class_missing_id")
    if missing_qcid:
        detail_html = (
            f'<div style="margin-top:8px;padding:8px 10px;border-left:3px solid var(--warn);'
            f'background:var(--surface-alt);font-size:0.84rem;color:var(--warn);">'
            f'Stored quasi-class <span class="mono">{e(missing_qcid)}</span> is not currently loaded; '
            f'showing base class values.</div>'
        )
    elif active_qc:
        bits: list[str] = []
        if active_qc.get("description"):
            bits.append(f'<div>{e(active_qc["description"])}</div>')
        extras: list[str] = []
        bonus_weapons = [str(w).replace("_", " ").title() for w in (active_qc.get("bonus_weapons") or [])]
        if bonus_weapons:
            extras.append(f'<strong>Bonus Weapons:</strong> {e(", ".join(bonus_weapons))}')
        armor_adds = [str(a).title() for a in (active_qc.get("allowed_armor_additions") or [])]
        if armor_adds:
            extras.append(f'<strong>Armor Additions:</strong> {e(", ".join(armor_adds))}')
        ov = active_qc.get("equipment_restrictions_override") or {}
        if ov.get("allow_shield") is True:
            extras.append('<strong>Shield:</strong> Allowed')
        elif ov.get("allow_shield") is False:
            extras.append('<strong>Shield:</strong> Disallowed')
        if extras:
            bits.append(f'<div style="margin-top:4px;font-size:0.82rem;color:var(--ink-muted);">{" · ".join(extras)}</div>')
        qc_feats = s.get("quasi_class_features") or []
        if qc_feats:
            li_html = "".join(f"<li>{e(ft)}</li>" for ft in qc_feats)
            bits.append(f'<ul style="margin:6px 0 0 18px;padding:0;font-size:0.82rem;">{li_html}</ul>')
        if bits:
            detail_html = (
                f'<div style="margin-top:8px;padding:8px 12px;border-left:3px solid var(--accent);'
                f'background:var(--surface-alt);font-size:0.85rem;">{"".join(bits)}</div>'
            )

    return f"""
            <div style="margin-top:20px;padding-top:16px;border-top:1px solid var(--border);">
              <label class="field-label" for="quasi_class_id" style="display:block;margin-bottom:6px;">
                Quasi-Class Overlay <span style="font-weight:400;color:var(--ink-muted);">(Optional)</span>
              </label>
              <select id="quasi_class_id" name="quasi_class_id"{disabled_attr} style="max-width:520px;width:100%;">
                {''.join(options)}
              </select>
              {peon_note}
              {detail_html}
            </div>"""


def _render_extensions_quasi_classes_table(game: GameData) -> str:
    """Render read-only table of loaded quasi-class overlays on /extensions."""
    if not game.quasi_classes:
        return ""
    rows: list[str] = []
    for qc in sorted(game.quasi_classes.values(), key=lambda x: str(x.get("name", "")).casefold()):
        allowed = [str(c).replace("_", " ").title() for c in (qc.get("allowed_base_classes") or [])]
        allowed_label = ", ".join(allowed) if allowed else "Any"
        reqs = _format_qc_ability_reqs(qc) or "None"
        surcharge = int(qc.get("xp_surcharge_pct", 0))
        source = str(qc.get("source") or "Plugin")
        rows.append(
            f"<tr>"
            f"<td><strong>{e(qc['name'])}</strong></td>"
            f"<td class=\"mono\">{e(qc['id'])}</td>"
            f"<td>{e(allowed_label)}</td>"
            f"<td>{e(reqs)}</td>"
            f"<td class=\"num-col\">+{surcharge}%</td>"
            f"<td>{e(source)}</td>"
            f"</tr>"
        )
    return f"""
    <section class="section-block" style="margin-bottom:24px;">
      <div class="section-header">
        <h2>Loaded Quasi-Classes ({len(game.quasi_classes)})</h2>
        <span class="section-meta">Read-only discovery from <span class="mono">plugins/&lt;id&gt;/quasi_classes/*.json</span> and optional <span class="mono">custom_data/quasi_classes/*.json</span>.</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Allowed Base Classes</th><th>Ability Req.</th><th class="num-col">XP Surcharge</th><th>Source</th></tr></thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
    </section>"""


def _render_preview_rail(char: dict[str, Any], s: dict[str, Any], sid: str) -> str:
    sid_q = quote(sid)
    mini_scores = "".join(
        f'<div class="mini-score"><span>{k}</span><span><strong>{s["scores"][k]}</strong> ({fmt_mod(s["mods"][k])})</span></div>'
        for k in ABILITY_KEYS
    )
    mini_saves = []
    for sv in s["saves"]:
        note_bits: list[str] = []
        if sv["bonus"]:
            note_bits.append(f"+{sv['bonus']}R")
        if sv.get("wis_bonus"):
            note_bits.append(f"{fmt_mod(sv['wis_bonus'])}W")
        note_span = (
            f' <span style="color:var(--ink-muted);font-size:0.78rem">(base {sv["base"]}, {", ".join(note_bits)})</span>'
            if note_bits
            else ""
        )
        mini_saves.append(
            f'<div class="mini-save-row"><span>{e(sv["label"])}</span>'
            f'<span class="mono"><strong>{sv["target"]}</strong>{note_span}</span></div>'
        )
    mini_saves_html = "".join(mini_saves)

    warnings = list(s["eligibility"]["issues"]) + list(s["equip_warnings"])
    advisories = list(s["eligibility"].get("advisories") or [])
    if warnings:
        status_html = "".join(f'<div class="preview-note">{e(w)}</div>' for w in warnings[:4])
        if len(warnings) > 4:
            status_html += f'<div class="preview-note">And {len(warnings) - 4} more rule notice(s).</div>'
    elif advisories:
        status_html = "".join(f'<div class="preview-advisory">{e(a)}</div>' for a in advisories[:3])
    else:
        status_html = '<div class="preview-ok">All core race, class, and gear requirements met.</div>'

    extra_block = ""
    if s["thief_skills"]:
        rows = " · ".join(f"{k} {v}%" for k, v in s["thief_skills"].items())
        extra_block += f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:10px;"><strong>Thief Skills:</strong> {e(rows)}</div>'
    if s["spell_slots"]:
        slot_line = " · ".join(f"L0: {v}" if k == "0" else f"L{k}: {v}" for k, v in s["spell_slots"].items())
        extra_block += f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:6px;"><strong>Spell Slots:</strong> <span class="mono">{e(slot_line)}</span></div>'
    if s.get("cantrips_known"):
        extra_block += f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:6px;"><strong>Cantrips/Orisons (L0):</strong> {e(", ".join(s["cantrips_known"]))}</div>'
    if char.get("spells_known"):
        extra_block += f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:10px;"><strong>Spells:</strong> {e(", ".join(char["spells_known"]))}</div>'
    if s.get("secondary_skills"):
        sk_preview = ", ".join(sk["text"] for sk in s["secondary_skills"])
        extra_block += f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:10px;"><strong>Secondary Skill:</strong> {e(sk_preview)}</div>'
    if s["magic_items"]:
        mi_names = ", ".join(mi["name"] for mi in s["magic_items"])
        extra_block += f'<div style="font-size:0.8rem;color:var(--accent);margin-bottom:10px;"><strong>Magic Items ({s["magic_item_chance_pct"]}%/slot):</strong> {e(mi_names)}</div>'
    if s.get("quasi_class_features"):
        extra_block += (
            f'<div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:10px;">'
            f'<strong>Quasi-Class ({e(s["quasi_class_name"])}):</strong> '
            f'{len(s["quasi_class_features"])} feature{"s" if len(s["quasi_class_features"]) != 1 else ""} '
            f'(+{int(s.get("xp_surcharge_pct", 0))}% XP req.)</div>'
        )
    if s["xp_next"] is not None:
        qc_note = f' +{int(s["xp_surcharge_pct"])}% QC' if s.get("xp_surcharge_pct") else ""
        xp_line = f'{s["xp_next"]:,} XP for Level {s["level"] + 1}{qc_note} ({fmt_mod(s["xp_pct"])}% XP adj.)'
    else:
        xp_line = f'XP adjustment: {fmt_mod(s["xp_pct"])}%'

    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")
    retinue_line = ""
    if ret_list or fol_bundle:
        bits = []
        if ret_list:
            bits.append(f"<strong>Retainers:</strong> {len(ret_list)}/{s['retainers']} (Loyalty {s['loyalty']})")
        if fol_bundle:
            bits.append(f"<strong>Followers:</strong> {fol_bundle.get('total_count', 0)}")
        retinue_line = f'<div style="font-size:0.8rem;color:var(--ink-2);margin-top:6px;">{" · ".join(bits)}</div>'

    include_ret_hidden = '<input type="hidden" name="include_retainers" value="1">' if char.get("include_retainers") else ""

    has_retinue = bool(ret_list or fol_bundle)
    include_retinue_checked = " checked" if char.get("include_retinue_sheet", True) else ""
    if has_retinue:
        export_controls_html = f"""
        <form method="get" action="/export/pdf" style="display:flex;flex-direction:column;gap:8px;">
          <input type="hidden" name="sid" value="{e(sid)}">
          <input type="hidden" name="scope" value="character">
          <input type="hidden" name="retinue_option" value="1">
          <label class="checkbox-row" style="font-size:0.82rem;padding:2px 0;" title="Include a separate companion sheet for retainers & stronghold followers in all exports">
            <input type="checkbox" name="retinue_sheet" value="1"{include_retinue_checked}>
            <span>Include Retinue &amp; Followers Sheet</span>
          </label>
          <button type="submit" formaction="/sheet" class="btn btn-block">Open Printable Sheet</button>
          <div class="export-links">
            <button type="submit" formaction="/export/pdf" class="btn btn-subtle btn-sm">PDF</button>
            <button type="submit" formaction="/export/html" class="btn btn-subtle btn-sm">HTML</button>
            <button type="submit" formaction="/export/json" class="btn btn-subtle btn-sm">JSON</button>
            <button type="submit" formaction="/export/text" class="btn btn-subtle btn-sm">Text</button>
            <button type="submit" formaction="/export/csv" class="btn btn-subtle btn-sm" style="grid-column:1 / -1;">CSV</button>
          </div>
        </form>
        """
    else:
        export_controls_html = f"""
        <a href="/sheet?sid={sid_q}" class="btn btn-block">Open Printable Sheet</a>
        <div class="export-links">
          <a href="/export/pdf?sid={sid_q}" class="btn btn-subtle btn-sm">PDF</a>
          <a href="/export/html?sid={sid_q}" class="btn btn-subtle btn-sm">HTML</a>
          <a href="/export/json?sid={sid_q}" class="btn btn-subtle btn-sm">JSON</a>
          <a href="/export/text?sid={sid_q}" class="btn btn-subtle btn-sm">Text</a>
          <a href="/export/csv?scope=character&sid={sid_q}" class="btn btn-subtle btn-sm" style="grid-column:1 / -1;">CSV</a>
        </div>
        """

    ac_val_html = f"{s['ac']} <span style=\"font-size:0.85rem;color:var(--ink-muted);\">[{s['ac_desc']}]</span>" if s["show_descending_ac"] else str(s["ac"])
    ac_lbl_html = "AC [DAC]" if s["show_descending_ac"] else "AC"
    if s["encumbrance_mode"] == "slots":
        load_html = f"<strong>Slots:</strong> <span class=\"mono\">{s['total_slots']}/{s['slots_light']}</span> ({e(s['enc_tier'])})"
    else:
        load_html = f"<strong>Weight:</strong> <span class=\"mono\">{s['total_weight']} lbs</span> ({e(s['enc_tier'])})"

    lvl_btns = ""
    if s["level"] < s["max_level"] or s["level"] > 1:
        up_html = (
            f'<form method="post" action="/action/level_up" style="flex:1;"><input type="hidden" name="sid" value="{e(sid)}">'
            f'<button type="submit" class="btn btn-accent btn-sm btn-block">+1 Level (L{s["level"] + 1})</button></form>'
            if s["level"] < s["max_level"]
            else ""
        )
        dn_html = (
            f'<form method="post" action="/action/level_down"><input type="hidden" name="sid" value="{e(sid)}">'
            f'<button type="submit" class="btn btn-subtle btn-sm" title="Step back 1 level">Undo</button></form>'
            if s["level"] > 1
            else ""
        )
        lvl_btns = f'<div style="display:flex;gap:6px;">{up_html}{dn_html}</div>'

    return f"""
    <aside class="preview-rail" aria-label="Live character summary">
      <div class="preview-title">{e(char.get('name') or 'Unnamed Adventurer')}</div>
      <div class="preview-sub">
        Level {s['level']} · {e(s['race']['name'])} · {e(s.get('class_display_name', s['cls']['name']))}<br>
        {e(char.get('alignment') or 'Unspecified')} · {e(xp_line)}
      </div>

      {status_html}

      <div class="stat-strip">
        <div class="stat-box"><div class="stat-val">{s['hp']}</div><div class="stat-lbl">HP ({e(s['hd_label'])})</div></div>
        <div class="stat-box"><div class="stat-val">{ac_val_html}</div><div class="stat-lbl">{ac_lbl_html}</div></div>
        <div class="stat-box"><div class="stat-val">{fmt_mod(s['melee_ab'])}</div><div class="stat-lbl">Melee AB</div></div>
        <div class="stat-box"><div class="stat-val">{s['move_ft']}'</div><div class="stat-lbl">Move</div></div>
      </div>

      <div class="mini-scores">{mini_scores}</div>

      <div class="mini-saves">
        <div style="font-family:var(--font-mono);font-size:0.74rem;color:var(--ink-muted);margin-bottom:2px;">SAVING THROWS (d20 &ge; target)</div>
        {mini_saves_html}
      </div>

      {extra_block}

      <div style="font-size:0.8rem;color:var(--ink-2);margin-bottom:6px;">
        <strong>Gold:</strong> <span class="mono">{s['remaining_gp']} gp</span> left · {load_html}
      </div>
      <div style="font-size:0.8rem;color:var(--ink-2);">
        {_render_preview_languages_line(s)}
      </div>
      {retinue_line}

      <div class="preview-actions">
        <form method="post" action="/action/save">
          <input type="hidden" name="sid" value="{e(sid)}">
          <button type="submit" class="btn btn-primary btn-block">Save to Roster</button>
        </form>
        {lvl_btns}
        {export_controls_html}
        <form method="post" action="/action/randomize_character">
          <input type="hidden" name="sid" value="{e(sid)}">
          <input type="hidden" name="level" value="{s['level']}">
          <input type="hidden" name="roll_method" value="{e(char.get('roll_method', '4d6_drop_lowest'))}">
          {include_ret_hidden}
          <button type="submit" class="btn btn-subtle btn-sm btn-block">Randomise Full Character (Lvl {s['level']})</button>
        </form>
        <form method="post" action="/action/random_name">
          <input type="hidden" name="sid" value="{e(sid)}">
          <input type="hidden" name="from" value="preview">
          <button type="submit" class="btn btn-subtle btn-sm btn-block">Randomise Name</button>
        </form>
      </div>
    </aside>
    """


def _render_retinue_section(s: dict[str, Any], sid: str) -> str:
    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")
    ret_ok = bool(s.get("retainer_eligible"))
    fol_ok = bool(s.get("follower_eligible"))
    fol_spec = s.get("follower_spec") or {}
    fol_dice = fol_spec.get("dice", "2d6")
    fol_sh = fol_spec.get("stronghold", "Stronghold")
    max_ret = int(s.get("retainers", 4))
    max_ret_lvl = int(s.get("max_retainer_level", 0))
    loyalty = int(s.get("loyalty", 7))

    if ret_ok and fol_ok:
        meta_txt = (
            f"Retainers eligible (up to {max_ret}, max Lvl {max_ret_lvl}, Loyalty {loyalty}) · "
            f"Followers eligible ({fol_dice} {fol_spec.get('title', 'Followers')})"
        )
    elif ret_ok:
        meta_txt = (
            f"Retainers eligible (up to {max_ret}, max Lvl {max_ret_lvl}, Loyalty {loyalty}) · "
            f"Stronghold Followers unlock at Level {s.get('follower_min_level', 9)}+"
        )
    else:
        meta_txt = (
            f"Level {s['level']}: Retainers unlock at Level {s.get('retainer_min_level', 2)}+ · "
            f"Stronghold Followers unlock at Level {s.get('follower_min_level', 9)}+"
        )

    controls_html = ""
    if ret_ok:
        count_opts = ['<option value="auto">Auto (1–' + str(max_ret) + ')</option>']
        for n in range(1, max_ret + 1):
            count_opts.append(f'<option value="{n}">{n} Retainer{"s" if n != 1 else ""}</option>')
        fol_btn = (
            f'<form method="post" action="/action/roll_followers" style="display:inline;">'
            f'<input type="hidden" name="sid" value="{e(sid)}">'
            f'<button type="submit" class="btn btn-accent">Roll Followers ({e(fol_dice)})</button></form>'
            if fol_ok
            else f'<span class="section-meta" style="padding:0 4px;">Stronghold Followers require Level {s.get("follower_min_level", 9)}+ ({e(fol_dice)} at Name Level).</span>'
        )
        clear_btn = (
            f'<form method="post" action="/action/clear_retinue" style="display:inline;">'
            f'<input type="hidden" name="sid" value="{e(sid)}">'
            f'<button type="submit" class="btn btn-danger btn-sm">Clear Retainers / Followers</button></form>'
            if (ret_list or fol_bundle)
            else ""
        )
        controls_html = f"""
        <div class="action-row" style="margin-top:0;margin-bottom:16px;align-items:flex-end;">
          <form method="post" action="/action/roll_retainers" class="inline-form">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field" style="min-width:160px;">
              <label for="retainer_count">Retainer Count (CHA max {max_ret})</label>
              <select id="retainer_count" name="count">{''.join(count_opts)}</select>
            </div>
            <button type="submit" class="btn btn-primary">Roll Retainers (Lvl 1–{max_ret_lvl})</button>
          </form>
          {fol_btn}
          {clear_btn}
        </div>
        """
    else:
        controls_html = f"""
        <div class="notice" style="margin-bottom:0;">
          <span><strong>Not yet eligible at Level {s['level']}.</strong> Raise this character to <strong>Level 2+</strong> in Section 3 to recruit retainers (max {max_ret} at Loyalty {loyalty}), or <strong>Level 9+</strong> to attract stronghold followers ({e(fol_dice)} for {e(fol_sh)}).</span>
        </div>
        """

    retainers_html = ""
    if ret_list:
        ret_rows = []
        for idx, r in enumerate(ret_list):
            ret_rows.append(f"""
            <tr>
              <td><strong>{e(r.get('name', 'Retainer'))}</strong><br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(r.get('demeanor', ''))}</span></td>
              <td>{e(r.get('race_name', ''))} {e(r.get('class_name', ''))}<br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(r.get('armor', ''))} · {e(r.get('primary_weapon', ''))}</span></td>
              <td class="num-col">{r.get('level', 1)}</td>
              <td class="num-col">{r.get('hp', 1)} <span style="font-size:0.74rem;color:var(--ink-muted);">({e(r.get('hd_label', ''))})</span></td>
              <td class="num-col">{r.get('ac', 11)}</td>
              <td class="num-col">{fmt_mod(int(r.get('melee_ab', 0)))}</td>
              <td class="num-col">{r.get('loyalty', loyalty)}</td>
              <td style="text-align:right;">
                <form method="post" action="/action/remove_retainer" style="display:inline;">
                  <input type="hidden" name="sid" value="{e(sid)}">
                  <input type="hidden" name="index" value="{idx}">
                  <button type="submit" class="btn btn-subtle btn-sm">Dismiss</button>
                </form>
              </td>
            </tr>
            """)
        retainers_html = f"""
        <h3 style="font-size:1.06rem;margin-bottom:8px;">Hired Retainers ({len(ret_list)} / {max_ret} max · 1/2 XP &amp; 15% Treasure Share)</h3>
        <div style="overflow-x:auto;margin-bottom:18px;">
          <table class="data-table">
            <thead><tr><th>Name</th><th>Class &amp; Gear</th><th class="num-col">Lvl</th><th class="num-col">HP</th><th class="num-col">AC</th><th class="num-col">AB</th><th class="num-col">Loyalty</th><th></th></tr></thead>
            <tbody>{''.join(ret_rows)}</tbody>
          </table>
        </div>
        """

    followers_html = ""
    if fol_bundle:
        lt = fol_bundle.get("lieutenant") or {}
        dice_str = " + ".join(str(d) for d in (fol_bundle.get("dice") or []))
        unit_rows = "".join(
            f"<tr><td><strong>{u.get('count', 1)}&times; {e(u.get('role', 'Follower'))}</strong></td>"
            f"<td class=\"num-col\">{e(u.get('hd', '1d6'))} ({u.get('hp_each', 4)} HP)</td>"
            f"<td class=\"num-col\">{u.get('ac', 14)}</td>"
            f"<td>{e(u.get('attack', '+0'))}</td>"
            f"<td class=\"num-col\">{u.get('morale', 8)}</td>"
            f"<td style=\"font-size:0.82rem;color:var(--ink-2);\">{e(u.get('equipment', ''))}</td></tr>"
            for u in (fol_bundle.get("units") or [])
        )
        lt_line = (
            f"<div style=\"font-size:0.86rem;color:var(--ink-2);margin-bottom:10px;\">"
            f"<strong>{e(lt.get('title', 'Lieutenant'))}:</strong> {e(lt.get('name', ''))} "
            f"({e(lt.get('race_class', ''))} Lvl {lt.get('level', 2)}, HP {lt.get('hp', 10)}, AC {lt.get('ac', 14)}, Attack {e(lt.get('attack', '+1'))}, ML {lt.get('morale', 8)})"
            f"</div>"
            if lt
            else ""
        )
        followers_html = f"""
        <div style="border-top:1px solid var(--rule);padding-top:14px;">
          <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:8px;">
            <h3 style="font-size:1.06rem;">Stronghold Followers — {e(fol_bundle.get('stronghold', 'Stronghold'))} ({fol_bundle.get('total_count', 0)} total)</h3>
            <span class="section-meta mono">{e(fol_bundle.get('formula', ''))}: [{e(dice_str)}] = {fol_bundle.get('total_count', 0)}</span>
          </div>
          {lt_line}
          <div style="overflow-x:auto;">
            <table class="data-table">
              <thead><tr><th>Squad</th><th class="num-col">HD / HP</th><th class="num-col">AC</th><th>Attack</th><th class="num-col">ML</th><th>Equipment</th></tr></thead>
              <tbody>{unit_rows}</tbody>
            </table>
          </div>
          <p style="font-size:0.8rem;color:var(--ink-muted);margin-top:8px;margin-bottom:0;">{e(fol_bundle.get('upkeep', ''))}</p>
        </div>
        """

    export_hint = (
        '<p class="section-meta" style="margin-top:12px;margin-bottom:0;">'
        'Companion sheet ready: toggle <strong>Include Retinue &amp; Followers Sheet</strong> in the preview rail or printable sheet toolbar across PDF, HTML, JSON, Text, and CSV exports.</p>'
        if (ret_list or fol_bundle)
        else ""
    )

    return f"""
    <div class="section-header">
      <h2>5. Retainers &amp; Stronghold Followers</h2>
      <span class="section-meta">{e(meta_txt)}</span>
    </div>
    {controls_html}
    {retainers_html}
    {followers_html}
    {export_hint}
    """


def _render_retinue_sheet_blocks(s: dict[str, Any]) -> str:
    blocks: list[str] = []
    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")

    if ret_list:
        items = "".join(
            f"<li><strong>{e(r.get('name', 'Retainer'))}</strong> "
            f"({e(r.get('race_name', ''))} {e(r.get('class_name', ''))} L{r.get('level', 1)}) — "
            f"HP {r.get('hp', 1)}, AC {r.get('ac', 11)}, AB {fmt_mod(int(r.get('melee_ab', 0)))}, "
            f"{e(r.get('primary_weapon', ''))}, Loyalty {r.get('loyalty', s['loyalty'])}</li>"
            for r in ret_list
        )
        blocks.append(
            f'<div class="cs-block"><div class="cs-block-title">RETAINERS ({len(ret_list)}/{s["retainers"]} · 1/2 XP &amp; 15% SHARE)</div>'
            f'<ul class="bullet-list" style="font-size:0.82rem;">{items}</ul></div>'
        )

    if fol_bundle:
        lt = fol_bundle.get("lieutenant") or {}
        parts = []
        if lt:
            parts.append(
                f"<strong>{e(lt.get('title', 'Lieutenant'))}:</strong> {e(lt.get('name', ''))} "
                f"(L{lt.get('level', 2)}, HP {lt.get('hp', 10)}, AC {lt.get('ac', 14)})"
            )
        for u in fol_bundle.get("units") or []:
            parts.append(
                f"{u.get('count', 1)}&times; {e(u.get('role', ''))} (AC {u.get('ac', 14)}, HP {u.get('hp_each', 4)}, ML {u.get('morale', 8)})"
            )
        blocks.append(
            f'<div class="cs-block"><div class="cs-block-title">STRONGHOLD FOLLOWERS — {e(fol_bundle.get("stronghold", "").upper())} ({fol_bundle.get("total_count", 0)} TOTAL)</div>'
            f'<div style="font-size:0.82rem;line-height:1.45;">{"<br>".join(parts)}</div></div>'
        )

    return "".join(blocks)


def _render_retinue_sheet_article(
    char: dict[str, Any],
    game: GameData,
    sheet: dict[str, Any] | None = None,
) -> str:
    """Render a standalone printable US Letter companion sheet for a character's retainers and stronghold followers."""
    s = sheet or compute_sheet(char, game)
    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")
    if not ret_list and not fol_bundle:
        return ""

    name = char.get("name") or "Unnamed Adventurer"
    fol_total = int((fol_bundle or {}).get("total_count", 0))

    ret_block = ""
    if ret_list:
        ret_rows = []
        for r in ret_list:
            ret_rows.append(
                f"<tr>"
                f"<td><strong>{e(r.get('name', 'Retainer'))}</strong><br>"
                f"<span style=\"color:#6B655B;font-size:0.7rem;\">{e(r.get('demeanor', ''))}</span></td>"
                f"<td>{e(r.get('race_name', ''))} {e(r.get('class_name', ''))}<br>"
                f"<span style=\"color:#6B655B;font-size:0.7rem;\">Move {r.get('move_ft', 30)}'</span></td>"
                f"<td class=\"num-col\">{r.get('level', 1)}</td>"
                f"<td class=\"num-col\">{r.get('hp', 1)} <span style=\"color:#6B655B;font-size:0.68rem;\">({e(r.get('hd_label', '1d6'))})</span></td>"
                f"<td class=\"num-col\"><strong>{r.get('ac', 11)}</strong></td>"
                f"<td class=\"num-col\">{fmt_mod(int(r.get('melee_ab', 0)))}/{fmt_mod(int(r.get('ranged_ab', 0)))}</td>"
                f"<td>{e(r.get('primary_weapon', ''))}<br>"
                f"<span style=\"color:#6B655B;font-size:0.7rem;\">{e(r.get('armor', ''))}</span></td>"
                f"<td class=\"num-col\"><strong>{r.get('loyalty', s['loyalty'])}</strong></td>"
                f"<td class=\"num-col\">______</td>"
                f"</tr>"
            )
        ret_block = f"""
        <div class="cs-block">
          <div class="cs-block-title">HIRED RETAINERS ({len(ret_list)} / {s['retainers']} MAX · LOYALTY {s['loyalty']} · 1/2 XP &amp; 15% TREASURE SHARE)</div>
          <table class="po-table">
            <thead>
              <tr>
                <th>Name &amp; Demeanor</th>
                <th>Race &amp; Class</th>
                <th class="num-col">Lvl</th>
                <th class="num-col">HP (HD)</th>
                <th class="num-col">AC</th>
                <th class="num-col">M/R AB</th>
                <th>Weapon &amp; Armor</th>
                <th class="num-col">Loy</th>
                <th class="num-col">Cur HP</th>
              </tr>
            </thead>
            <tbody>{''.join(ret_rows)}</tbody>
          </table>
        </div>
        """

    fol_block = ""
    if fol_bundle:
        lt = fol_bundle.get("lieutenant") or {}
        dice_txt = " + ".join(str(d) for d in (fol_bundle.get("dice") or []))
        lt_html = ""
        if lt:
            lt_html = (
                f'<div class="lieutenant-box" style="background:#F4F1EA;border:1px solid #D4CEC2;padding:7px 10px;margin-bottom:8px;font-size:0.82rem;">'
                f'<strong>{e(lt.get("title", "Lieutenant"))}: {e(lt.get("name", ""))}</strong> '
                f'({e(lt.get("race_class", ""))} Level {lt.get("level", 2)}) — '
                f'HP <strong>{lt.get("hp", 10)}</strong> · AC <strong>{lt.get("ac", 14)}</strong> · '
                f'Attack {e(lt.get("attack", "+1"))} · Morale {lt.get("morale", 8)}'
                f'</div>'
            )
        unit_rows = "".join(
            f"<tr>"
            f"<td><strong>{u.get('count', 1)}&times; {e(u.get('role', 'Follower'))}</strong></td>"
            f"<td class=\"num-col\">{e(u.get('hd', '1d6'))} ({u.get('hp_each', 4)} HP)</td>"
            f"<td class=\"num-col\"><strong>{u.get('ac', 14)}</strong></td>"
            f"<td>{e(u.get('attack', '+0'))}</td>"
            f"<td class=\"num-col\">{u.get('morale', 8)}</td>"
            f"<td>{e(u.get('equipment', ''))}</td>"
            f"<td class=\"num-col\">___ / {u.get('count', 1)}</td>"
            f"</tr>"
            for u in (fol_bundle.get("units") or [])
        )
        fol_block = f"""
        <div class="cs-block">
          <div class="cs-block-title">STRONGHOLD FOLLOWERS — {e(fol_bundle.get('stronghold', 'Stronghold').upper())} ({e(fol_bundle.get('formula', ''))}: [{e(dice_txt)}] = {fol_total} TOTAL)</div>
          {lt_html}
          <table class="po-table">
            <thead>
              <tr>
                <th>Squad / Unit</th>
                <th class="num-col">HD (HP ea)</th>
                <th class="num-col">AC</th>
                <th>Attack</th>
                <th class="num-col">ML</th>
                <th>Equipment</th>
                <th class="num-col">Active</th>
              </tr>
            </thead>
            <tbody>{unit_rows}</tbody>
          </table>
          <div style="font-size:0.78rem;color:#4A453E;margin-top:6px;">{e(fol_bundle.get('upkeep', ''))}</div>
        </div>
        """

    return f"""
    <article class="char-sheet retinue-sheet">
      <div class="cs-header" style="grid-template-columns:minmax(0,1fr) 178px;">
        <div>
          <div class="cs-name" style="font-size:1.75rem;">{e(name)} — Retinue &amp; Followers</div>
          <div class="cs-meta">
            <strong>Employer:</strong> Level {s['level']} {e(s['race']['name'])} {e(s['cls']['name'])} · {e(char.get('alignment') or 'Neutral')}<br>
            Charisma {s['scores']['CHA']} ({fmt_mod(s['mods']['CHA'])}) · Retainer Share: 1/2 XP &amp; 15% Treasure
          </div>
        </div>
        <div class="cs-xp-box">
          Max Retainers: {s['retainers']} (Lvl &le; {s['max_retainer_level']})<br>
          Hired Retainers: {len(ret_list)}<br>
          Base Loyalty: {s['loyalty']} (2d6 &le;)<br>
          Followers: {fol_total}
        </div>
      </div>

      <div class="cs-vitals">
        <div class="cs-vital-box"><div class="cs-vital-val">{len(ret_list)} / {s['retainers']}</div><div class="cs-vital-lbl">RETAINERS</div></div>
        <div class="cs-vital-box"><div class="cs-vital-val">{f"Lvl {s['max_retainer_level']}" if s['max_retainer_level'] else '—'}</div><div class="cs-vital-lbl">MAX RET. LVL</div></div>
        <div class="cs-vital-box"><div class="cs-vital-val">{s['loyalty']}</div><div class="cs-vital-lbl">LOYALTY (2d6)</div></div>
        <div class="cs-vital-box"><div class="cs-vital-val">1/2 &amp; 15%</div><div class="cs-vital-lbl">XP / SHARE</div></div>
        <div class="cs-vital-box"><div class="cs-vital-val">{fol_total}</div><div class="cs-vital-lbl">FOLLOWERS</div></div>
      </div>

      {ret_block}
      {fol_block}

      <div class="cs-block">
        <div class="cs-block-title">WAGES, LOYALTY CHECKS &amp; STRONGHOLD LEDGER</div>
        <div class="cs-notes-lines" style="min-height:96px;"></div>
      </div>

      <div class="cs-footer">
        <span>Basic Fantasy RPG · Retinue &amp; Followers Companion Sheet</span>
        <span>Monthly Upkeep: ________ gp · Morale Checks: ________ · Share: ________</span>
      </div>
    </article>
    """


def render_generator_page(
    char: dict[str, Any], game: GameData, sid: str, notice: tuple[str, str] | None = None
) -> str:
    s = compute_sheet(char, game)
    roll_methods = game.rules.get("roll_methods", [])
    current_method = char.get("roll_method", "4d6_drop_lowest")
    method_obj = next((m for m in roll_methods if m["id"] == current_method), roll_methods[0] if roll_methods else {})
    is_assignable = bool(method_obj.get("assignable", True))

    # Build roll method options
    method_options = "".join(
        f'<option value="{e(m["id"])}"{" selected" if m["id"] == current_method else ""}>{e(m["label"])}</option>'
        for m in roll_methods
    )

    # Ability score cells
    ab_meta = {a["key"]: a for a in game.rules.get("abilities", [])}
    ab_cells = []
    roll_hist = char.get("roll_history") or {}
    for k in ABILITY_KEYS:
        val = s["scores"][k]
        m = s["mods"][k]
        meta = ab_meta.get(k, {"name": k, "desc": ""})
        dice_html = _render_dice_breakdown(roll_hist.get(k))
        if current_method == "manual" or is_assignable:
            score_control = (
                f'<input type="number" name="ab_{k}" min="3" max="18" value="{val}" '
                f'aria-label="{e(meta["name"])} score" style="width:72px;font-family:var(--font-mono);font-weight:600;text-align:center;">'
            )
        else:
            score_control = f'<span class="ability-big">{val}</span>'
        ab_cells.append(f"""
        <div class="ability-cell">
          <div class="ability-head">
            <span class="ability-abbr">{e(meta['name'])}</span>
            <span class="ability-mod {mod_class(m)}">{fmt_mod(m)}</span>
          </div>
          <div class="ability-score-row">
            {score_control}
            <span style="font-size:0.76rem;color:var(--ink-muted);line-height:1.25;">{e(meta['desc'])}</span>
          </div>
          <div class="ability-dice">{dice_html}</div>
        </div>
        """)

    ab_select_opts = "".join(f'<option value="{k}">{k} ({s["scores"][k]})</option>' for k in ABILITY_KEYS)
    ab_select_opts_b = "".join(
        f'<option value="{k}"{" selected" if k == "DEX" else ""}>{k} ({s["scores"][k]})</option>' for k in ABILITY_KEYS
    )

    swap_section = ""
    if is_assignable:
        swap_section = f"""
        <form method="post" action="/action/swap_abilities" class="swap-bar">
          <input type="hidden" name="sid" value="{e(sid)}">
          <div class="field" style="min-width:130px;">
            <label for="swap_a">Swap score</label>
            <select id="swap_a" name="swap_a">{ab_select_opts}</select>
          </div>
          <div class="field" style="min-width:130px;">
            <label for="swap_b">with</label>
            <select id="swap_b" name="swap_b">{ab_select_opts_b}</select>
          </div>
          <button type="submit" class="btn btn-subtle">Swap</button>
        </form>
        """

    # Identity dropdown options
    align_opts = "".join(
        f'<option value="{e(a)}"{" selected" if char.get("alignment") == a else ""}>{e(a)}</option>'
        for a in game.rules.get("alignments", ["Lawful", "Neutral", "Chaotic"])
    )
    level_opts = (
        f'<option value="0"{" selected" if s["level"] == 0 else ""}>Level 0 (Peon)</option>'
        + "".join(
            f'<option value="{lv}"{" selected" if s["level"] == lv else ""}>Level {lv}</option>'
            for lv in range(1, 21)
        )
    )
    rand_method_opts = "".join(
        f'<option value="{e(m["id"])}"{" selected" if m["id"] == current_method else ""}>{e(m["label"])}</option>'
        for m in roll_methods
        if m["id"] != "manual"
    )

    # Race cards
    race_items = []
    for rid, r in game.races.items():
        selected = rid == char.get("race_id")
        reqs = []
        for ab, mn in r.get("ability_min", {}).items():
            ok = s["scores"][ab] >= int(mn)
            reqs.append((f"{ab} {mn}+", ok))
        for ab, mx in r.get("ability_max", {}).items():
            ok = s["scores"][ab] <= int(mx)
            reqs.append((f"{ab} max {mx}", ok))
        all_ok = all(ok for _, ok in reqs)
        req_text = ", ".join(txt for txt, _ in reqs) if reqs else "No ability limits"
        if not all_ok:
            req_text = "Unmet: " + req_text
        race_items.append(f"""
        <div class="choice-item{" selected" if selected else ""}{"" if all_ok else " invalid"}">
          <div class="choice-head">
            <label class="choice-title" style="display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--ink);">
              <input type="radio" name="race_id" value="{e(rid)}"{" checked" if selected else ""} style="accent-color:var(--accent);">
              {e(r['name'])}
            </label>
            <span class="choice-meta">Max d{r.get('max_hit_die', 8)}{' · +10% XP' if r.get('xp_bonus_pct') else ''}</span>
          </div>
          <div class="choice-desc">{e(r.get('description', ''))}</div>
          <div class="choice-req{"" if all_ok else " warn"}">{e(req_text)} · {e(r.get('source', 'Core'))}</div>
        </div>
        """)

    # Class cards
    cur_race = s["race"]
    allowed_for_race = cur_race.get("allowed_classes", [])
    class_items = []
    for cid, c in game.classes.items():
        selected = cid == char.get("class_id")
        prs = c.get("prime_requisites", [])
        ab_mins = dict(c.get("ability_min") or {})
        for p in prs:
            ab_mins.setdefault(p, 9)
        unmet_reqs = [f"{ab} {mn}+" for ab, mn in ab_mins.items() if s["scores"][ab] < int(mn)]
        pr_ok = len(unmet_reqs) == 0
        race_ok = (not allowed_for_race) or (cid in allowed_for_race)
        all_ok = pr_ok and race_ok
        notes = []
        if not race_ok:
            notes.append(f"Restricted for {cur_race['name']}")
        if unmet_reqs:
            notes.append(f"Requires {', '.join(unmet_reqs)}")
        if not notes:
            notes.append(f"Prime Req: {', '.join(prs) if prs else 'None'}")
        class_items.append(f"""
        <div class="choice-item{" selected" if selected else ""}{"" if all_ok else " invalid"}">
          <div class="choice-head">
            <label class="choice-title" style="display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--ink);">
              <input type="radio" name="class_id" value="{e(cid)}"{" checked" if selected else ""} style="accent-color:var(--accent);">
              {e(c['name'])}
            </label>
            <span class="choice-meta">d{c.get('hit_die', 6)} HD · L1 AB {fmt_mod(int((c.get('levels', {}).get('1', {}) or {}).get('attack_bonus', 0)))}</span>
          </div>
          <div class="choice-desc">{e(c.get('description', ''))}</div>
          <div class="choice-req{"" if all_ok else " warn"}">{e(' · '.join(notes))} · {e(c.get('source', 'Core'))}</div>
        </div>
        """)

    # Armor, Shield, Weapons, Gear
    enc_is_slots = s["encumbrance_mode"] == "slots"
    armor_opts = "".join(
        f'<option value="{e(a["id"])}"{" selected" if char.get("armor_id") == a["id"] else ""}>'
        f'{e(a["name"])} (AC {a["ac"]}, {a["cost_gp"]} gp, {a.get("slots", 1) if enc_is_slots else a["weight"]} {"slots" if enc_is_slots else "lbs"})</option>'
        for a in game.equipment.get("armor", [])
    )
    shield_opts = "".join(
        f'<option value="{e(sh["id"])}"{" selected" if char.get("shield_id") == sh["id"] else ""}>'
        f'{e(sh["name"])} (+{sh["ac_bonus"]} AC, {sh["cost_gp"]} gp, {sh.get("slots", 1) if enc_is_slots else sh["weight"]} {"slots" if enc_is_slots else "lbs"})</option>'
        for sh in game.equipment.get("shields", [])
    )
    weapon_opts = "".join(
        f'<option value="{e(w["id"])}">{e(w["name"])} ({w["damage"]}, {w["cost_gp"]} gp, {w.get("slots", 1) if enc_is_slots else w["weight"]} {"slots" if enc_is_slots else "lbs"})</option>'
        for w in game.equipment.get("weapons", [])
    )
    gear_opts = "".join(
        f'<option value="{e(g["id"])}">{e(g["name"])} ({g["cost_gp"]} gp, {g.get("slots", 1) if enc_is_slots else g["weight"]} {"slots" if enc_is_slots else "lbs"})</option>'
        for g in game.equipment.get("gear", [])
    )

    weapon_rows = []
    for idx, w in enumerate(s["weapons"]):
        ab = s["ranged_ab"] if w.get("type") == "ranged" else s["melee_ab"]
        wt_cell = f"{w.get('slots', 1)} slots" if enc_is_slots else f"{w['weight']} lbs"
        weapon_rows.append(f"""
        <tr>
          <td><strong>{e(w['name'])}</strong> <span style="color:var(--ink-muted);font-size:0.82rem;">{e(w.get('notes', ''))}</span></td>
          <td class="num-col">{fmt_mod(ab)}</td>
          <td class="num-col">{e(w['damage'])}</td>
          <td class="num-col">{w['cost_gp']} gp</td>
          <td class="num-col">{wt_cell}</td>
          <td style="text-align:right;">
            <form method="post" action="/action/remove_weapon" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="index" value="{idx}">
              <button type="submit" class="btn btn-subtle btn-sm">Remove</button>
            </form>
          </td>
        </tr>
        """)
    wt_col_hdr = "Slots" if enc_is_slots else "Wt"
    weapons_table = (
        f'<table class="data-table"><thead><tr><th>Weapon</th><th class="num-col">AB</th><th class="num-col">Damage</th><th class="num-col">Cost</th><th class="num-col">{wt_col_hdr}</th><th></th></tr></thead><tbody>'
        + "".join(weapon_rows)
        + "</tbody></table>"
        if weapon_rows
        else '<p style="font-size:0.9rem;color:var(--ink-muted);">No weapons selected yet. Equip a starter pack or add weapons below.</p>'
    )

    gear_rows = []
    for idx, g in enumerate(s["gear"]):
        g_wt_cell = f"{g.get('slots', 1)} slots" if enc_is_slots else f"{g['weight']} lbs"
        gear_rows.append(f"""
        <tr>
          <td>{e(g['name'])}</td>
          <td class="num-col">{g['cost_gp']} gp</td>
          <td class="num-col">{g_wt_cell}</td>
          <td style="text-align:right;">
            <form method="post" action="/action/remove_gear" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="index" value="{idx}">
              <button type="submit" class="btn btn-subtle btn-sm">Remove</button>
            </form>
          </td>
        </tr>
        """)
    gear_table = (
        f'<table class="data-table"><thead><tr><th>Gear Item</th><th class="num-col">Cost</th><th class="num-col">{wt_col_hdr}</th><th></th></tr></thead><tbody>'
        + "".join(gear_rows)
        + "</tbody></table>"
        if gear_rows
        else '<p style="font-size:0.9rem;color:var(--ink-muted);">Pack is currently empty.</p>'
    )

    # Bonus Languages checklist
    bonus_slots = int(s["bonus_lang_slots"])
    active_bonus = list(s.get("bonus_languages_active") or [])
    inactive_bonus = list(s.get("bonus_languages_inactive") or [])
    active_bonus_keys = {l.casefold() for l in active_bonus}
    inactive_bonus_keys = {l.casefold() for l in inactive_bonus}
    base_lang_keys = {l.casefold() for l in s["base_languages"]}
    lang_box_parts: list[str] = []
    for l in game.rules.get("bonus_languages", []):
        l_key = l.casefold()
        if l_key in base_lang_keys:
            continue
        is_active = l_key in active_bonus_keys
        is_inactive = l_key in inactive_bonus_keys
        checked_attr = " checked" if (is_active or is_inactive) else ""
        disabled_attr = " disabled" if bonus_slots == 0 else ""
        inactive_tag = ' <span style="color:var(--warn);font-size:0.78rem;">(inactive)</span>' if is_inactive else ""
        row_style = ' style="opacity:0.65;cursor:not-allowed;"' if bonus_slots == 0 else ""
        lang_box_parts.append(
            f'<label class="checkbox-row"{row_style}><input type="checkbox" name="bonus_languages" value="{e(l)}"'
            f'{checked_attr}{disabled_attr}><span>{e(l)}{inactive_tag}</span></label>'
        )
    lang_boxes = "".join(lang_box_parts)
    if bonus_slots == 0:
        lang_meta = (
            f'Innate: {e(", ".join(s["base_languages"]))} · '
            f'INT bonus slots: <strong>0</strong> (requires INT 13+)'
        )
        lang_hint_html = (
            f'<p class="section-meta" style="margin-top:8px;">INT {s["scores"]["INT"]} grants 0 bonus language slots '
            f'(+1 at 13–15, +2 at 16–17, +3 at 18).</p>'
        )
        if inactive_bonus:
            lang_hint_html += (
                f'<p class="section-meta" style="margin-top:4px;color:var(--warn);">'
                f'Saved but currently inactive: {e(", ".join(inactive_bonus))}.</p>'
            )
            lang_actions_html = (
                '<div class="action-row">'
                '<button type="submit" name="clear_inactive" value="1" class="btn btn-subtle btn-sm">Clear Inactive Languages</button>'
                '</div>'
            )
        else:
            lang_actions_html = ""
    else:
        lang_meta = (
            f'Innate: {e(", ".join(s["base_languages"]))} · '
            f'Bonus slots used: <strong>{len(active_bonus)}/{bonus_slots}</strong>'
        )
        lang_hint_html = ""
        if inactive_bonus:
            lang_hint_html = (
                f'<p class="section-meta" style="margin-top:8px;color:var(--warn);">'
                f'Saved over INT {s["scores"]["INT"]} limit (inactive until you uncheck others or raise INT): '
                f'{e(", ".join(inactive_bonus))}.</p>'
            )
        lang_actions_html = '<div class="action-row"><button type="submit" class="btn btn-subtle">Save Languages</button></div>'

    # Spells checklist (Level-0 cantrips/orisons stored separately in cantrips_known + leveled spells 1-6)
    spells_section = ""
    if s["spell_type"]:
        known_c = set(s.get("cantrips_known") or [])
        known = set(char.get("spells_known", []))
        slot_summary = " · ".join(
            f"L0: {v}" if k == "0" else f"L{k}: {v}" for k, v in s["spell_slots"].items()
        ) if s["spell_slots"] else "No spell slots at this level"
        groups_html = []
        for sp_lvl, sp_list in sorted(s["available_spells_by_level"].items(), key=lambda kv: int(kv[0])):
            is_c0 = str(sp_lvl) == "0"
            slot_cnt = s["spell_slots"].get(sp_lvl, 0)
            input_name = "cantrips_known" if is_c0 else "spells_known"
            checked_set = known_c if is_c0 else known
            group_heading = "Cantrips / Orisons (L0)" if is_c0 else f"Level {e(sp_lvl)} Spells"
            spell_boxes = "".join(
                f'<label class="checkbox-row" style="align-items:flex-start;">'
                f'<input type="checkbox" name="{input_name}" value="{e(sp["name"])}"{" checked" if sp["name"] in checked_set else ""} style="margin-top:3px;">'
                f'<span><strong>{e(sp["name"])}</strong> <span style="color:var(--ink-muted);font-size:0.8rem;">({e(sp["range"])}, {e(sp["duration"])})</span><br>'
                f'<span style="font-size:0.8rem;color:var(--ink-2);">{e(sp["desc"])}</span></span></label>'
                for sp in sp_list
            )
            groups_html.append(
                f'<div class="spell-level-group">'
                f'<div class="spell-level-head"><span>{group_heading}</span><span>{slot_cnt} slot{"s" if slot_cnt != 1 else ""}</span></div>'
                f'<div class="form-grid">{spell_boxes}</div>'
                f'</div>'
            )
        sp_heading = "Cantrips &amp; Spells" if s.get("cantrip_slots") else "Spells"
        spells_section = f"""
        <hr class="divider">
        <form method="post" action="/action/update_spells">
          <input type="hidden" name="sid" value="{e(sid)}">
          <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
            <h3 style="font-size:1.1rem;">{sp_heading} ({e(s['spell_type'].replace('_', ' ').title())})</h3>
            <span class="section-meta mono">{e(slot_summary)} · <a href="/spells?sid={quote(sid)}&amp;list={quote(str(s['spell_type']))}" style="color:var(--accent);text-decoration:none;font-weight:600;">Manage Spell Lists</a></span>
          </div>
          {''.join(groups_html) or '<p style="font-size:0.9rem;color:var(--ink-muted);">No spell slots unlocked at this level.</p>'}
          <div class="action-row"><button type="submit" class="btn btn-subtle">Save Spells</button></div>
        </form>
        """

    # Plugin background & optional hook rollers (e.g. Origins & Keepsakes JSON, Secondary Skills JSON, Class Familiars .py)
    plugin_bg_html = ""
    if game.registry.background_rollers:
        notes_li = "".join(f"<li>{e(n)}</li>" for n in s["plugin_notes"])
        notes_block = f'<ul class="bullet-list" style="margin-top:10px;">{notes_li}</ul>' if notes_li else ""
        sec_skills_block = ""
        if s.get("secondary_skills"):
            sk_cards_list: list[str] = []
            for sk in s["secondary_skills"]:
                bonus_html = (
                    f' — <span style="color:var(--ink-2);">{e(sk["skill_bonus"])}</span>'
                    if sk.get("skill_bonus")
                    else ""
                )
                sk_cards_list.append(
                    f'<div style="padding:8px 12px;border-left:3px solid var(--accent);'
                    f'background:var(--surface-alt);margin-top:8px;font-size:0.86rem;">'
                    f'<strong>{e(sk["text"])}</strong>{bonus_html}</div>'
                )
            sec_skills_block = (
                f'<div style="margin-top:12px;">'
                f'<div class="field-label" style="font-size:0.8rem;margin-bottom:4px;">Secondary Skills &amp; Specialties '
                f'<span style="font-weight:400;color:var(--ink-muted);">(Reference bonus only)</span></div>'
                f'{"".join(sk_cards_list)}</div>'
            )
        btn_parts: list[str] = []
        inelig_hints: list[str] = []
        plugin_data_cur = char.get("plugin_data") or {}
        for br in game.registry.background_rollers:
            pid = br["plugin_id"]
            if is_roller_eligible(br, char, game):
                btn_parts.append(
                    f'<form method="post" action="/action/roll_background" style="display:inline;margin-left:6px;">'
                    f'<input type="hidden" name="sid" value="{e(sid)}">'
                    f'<input type="hidden" name="plugin_id" value="{e(pid)}">'
                    f'<button type="submit" class="btn btn-subtle btn-sm">{e(br["label"])}</button></form>'
                )
                if br.get("optional") and plugin_data_cur.get(pid):
                    btn_parts.append(
                        f'<form method="post" action="/action/roll_background" style="display:inline;margin-left:6px;">'
                        f'<input type="hidden" name="sid" value="{e(sid)}">'
                        f'<input type="hidden" name="plugin_id" value="{e(pid)}">'
                        f'<input type="hidden" name="clear" value="1">'
                        f'<button type="submit" class="btn btn-danger btn-sm">{e(br.get("clear_label") or "Clear")}</button></form>'
                    )
            else:
                rt_meta = game.random_tables.get(pid) or {}
                reason = "requires Level 1+" if rt_meta.get("purpose") == "secondary_skill" else "requires eligible caster class"
                inelig_hints.append(f"{br.get('opt_in_label') or pid}: {reason}")
        hint_html = (
            f'<p class="section-meta" style="margin-top:6px;">{e(" · ".join(inelig_hints))}</p>'
            if inelig_hints
            else ""
        )
        plugin_bg_html = f"""
        <hr class="divider">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <h3 style="font-size:1.05rem;">Background, Specialties &amp; Familiar (Plugins)</h3>
          <div>{''.join(btn_parts)}</div>
        </div>
        {hint_html}
        {sec_skills_block}
        {notes_block}
        """

    opt_plugin_selected = set(char.get("include_optional_plugins") or [])
    opt_plugin_checkboxes = "".join(
        f'<label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;" '
        f'title="Optionally invoke {e(br["label"])} during character generation when eligible">'
        f'<input type="checkbox" name="opt_plugin_{e(br["plugin_id"])}" value="1"'
        f'{" checked" if br["plugin_id"] in opt_plugin_selected else ""}>'
        f'<span>{e(br.get("opt_in_label") or br["label"])}</span></label>'
        for br in game.registry.background_rollers
        if br.get("optional")
    )

    hp_rolls_display = ", ".join(str(r) for r in s["hp_rolls"])
    gold_dice_display = " + ".join(str(d) for d in (char.get("gold_dice") or []))
    hr = s["house_rules"]
    any_nondefault_hr = (
        hr["max_hp_first"]
        or hr["reroll_hp_1s"]
        or hr["wis_mental_saves"]
        or not hr["strict_rules"]
        or hr["include_coin_weight"]
        or hr["show_descending_ac"]
        or hr["encumbrance_mode"] != "weight"
    )
    hr_summary_parts = [
        "Strict Core" if hr["strict_rules"] else "Relaxed Rules",
        "Slots Encumbrance" if hr["encumbrance_mode"] == "slots" else "Weight Encumbrance",
    ]
    if hr["max_hp_first"]:
        hr_summary_parts.append("Max HP L1")
    if hr["reroll_hp_1s"]:
        hr_summary_parts.append("Reroll 1s")
    if hr["wis_mental_saves"]:
        hr_summary_parts.append("WIS Saves")
    if hr["include_coin_weight"]:
        hr_summary_parts.append("Coin Weight")
    if hr["show_descending_ac"]:
        hr_summary_parts.append(f"DAC ({hr['dac_base']})")

    prog_log = s.get("progression_log") or []
    prog_summary_html = ""
    if prog_log:
        recent = prog_log[-3:]
        log_bits = []
        for entry in recent:
            die_txt = f"d{s['hd']}={entry['die_roll']}" if entry.get("die_roll") is not None else "flat"
            sp_txt = f", +{len(entry['spells_added'])} spell" if entry.get("spells_added") else ""
            log_bits.append(f"L{entry['from_level']}&rarr;L{entry['to_level']} ({die_txt}, +{entry['hp_gained']} HP{sp_txt})")
        prog_summary_html = f'<div class="prog-log-line"><strong>Advancement Log:</strong> {" · ".join(log_bits)}</div>'

    level_up_btn_html = (
        f'<form method="post" action="/action/level_up" style="display:inline;">'
        f'<input type="hidden" name="sid" value="{e(sid)}">'
        f'<button type="submit" class="btn btn-accent btn-sm">Level Up (+1 to L{s["level"] + 1})</button></form>'
        if s["level"] < s["max_level"]
        else f'<span class="section-meta">Maximum class level (L{s["max_level"]}) reached</span>'
    )
    level_down_btn_html = (
        f'<form method="post" action="/action/level_down" style="display:inline;">'
        f'<input type="hidden" name="sid" value="{e(sid)}">'
        f'<button type="submit" class="btn btn-subtle btn-sm">Undo Level (-1)</button></form>'
        if s["level"] > 1
        else ""
    )
    next_xp_note = f"Next level at {s['xp_next']:,} XP" if s["xp_next"] is not None else "At maximum level"
    rules_mode_note = (
        "Strict Core Rules enforced"
        if hr["strict_rules"]
        else "Relaxed House-Rule Mode (unmet core limits shown as advisories)"
    )

    if s["encumbrance_mode"] == "slots":
        coin_str = f" (incl. {s['coin_slots']} coin slots)" if s["include_coin_weight"] and s["coin_slots"] else ""
        equip_load_meta = f"Slots: <strong class=\"mono\">{s['total_slots']}/{s['slots_light']}</strong> (heavy &le; {s['slots_heavy']}, {e(s['enc_tier'])}, {s['move_ft']}' move){coin_str}"
    else:
        coin_str = f" (incl. {s['coin_weight']} lbs coins)" if s["include_coin_weight"] and s["coin_weight"] else ""
        equip_load_meta = f"Load: <strong class=\"mono\">{s['total_weight']} lbs</strong> ({e(s['enc_tier'])}, {s['move_ft']}' move){coin_str}"

    body = f"""
    <section class="masthead">
      <div>
        <div class="masthead-kicker">Basic Fantasy RPG · {len(game.races)} Races · {len(game.classes)} Classes · Pure Python Engine</div>
        <h1>Character Folio &amp; Sheet Forge</h1>
        <p class="masthead-lead">Roll ability scores using classic 3d6 or optional house methods, pair extensible JSON races and classes, outfit your adventurer, and print a clean archival character sheet—all served natively in Python with zero JavaScript.</p>
        <div class="masthead-actions">
          <form method="post" action="/action/randomize_character" class="masthead-rand-form">
            <input type="hidden" name="sid" value="{e(sid)}">
            <label for="rand_level" class="sr-only">Random character level</label>
            <select id="rand_level" name="level" title="Character level for random generation">{level_opts}</select>
            <label for="rand_method" class="sr-only">Rolling method for random generation</label>
            <select id="rand_method" name="roll_method" title="Ability score rolling method">{rand_method_opts}</select>
            <label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;" title="Auto-roll retainers (Level 2+) and stronghold followers (Level 9+) when randomising">
              <input type="checkbox" name="include_retainers" value="1"{" checked" if char.get("include_retainers") else ""}>
              <span>Retainers &amp; Followers (Lvl 2+/9+)</span>
            </label>
            {opt_plugin_checkboxes}
            <button type="submit" class="btn btn-primary">Randomise Full Character</button>
          </form>
          <form method="post" action="/action/random_name" style="display:inline;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <input type="hidden" name="from" value="masthead">
            <button type="submit" class="btn">Randomise Name</button>
          </form>
          <a href="/party?sid={quote(sid)}" class="btn btn-subtle">Generate Party</a>
          <a href="/sheet?sid={quote(sid)}" class="btn btn-subtle">View Printable Sheet</a>
        </div>
      </div>
      <div class="masthead-art">
        <img src="{BANNER_IMG}" alt="Engraved leather character folio with brass compass, quill pen, and polyhedral dice" referrerpolicy="no-referrer">
      </div>
    </section>

    <div class="workspace">
      <div>
        <!-- 01. Ability Scores -->
        <section class="section-block" id="abilities">
          <div class="section-header">
            <h2>1. Ability Scores</h2>
            <span class="section-meta">{e(method_obj.get('description', 'Roll six core ability scores.'))}</span>
          </div>

          <form method="post" action="/action/roll_abilities" class="inline-form" style="margin-bottom:10px;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field" style="flex:1;min-width:240px;">
              <label for="roll_method">Rolling method</label>
              <select id="roll_method" name="roll_method">{method_options}</select>
            </div>
            <button type="submit" class="btn btn-primary">Roll Scores</button>
            <button type="submit" name="auto_assign" value="1" class="btn btn-subtle">Roll &amp; Auto-Assign</button>
          </form>

          <form method="post" action="/action/update_abilities">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="ability-grid">{''.join(ab_cells)}</div>
            <div class="action-row">
              {'<button type="submit" class="btn">Save Assigned Scores</button>' if is_assignable else ''}
              <button type="submit" formaction="/action/auto_assign_class" class="btn btn-subtle">Auto-Assign for {e(s['cls']['name'])}</button>
            </div>
          </form>

          {swap_section}
        </section>

        <!-- 02. Race & Class -->
        <section class="section-block" id="race-class">
          <div class="section-header">
            <h2>2. Race &amp; Class</h2>
            <span class="section-meta">{e(rules_mode_note)} · Loaded from <span class="mono">data/</span> &amp; <span class="mono">plugins/</span></span>
          </div>
          <form method="post" action="/action/update_race_class">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field-label" style="margin-bottom:8px;">Select Race</div>
            <div class="choice-list" style="margin-bottom:20px;">{''.join(race_items)}</div>

            <div class="field-label" style="margin-bottom:8px;">Select Class</div>
            <div class="choice-list">{''.join(class_items)}</div>

            {_render_quasi_class_selector(char, s, game)}

            <div class="action-row">
              <button type="submit" class="btn btn-primary">Apply Race &amp; Class</button>
              <span class="section-meta">Hit die adjusts automatically for Elf/Halfling caps (max d6).</span>
            </div>
          </form>
        </section>

        <!-- 03. Identity, Level, Hit Points & Gold -->
        <section class="section-block" id="identity">
          <div class="section-header">
            <h2>3. Identity, Vitality &amp; Gold</h2>
            <span class="section-meta">Level {s['level']}{f" (capped at L{s['max_level']})" if s.get('requested_level', s['level']) > s.get('max_level', 20) else ""} · {e(s['hd_label'])}{f" ({e(s['hit_die_override_source'])})" if s.get('hit_die_override_source') else ""} · Starting wealth 3d6 × 10 gp</span>
          </div>

          <div class="level-controls-bar">
            <div style="font-size:0.86rem;">
              <strong>Guided Advancement:</strong> Level {s['level']} ({e(next_xp_note)})
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
              {level_up_btn_html}
              {level_down_btn_html}
            </div>
          </div>

          <form method="post" action="/action/update_identity">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="form-grid-3">
              <div class="field">
                <label for="name">Character Name</label>
                <div style="display:flex;gap:8px;align-items:stretch;">
                  <input id="name" type="text" name="name" value="{e(char.get('name', ''))}" style="flex:1;min-width:0;">
                  <button type="submit" formaction="/action/random_name" class="btn btn-subtle btn-sm" title="Pick a random race-appropriate name">Randomise</button>
                </div>
              </div>
              <div class="field">
                <label for="level">Level</label>
                <select id="level" name="level">{level_opts}</select>
              </div>
              <div class="field">
                <label for="alignment">Alignment</label>
                <select id="alignment" name="alignment">{align_opts}</select>
              </div>
              <div class="field">
                <label for="player">Player Name</label>
                <input id="player" type="text" name="player" value="{e(char.get('player', ''))}">
              </div>
              <div class="field">
                <label for="deity">Deity / Patron</label>
                <input id="deity" type="text" name="deity" value="{e(char.get('deity', ''))}">
              </div>
              <div class="field">
                <label for="xp">Current XP</label>
                <input id="xp" type="number" name="xp" min="0" value="{e(char.get('xp', 0))}">
              </div>
              <div class="field">
                <label for="age">Age</label>
                <input id="age" type="text" name="age" placeholder="{e(s['race'].get('typical_age', ''))}" value="{e(char.get('age', ''))}">
              </div>
              <div class="field">
                <label for="height">Height</label>
                <input id="height" type="text" name="height" placeholder="{e(s['race'].get('typical_height', ''))}" value="{e(char.get('height', ''))}">
              </div>
              <div class="field">
                <label for="weight">Weight</label>
                <input id="weight" type="text" name="weight" placeholder="{e(s['race'].get('typical_weight', ''))}" value="{e(char.get('weight', ''))}">
              </div>
              <div class="field">
                <label for="hp_override">HP Override (blank = rolled {s['computed_hp']})</label>
                <input id="hp_override" type="number" name="hp_override" min="1" value="{e(char.get('hp_override') if char.get('hp_override') not in (None, '') else '')}">
              </div>
              <div class="field">
                <label for="starting_gold">Starting Gold (gp)</label>
                <input id="starting_gold" type="number" name="starting_gold" min="0" value="{e(char.get('starting_gold', 0))}">
              </div>
              <div class="field" style="justify-content:flex-end;">
                <label class="checkbox-row" style="min-height:38px;">
                  <input type="checkbox" name="max_hp_first" value="1"{" checked" if hr["max_hp_first"] else ""}>
                  <span>Max HP at Level 1</span>
                </label>
              </div>
              <div class="field field-full">
                <label for="notes">Character Notes</label>
                <textarea id="notes" name="notes" placeholder="Appearance, bond, rumors heard at the tavern...">{e(char.get('notes', ''))}</textarea>
              </div>
            </div>
            <div class="action-row">
              <button type="submit" class="btn btn-primary">Update Details</button>
              <button type="submit" formaction="/action/roll_hp" class="btn btn-subtle">Roll Hit Points ({e(s['hd_label'])})</button>
              <button type="submit" formaction="/action/roll_gold" class="btn btn-subtle">Roll Gold (3d6 × 10)</button>
            </div>
          </form>

          <div class="kv-line" style="margin-top:12px;">
            <span><strong>HP Rolls (L1–{s['hd_levels']}):</strong> <span class="mono">[{e(hp_rolls_display)}]</span> + CON {fmt_mod(s['mods']['CON'])}/die{f' + {s["flat_hp_bonus"]} flat (L10–{s["level"]}, no CON)' if s['flat_hp_bonus'] > 0 else ''} = <strong>{s['hp']} hp</strong></span>
            <span><strong>Gold Roll:</strong> <span class="mono">{f'({gold_dice_display}) × 10 = ' if gold_dice_display else ''}{char.get('starting_gold', 0)} gp</span></span>
          </div>
          {prog_summary_html}

          <details id="house-rules" class="house-rules-details"{" open" if any_nondefault_hr else ""}>
            <summary>Campaign House Rules ({e(" · ".join(hr_summary_parts))})</summary>
            <form method="post" action="/action/update_house_rules">
              <input type="hidden" name="sid" value="{e(sid)}">
              <div class="house-rules-grid">
                <label class="checkbox-row">
                  <input type="checkbox" name="max_hp_first" value="1"{" checked" if hr["max_hp_first"] else ""}>
                  <span>Max Hit Die at Level 1</span>
                </label>
                <label class="checkbox-row">
                  <input type="checkbox" name="reroll_hp_1s" value="1"{" checked" if hr["reroll_hp_1s"] else ""}>
                  <span>Reroll 1s on Hit Dice</span>
                </label>
                <label class="checkbox-row">
                  <input type="checkbox" name="wis_mental_saves" value="1"{" checked" if hr["wis_mental_saves"] else ""}>
                  <span>Apply WIS Mod to Mental Saves (Wands, Paralysis, Spells)</span>
                </label>
                <label class="checkbox-row">
                  <input type="checkbox" name="strict_rules" value="1"{" checked" if hr["strict_rules"] else ""}>
                  <span>Enforce Strict Core Race, Class &amp; Gear Restrictions</span>
                </label>
                <label class="checkbox-row">
                  <input type="checkbox" name="include_coin_weight" value="1"{" checked" if hr["include_coin_weight"] else ""}>
                  <span>Include Coin Weight (10 gp/lb or 100 gp/slot)</span>
                </label>
                <label class="checkbox-row">
                  <input type="checkbox" name="show_descending_ac" value="1"{" checked" if hr["show_descending_ac"] else ""}>
                  <span>Display Classic Descending AC [DAC]</span>
                </label>
                <div class="field">
                  <label for="hr_enc_mode">Encumbrance System</label>
                  <select id="hr_enc_mode" name="encumbrance_mode">
                    <option value="weight"{" selected" if hr["encumbrance_mode"] == "weight" else ""}>Standard Weight (lbs)</option>
                    <option value="slots"{" selected" if hr["encumbrance_mode"] == "slots" else ""}>Slot-Based (Knave / OSE Variant)</option>
                  </select>
                </div>
                <div class="field">
                  <label for="hr_dac_base">Descending AC Formula</label>
                  <select id="hr_dac_base" name="dac_base">
                    <option value="19"{" selected" if int(hr["dac_base"]) == 19 else ""}>BFRPG / Holmes (19 - AAC)</option>
                    <option value="20"{" selected" if int(hr["dac_base"]) == 20 else ""}>Target-20 (20 - AAC)</option>
                  </select>
                </div>
              </div>
              <div class="action-row" style="margin-top:12px;">
                <button type="submit" class="btn btn-primary btn-sm">Apply House Rules</button>
              </div>
            </form>
          </details>

          {plugin_bg_html}
        </section>

        <!-- 04. Equipment & Spells -->
        <section class="section-block" id="equipment">
          <div class="section-header">
            <h2>4. Equipment, Armor &amp; Languages</h2>
            <span class="section-meta">Remaining: <strong class="mono">{s['remaining_gp']} gp</strong> · {equip_load_meta}</span>
          </div>

          <div class="action-row" style="margin-top:0;margin-bottom:18px;">
            <form method="post" action="/action/starter_pack" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <button type="submit" class="btn btn-primary">Equip {e(s['cls']['name'])} Starter Pack</button>
            </form>
            <form method="post" action="/action/clear_gear" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <button type="submit" class="btn btn-subtle">Clear Equipment</button>
            </form>
          </div>

          <form method="post" action="/action/update_armor" class="inline-form" style="margin-bottom:20px;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field" style="flex:1;min-width:200px;">
              <label for="armor_id">Armor</label>
              <select id="armor_id" name="armor_id">{armor_opts}</select>
            </div>
            <div class="field" style="flex:1;min-width:180px;">
              <label for="shield_id">Shield</label>
              <select id="shield_id" name="shield_id">{shield_opts}</select>
            </div>
            <button type="submit" class="btn">Update Armor</button>
          </form>

          <h3 style="font-size:1.08rem;margin-bottom:8px;">Weapons</h3>
          {weapons_table}
          <form method="post" action="/action/add_weapon" class="inline-form" style="margin-top:10px;margin-bottom:22px;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field" style="flex:1;min-width:220px;">
              <label for="weapon_id" class="sr-only">Choose weapon</label>
              <select id="weapon_id" name="weapon_id">{weapon_opts}</select>
            </div>
            <button type="submit" class="btn btn-subtle">Add Weapon</button>
          </form>

          <h3 style="font-size:1.08rem;margin-bottom:8px;">Adventuring Gear</h3>
          {gear_table}
          <form method="post" action="/action/add_gear" class="inline-form" style="margin-top:10px;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div class="field" style="flex:1;min-width:220px;">
              <label for="gear_id" class="sr-only">Choose gear</label>
              <select id="gear_id" name="gear_id">{gear_opts}</select>
            </div>
            <button type="submit" class="btn btn-subtle">Add Gear</button>
          </form>

          {spells_section}

          <hr class="divider">
          <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
            <h3 style="font-size:1.08rem;">Magic Items</h3>
            <span class="section-meta">{s['magic_item_chance_pct']}% chance per class-appropriate item slot at Level {s['level']}</span>
          </div>
          {('<ul class="bullet-list" style="margin-bottom:12px;">' + ''.join(f'<li><strong>{e(mi["name"])}</strong>' + (f' <span style="color:var(--ink-muted);font-size:0.84rem;">— {e(mi["desc"])}</span>' if mi.get("desc") else '') + '</li>' for mi in s['magic_items']) + '</ul>') if s['magic_items'] else '<p style="font-size:0.9rem;color:var(--ink-muted);margin-bottom:12px;">No magical items currently carried.</p>'}
          <form method="post" action="/action/roll_magic_items" style="display:inline;">
            <input type="hidden" name="sid" value="{e(sid)}">
            <button type="submit" class="btn btn-subtle btn-sm">Roll Magic Items (L{s['level']} · {s['magic_item_chance_pct']}%/slot)</button>
          </form>

          <hr class="divider">
          <form id="bonus-languages" method="post" action="/action/update_languages">
            <input type="hidden" name="sid" value="{e(sid)}">
            <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
              <h3 style="font-size:1.08rem;">Bonus Languages</h3>
              <span class="section-meta">{lang_meta}</span>
            </div>
            <div class="check-grid">{lang_boxes}</div>
            {lang_hint_html}
            {lang_actions_html}
          </form>
        </section>

        <!-- 05. Retainers & Stronghold Followers -->
        <section class="section-block" id="retinue">
          {_render_retinue_section(s, sid)}
        </section>
      </div>

      {_render_preview_rail(char, s, sid)}
    </div>
    """
    return layout("Character Generator", "generator", sid, body, notice)


def render_sheet_page(
    char: dict[str, Any],
    game: GameData,
    sid: str,
    standalone: bool = False,
    notice: tuple[str, str] | None = None,
    export_query: str | None = None,
    include_retinue_sheet: bool = True,
    print_mode: str = "standard",
) -> str:
    s = compute_sheet(char, game)
    sid_q = quote(sid)
    export_q = export_query or f"sid={sid_q}"
    is_ink_saver = print_mode == "ink_saver"

    ab_rows = "".join(
        f'<div class="cs-ab-row">'
        f'<span><strong>{k}</strong></span>'
        f'<span class="cs-ab-score">{s["scores"][k]}</span>'
        f'<span class="cs-ab-mod">{fmt_mod(s["mods"][k])}</span>'
        f'</div>'
        for k in ABILITY_KEYS
    )

    save_item_parts = []
    for sv in s["saves"]:
        b_parts: list[str] = []
        if sv["bonus"]:
            b_parts.append(f"+{sv['bonus']}R")
        if sv.get("wis_bonus"):
            b_parts.append(f"{fmt_mod(sv['wis_bonus'])}W")
        note_line = (
            f'<br><span style="color:#6B655B">base {sv["base"]}, {" ".join(b_parts)}</span>'
            if b_parts
            else ""
        )
        save_item_parts.append(
            f'<div class="cs-save-item">'
            f'<div class="cs-save-num">{sv["target"]}</div>'
            f'<div class="cs-save-lbl">{e(sv["label"])}{note_line}</div></div>'
        )
    save_items = "".join(save_item_parts)

    weapon_rows = "".join(
        f'<tr><td><strong>{e(w["name"])}</strong></td>'
        f'<td class="num-col">{fmt_mod(s["ranged_ab"] if w.get("type") == "ranged" else s["melee_ab"])}</td>'
        f'<td class="num-col">{e(w["damage"])}{fmt_mod(s["mods"]["STR"]) if w.get("type") == "melee" and s["mods"]["STR"] != 0 else ""}</td>'
        f'<td>{e(w.get("range") or "Melee")}</td></tr>'
        for w in s["weapons"]
    ) or '<tr><td colspan="4" style="color:#6B655B;">Unarmed (1d2 + STR modifier)</td></tr>'

    if s["encumbrance_mode"] == "slots":
        gear_list = ", ".join(f'{g["name"]} ({g.get("slots", 1)}s / {g["weight"]} lb)' for g in s["gear"]) or "None carried"
        coin_txt = f" · Coins: {s['coin_slots']} slots" if s["include_coin_weight"] and s["coin_slots"] else ""
        load_summary_html = (
            f'<strong>Gold Remaining:</strong> <span class="mono">{s["remaining_gp"]} gp</span> · '
            f'<strong>Slots:</strong> <span class="mono">{s["total_slots"]}/{s["slots_light"]}</span> '
            f'({e(s["enc_tier"])}; heavy &le; {s["slots_heavy"]}){coin_txt}'
        )
    else:
        gear_list = ", ".join(f'{g["name"]} ({g["weight"]} lb)' for g in s["gear"]) or "None carried"
        coin_txt = f" · incl. {s['coin_weight']} lb coins" if s["include_coin_weight"] and s["coin_weight"] else ""
        load_summary_html = (
            f'<strong>Gold Remaining:</strong> <span class="mono">{s["remaining_gp"]} gp</span> · '
            f'<strong>Load:</strong> <span class="mono">{s["total_weight"]} lbs</span> '
            f'({e(s["enc_tier"])}; light &le; {s["light_limit"]} lb){coin_txt}'
        )

    traits_li = "".join(f"<li>{e(t)}</li>" for t in s["race"].get("traits", []))
    feats_li = "".join(f"<li>{e(f)}</li>" for f in s["cls"].get("features", []))
    qc_feats_li = "".join(
        f"<li><strong>[{e(s['quasi_class_name'])}]</strong> {e(f)}</li>"
        for f in (s.get("quasi_class_features") or [])
    )

    thief_block = ""
    if s["thief_skills"]:
        skills_html = "".join(
            f'<div style="display:flex;justify-content:space-between;border-bottom:1px solid #EBE6DC;padding:3px 0;font-size:0.86rem;">'
            f'<span>{e(sk)}</span><span class="mono"><strong>{pct}%</strong></span></div>'
            for sk, pct in s["thief_skills"].items()
        )
        thief_block = f'<div class="cs-block"><div class="cs-block-title">THIEF ABILITIES (d% &le; target)</div>{skills_html}</div>'

    turn_block = ""
    if s["turn_undead"]:
        tu_html = "".join(
            f'<div style="display:flex;justify-content:space-between;border-bottom:1px solid #EBE6DC;padding:3px 0;font-size:0.84rem;">'
            f'<span>{e(foe)}</span><span class="mono"><strong>{e(roll)}</strong></span></div>'
            for foe, roll in s["turn_undead"].items()
        )
        turn_block = f'<div class="cs-block"><div class="cs-block-title">TURN UNDEAD — LEVEL {s["level"]} (d20 &ge; target; T=auto, D=destroy)</div>{tu_html}</div>'

    spell_block = ""
    if s["spell_slots"] or s.get("cantrips_known") or char.get("spells_known"):
        slot_hdr = " · ".join(
            f"L0:{v}" if k == "0" else f"L{k}:{v}"
            for k, v in s["spell_slots"].items()
        ) if s["spell_slots"] else "None"
        sp_parts: list[str] = []
        if s.get("cantrips_known"):
            sp_parts.append(f'<div><strong>Cantrips / Orisons (L0):</strong> {e(", ".join(s["cantrips_known"]))}</div>')
        if char.get("spells_known"):
            sp_parts.append(f'<div><strong>Spells:</strong> {e(", ".join(char["spells_known"]))}</div>')
        known_html = "".join(sp_parts) or "None prepared"
        sp_title = "CANTRIPS &amp; SPELLBOOK" if (s.get("cantrip_slots") or s.get("cantrips_known")) else "SPELLBOOK / PREPARED SPELLS"
        spell_block = (
            f'<div class="cs-block"><div class="cs-block-title">{sp_title} ({e(slot_hdr)})</div>'
            f'<div style="font-size:0.88rem;">{known_html}</div></div>'
        )

    sec_skills_sheet_block = ""
    if s.get("secondary_skills"):
        sk_sheet_list: list[str] = []
        for sk in s["secondary_skills"]:
            sb_suffix = f" — {e(sk['skill_bonus'])}" if sk.get("skill_bonus") else ""
            sk_sheet_list.append(f'<li><strong>{e(sk["text"])}</strong>{sb_suffix}</li>')
        sec_skills_sheet_block = (
            f'<div class="cs-block"><div class="cs-block-title">SECONDARY SKILLS &amp; SPECIALTIES (REF.)</div>'
            f'<ul class="bullet-list" style="font-size:0.84rem;">{"".join(sk_sheet_list)}</ul></div>'
        )

    bg_lines = "<br>".join(e(n) for n in s["plugin_notes"])
    notes_content = e(char.get("notes", "")).replace("\n", "<br>")
    combined_notes = "<br>".join(p for p in [bg_lines, notes_content] if p)

    ret_list = s.get("retinue_retainers") or []
    fol_bundle = s.get("retinue_followers")
    has_retinue = bool(ret_list or fol_bundle)
    retinue_sheet_blocks = _render_retinue_sheet_blocks(s)
    retainers_detail_txt = (
        f"Retainers: {len(ret_list)}/{s['retainers']} (Loyalty {s['loyalty']})"
        if ret_list
        else f"Max Retainers: {s['retainers']} (Loyalty {s['loyalty']})"
    )

    toolbar = ""
    if not standalone:
        include_ret_hidden = '<input type="hidden" name="include_retainers" value="1">' if char.get("include_retainers") else ""
        parsed_q = parse_qs(export_q, keep_blank_values=False)
        hidden_export_inputs = "".join(
            f'<input type="hidden" name="{e(k)}" value="{e(vals[0])}">'
            for k, vals in parsed_q.items()
            if vals and k not in ("retinue_sheet", "include_retinue_sheet", "retinue_option", "scope", "print_mode")
        )
        ink_checked = " checked" if is_ink_saver else ""
        retinue_toggle_html = ""
        if has_retinue:
            retinue_checked = " checked" if include_retinue_sheet else ""
            retinue_toggle_html = f"""
              <input type="hidden" name="retinue_option" value="1">
              <label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;" title="Include a dedicated Retinue & Stronghold Followers companion sheet in view and exports">
                <input type="checkbox" name="retinue_sheet" value="1"{retinue_checked}>
                <span>Include Retinue &amp; Followers Sheet</span>
              </label>
            """
        export_toolbar_controls = f"""
        <form method="get" action="/export/pdf" style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
          {hidden_export_inputs}
          <input type="hidden" name="scope" value="character">
          {retinue_toggle_html}
          <label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;" title="Remove shaded boxes, colors, and decorative imagery for low-ink B&W printing">
            <input type="checkbox" name="print_mode" value="ink_saver"{ink_checked}>
            <span>Ink-Saver Print</span>
          </label>
          <button type="submit" formaction="/sheet" class="btn btn-subtle btn-sm">Apply</button>
          <button type="submit" formaction="/export/json" class="btn btn-subtle btn-sm">Download JSON</button>
          <button type="submit" formaction="/export/text" class="btn btn-subtle btn-sm">Download Text</button>
          <button type="submit" formaction="/export/csv" class="btn btn-subtle btn-sm">Download CSV</button>
          <button type="submit" formaction="/export/html" class="btn btn-subtle btn-sm">Download Printable HTML</button>
          <button type="submit" formaction="/export/pdf" class="btn btn-primary btn-sm">Download PDF</button>
        </form>
        """
        level_up_sheet_btn = (
            f'<form method="post" action="/action/level_up" style="display:inline;">'
            f'<input type="hidden" name="sid" value="{e(sid)}"><input type="hidden" name="from" value="sheet">'
            f'<button type="submit" class="btn btn-accent btn-sm">+1 Level</button></form>'
            if s["level"] < s["max_level"]
            else ""
        )
        toolbar = f"""
        <div class="sheet-toolbar">
          <div style="font-size:0.9rem;color:var(--ink-2);">
            <strong>Print tip:</strong> Press <span class="mono">Ctrl+P</span> (or <span class="mono">Cmd+P</span>) to print or save as PDF.
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            {level_up_sheet_btn}
            <form method="post" action="/action/random_name" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="from" value="sheet">
              <button type="submit" class="btn btn-subtle btn-sm">Randomise Name</button>
            </form>
            <form method="post" action="/action/randomize_character" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="from" value="sheet">
              <input type="hidden" name="level" value="{s['level']}">
              <input type="hidden" name="roll_method" value="{e(char.get('roll_method', '4d6_drop_lowest'))}">
              {include_ret_hidden}
              <button type="submit" class="btn btn-subtle btn-sm">Randomise (Lvl {s['level']})</button>
            </form>
            <a href="/?sid={sid_q}" class="btn btn-subtle btn-sm">Back to Editor</a>
            {export_toolbar_controls}
          </div>
        </div>
        """

    render_crest = (not standalone) and (not is_ink_saver)
    crest_src = f'<img src="{CREST_IMG}" class="cs-crest ink-hide" alt="Basic Fantasy emblem" referrerpolicy="no-referrer">' if render_crest else ""
    header_cls = "cs-header has-crest" if render_crest else "cs-header"
    header_grid_style = "" if render_crest else ' style="grid-template-columns:minmax(0,1fr) 170px;"'

    ac_vital_val = f"{s['ac']} [{s['ac_desc']}]" if s["show_descending_ac"] else str(s["ac"])
    ac_vital_style = ' style="font-size:1.25rem;"' if s["show_descending_ac"] else ""
    lg_suffix = f" ({s['ac_vs_large']} lg)" if s["ac_vs_large"] != s["ac"] else ""
    ac_vital_lbl = f"AC [DAC]{lg_suffix}" if s["show_descending_ac"] else f"AC{lg_suffix}"

    sheet_html = f"""
    {toolbar}
    <article class="char-sheet">
      <div class="{header_cls}"{header_grid_style}>
        {crest_src}
        <div>
          <div class="cs-name">{e(char.get('name') or 'Unnamed Adventurer')}</div>
          <div class="cs-meta">
            <strong>{e(s['race']['name'])} {e(s.get('class_display_name', s['cls']['name']))}</strong> · Level {s['level']} · {e(char.get('alignment') or '—')}<br>
            Player: {e(char.get('player') or '____________')} · Deity: {e(char.get('deity') or '____________')}
          </div>
        </div>
        <div class="cs-xp-box">
          XP: {char.get('xp', 0):,}<br>
          Next: {f'{s["xp_next"]:,}' if s['xp_next'] is not None else '—'}{f' (+{int(s["xp_surcharge_pct"])}% QC)' if s.get('xp_surcharge_pct') else ''}<br>
          XP Adj.: {fmt_mod(s['xp_pct'])}%<br>
          HD: {e(s['hd_label'])}
        </div>
      </div>

      <div class="cs-grid-main">
        <div>
          <div class="cs-abilities">{ab_rows}</div>
          <div class="cs-block" style="margin-top:12px;">
            <div class="cs-block-title">CHARACTER DETAILS</div>
            <div style="font-size:0.84rem;line-height:1.6;">
              Age: {e(char.get('age') or '—')} · Height: {e(char.get('height') or '—')}<br>
              Weight: {e(char.get('weight') or '—')}<br>
              {e(retainers_detail_txt)}
            </div>
          </div>
          <div class="cs-block">
            <div class="cs-block-title">LANGUAGES</div>
            <div style="font-size:0.85rem;">{e(', '.join(s['languages']))}</div>
          </div>
        </div>

        <div>
          <div class="cs-vitals">
            <div class="cs-vital-box"><div class="cs-vital-val">{s['hp']}</div><div class="cs-vital-lbl">HIT POINTS</div></div>
            <div class="cs-vital-box"><div class="cs-vital-val"{ac_vital_style}>{ac_vital_val}</div><div class="cs-vital-lbl">{ac_vital_lbl}</div></div>
            <div class="cs-vital-box"><div class="cs-vital-val">{fmt_mod(s['melee_ab'])}</div><div class="cs-vital-lbl">MELEE AB</div></div>
            <div class="cs-vital-box"><div class="cs-vital-val">{fmt_mod(s['ranged_ab'])}</div><div class="cs-vital-lbl">RANGED AB</div></div>
            <div class="cs-vital-box"><div class="cs-vital-val">{s['move_ft']}'</div><div class="cs-vital-lbl">MOVE / RND</div></div>
          </div>

          <div class="cs-block">
            <div class="cs-block-title">SAVING THROWS (roll 1d20 &ge; target; modifiers applied)</div>
            <div class="cs-saves-grid">{save_items}</div>
          </div>

          <div class="cs-block">
            <div class="cs-block-title">ARMOR &amp; WEAPONS</div>
            <div style="font-size:0.85rem;margin-bottom:6px;">
              <strong>Armor:</strong> {e(s['armor']['name'])} (AC {s['armor']['ac']}) · <strong>Shield:</strong> {e(s['shield']['name'])} (+{s['shield']['ac_bonus']} AC) · <strong>Init:</strong> {fmt_mod(s['initiative_mod'])}
            </div>
            <table class="data-table" style="font-size:0.84rem;">
              <thead><tr><th>Weapon</th><th class="num-col">AB</th><th class="num-col">Damage</th><th>Range</th></tr></thead>
              <tbody>{weapon_rows}</tbody>
            </table>
          </div>

          <div class="cs-block">
            <div class="cs-block-title">EQUIPMENT &amp; TREASURE</div>
            <div style="font-size:0.84rem;margin-bottom:6px;">
              {load_summary_html}
            </div>
            <div style="font-size:0.84rem;color:#3A3630;">{e(gear_list)}</div>
          </div>
          {('<div class="cs-block"><div class="cs-block-title">MAGIC ITEMS (' + str(s['magic_item_chance_pct']) + '%/slot at Level ' + str(s['level']) + ')</div><ul class="bullet-list" style="font-size:0.82rem;">' + ''.join(f'<li><strong>{e(mi["name"])}</strong>' + (f' — {e(mi["desc"])}' if mi.get("desc") else '') + '</li>' for mi in s['magic_items']) + '</ul></div>') if s['magic_items'] else ''}
        </div>
      </div>

      <div class="cs-two-col">
        <div class="cs-block">
          <div class="cs-block-title">RACIAL &amp; CLASS ABILITIES</div>
          <ul class="bullet-list" style="font-size:0.83rem;">{traits_li}{feats_li}{qc_feats_li}</ul>
        </div>
        <div>
          {thief_block}
          {turn_block}
          {spell_block}
          {sec_skills_sheet_block}
          {retinue_sheet_blocks}
          <div class="cs-block">
            <div class="cs-block-title">BACKGROUND &amp; SESSION NOTES</div>
            <div class="cs-notes-lines">{combined_notes}</div>
          </div>
        </div>
      </div>

      <div class="cs-footer">
        <span>Basic Fantasy RPG · Character Sheet</span>
        <span>Current HP: ________ · GP: ________ · SP: ________ · CP: ________</span>
      </div>
    </article>
    {f'<div class="retinue-sheet-page">{_render_retinue_sheet_article(char, game, s)}</div>' if (has_retinue and include_retinue_sheet) else ''}
    """

    body_cls = "ink-saver" if is_ink_saver else ""
    if standalone:
        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{e(char.get('name') or 'Character')} — Basic Fantasy Character Sheet</title>
  <style>{CSS}</style>
</head>
<body{f' class="{body_cls}"' if body_cls else ''} style="background:#FFFFFF;padding:16px;">
  {sheet_html}
</body>
</html>
"""
    return layout("Character Sheet", "sheet", sid, sheet_html, notice, body_class=body_cls)


def render_roster_page(
    saved: list[dict[str, Any]],
    game: GameData,
    sid: str,
    notice: tuple[str, str] | None = None,
    rosters: list[dict[str, Any]] | None = None,
    storage_backend: str = "json",
    select_all: bool = False,
) -> str:
    sid_q = quote(sid)
    checked_attr = " checked" if select_all else ""
    rows = []
    any_retinue = False
    for c in saved:
        s = compute_sheet(c, game)
        cid = c.get("id", "")
        r_cnt = len(s["retinue_retainers"])
        f_cnt = int((s["retinue_followers"] or {}).get("total_count", 0))
        retinue_sub = ""
        if r_cnt or f_cnt:
            any_retinue = True
            parts = []
            if r_cnt:
                parts.append(f"{r_cnt} retainer{'s' if r_cnt != 1 else ''}")
            if f_cnt:
                parts.append(f"{f_cnt} followers")
            retinue_sub = f'<br><span style="font-size:0.76rem;color:var(--ink-muted);">{" · ".join(parts)}</span>'
        rows.append(f"""
        <tr>
          <td class="roster-check-cell">
            <input type="checkbox" form="roster-party-form" name="id" value="{e(cid)}"{checked_attr} aria-label="Select {e(c.get('name') or 'character')} for party packet">
          </td>
          <td><strong>{e(c.get('name') or 'Unnamed')}</strong><br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(c.get('saved_at', ''))}</span></td>
          <td>{e(s['race']['name'])} {e(s['cls']['name'])}{retinue_sub}</td>
          <td class="num-col">{s['level']}</td>
          <td class="num-col">{s['hp']}</td>
          <td class="num-col">{s['ac']}</td>
          <td class="mono" style="font-size:0.8rem;white-space:nowrap;">
            {s['scores']['STR']}/{s['scores']['INT']}/{s['scores']['WIS']}/{s['scores']['DEX']}/{s['scores']['CON']}/{s['scores']['CHA']}
          </td>
          <td style="text-align:right;white-space:nowrap;">
            <form method="post" action="/action/load_saved" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="char_id" value="{e(cid)}">
              <button type="submit" class="btn btn-subtle btn-sm">Edit</button>
            </form>
            <a href="/sheet?id={quote(cid)}&sid={sid_q}" class="btn btn-subtle btn-sm">Print</a>
            <a href="/export/pdf?id={quote(cid)}" class="btn btn-subtle btn-sm">PDF</a>
            <a href="/export/json?id={quote(cid)}" class="btn btn-subtle btn-sm">JSON</a>
            <a href="/export/text?id={quote(cid)}" class="btn btn-subtle btn-sm">Text</a>
            <a href="/export/csv?id={quote(cid)}" class="btn btn-subtle btn-sm">CSV</a>
            <form method="post" action="/action/delete_saved" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="char_id" value="{e(cid)}">
              <button type="submit" class="btn btn-danger btn-sm">Delete</button>
            </form>
          </td>
        </tr>
        """)

    roster_retinue_opt = (
        '<input type="hidden" name="retinue_option" value="1">'
        '<label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;">'
        '<input type="checkbox" name="retinue_sheet" value="1" checked>'
        '<span>Include Retinue &amp; Followers Sheets</span>'
        '</label>'
        if any_retinue
        else ""
    )

    party_bar = ""
    if rows:
        party_bar = f"""
        <form id="roster-party-form" method="get" action="/export/roster/party/html" class="roster-export-bar">
          <input type="hidden" name="sid" value="{e(sid)}">
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;flex:1;min-width:240px;">
            <label for="party_name" style="white-space:nowrap;font-size:0.84rem;color:var(--ink-2);"><strong>Selected Characters:</strong></label>
            <input id="party_name" type="text" name="name" placeholder="Roster or party title (e.g. Company of the Red Lantern)" style="max-width:300px;min-height:34px;font-size:0.86rem;padding:5px 9px;">
            <a href="/roster?sid={sid_q}&select=all" class="btn btn-subtle btn-sm">Select All</a>
            <a href="/roster?sid={sid_q}" class="btn btn-subtle btn-sm">Clear</a>
            {roster_retinue_opt}
            <label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;">
              <input type="checkbox" name="print_mode" value="ink_saver">
              <span>Ink-Saver Print</span>
            </label>
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
            <button type="submit" formmethod="post" formaction="/action/save_roster" class="btn btn-accent btn-sm">Save Roster</button>
            <button type="submit" formaction="/export/roster/party/pdf" class="btn btn-primary btn-sm">PDF Packet</button>
            <button type="submit" class="btn btn-subtle btn-sm">Printable Packet</button>
            <button type="submit" formaction="/export/roster/party/json" class="btn btn-subtle btn-sm">JSON</button>
            <button type="submit" formaction="/export/roster/party/text" class="btn btn-subtle btn-sm">Text</button>
            <button type="submit" formaction="/export/roster/party/csv" class="btn btn-subtle btn-sm">CSV</button>
          </div>
        </form>
        """

    table_html = (
        '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th class="roster-check-cell" title="Select for party export">Sel</th><th>Name</th><th>Race &amp; Class</th><th class="num-col">Lvl</th><th class="num-col">HP</th><th class="num-col">AC</th><th>STR/INT/WIS/DEX/CON/CHA</th><th style="text-align:right;">Actions</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table></div>"
        if rows
        else '<p style="color:var(--ink-muted);padding:16px 0;">No characters saved yet. Build a character in the Generator and click <strong>Save to Roster</strong>.</p>'
    )

    header_exports = ""
    if rows:
        header_exports = (
            f'<a href="/export/roster/party/pdf?all=1&sid={sid_q}" class="btn btn-accent btn-sm">All as PDF Packet</a>'
            f'<a href="/export/roster/party/html?all=1&sid={sid_q}" class="btn btn-subtle btn-sm">All as Party Packet</a>'
            f'<a href="/export/csv" class="btn btn-subtle btn-sm">Export Roster CSV</a>'
        )

    roster_rows = []
    for r in rosters or []:
        rid = str(r.get("id", ""))
        members = r.get("members", [])
        counts = r.get("counts", {})
        lvl_span = (
            f"L{r.get('min_level', 1)}"
            if r.get("min_level") == r.get("max_level")
            else f"L{r.get('min_level', 1)}–{r.get('max_level', 1)}"
        )
        roster_rows.append(f"""
        <tr>
          <td><strong>{e(r.get('name') or 'Saved Roster')}</strong><br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(r.get('saved_at', ''))}</span></td>
          <td class="num-col">{len(members)}</td>
          <td class="num-col">{e(lvl_span)}</td>
          <td>{counts.get('fighter', 0)}F / {counts.get('spellcaster', 0)}C / {counts.get('specialist', 0)}S</td>
          <td style="text-align:right;white-space:nowrap;">
            <form method="post" action="/action/load_roster" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="roster_id" value="{e(rid)}">
              <button type="submit" class="btn btn-subtle btn-sm">Open in Party</button>
            </form>
            <a href="/export/saved_roster/pdf?rid={quote(rid)}" class="btn btn-primary btn-sm">PDF</a>
            <a href="/export/saved_roster/html?rid={quote(rid)}&sid={sid_q}" class="btn btn-subtle btn-sm">Print Packet</a>
            <a href="/export/saved_roster/json?rid={quote(rid)}" class="btn btn-subtle btn-sm">JSON</a>
            <a href="/export/saved_roster/text?rid={quote(rid)}" class="btn btn-subtle btn-sm">Text</a>
            <a href="/export/saved_roster/csv?rid={quote(rid)}" class="btn btn-subtle btn-sm">CSV</a>
            <form method="post" action="/action/delete_roster" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="roster_id" value="{e(rid)}">
              <button type="submit" class="btn btn-danger btn-sm">Delete</button>
            </form>
          </td>
        </tr>
        """)

    saved_rosters_html = (
        '<div style="overflow-x:auto;"><table class="data-table"><thead><tr><th>Roster Name</th><th class="num-col">Members</th><th class="num-col">Levels</th><th>Mix</th><th style="text-align:right;">Actions</th></tr></thead><tbody>'
        + "".join(roster_rows)
        + "</tbody></table></div>"
        if roster_rows
        else '<p style="color:var(--ink-muted);padding:12px 0;">No named rosters saved yet. Check characters above and click <strong>Save Roster</strong> to persist a roster group.</p>'
    )

    backend_label = "SQLite (WAL)" if storage_backend == "sqlite" else "Atomic JSON Store"

    body = f"""
    <section class="section-block">
      <div class="section-header">
        <div>
          <h2>Saved Character Roster</h2>
          <span class="section-meta">Persistent storage: {e(backend_label)} · Check characters below to save a named roster or export a party packet.</span>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
          {header_exports}
          <a href="/?sid={sid_q}" class="btn btn-primary btn-sm">Back to Generator</a>
        </div>
      </div>
      {party_bar}
      {table_html}
    </section>
    <section class="section-block">
      <div class="section-header">
        <div>
          <h2>Persisted Rosters</h2>
          <span class="section-meta">Named roster groups saved in persistent storage across sessions and replicas.</span>
        </div>
      </div>
      {saved_rosters_html}
    </section>
    """
    return layout("Saved Roster", "roster", sid, body, notice)


SAMPLE_RACE_JSON = json.dumps(
    {
        "id": "half_elf",
        "name": "Half-Elf",
        "description": "Walking between human and elven worlds with sharp eyesight and broad versatility.",
        "ability_min": {"CHA": 9},
        "ability_max": {},
        "max_hit_die": 8,
        "allowed_classes": ["cleric", "fighter", "magic_user", "thief", "fighter_magic_user"],
        "xp_bonus_pct": 0,
        "base_languages": ["Common", "Elvish"],
        "saving_throw_bonuses": {
            "death_ray_poison": 0,
            "magic_wands": 1,
            "paralysis_petrify": 0,
            "dragon_breath": 0,
            "spells": 1,
        },
        "attack_bonuses": {"melee": 0, "ranged": 0},
        "initiative_bonus": 0,
        "ac_bonus_vs_large": 0,
        "weapon_restrictions": "none",
        "traits": [
            "Low-Light Vision: 60 feet in dim light.",
            "Secret Doors: Find secret doors on 1–2 on d6 when searching.",
        ],
    },
    indent=2,
)

SAMPLE_CLASS_JSON = json.dumps(
    {
        "id": "assassin",
        "name": "Assassin",
        "description": "Shadowy blade-for-hire specializing in ambush, disguises, and poisons.",
        "hit_die": 6,
        "prime_requisites": ["DEX", "STR"],
        "armor_allowed": ["none", "leather"],
        "shield_allowed": False,
        "weapon_restriction": "none",
        "turn_undead": False,
        "spellcaster": None,
        "features": [
            "Assassination: Gains bonus strike chance against surprised foes.",
            "Disguise: May pass as another class or guild member in plain sight.",
        ],
        "levels": {
            "1": {"xp": 0, "attack_bonus": 1, "saves": {"death_ray_poison": 13, "magic_wands": 14, "paralysis_petrify": 13, "dragon_breath": 16, "spells": 15}, "spells_l1": 0},
            "2": {"xp": 1500, "attack_bonus": 1, "saves": {"death_ray_poison": 13, "magic_wands": 14, "paralysis_petrify": 13, "dragon_breath": 16, "spells": 15}, "spells_l1": 0},
        },
    },
    indent=2,
)


SAMPLE_RANDOM_TABLE_JSON = json.dumps(
    {
        "id": "tavern_rumors",
        "name": "Tavern Rumors & Wayfarer Hooks",
        "purpose": "encounter_hook",
        "include_in_notes": False,
        "description": "Quick rumors overheard at roadside inns or waystations.",
        "tables": [
            {
                "key": "rumor",
                "label": "Overheard Rumor",
                "chance_pct": 100,
                "entries": [
                    {"range": "1-2", "text": "A sunken shrine [[1d4+1]] miles east glows with pale green fire after midnight."},
                    {"range": "3-4", "text": "Merchants are paying [[2d6+10]] gp per guard for safe escort past the old stone bridge."},
                    {"range": "5-6", "text": "A retired dwarf mason left a ciphered map wedged behind the hearthstone here."},
                ],
            },
            {
                "key": "patron",
                "label": "Source",
                "chance_pct": 75,
                "entries": [
                    "A mud-spattered courier nursing spiced cider",
                    "A taciturn lantern-maker counting bent silver",
                    "A half-asleep muleteer with a bandaged wrist",
                ],
            },
        ],
    },
    indent=2,
)


def render_extensions_page(
    game: GameData, sid: str, notice: tuple[str, str] | None = None
) -> str:
    plugin_rows = []
    for p in game.plugins_meta:
        state_label = "Enabled" if p["enabled"] else "Disabled"
        state_color = "var(--ok)" if p["enabled"] else "var(--ink-muted)"
        err_html = f'<br><span style="color:var(--warn);font-size:0.8rem;">Error: {e(p["error"])}</span>' if p.get("error") else ""
        btn_label = "Disable" if p["enabled"] else "Enable"
        kind_txt = p.get("kind", "Plugin")
        provides_txt = p.get("provides", "")
        meta_line = f"{kind_txt} · {provides_txt}" if provides_txt else kind_txt
        plugin_rows.append(f"""
        <tr>
          <td><strong>{e(p['name'])}</strong> <span class="mono" style="font-size:0.76rem;color:var(--ink-muted);">plugins/{e(p['file'])}</span><br>
          <span style="font-size:0.84rem;color:var(--ink-2);">{e(p.get('description', ''))}</span>{err_html}</td>
          <td style="font-size:0.84rem;color:var(--ink-muted);white-space:nowrap;">{e(meta_line)}</td>
          <td style="color:{state_color};font-weight:600;white-space:nowrap;">{state_label}</td>
          <td style="text-align:right;">
            <form method="post" action="/action/toggle_plugin">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="plugin_id" value="{e(p['id'])}">
              <button type="submit" class="btn {'btn-subtle' if p['enabled'] else 'btn-primary'} btn-sm">{btn_label}</button>
            </form>
          </td>
        </tr>
        """)

    core_races = {"human", "dwarf", "elf", "halfling"}
    race_rows = []
    for rid, r in game.races.items():
        del_btn = ""
        if rid in game.race_files and rid not in core_races:
            del_btn = (
                f'<form method="post" action="/action/delete_race" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="race_id" value="{e(rid)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete</button></form>'
            )
        race_rows.append(
            f'<tr><td><strong>{e(r["name"])}</strong></td><td class="mono">{e(rid)}</td>'
            f'<td>{e(r.get("source", ""))}</td><td class="num-col">d{r.get("max_hit_die", 8)}</td>'
            f'<td style="text-align:right;">{del_btn}</td></tr>'
        )

    core_classes = {"cleric", "fighter", "magic_user", "thief", "fighter_magic_user", "magic_user_thief"}
    class_rows = []
    for cid, c in game.classes.items():
        del_btn = ""
        if cid in game.class_files and cid not in core_classes:
            del_btn = (
                f'<form method="post" action="/action/delete_class" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="class_id" value="{e(cid)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete</button></form>'
            )
        class_rows.append(
            f'<tr><td><strong>{e(c["name"])}</strong></td><td class="mono">{e(cid)}</td>'
            f'<td>{e(c.get("source", ""))}</td><td class="num-col">d{c.get("hit_die", 6)}</td>'
            f'<td style="text-align:right;">{del_btn}</td></tr>'
        )

    err_banner = ""
    if game.load_errors:
        items = "".join(f"<li>{e(er)}</li>" for er in game.load_errors)
        err_banner = f'<div class="notice warn"><ul>{items}</ul></div>'

    encounter_rows = []
    for eid, enc in sorted(game.encounters.items(), key=lambda kv: kv[1].get("name", kv[0])):
        del_btn = ""
        if eid in game.encounter_files:
            del_btn = (
                f'<form method="post" action="/action/delete_encounter" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="encounter_id" value="{e(eid)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete</button></form>'
            )
        encounter_rows.append(
            f'<tr><td><strong>{e(enc["name"])}</strong></td>'
            f'<td class="mono">{e(eid)}</td>'
            f'<td>{e(str(enc.get("category", "human")).title())}</td>'
            f'<td style="font-size:0.84rem;color:var(--ink-2);">{e(enc.get("source", ""))}</td>'
            f'<td style="text-align:right;">{del_btn}</td></tr>'
        )

    random_table_rows = []
    for rtid, rt in sorted(game.random_tables.items(), key=lambda kv: kv[1].get("name", kv[0])):
        sub_keys = ", ".join(str(t.get("key", "")) for t in rt.get("tables", []))
        roll_btn = (
            f'<form method="post" action="/action/roll_random_table" style="display:inline;">'
            f'<input type="hidden" name="sid" value="{e(sid)}">'
            f'<input type="hidden" name="table_id" value="{e(rtid)}">'
            f'<button type="submit" class="btn btn-subtle btn-sm">Roll Sample</button></form>'
        )
        del_btn = ""
        if rtid in game.random_table_files:
            del_btn = (
                f'<form method="post" action="/action/delete_random_table" style="display:inline;margin-left:6px;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="table_id" value="{e(rtid)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete</button></form>'
            )
        notes_badge = " · Auto Notes" if rt.get("include_in_notes") else ""
        random_table_rows.append(
            f'<tr><td><strong>{e(rt["name"])}</strong></td>'
            f'<td class="mono">{e(rtid)}</td>'
            f'<td>{e(str(rt.get("purpose", "general")).replace("_", " ").title())}{notes_badge}</td>'
            f'<td class="mono" style="font-size:0.8rem;">{len(rt.get("tables", []))} ({e(sub_keys)})</td>'
            f'<td style="font-size:0.84rem;color:var(--ink-2);">{e(rt.get("source", ""))}</td>'
            f'<td style="text-align:right;white-space:nowrap;">{roll_btn}{del_btn}</td></tr>'
        )

    body = f"""
    <section class="masthead" style="grid-template-columns:minmax(0,1.4fr) minmax(0,0.8fr);">
      <div>
        <div class="masthead-kicker">Extensible Architecture · Hot-Reloadable JSON &amp; Python Plugins</div>
        <h1>Data &amp; Plugins</h1>
        <p class="masthead-lead">Drop new <span class="mono">.json</span> files into <span class="mono">data/races/</span>, <span class="mono">data/classes/</span>, <span class="mono">data/encounters/</span>, or <span class="mono">data/random_tables/</span>, add a JSON supplement bundle under <span class="mono">plugins/&lt;id&gt;/</span> (including <span class="mono">random_tables/*.json</span>), or create custom options directly below. See <span class="mono">docs/PLUGIN_ARCHITECTURE.md</span> for full schemas.</p>
        <form method="post" action="/action/reload_data">
          <input type="hidden" name="sid" value="{e(sid)}">
          <button type="submit" class="btn btn-primary">Reload Data &amp; Plugins</button>
        </form>
      </div>
      <div class="masthead-art">
        <img src="{GEAR_IMG}" class="ext-art" alt="Line-art sketch of adventuring gear including backpack, rope, torch, lantern, and scroll" referrerpolicy="no-referrer">
      </div>
    </section>

    {err_banner}

    <section class="section-block">
      <div class="section-header">
        <h2>Plugins &amp; Supplement Bundles</h2>
        <span class="section-meta">JSON bundles via <span class="mono">plugins/&lt;id&gt;/plugin.json</span> &amp; Python hooks via <span class="mono">plugins/*.py</span> · config in <span class="mono">data/plugins_config.json</span></span>
      </div>
      <table class="data-table">
        <thead><tr><th>Plugin</th><th>Format &amp; Contents</th><th>Status</th><th style="text-align:right;">Action</th></tr></thead>
        <tbody>{''.join(plugin_rows) or '<tr><td colspan="4">No plugins found.</td></tr>'}</tbody>
      </table>
    </section>

    <div class="form-grid" style="margin-bottom:24px;">
      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header"><h2>Loaded Races ({len(game.races)})</h2></div>
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Source</th><th class="num-col">Max HD</th><th></th></tr></thead>
          <tbody>{''.join(race_rows)}</tbody>
        </table>
      </section>
      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header"><h2>Loaded Classes ({len(game.classes)})</h2></div>
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Source</th><th class="num-col">HD</th><th></th></tr></thead>
          <tbody>{''.join(class_rows)}</tbody>
        </table>
      </section>
    </div>

    {_render_extensions_quasi_classes_table(game)}

    <section class="section-block" style="margin-bottom:24px;">
      <div class="section-header">
        <div>
          <h2>Loaded Spell Lists ({len(game.spells)})</h2>
          <span class="section-meta">View, edit, clone, import, create, or reset spell lists in the dedicated Spell Lists manager.</span>
        </div>
        <a href="/spells?sid={quote(sid)}" class="btn btn-subtle btn-sm">Manage Spell Lists</a>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Levels</th><th class="num-col">Spells</th><th>Source</th><th style="text-align:right;">Action</th></tr></thead>
          <tbody>{''.join(
              f'<tr><td><strong>{e((game.spell_list_meta.get(lid) or {}).get("name", lid.replace("_", " ").title()))}</strong></td>'
              f'<td class="mono">{e(lid)}</td>'
              f'<td class="mono" style="font-size:0.8rem;">{e(", ".join("L" + lv for lv in sorted(lv_map.keys(), key=lambda x: int(x) if str(x).isdigit() else 999)))}</td>'
              f'<td class="num-col">{sum(len(v) for v in lv_map.values() if isinstance(v, list))}</td>'
              f'<td style="font-size:0.84rem;color:var(--ink-2);">{e((game.spell_list_meta.get(lid) or {}).get("source", ""))}</td>'
              f'<td style="text-align:right;"><a href="/spells?sid={quote(sid)}&amp;list={quote(lid)}" class="btn btn-subtle btn-sm">View / Edit</a></td></tr>'
              for lid, lv_map in sorted(game.spells.items())
          ) or '<tr><td colspan="6">No spell lists loaded.</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <section class="section-block" style="margin-bottom:24px;">
      <div class="section-header">
        <h2>Loaded Encounters ({len(game.encounters)})</h2>
        <span class="section-meta">Loaded from <span class="mono">data/encounters/*.json</span> and enabled <span class="mono">plugins/&lt;id&gt;/encounters/*.json</span> bundles.</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Category</th><th>Source</th><th></th></tr></thead>
          <tbody>{''.join(encounter_rows) or '<tr><td colspan="5">No encounters loaded.</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <section class="section-block" style="margin-bottom:24px;">
      <div class="section-header">
        <h2>Loaded Random Tables ({len(game.random_tables)})</h2>
        <span class="section-meta">Loaded from <span class="mono">data/random_tables/*.json</span> and enabled <span class="mono">plugins/&lt;id&gt;/random_tables/*.json</span> bundles via <span class="mono">RandomTableHandler</span>.</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead><tr><th>Name</th><th>ID</th><th>Purpose</th><th>Sub-Tables</th><th>Source</th><th style="text-align:right;">Actions</th></tr></thead>
          <tbody>{''.join(random_table_rows) or '<tr><td colspan="6">No random tables loaded.</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <div class="form-grid" style="margin-bottom:24px;">
      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Add Custom Race (JSON)</h2>
          <span class="section-meta">Writes to <span class="mono">data/races/&lt;id&gt;.json</span></span>
        </div>
        <form method="post" action="/action/add_race">
          <input type="hidden" name="sid" value="{e(sid)}">
          <textarea name="race_json" class="code-editor" aria-label="Custom race JSON">{e(SAMPLE_RACE_JSON)}</textarea>
          <div class="action-row"><button type="submit" class="btn btn-primary">Save Custom Race</button></div>
        </form>
      </section>

      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Add Custom Class (JSON)</h2>
          <span class="section-meta">Writes to <span class="mono">data/classes/&lt;id&gt;.json</span></span>
        </div>
        <form method="post" action="/action/add_class">
          <input type="hidden" name="sid" value="{e(sid)}">
          <textarea name="class_json" class="code-editor" aria-label="Custom class JSON">{e(SAMPLE_CLASS_JSON)}</textarea>
          <div class="action-row"><button type="submit" class="btn btn-primary">Save Custom Class</button></div>
        </form>
      </section>
    </div>

    <div class="form-grid">
      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Add Custom Encounter (JSON)</h2>
          <span class="section-meta">Writes to <span class="mono">data/encounters/&lt;id&gt;.json</span> (or package inside <span class="mono">plugins/&lt;id&gt;/encounters/</span>)</span>
        </div>
        <form method="post" action="/action/add_encounter">
          <input type="hidden" name="sid" value="{e(sid)}">
          <textarea name="encounter_json" class="code-editor" aria-label="Custom encounter JSON">{e(SAMPLE_ENCOUNTER_JSON)}</textarea>
          <div class="action-row"><button type="submit" class="btn btn-primary">Save Custom Encounter</button></div>
        </form>
      </section>

      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Add Custom Random Table (JSON)</h2>
          <span class="section-meta">Writes to <span class="mono">data/random_tables/&lt;id&gt;.json</span> (or package inside <span class="mono">plugins/&lt;id&gt;/random_tables/</span>)</span>
        </div>
        <form method="post" action="/action/add_random_table">
          <input type="hidden" name="sid" value="{e(sid)}">
          <textarea name="random_table_json" class="code-editor" aria-label="Custom random table JSON">{e(SAMPLE_RANDOM_TABLE_JSON)}</textarea>
          <div class="action-row"><button type="submit" class="btn btn-primary">Save Custom Random Table</button></div>
        </form>
      </section>
    </div>
    """
    return layout("Data & Plugins", "extensions", sid, body, notice)


def _render_sheet_article(
    char: dict[str, Any],
    game: GameData,
    standalone: bool = True,
    print_mode: str = "standard",
) -> str:
    """Reusable inner character-sheet article HTML used for single exports and party print packets."""
    full = render_sheet_page(char, game, "", standalone=True, include_retinue_sheet=False, print_mode=print_mode)
    start = full.find('<article class="char-sheet">')
    end = full.rfind("</article>")
    if start != -1 and end != -1:
        return full[start : end + len("</article>")]
    return full


def render_party_page(
    party: dict[str, Any],
    game: GameData,
    sid: str,
    notice: tuple[str, str] | None = None,
    select_mode: str = "all",
    funnel: dict[str, Any] | None = None,
) -> str:
    sid_q = quote(sid)
    size = int(party.get("size", 5))
    min_level = int(party.get("min_level", 1))
    max_level = int(party.get("max_level", 3))
    cur_method = party.get("roll_method", "4d6_drop_lowest")
    counts = party.get("counts", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    pcts = party.get("percentages", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    members = party.get("members", [])
    member_checked = " checked" if select_mode != "none" else ""

    cur_ratio = party.get("role_ratio") or {"fighter": 5, "spellcaster": 2, "specialist": 2}
    r_ftr = max(0, min(20, int(cur_ratio.get("fighter", 5))))
    r_cst = max(0, min(20, int(cur_ratio.get("spellcaster", 2))))
    r_spc = max(0, min(20, int(cur_ratio.get("specialist", 2))))

    roll_methods = [m for m in game.rules.get("roll_methods", []) if m["id"] != "manual"]
    size_opts = "".join(
        f'<option value="{n}"{" selected" if n == size else ""}>{n} Characters</option>'
        for n in range(3, 11)
    )
    min_lvl_opts = "".join(
        f'<option value="{lv}"{" selected" if lv == min_level else ""}>Level {lv}</option>'
        for lv in range(1, 21)
    )
    max_lvl_opts = "".join(
        f'<option value="{lv}"{" selected" if lv == max_level else ""}>Level {lv}</option>'
        for lv in range(1, 21)
    )
    method_opts = "".join(
        f'<option value="{e(m["id"])}"{" selected" if m["id"] == cur_method else ""}>{e(m["label"])}</option>'
        for m in roll_methods
    )

    role_labels = {
        "fighter": "Fighter",
        "spellcaster": "Spellcaster",
        "specialist": "Specialist",
    }

    rows = []
    for idx, m in enumerate(members):
        s = compute_sheet(m, game)
        role_txt = role_labels.get(m.get("party_role", ""), "Member")
        extra_bits = []
        if s["spell_slots"]:
            extra_bits.append("Slots " + "/".join(str(s["spell_slots"].get(str(k), 0)) for k in sorted(int(x) for x in s["spell_slots"])))
        if s["thief_skills"]:
            extra_bits.append("Thief skills")
        if s["turn_undead"]:
            extra_bits.append("Turn Undead")
        if s["magic_items"]:
            extra_bits.append(f"{len(s['magic_items'])} magic item{'s' if len(s['magic_items']) != 1 else ''}")
        extra_str = " · ".join(extra_bits) if extra_bits else f"{s['remaining_gp']} gp"
        rows.append(f"""
        <tr>
          <td class="roster-check-cell">
            <input type="checkbox" form="party-manifest-form" name="member_idx" value="{idx}"{member_checked} aria-label="Select {e(m.get('name') or 'party member')}">
          </td>
          <td class="num-col" style="color:var(--ink-muted);">{idx + 1}</td>
          <td>
            <strong>{e(m.get('name') or 'Unnamed')}</strong><br>
            <span style="font-size:0.78rem;color:var(--ink-muted);">{e(m.get('alignment', ''))} · {e(extra_str)}</span>
          </td>
          <td>{e(s['race']['name'])} {e(s['cls']['name'])}<br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(role_txt)}</span></td>
          <td class="num-col">{s['level']}</td>
          <td class="num-col">{s['hp']} <span style="font-size:0.74rem;color:var(--ink-muted);">({e(s['hd_label'])})</span></td>
          <td class="num-col">{s['ac']}</td>
          <td class="num-col">{fmt_mod(s['melee_ab'])} / {fmt_mod(s['ranged_ab'])}</td>
          <td class="mono" style="font-size:0.78rem;white-space:nowrap;">
            {s['scores']['STR']}/{s['scores']['INT']}/{s['scores']['WIS']}/{s['scores']['DEX']}/{s['scores']['CON']}/{s['scores']['CHA']}
          </td>
          <td style="text-align:right;white-space:nowrap;">
            <form method="post" action="/action/load_party_member" style="display:inline;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="index" value="{idx}">
              <button type="submit" class="btn btn-subtle btn-sm">Edit</button>
            </form>
            <a href="/sheet?party_idx={idx}&sid={sid_q}" class="btn btn-subtle btn-sm">Sheet</a>
            <a href="/export/pdf?party_idx={idx}&sid={sid_q}" class="btn btn-subtle btn-sm">PDF</a>
          </td>
        </tr>
        """)

    lvl_label = f"Level {min_level}" if min_level == max_level else f"Levels {min_level}–{max_level}"

    any_party_retinue = any(bool(m.get("retainers") or m.get("followers")) for m in members)
    party_retinue_opt = (
        '<input type="hidden" name="retinue_option" value="1">'
        '<label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;">'
        '<input type="checkbox" name="retinue_sheet" value="1" checked>'
        '<span>Include Retinue &amp; Followers Sheets</span>'
        '</label>'
        if any_party_retinue
        else ""
    )

    party_hr = party.get("house_rules") or {}

    body = f"""
    <section class="masthead" style="grid-template-columns:minmax(0,1.45fr) minmax(0,0.85fr);">
      <div>
        <div class="masthead-kicker">Balanced Company Generator · 3–10 Adventurers · Levels 1–20</div>
        <h1>Party Generator &amp; Packet Export</h1>
        <p class="masthead-lead">Roll a custom or balanced adventuring company across Levels 1–20—defaults to 5 : 2 : 2 (fighters : spellcasters : specialists), or adjust the role ratio below across core and enabled supplement classes.</p>
        <div class="masthead-actions">
          <a href="/export/party/pdf?sid={sid_q}" class="btn btn-primary">Download PDF Packet</a>
          <a href="/export/party/pdf?sid={sid_q}&print_mode=ink_saver" class="btn btn-subtle">PDF (Ink-Saver)</a>
          <a href="/export/party/html?sid={sid_q}" class="btn btn-subtle">Printable HTML</a>
          <a href="/export/party/html?sid={sid_q}&print_mode=ink_saver" class="btn btn-subtle">HTML (Ink-Saver)</a>
          <a href="/export/party/json?sid={sid_q}" class="btn btn-subtle">Export JSON</a>
          <a href="/export/party/text?sid={sid_q}" class="btn btn-subtle">Export Text</a>
          <a href="/export/party/csv?sid={sid_q}" class="btn btn-subtle">Export CSV</a>
        </div>
      </div>
      <div class="masthead-art">
        <img src="{GEAR_IMG}" class="ext-art" alt="Engraved sketch of adventuring company supplies and equipment" referrerpolicy="no-referrer">
      </div>
    </section>

    <section class="section-block">
      <div class="section-header">
        <h2>Party Parameters</h2>
        <span class="section-meta">Generated {e(party.get('generated_at', ''))} · {e(lvl_label)}</span>
      </div>
      <form method="post" action="/action/generate_party" class="form-grid-4" style="align-items:end;">
        <input type="hidden" name="sid" value="{e(sid)}">
        <div class="field">
          <label for="party_size">Party Size</label>
          <select id="party_size" name="party_size">{size_opts}</select>
        </div>
        <div class="field">
          <label for="min_level">Min Level</label>
          <select id="min_level" name="min_level">{min_lvl_opts}</select>
        </div>
        <div class="field">
          <label for="max_level">Max Level</label>
          <select id="max_level" name="max_level">{max_lvl_opts}</select>
        </div>
        <div class="field">
          <label for="party_roll_method">Rolling Method</label>
          <select id="party_roll_method" name="roll_method">{method_opts}</select>
        </div>
        <div class="field-full">
          <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:end;padding:10px 12px;border:1px solid var(--border);background:var(--surface-alt,#f8f5ef);">
            <div style="min-width:190px;flex:1 1 220px;">
              <div style="font-size:0.78rem;font-weight:600;text-transform:uppercase;letter-spacing:0.04em;color:var(--ink);">Composition Ratio (F : C : S)</div>
              <div style="font-size:0.76rem;color:var(--ink-muted);margin-top:2px;">Weights 0–20 (set 0 to exclude a role; default 5 : 2 : 2).</div>
            </div>
            <div class="field" style="width:96px;margin:0;">
              <label for="ratio_fighter">Fighters</label>
              <input id="ratio_fighter" name="ratio_fighter" type="number" min="0" max="20" value="{r_ftr}">
            </div>
            <div class="field" style="width:106px;margin:0;">
              <label for="ratio_spellcaster">Spellcasters</label>
              <input id="ratio_spellcaster" name="ratio_spellcaster" type="number" min="0" max="20" value="{r_cst}">
            </div>
            <div class="field" style="width:100px;margin:0;">
              <label for="ratio_specialist">Specialists</label>
              <input id="ratio_specialist" name="ratio_specialist" type="number" min="0" max="20" value="{r_spc}">
            </div>
          </div>
        </div>
        <div class="field-full">
          <details class="house-rules-details">
            <summary>Party Campaign House Rules (HP L1, Reroll 1s, WIS Saves, Coin Weight, DAC, Slots)</summary>
            <div class="house-rules-grid">
              <label class="checkbox-row">
                <input type="checkbox" name="max_hp_first" value="1"{" checked" if party_hr.get("max_hp_first") else ""}>
                <span>Max Hit Die at Level 1</span>
              </label>
              <label class="checkbox-row">
                <input type="checkbox" name="reroll_hp_1s" value="1"{" checked" if party_hr.get("reroll_hp_1s") else ""}>
                <span>Reroll 1s on Hit Dice</span>
              </label>
              <label class="checkbox-row">
                <input type="checkbox" name="wis_mental_saves" value="1"{" checked" if party_hr.get("wis_mental_saves") else ""}>
                <span>WIS Modifier on Mental Saves</span>
              </label>
              <label class="checkbox-row">
                <input type="checkbox" name="include_coin_weight" value="1"{" checked" if party_hr.get("include_coin_weight") else ""}>
                <span>Include Coin Weight</span>
              </label>
              <label class="checkbox-row">
                <input type="checkbox" name="show_descending_ac" value="1"{" checked" if party_hr.get("show_descending_ac") else ""}>
                <span>Show Descending AC [DAC]</span>
              </label>
              <div class="field">
                <label for="party_enc_mode">Encumbrance</label>
                <select id="party_enc_mode" name="encumbrance_mode">
                  <option value="weight"{" selected" if party_hr.get("encumbrance_mode", "weight") == "weight" else ""}>Weight (lbs)</option>
                  <option value="slots"{" selected" if party_hr.get("encumbrance_mode") == "slots" else ""}>Item Slots</option>
                </select>
              </div>
            </div>
          </details>
        </div>
        <div class="field-full action-row" style="margin-top:4px;">
          <button type="submit" class="btn btn-primary">Generate New Party</button>
          <button type="submit" formaction="/action/save_party" class="btn btn-subtle">Save All Members to Roster</button>
        </div>
      </form>
    </section>

    <div class="party-summary-strip">
      <div class="party-stat-cell">
        <div class="party-stat-val">{size}</div>
        <div class="party-stat-lbl">Total Members ({e(lvl_label)})</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{counts.get('fighter', 0)} <span style="font-size:1rem;color:var(--ink-muted);font-family:var(--font-mono);">({pcts.get('fighter', 0)}%)</span></div>
        <div class="party-stat-lbl">Fighters &amp; Frontliners</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{counts.get('spellcaster', 0)} <span style="font-size:1rem;color:var(--ink-muted);font-family:var(--font-mono);">({pcts.get('spellcaster', 0)}%)</span></div>
        <div class="party-stat-lbl">Spellcasters</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{counts.get('specialist', 0)} <span style="font-size:1rem;color:var(--ink-muted);font-family:var(--font-mono);">({pcts.get('specialist', 0)}%)</span></div>
        <div class="party-stat-lbl">Thieves &amp; Specialists</div>
      </div>
    </div>

    <section class="section-block" id="manifest">
      <div class="section-header">
        <h2>Company Manifest</h2>
        <span class="section-meta">Check members to export/save a subset, or click <strong>Select All</strong>, <strong>Edit</strong>, <strong>Sheet</strong>, or <strong>PDF</strong>.</span>
      </div>
      <form id="party-manifest-form" method="get" action="/export/party/pdf" class="roster-export-bar">
        <input type="hidden" name="sid" value="{e(sid)}">
        <input type="hidden" name="filter_selected" value="1">
        <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px;">
          <strong style="font-size:0.84rem;color:var(--ink-2);">Member Selection:</strong>
          <a href="/party?sid={sid_q}&select=all#manifest" class="btn btn-subtle btn-sm">Select All</a>
          <a href="/party?sid={sid_q}&select=none#manifest" class="btn btn-subtle btn-sm">Clear</a>
          {party_retinue_opt}
          <label class="checkbox-row" style="font-size:0.84rem;white-space:nowrap;">
            <input type="checkbox" name="print_mode" value="ink_saver">
            <span>Ink-Saver Print</span>
          </label>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
          <button type="submit" class="btn btn-primary btn-sm">Export Selected PDF</button>
          <button type="submit" formaction="/export/party/html" class="btn btn-subtle btn-sm">Printable HTML</button>
          <button type="submit" formaction="/export/party/json" class="btn btn-subtle btn-sm">JSON</button>
          <button type="submit" formaction="/export/party/text" class="btn btn-subtle btn-sm">Text</button>
          <button type="submit" formaction="/export/party/csv" class="btn btn-subtle btn-sm">CSV</button>
          <button type="submit" formmethod="post" formaction="/action/save_party" class="btn btn-accent btn-sm">Save Selected to Roster</button>
        </div>
      </form>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead>
            <tr>
              <th class="roster-check-cell" title="Select member">Sel</th>
              <th class="num-col">#</th>
              <th>Name</th>
              <th>Race &amp; Class</th>
              <th class="num-col">Lvl</th>
              <th class="num-col">HP</th>
              <th class="num-col">AC</th>
              <th class="num-col">Melee / Ranged</th>
              <th>STR/INT/WIS/DEX/CON/CHA</th>
              <th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
    </section>

    {_render_funnel_section(funnel, game, sid)}
    """
    return layout("Party Generator", "party", sid, body, notice)


def _render_peon_card(
    peon: dict[str, Any],
    idx: int,
    game: GameData,
    sid: str,
    interactive: bool = True,
) -> str:
    s = compute_sheet(peon, game)
    is_peon = bool(s.get("is_peon"))
    sid_q = quote(sid)
    race = s["race"]

    pdata = (peon.get("plugin_data") or {}).get("funnel_occupations") or {}
    occ = pdata.get("occupation_and_weapon") or "Peasant Laborer (Club 1d4)"
    gear = pdata.get("trade_gear") or "Simple trade tools"
    coins = pdata.get("pocket_change") or "Few copper coins"

    ab_cells = "".join(
        f'<div class="peon-ab-cell"><strong>{k}</strong><br>{s["scores"][k]} ({fmt_mod(s["mods"][k])})</div>'
        for k in ABILITY_KEYS
    )
    save_cells = "".join(
        f'<div class="peon-save-cell"><div>{e(sv["short"])}</div><strong>{sv["target"]}</strong></div>'
        for sv in s.get("saves") or []
    )
    langs_str = ", ".join(s.get("languages") or ["Common"])

    if interactive:
        if is_peon:
            eligible_classes = [
                (cid, cdata)
                for cid, cdata in game.classes.items()
                if validate_race_class(peon, race, cdata, strict_rules=True)["valid"]
            ]
            if not eligible_classes:
                allowed = race.get("allowed_classes") or list(game.classes.keys())
                eligible_classes = [(cid, game.classes[cid]) for cid in allowed if cid in game.classes]
            cls_opts = "".join(
                f'<option value="{e(cid)}">{e(cdata["name"])}</option>'
                for cid, cdata in eligible_classes
            )
            foot_html = f"""
            <form method="post" action="/action/graduate_peon" class="peon-grad-form">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="index" value="{idx}">
              <select name="target_class_id" aria-label="Target class for {e(peon.get('name') or 'peon')}">{cls_opts}</select>
              <button type="submit" class="btn btn-primary btn-sm">Graduate to Level 1</button>
            </form>
            <div style="display:flex;gap:4px;">
              <form method="post" action="/action/load_funnel_member" style="display:inline;">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="index" value="{idx}">
                <button type="submit" class="btn btn-subtle btn-sm">Edit</button>
              </form>
            </div>
            """
        else:
            foot_html = f"""
            <span class="mono" style="font-size:0.76rem;font-weight:600;color:var(--accent);">
              Survived &rarr; Level {s['level']} {e(s['cls']['name'])} ({s['hp']} HP)
            </span>
            <div style="display:flex;gap:4px;">
              <form method="post" action="/action/load_funnel_member" style="display:inline;">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="index" value="{idx}">
                <button type="submit" class="btn btn-subtle btn-sm">Edit</button>
              </form>
              <form method="post" action="/action/save_funnel_member" style="display:inline;">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="index" value="{idx}">
                <button type="submit" class="btn btn-accent btn-sm">Save to Roster</button>
              </form>
              <a href="/sheet?funnel_idx={idx}&sid={sid_q}" class="btn btn-subtle btn-sm">Sheet</a>
            </div>
            """
    else:
        if is_peon:
            foot_html = (
                '<span class="mono" style="font-size:0.68rem;color:var(--accent);">'
                'Graduate: [ ] Ftr &nbsp; [ ] Clr &nbsp; [ ] Thf &nbsp; [ ] MU &nbsp; [ ] _____'
                '</span>'
            )
        else:
            foot_html = (
                f'<span class="mono" style="font-size:0.68rem;font-weight:600;">'
                f'SURVIVOR &rarr; Level {s["level"]} {e(s["cls"]["name"])} ({s["hp"]} HP)</span>'
            )

    dac_note = f"[DAC {s['ac_desc']}]" if s["show_descending_ac"] else "Ascending"
    return f"""
    <article class="peon-card">
      <div class="peon-card-head">
        <div>
          <div class="peon-card-name">{e(peon.get('name') or s['name'])}</div>
          <div class="peon-card-meta">{e(race['name'])} · {e(s['cls']['name'])} · {e(peon.get('alignment') or 'Neutral')}</div>
        </div>
        <span class="mono" style="font-size:0.78rem;font-weight:600;color:var(--accent);white-space:nowrap;">#{idx + 1} · L{s['level']}</span>
      </div>
      <div class="peon-card-body">
        <div class="peon-vitals-row">
          <div class="peon-vital"><div class="peon-vital-v">{s['hp']}</div><div class="peon-vital-l">HP ({'1d4' if is_peon else e(s['hd_label'])})</div></div>
          <div class="peon-vital"><div class="peon-vital-v">{s['ac']}</div><div class="peon-vital-l">AC {e(dac_note)}</div></div>
          <div class="peon-vital"><div class="peon-vital-v">{fmt_mod(s['melee_ab'])}/{fmt_mod(s['ranged_ab'])}</div><div class="peon-vital-l">MELEE/RNG</div></div>
          <div class="peon-vital"><div class="peon-vital-v">{s['move_ft']}'</div><div class="peon-vital-l">{'NORMAL MAN' if is_peon else e(s['enc_tier'].upper())}</div></div>
        </div>
        <div class="peon-ab-row">{ab_cells}</div>
        <div>
          <div class="mono" style="font-size:0.64rem;font-weight:600;margin-bottom:3px;color:var(--ink);">SAVING THROWS{' (Normal Man)' if is_peon else ''}</div>
          <div class="peon-saves-row">{save_cells}</div>
        </div>
        <div class="peon-kv"><strong>Occupation &amp; Weapon:</strong> {e(occ)}</div>
        <div class="peon-kv"><strong>Trade Gear:</strong> {e(gear)}</div>
        <div class="peon-kv"><strong>Pocket Change:</strong> {e(coins)} · <strong>Languages:</strong> {e(langs_str)}</div>
        <div class="peon-notes-box"><span>CUR HP / LOOT / NOTES</span><span>Max {s['hp']} HP · XP: ____</span></div>
      </div>
      <div class="peon-card-foot">{foot_html}</div>
    </article>
    """


def _render_funnel_section(
    funnel: dict[str, Any] | None,
    game: GameData,
    sid: str,
) -> str:
    sid_q = quote(sid)
    roll_methods = [m for m in game.rules.get("roll_methods", []) if m["id"] != "manual"]
    cur_count = int((funnel or {}).get("count", 4))
    cur_method = str((funnel or {}).get("roll_method", "3d6_order"))
    members = list((funnel or {}).get("members") or [])

    count_opts = "".join(
        f'<option value="{n}"{" selected" if n == cur_count else ""}>{n} Peon{"s" if n != 1 else ""}</option>'
        for n in (4, 8, 2, 3, 5, 6, 10)
    )
    method_opts = "".join(
        f'<option value="{e(m["id"])}"{" selected" if m["id"] == cur_method else ""}>{e(m["label"])}</option>'
        for m in roll_methods
    )
    cards_html = "".join(
        _render_peon_card(peon, idx, game, sid, interactive=True)
        for idx, peon in enumerate(members)
    )
    if not cards_html:
        cards_html = (
            '<div class="preview-advisory">'
            'No funnel squad rolled yet. Click <strong>Roll Funnel Squad</strong> to generate 4 Level-0 commoners with '
            '1d4 HP, Normal Man saves (17), improvised weapons, and trade gear.'
            '</div>'
        )

    export_btns = ""
    if members:
        export_btns = f"""
        <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px;">
          <a href="/export/funnel/pdf?sid={sid_q}" class="btn btn-primary btn-sm">Download 4-Up PDF</a>
          <a href="/export/funnel/pdf?sid={sid_q}&print_mode=ink_saver" class="btn btn-subtle btn-sm">4-Up PDF (Ink-Saver)</a>
          <a href="/export/funnel/html?sid={sid_q}" class="btn btn-subtle btn-sm">Print 4-Up Grid (HTML)</a>
          <a href="/export/funnel/html?sid={sid_q}&print_mode=ink_saver" class="btn btn-subtle btn-sm">4-Up HTML (Ink-Saver)</a>
          <a href="/export/funnel/json?sid={sid_q}" class="btn btn-subtle btn-sm">Export Funnel JSON</a>
        </div>
        """

    return f"""
    <section class="section-block" id="funnel">
      <div class="section-header">
        <h2>Level-0 Funnel Squad (4-Up Peon Mode)</h2>
        <span class="section-meta">1d4 + CON HP (min 1) · Attack +0 · Normal Man Saves (17) · Graduate survivors to Level 1</span>
      </div>
      <form method="post" action="/action/generate_funnel" class="form-grid-3" style="align-items:end;margin-bottom:14px;">
        <input type="hidden" name="sid" value="{e(sid)}">
        <div class="field">
          <label for="funnel_count">Squad Size</label>
          <select id="funnel_count" name="count">{count_opts}</select>
        </div>
        <div class="field">
          <label for="funnel_roll_method">Rolling Method</label>
          <select id="funnel_roll_method" name="roll_method">{method_opts}</select>
        </div>
        <div class="action-row" style="margin:0;">
          <button type="submit" class="btn btn-primary">Roll Funnel Squad</button>
        </div>
      </form>
      {export_btns}
      <div class="funnel-grid">
        {cards_html}
      </div>
    </section>
    """


def render_funnel_print_html(
    funnel: dict[str, Any],
    game: GameData,
    print_mode: str = "standard",
) -> str:
    """Standalone printable 4-Up Compact Grid (2x2 quarter-page cards per US Letter page)."""
    members = list(funnel.get("members") or [])
    title = funnel.get("name") or "Level-0 Funnel Squad (4-Up Peon Grid)"
    is_ink_saver = print_mode == "ink_saver"
    body_cls = ' class="ink-saver"' if is_ink_saver else ""

    pages: list[str] = []
    for start in range(0, len(members), 4):
        chunk = members[start : start + 4]
        cards = "".join(
            _render_peon_card(peon, start + i, game, "", interactive=False)
            for i, peon in enumerate(chunk)
        )
        pages.append(f'<div class="peon-sheet-4up">{cards}</div>')

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{e(title)} — Basic Fantasy Folio</title>
  <style>{CSS}</style>
</head>
<body{body_cls} style="background:#FFFFFF;padding:16px;">
  <div class="sheet-toolbar">
    <div>
      <strong>{e(title)}</strong><br>
      <span style="font-size:0.84rem;color:var(--ink-2);">
        {len(members)} Peon{'s' if len(members) != 1 else ''} · {len(pages)} Page{'s' if len(pages) != 1 else ''} (4-Up 2&times;2 Compact Grid) · Normal Man Saves (17)
      </span>
    </div>
    <span class="mono" style="font-size:0.82rem;color:var(--ink-muted);">{'Ink-Saver B&amp;W Mode · ' if is_ink_saver else ''}Press Ctrl+P / Cmd+P to print 4 cards per page</span>
  </div>
  {''.join(pages)}
</body>
</html>
"""


def _render_party_overview_sheet(party: dict[str, Any], game: GameData) -> str:
    """Archival US Letter cover/summary sheet summarizing the entire adventuring company."""
    members = party.get("members", [])
    sheets = [(m, compute_sheet(m, game)) for m in members]
    size = len(sheets)
    counts = party.get("counts", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    pcts = party.get("percentages", {"fighter": 0, "spellcaster": 0, "specialist": 0})
    min_lv = int(party.get("min_level", 1))
    max_lv = int(party.get("max_level", min_lv))
    lvl_label = f"Level {min_lv}" if min_lv == max_lv else f"Levels {min_lv}–{max_lv}"
    title = party.get("name", "Basic Fantasy RPG Party Packet")

    total_hp = sum(s["hp"] for _, s in sheets)
    avg_hp = f"{(total_hp / size):.1f}" if size else "0"
    avg_ac = f"{(sum(s['ac'] for _, s in sheets) / size):.1f}" if size else "0"
    total_gp = round(sum(s["remaining_gp"] for _, s in sheets), 1)
    total_wt = round(sum(s["total_weight"] for _, s in sheets), 1)
    all_langs = sorted({lang for _, s in sheets for lang in s["languages"]})

    # Combat & roster summary table rows
    manifest_rows = []
    save_rows = []
    front_rank: list[str] = []
    mid_rank: list[str] = []
    rear_rank: list[str] = []
    casters_lines: list[str] = []
    specialists_lines: list[str] = []
    turners_lines: list[str] = []

    role_short = {
        "fighter": "Fighter",
        "spellcaster": "Caster",
        "specialist": "Specialist",
    }

    for idx, (m, s) in enumerate(sheets, start=1):
        nm = m.get("name") or f"Member {idx}"
        role_key = m.get("party_role", "")
        if role_key == "fighter":
            front_rank.append(nm)
        elif role_key == "specialist":
            mid_rank.append(nm)
        else:
            rear_rank.append(nm)

        first_wpn = s["weapons"][0]["name"] if s["weapons"] else "Unarmed"
        manifest_rows.append(
            f'<tr>'
            f'<td class="num-col" style="color:#6B655B;">{idx}</td>'
            f'<td><strong>{e(nm)}</strong><br><span style="color:#6B655B;font-size:0.68rem;">{e(m.get("alignment", "—"))} · {e(first_wpn)}</span></td>'
            f'<td>{e(s["race"]["name"])} {e(s["cls"]["name"])}<br><span style="color:#6B655B;font-size:0.68rem;">{e(role_short.get(role_key, "Member"))}</span></td>'
            f'<td class="num-col">{s["level"]}</td>'
            f'<td class="num-col"><strong>{s["hp"]}</strong><br><span style="color:#6B655B;font-size:0.65rem;">{e(s["hd_label"])}</span></td>'
            f'<td class="num-col"><strong>{s["ac"]}</strong></td>'
            f'<td class="num-col">{fmt_mod(s["melee_ab"])}/{fmt_mod(s["ranged_ab"])}</td>'
            f'<td class="num-col">{s["move_ft"]}\'</td>'
            f'<td class="num-col">{fmt_mod(s["initiative_mod"])}</td>'
            f'<td class="mono" style="font-size:0.68rem;white-space:nowrap;">'
            f'{s["scores"]["STR"]}/{s["scores"]["INT"]}/{s["scores"]["WIS"]}/{s["scores"]["DEX"]}/{s["scores"]["CON"]}/{s["scores"]["CHA"]}'
            f'</td>'
            f'</tr>'
        )

        sv_cells = "".join(
            f'<td class="num-col"><strong>{sv["target"]}</strong></td>'
            for sv in s["saves"]
        )
        save_rows.append(f'<tr><td><strong>{e(nm)}</strong></td>{sv_cells}</tr>')

        if s["spell_slots"]:
            slot_str = " / ".join(f"L{k}:{v}" for k, v in s["spell_slots"].items())
            casters_lines.append(f"<li><strong>{e(nm)}</strong> ({e(s['cls']['name'])} {s['level']}): <span class=\"mono\">{e(slot_str)}</span></li>")
        if s["turn_undead"]:
            best_tu = s["turn_undead"].get("Skeleton (1 HD)", "—")
            turners_lines.append(f"<li><strong>{e(nm)}</strong> ({e(s['cls']['name'])} {s['level']}): Turn Undead (Skel {e(best_tu)})</li>")
        if s["thief_skills"]:
            ol = s["thief_skills"].get("Open Locks", "—")
            rt = s["thief_skills"].get("Remove Traps", "—")
            ms = s["thief_skills"].get("Move Silently", "—")
            hd = s["thief_skills"].get("Hide", "—")
            specialists_lines.append(f"<li><strong>{e(nm)}</strong> ({e(s['cls']['name'])} {s['level']}): Locks {ol}%, Traps {rt}%, Silent {ms}%, Hide {hd}%</li>")

    magic_lines = [
        f"<li><strong>{e(m.get('name') or 'Member')}</strong>: {e(', '.join(mi['name'] for mi in s['magic_items']))}</li>"
        for m, s in sheets
        if s["magic_items"]
    ]

    caps_html_parts = []
    if casters_lines:
        caps_html_parts.append(f'<div style="font-size:0.74rem;font-weight:600;margin:4px 0 2px 0;">Spell Slots</div><ul class="bullet-list" style="font-size:0.74rem;">{"".join(casters_lines)}</ul>')
    if turners_lines:
        caps_html_parts.append(f'<div style="font-size:0.74rem;font-weight:600;margin:6px 0 2px 0;">Turning Undead</div><ul class="bullet-list" style="font-size:0.74rem;">{"".join(turners_lines)}</ul>')
    if specialists_lines:
        caps_html_parts.append(f'<div style="font-size:0.74rem;font-weight:600;margin:6px 0 2px 0;">Thief &amp; Scout Skills</div><ul class="bullet-list" style="font-size:0.74rem;">{"".join(specialists_lines)}</ul>')
    if magic_lines:
        caps_html_parts.append(f'<div style="font-size:0.74rem;font-weight:600;margin:6px 0 2px 0;">Notable Magic Items</div><ul class="bullet-list" style="font-size:0.74rem;">{"".join(magic_lines)}</ul>')
    if not caps_html_parts:
        caps_html_parts.append('<div style="font-size:0.76rem;color:#6B655B;">Pure martial company — no spell slots, turning, thief skills, or magic items recorded.</div>')

    return f"""
    <article class="char-sheet party-overview-sheet">
      <div class="po-header">
        <div>
          <div class="cs-name" style="font-size:1.75rem;">{e(title)}</div>
          <div class="cs-meta">
            <strong>Party Overview &amp; Summary Sheet</strong> · {size} Adventurers · {e(lvl_label)}<br>
            Mix: {counts.get('fighter', 0)} Fighters ({pcts.get('fighter', 0)}%) ·
            {counts.get('spellcaster', 0)} Spellcasters ({pcts.get('spellcaster', 0)}%) ·
            {counts.get('specialist', 0)} Thieves &amp; Specialists ({pcts.get('specialist', 0)}%)
          </div>
        </div>
        <div class="cs-xp-box" style="min-width:170px;">
          Packet Date: {e(party.get('generated_at', '')[:10])}<br>
          Members: {size} ({e(lvl_label)})<br>
          Sheets Following: {size}<br>
          Gold Remaining: {total_gp} gp
        </div>
      </div>

      <div class="po-vitals">
        <div class="po-vital-box"><div class="po-vital-val">{size}</div><div class="po-vital-lbl">PARTY SIZE</div></div>
        <div class="po-vital-box"><div class="po-vital-val">{total_hp}</div><div class="po-vital-lbl">TOTAL HP</div></div>
        <div class="po-vital-box"><div class="po-vital-val">{avg_hp}</div><div class="po-vital-lbl">AVG HP</div></div>
        <div class="po-vital-box"><div class="po-vital-val">{avg_ac}</div><div class="po-vital-lbl">AVG AC</div></div>
        <div class="po-vital-box"><div class="po-vital-val">{total_gp}</div><div class="po-vital-lbl">TOTAL GP</div></div>
        <div class="po-vital-box"><div class="po-vital-val">{total_wt}</div><div class="po-vital-lbl">LOAD (LBS)</div></div>
      </div>

      <div class="cs-block">
        <div class="cs-block-title">COMPANY MANIFEST &amp; COMBAT SUMMARY</div>
        <table class="po-table">
          <thead>
            <tr>
              <th class="num-col">#</th>
              <th>Name</th>
              <th>Race &amp; Class</th>
              <th class="num-col">Lvl</th>
              <th class="num-col">HP</th>
              <th class="num-col">AC</th>
              <th class="num-col">M/R AB</th>
              <th class="num-col">Move</th>
              <th class="num-col">Init</th>
              <th>STR/INT/WIS/DEX/CON/CHA</th>
            </tr>
          </thead>
          <tbody>{''.join(manifest_rows)}</tbody>
        </table>
      </div>

      <div class="cs-block">
        <div class="cs-block-title">SAVING THROWS QUICK REFERENCE (roll d20 &ge; target; racial bonuses applied)</div>
        <table class="po-table">
          <thead>
            <tr>
              <th>Character</th>
              <th class="num-col">Death / Poison</th>
              <th class="num-col">Magic Wands</th>
              <th class="num-col">Paralysis / Petrify</th>
              <th class="num-col">Dragon Breath</th>
              <th class="num-col">Spells</th>
            </tr>
          </thead>
          <tbody>{''.join(save_rows)}</tbody>
        </table>
      </div>

      <div class="cs-two-col">
        <div>
          <div class="cs-block">
            <div class="cs-block-title">SPECIAL CAPABILITIES &amp; MAGIC</div>
            {''.join(caps_html_parts)}
          </div>
          <div class="cs-block">
            <div class="cs-block-title">PARTY LANGUAGES</div>
            <div style="font-size:0.78rem;">{e(', '.join(all_langs) if all_langs else 'Common')}</div>
          </div>
        </div>
        <div>
          <div class="cs-block">
            <div class="cs-block-title">SUGGESTED MARCHING ORDER</div>
            <div class="po-rank-row"><strong>Front Rank</strong><span>{e(', '.join(front_rank) or '—')}</span></div>
            <div class="po-rank-row"><strong>Middle Rank</strong><span>{e(', '.join(mid_rank) or '—')}</span></div>
            <div class="po-rank-row"><strong>Rear Rank</strong><span>{e(', '.join(rear_rank) or '—')}</span></div>
          </div>
          <div class="cs-block">
            <div class="cs-block-title">TORCH TURNS, WATCHES &amp; SESSION NOTES</div>
            <div class="cs-notes-lines" style="min-height:110px;"></div>
          </div>
        </div>
      </div>

      <div class="cs-footer">
        <span>Basic Fantasy RPG · Party Overview &amp; Summary Sheet</span>
        <span>Light: _______ · Rations: _______ · Treasure Share: _______</span>
      </div>
    </article>
    """


def render_party_print_html(
    party: dict[str, Any],
    game: GameData,
    include_retinue_sheet: bool = True,
    print_mode: str = "standard",
) -> str:
    """Standalone multi-page printable HTML packet (overview sheet + character sheets + optional retinue sheets)."""
    counts = party.get("counts", {})
    pcts = party.get("percentages", {})
    title = party.get("name", "Basic Fantasy RPG Party Packet")
    is_ink_saver = print_mode == "ink_saver"
    body_cls = ' class="ink-saver"' if is_ink_saver else ""
    overview_html = f'<div class="party-sheet-page">{_render_party_overview_sheet(party, game)}</div>'
    pages = [overview_html]
    retinue_sheets_count = 0
    for member in party.get("members", []):
        article = _render_sheet_article(member, game, standalone=True, print_mode=print_mode)
        pages.append(f'<div class="party-sheet-page">{article}</div>')
        if include_retinue_sheet:
            ms = compute_sheet(member, game)
            if ms.get("retinue_retainers") or ms.get("retinue_followers"):
                ret_article = _render_retinue_sheet_article(member, game, ms)
                if ret_article:
                    pages.append(f'<div class="party-sheet-page">{ret_article}</div>')
                    retinue_sheets_count += 1

    retinue_subtitle = (
        f" + {retinue_sheets_count} Retinue &amp; Followers Sheet{'s' if retinue_sheets_count != 1 else ''}"
        if retinue_sheets_count
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{e(title)}</title>
  <style>{CSS}</style>
</head>
<body{body_cls} style="background:#FFFFFF;padding:16px;">
  <div class="sheet-toolbar">
    <div>
      <strong>{e(title)}</strong><br>
      <span style="font-size:0.84rem;color:var(--ink-2);">
        Overview Sheet + {len(party.get('members', []))} Character Sheets{retinue_subtitle} ·
        {counts.get('fighter', 0)} Fighters ({pcts.get('fighter', 0)}%) ·
        {counts.get('spellcaster', 0)} Spellcasters ({pcts.get('spellcaster', 0)}%) ·
        {counts.get('specialist', 0)} Thieves &amp; Specialists ({pcts.get('specialist', 0)}%)
      </span>
    </div>
    <span class="mono" style="font-size:0.82rem;color:var(--ink-muted);">{'Ink-Saver B&W Mode · ' if is_ink_saver else ''}Press Ctrl+P / Cmd+P to print 1 sheet per page</span>
  </div>
  {''.join(pages)}
</body>
</html>
"""


SAMPLE_ENCOUNTER_JSON = json.dumps(
    {
        "id": "border_tax_collectors",
        "name": "Border Tax Collectors",
        "category": "human",
        "weight": 6,
        "terrains": ["road", "clear", "settlement"],
        "summary": "A stern magistrate and armed bailiffs levying duties on wagons and foreign adventurers.",
        "alignment_weights": {"Lawful": 70, "Neutral": 25, "Chaotic": 5},
        "reaction_mod": 0,
        "scale_tiers": {
            "small": {"group_dice": "1d3+2", "label": "Reeve & Bailiffs"},
            "standard": {"group_dice": "1d6+4", "label": "Tax Escort"},
            "large": {"group_dice": "2d6+6", "label": "Treasury Train"},
        },
        "base_units": [
            {
                "role": "Armed Bailiff",
                "count_expr": "remaining",
                "ac": 14,
                "ac_desc": 5,
                "hd": "1",
                "hp_avg": 5,
                "attack": "+1 (Halberd 1d10 or Club 1d4)",
                "move": "30' (10')",
                "morale": 8,
                "save_as": "F1",
                "xp": 25,
                "equipment": "Studded leather, surcoat, halberd, wax stamp box",
            }
        ],
        "leaders": [
            {
                "title": "Magistrate / Reeve",
                "class_id": "fighter",
                "min_group_size": 1,
                "level_range": [1, 3],
                "count_dice": "1",
                "morale": 8,
                "role_note": "Reads out royal writs and inspects cargo for untaxed silver.",
            }
        ],
        "mounts_and_vehicles": ["1 locked iron strongbox mounted on a two-wheeled cart"],
        "activities": ["Setting up a folding desk across the road to weigh coin pouches."],
        "motives": ["Collecting overdue road levies before dusk."],
        "hooks": ["Offers to waive the toll if the party delivers a warrant to the next village."],
        "treasure_notes": ["Strongbox contains 3d10 gp and 4d10 sp in stamped silver."],
    },
    indent=2,
)


def render_encounters_page(
    encounter: dict[str, Any], game: GameData, sid: str, notice: tuple[str, str] | None = None
) -> str:
    sid_q = quote(sid)
    cur_type = encounter.get("encounter_id", "")
    cur_cat = encounter.get("filter_category", "any")
    cur_terr = encounter.get("filter_terrain", "any")
    cur_scale = encounter.get("scale", "standard")
    rx = encounter.get("reaction") or {}
    sp = encounter.get("surprise") or {}

    type_opts = '<option value="random">Random Matching Table</option>' + "".join(
        f'<option value="{e(eid)}"{" selected" if eid == cur_type else ""}>{e(enc["name"])} ({e(str(enc.get("category", "human")).title())})</option>'
        for eid, enc in sorted(game.encounters.items(), key=lambda kv: kv[1].get("name", kv[0]))
    )
    cat_opts = "".join(
        f'<option value="{e(k)}"{" selected" if k == cur_cat else ""}>{e(v)}</option>'
        for k, v in CATEGORY_LABELS.items()
    )
    terr_opts = "".join(
        f'<option value="{e(k)}"{" selected" if k == cur_terr else ""}>{e(v)}</option>'
        for k, v in TERRAIN_LABELS.items()
    )
    scale_opts = "".join(
        f'<option value="{e(k)}"{" selected" if k == cur_scale else ""}>{e(v)}</option>'
        for k, v in SCALE_LABELS.items()
    )

    unit_rows = []
    for u in encounter.get("units", []):
        unit_rows.append(
            f'<tr>'
            f'<td><strong>{u["count"]}× {e(u["role"])}</strong>'
            + (f'<br><span style="font-size:0.78rem;color:var(--ink-muted);">{e(u["equipment"])}</span>' if u.get("equipment") else "")
            + f'</td>'
            f'<td class="num-col">{u["ac"]} <span style="color:var(--ink-muted);font-size:0.76rem;">[{u["ac_desc"]}]</span></td>'
            f'<td class="num-col">{e(u["hd"])}</td>'
            f'<td style="font-size:0.84rem;">{e(u["attack"])}</td>'
            f'<td class="mono" style="font-size:0.78rem;">{e(u["hp_display"])}</td>'
            f'<td class="num-col">{u["morale"]}</td>'
            f'<td class="num-col">{u["xp_total"]}</td>'
            f'</tr>'
        )

    leader_rows = []
    for ld in encounter.get("leaders", []):
        extras = []
        if ld.get("equipment"):
            extras.append(ld["equipment"])
        if ld.get("magic_items"):
            extras.append("Magic: " + ", ".join(ld["magic_items"]))
        if ld.get("spells_known"):
            extras.append("Spells: " + ", ".join(ld["spells_known"]))
        if ld.get("role_note"):
            extras.append(ld["role_note"])
        sub_txt = " · ".join(extras)
        tag = ld["race_class"] if ld.get("is_classed") else ld.get("title", "Leader")
        leader_rows.append(
            f'<tr>'
            f'<td><strong>{e(ld["name"])}</strong> <span style="color:var(--ink-muted);font-size:0.8rem;">({e(tag)})</span>'
            + (f'<br><span style="font-size:0.78rem;color:var(--ink-2);">{e(sub_txt)}</span>' if sub_txt else "")
            + f'</td>'
            f'<td class="num-col">{ld["ac"]} <span style="color:var(--ink-muted);font-size:0.76rem;">[{ld["ac_desc"]}]</span></td>'
            f'<td class="num-col">{e(ld["hd"])}</td>'
            f'<td style="font-size:0.84rem;">{e(ld["attack"])}</td>'
            f'<td class="num-col"><strong>{ld["hp"]}</strong></td>'
            f'<td class="num-col">{ld["morale"]}</td>'
            f'<td class="num-col">{ld["xp"]}</td>'
            f'</tr>'
        )

    mounts_html = ""
    if encounter.get("mounts_and_vehicles"):
        li = "".join(f"<li>{e(mv)}</li>" for mv in encounter["mounts_and_vehicles"])
        mounts_html = (
            f'<section class="section-block">'
            f'<div class="section-header"><h2>Mounts, Beasts &amp; Vehicles</h2></div>'
            f'<ul class="bullet-list">{li}</ul>'
            f'</section>'
        )

    leaders_section = ""
    if leader_rows:
        leaders_section = f"""
        <section class="section-block">
          <div class="section-header">
            <h2>Leaders &amp; Notable Individuals</h2>
            <span class="section-meta">Classed officers use full BFRPG stat generation (including 10%/level magic items above Level 1).</span>
          </div>
          <div style="overflow-x:auto;">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Name &amp; Role</th>
                  <th class="num-col">AC [Desc]</th>
                  <th class="num-col">HD</th>
                  <th>Attack</th>
                  <th class="num-col">HP</th>
                  <th class="num-col">ML</th>
                  <th class="num-col">XP</th>
                </tr>
              </thead>
              <tbody>{''.join(leader_rows)}</tbody>
            </table>
          </div>
        </section>
        """

    body = f"""
    <section class="masthead" style="grid-template-columns:minmax(0,1.45fr) minmax(0,0.85fr);">
      <div>
        <div class="masthead-kicker">Wilderness &amp; Road Tables · {len(game.encounters)} Active Encounter Types</div>
        <h1>Humanoid Encounter Generator</h1>
        <p class="masthead-lead">Roll wandering mercenary bands, merchant caravans, pilgrims, refugees, vagabonds, soldiers, raiders, explorers, or orc, goblin, and humanoid warbands—complete with B/X reaction rolls, morale, stat blocks, motives, and a printable Referee overview.</p>
        <div class="masthead-actions">
          <a href="/export/encounter/html?sid={sid_q}" class="btn btn-primary">Printable Overview</a>
          <a href="/export/encounter/html?sid={sid_q}&print_mode=ink_saver" class="btn btn-subtle">Ink-Saver Print</a>
          <a href="/export/encounter/json?sid={sid_q}" class="btn btn-subtle">Export JSON</a>
          <a href="/export/encounter/text?sid={sid_q}" class="btn btn-subtle">Export Text</a>
          <a href="/extensions?sid={sid_q}" class="btn btn-subtle">Manage Encounter Plugins</a>
        </div>
      </div>
      <div class="masthead-art">
        <img src="{BANNER_IMG}" class="ext-art" alt="Engraved banner illustration of frontier wilderness and travelers" referrerpolicy="no-referrer">
      </div>
    </section>

    <section class="section-block">
      <div class="section-header">
        <h2>Encounter Parameters</h2>
        <span class="section-meta">Generated {e(encounter.get('generated_at', ''))} · Source: {e(encounter.get('source', ''))}</span>
      </div>
      <form method="post" action="/action/generate_encounter" class="form-grid-4" style="align-items:end;">
        <input type="hidden" name="sid" value="{e(sid)}">
        <div class="field">
          <label for="enc_category">Category</label>
          <select id="enc_category" name="category">{cat_opts}</select>
        </div>
        <div class="field">
          <label for="enc_terrain">Terrain / Setting</label>
          <select id="enc_terrain" name="terrain">{terr_opts}</select>
        </div>
        <div class="field">
          <label for="enc_scale">Group Size</label>
          <select id="enc_scale" name="scale">{scale_opts}</select>
        </div>
        <div class="field">
          <label for="enc_id">Specific Encounter (Optional)</label>
          <select id="enc_id" name="encounter_id">{type_opts}</select>
        </div>
        <div class="field-full action-row" style="margin-top:4px;">
          <button type="submit" class="btn btn-primary">Roll Selected / Filtered</button>
          <button type="submit" name="encounter_id" value="random" class="btn btn-subtle">Roll Random Matching Encounter</button>
        </div>
      </form>
    </section>

    <div class="party-summary-strip">
      <div class="party-stat-cell">
        <div class="party-stat-val">{encounter.get('total_individuals', 0)}</div>
        <div class="party-stat-lbl">Total Individuals ({e(encounter.get('scale_label', ''))})</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{encounter.get('total_hp', 0)}</div>
        <div class="party-stat-lbl">Combined Hit Points</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{encounter.get('total_xp', 0)}</div>
        <div class="party-stat-lbl">Total XP Value</div>
      </div>
      <div class="party-stat-cell">
        <div class="party-stat-val">{e(encounter.get('alignment', 'Neutral'))}</div>
        <div class="party-stat-lbl">Alignment · {e(encounter.get('terrain_label', ''))}</div>
      </div>
    </div>

    <div class="enc-rx-bar">
      <div>
        <div class="enc-rx-lbl">B/X Reaction Roll (2d6{int(rx.get('modifier', 0)):+d})</div>
        <div class="enc-rx-val">{rx.get('total', '—')} — {e(rx.get('label', 'Neutral'))}</div>
        <div class="enc-rx-sub">{e(rx.get('guidance', ''))}</div>
      </div>
      <div>
        <div class="enc-rx-lbl">Encounter Distance</div>
        <div class="enc-rx-val">{encounter.get('distance_ft', 0)} ft</div>
        <div class="enc-rx-sub">{e(encounter.get('distance_note', ''))}</div>
      </div>
      <div>
        <div class="enc-rx-lbl">Surprise Check (1–2 on d6)</div>
        <div class="enc-rx-val" style="font-size:1rem;">{e(sp.get('summary', 'No surprise'))}</div>
        <div class="enc-rx-sub">Party d6: {sp.get('party_d6', '?')} · Encounter d6: {sp.get('encounter_d6', '?')}</div>
      </div>
    </div>

    <section class="section-block">
      <div class="section-header">
        <div>
          <h2>{e(encounter.get('title', encounter.get('type_name', 'Encounter')))}</h2>
          <span class="section-meta">{e(encounter.get('summary', ''))}</span>
        </div>
      </div>
      <div class="enc-kv-grid">
        <div class="enc-detail-box">
          <div class="enc-detail-lbl">Current Activity</div>
          <div class="enc-detail-val">{e(encounter.get('activity', ''))}</div>
        </div>
        <div class="enc-detail-box">
          <div class="enc-detail-lbl">Motive &amp; Objective</div>
          <div class="enc-detail-val">{e(encounter.get('motive', ''))}</div>
        </div>
        <div class="enc-detail-box">
          <div class="enc-detail-lbl">Rumor / Adventure Hook</div>
          <div class="enc-detail-val">{e(encounter.get('hook', ''))}</div>
        </div>
        <div class="enc-detail-box">
          <div class="enc-detail-lbl">Treasure, Goods &amp; Salvage</div>
          <div class="enc-detail-val">{e(encounter.get('treasure_note', ''))}</div>
        </div>
      </div>
    </section>

    <section class="section-block">
      <div class="section-header">
        <h2>Rank-and-File Composition</h2>
        <span class="section-meta">BFRPG Ascending AC shown first; classic B/X Descending AC in brackets.</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead>
            <tr>
              <th>Unit &amp; Gear</th>
              <th class="num-col">AC [Desc]</th>
              <th class="num-col">HD</th>
              <th>Attack</th>
              <th>HP Rolls</th>
              <th class="num-col">ML</th>
              <th class="num-col">XP</th>
            </tr>
          </thead>
          <tbody>{''.join(unit_rows)}</tbody>
        </table>
      </div>
    </section>

    {leaders_section}
    {mounts_html}
    """
    return layout("Humanoid Encounters", "encounters", sid, body, notice)


def render_encounter_print_html(encounter: dict[str, Any], print_mode: str = "standard") -> str:
    """Standalone archival US Letter printable encounter overview sheet."""
    title = encounter.get("title", encounter.get("type_name", "Encounter Overview"))
    rx = encounter.get("reaction") or {}
    sp = encounter.get("surprise") or {}
    is_ink_saver = print_mode == "ink_saver"
    body_cls = ' class="ink-saver"' if is_ink_saver else ""

    unit_rows = []
    for u in encounter.get("units", []):
        unit_rows.append(
            f'<tr>'
            f'<td><strong>{u["count"]}× {e(u["role"])}</strong>'
            + (f'<br><span style="color:#6B655B;font-size:0.68rem;">{e(u["equipment"])}</span>' if u.get("equipment") else "")
            + f'</td>'
            f'<td class="num-col">{u["ac"]} [{u["ac_desc"]}]</td>'
            f'<td class="num-col">{e(u["hd"])}</td>'
            f'<td style="font-size:0.72rem;">{e(u["attack"])}</td>'
            f'<td class="mono" style="font-size:0.68rem;">{e(u["hp_display"])}</td>'
            f'<td class="num-col">{u["morale"]}</td>'
            f'<td class="num-col">{u["xp_total"]}</td>'
            f'</tr>'
        )

    leader_rows = []
    for ld in encounter.get("leaders", []):
        extras = []
        if ld.get("equipment"):
            extras.append(ld["equipment"])
        if ld.get("magic_items"):
            extras.append("Magic: " + ", ".join(ld["magic_items"]))
        if ld.get("spells_known"):
            extras.append("Spells: " + ", ".join(ld["spells_known"]))
        if ld.get("role_note"):
            extras.append(ld["role_note"])
        tag = ld["race_class"] if ld.get("is_classed") else ld.get("title", "Leader")
        leader_rows.append(
            f'<tr>'
            f'<td><strong>{e(ld["name"])}</strong> ({e(tag)})'
            + (f'<br><span style="color:#6B655B;font-size:0.68rem;">{e(" · ".join(extras))}</span>' if extras else "")
            + f'</td>'
            f'<td class="num-col">{ld["ac"]} [{ld["ac_desc"]}]</td>'
            f'<td class="num-col">{e(ld["hd"])}</td>'
            f'<td style="font-size:0.72rem;">{e(ld["attack"])}</td>'
            f'<td class="num-col"><strong>{ld["hp"]}</strong></td>'
            f'<td class="num-col">{ld["morale"]}</td>'
            f'<td class="num-col">{ld["xp"]}</td>'
            f'</tr>'
        )

    leader_block = ""
    if leader_rows:
        leader_block = f"""
      <div class="cs-block">
        <div class="cs-block-title">LEADERS &amp; NOTABLE INDIVIDUALS</div>
        <table class="po-table">
          <thead>
            <tr>
              <th>Name &amp; Details</th>
              <th class="num-col">AC [Desc]</th>
              <th class="num-col">HD</th>
              <th>Attack</th>
              <th class="num-col">HP</th>
              <th class="num-col">ML</th>
              <th class="num-col">XP</th>
            </tr>
          </thead>
          <tbody>{''.join(leader_rows)}</tbody>
        </table>
      </div>
        """

    mounts_block = ""
    if encounter.get("mounts_and_vehicles"):
        li = "".join(f"<li>{e(mv)}</li>" for mv in encounter["mounts_and_vehicles"])
        mounts_block = f"""
      <div class="cs-block">
        <div class="cs-block-title">MOUNTS, BEASTS &amp; VEHICLES</div>
        <ul class="bullet-list" style="font-size:0.78rem;">{li}</ul>
      </div>
        """

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{e(title)} — Basic Fantasy Encounter Overview</title>
  <style>{CSS}</style>
</head>
<body{body_cls} style="background:#FFFFFF;padding:16px;">
  <div class="sheet-toolbar">
    <div>
      <strong>{e(title)}</strong><br>
      <span style="font-size:0.84rem;color:var(--ink-2);">
        {e(encounter.get('type_name', ''))} · {encounter.get('total_individuals', 0)} Individuals · {e(encounter.get('terrain_label', ''))} · Reaction {rx.get('total', '—')} ({e(rx.get('label', 'Neutral'))})
      </span>
    </div>
    <span class="mono" style="font-size:0.82rem;color:var(--ink-muted);">{'Ink-Saver B&W Mode · ' if is_ink_saver else ''}Press Ctrl+P / Cmd+P to print</span>
  </div>
  <article class="char-sheet party-overview-sheet encounter-overview-sheet">
    <div class="po-header">
      <div>
        <div class="cs-name" style="font-size:1.65rem;">{e(title)}</div>
        <div class="cs-meta">
          <strong>{e(encounter.get('type_name', ''))}</strong> ({e(str(encounter.get('category', '')).title())}) · {e(encounter.get('scale_label', ''))} · {e(encounter.get('terrain_label', ''))}<br>
          {e(encounter.get('summary', ''))}
        </div>
      </div>
      <div class="cs-xp-box" style="min-width:175px;">
        Generated: {e(encounter.get('generated_at', '')[:10])}<br>
        Alignment: {e(encounter.get('alignment', 'Neutral'))}<br>
        Distance: {encounter.get('distance_ft', 0)} ft<br>
        Total XP: {encounter.get('total_xp', 0)}
      </div>
    </div>

    <div class="po-vitals">
      <div class="po-vital-box"><div class="po-vital-val">{encounter.get('total_individuals', 0)}</div><div class="po-vital-lbl">INDIVIDUALS</div></div>
      <div class="po-vital-box"><div class="po-vital-val">{encounter.get('total_hp', 0)}</div><div class="po-vital-lbl">TOTAL HP</div></div>
      <div class="po-vital-box"><div class="po-vital-val">{encounter.get('total_xp', 0)}</div><div class="po-vital-lbl">TOTAL XP</div></div>
      <div class="po-vital-box"><div class="po-vital-val">{encounter.get('distance_ft', 0)}'</div><div class="po-vital-lbl">DISTANCE</div></div>
      <div class="po-vital-box"><div class="po-vital-val">{rx.get('total', '—')}</div><div class="po-vital-lbl">REACTION</div></div>
      <div class="po-vital-box"><div class="po-vital-val">{sp.get('party_d6', '?')}/{sp.get('encounter_d6', '?')}</div><div class="po-vital-lbl">SURPRISE d6</div></div>
    </div>

    <div class="cs-two-col">
      <div class="cs-block">
        <div class="cs-block-title">REACTION &amp; SITUATION</div>
        <div style="font-size:0.78rem;line-height:1.45;">
          <strong>Reaction (2d6{int(rx.get('modifier', 0)):+d} = {rx.get('total', '—')}):</strong> {e(rx.get('label', 'Neutral'))} — {e(rx.get('guidance', ''))}<br>
          <strong>Surprise:</strong> {e(sp.get('summary', 'No surprise'))}<br>
          <strong>Activity:</strong> {e(encounter.get('activity', ''))}<br>
          <strong>Motive:</strong> {e(encounter.get('motive', ''))}
        </div>
      </div>
      <div class="cs-block">
        <div class="cs-block-title">RUMOR, HOOK &amp; TREASURE</div>
        <div style="font-size:0.78rem;line-height:1.45;">
          <strong>Hook:</strong> {e(encounter.get('hook', ''))}<br>
          <strong>Treasure / Goods:</strong> {e(encounter.get('treasure_note', ''))}
        </div>
      </div>
    </div>

    <div class="cs-block">
      <div class="cs-block-title">COMPOSITION &amp; COMBAT STATS (Ascending AC [Descending AC])</div>
      <table class="po-table">
        <thead>
          <tr>
            <th>Unit &amp; Gear</th>
            <th class="num-col">AC [Desc]</th>
            <th class="num-col">HD</th>
            <th>Attack</th>
            <th>HP Rolls</th>
            <th class="num-col">ML</th>
            <th class="num-col">XP</th>
          </tr>
        </thead>
        <tbody>{''.join(unit_rows)}</tbody>
      </table>
    </div>

    {leader_block}
    {mounts_block}

    <div class="cs-block">
      <div class="cs-block-title">REFEREE TRACKER &amp; SESSION NOTES</div>
      <div class="cs-notes-lines" style="min-height:105px;"></div>
    </div>

    <div class="cs-footer">
      <span>Basic Fantasy RPG · Encounter Overview · {e(encounter.get('source', ''))}</span>
      <span>Turn: _____ · Morale Check: _____ · Casualties: _____</span>
    </div>
  </article>
</body>
</html>
"""


SAMPLE_SPELL_LIST_JSON = json.dumps(
    {
        "id": "warlock",
        "name": "Warlock",
        "description": "Pact-bound caster wielding hexes, wards, and eldritch conjurations.",
        "spells": {
            "1": [
                {
                    "name": "Hex",
                    "range": "60'",
                    "duration": "1 turn/lvl",
                    "desc": "Places a minor curse imposing -1 on the target's attack rolls and saving throws (save vs. Spells).",
                },
                {
                    "name": "Eldritch Glow",
                    "range": "30'",
                    "duration": "6 turns",
                    "desc": "Illuminates a 20' radius with pale green flame and outlines invisible foes.",
                },
            ],
            "2": [
                {
                    "name": "Shadow Step",
                    "range": "Self",
                    "duration": "Instant",
                    "desc": "Slip instantaneously between shadows up to 60' away.",
                }
            ],
        },
    },
    indent=2,
)


def _spell_origin_badge(meta: dict[str, Any]) -> str:
    origin = str(meta.get("origin", "custom"))
    has_override = bool(meta.get("has_override"))
    if has_override:
        base_lbl = "Core" if origin == "core" else ("Core+Plugin" if origin == "core+plugin" else "Plugin")
        return f'<span class="spell-meta-tag override">{e(base_lbl)} · Edited</span>'
    if origin == "core":
        return '<span class="spell-meta-tag">Core SRD</span>'
    if origin == "core+plugin":
        return '<span class="spell-meta-tag">Core + Plugin</span>'
    if origin == "plugin":
        return '<span class="spell-meta-tag">Plugin</span>'
    return '<span class="spell-meta-tag custom">Custom</span>'


def render_spells_page(
    game: GameData,
    sid: str,
    notice: tuple[str, str] | None = None,
    selected_list_id: str = "",
    selected_level: str = "",
    query: str = "",
    edit_spell: str = "",
    edit_level: str = "",
) -> str:
    sid_q = quote(sid)
    sorted_ids = sorted(game.spells.keys())
    active_id = selected_list_id.strip().lower()
    if active_id not in game.spells:
        active_id = sorted_ids[0] if sorted_ids else ""

    # Directory table of all spell lists
    dir_rows = []
    clone_options = ['<option value="">— Start empty —</option>']
    for lid in sorted_ids:
        lv_map = game.spells[lid]
        meta = game.spell_list_meta.get(lid) or {
            "id": lid,
            "name": lid.replace("_", " ").title(),
            "description": "",
            "origin": "custom",
            "has_override": False,
        }
        lname = meta.get("name") or lid.replace("_", " ").title()
        lv_keys = sorted(lv_map.keys(), key=lambda x: int(x) if str(x).isdigit() else 999)
        lv_summary = ", ".join(f"L{k}" for k in lv_keys) if lv_keys else "Empty"
        total_sp = sum(len(v) for v in lv_map.values() if isinstance(v, list))
        row_cls = ' class="spell-dir-row-active"' if lid == active_id else ""
        clone_options.append(f'<option value="{e(lid)}">{e(lname)} ({e(lid)} · {total_sp} spells)</option>')

        reset_or_del = ""
        if meta.get("has_override"):
            reset_or_del = (
                f'<form method="post" action="/action/delete_spell_list" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="list_id" value="{e(lid)}">'
                f'<button type="submit" class="btn btn-subtle btn-sm">Reset Default</button></form>'
            )
        elif meta.get("origin") == "custom":
            reset_or_del = (
                f'<form method="post" action="/action/delete_spell_list" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="list_id" value="{e(lid)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete</button></form>'
            )

        dir_rows.append(
            f'<tr{row_cls}>'
            f'<td><strong>{e(lname)}</strong><br>'
            f'<span style="font-size:0.8rem;color:var(--ink-muted);">{e(meta.get("description") or "")}</span></td>'
            f'<td class="mono">{e(lid)}</td>'
            f'<td>{_spell_origin_badge(meta)}</td>'
            f'<td class="mono" style="font-size:0.8rem;">{e(lv_summary)}</td>'
            f'<td class="num-col">{total_sp}</td>'
            f'<td style="text-align:right;white-space:nowrap;">'
            f'<div class="spell-action-group">'
            f'<a href="/spells?sid={sid_q}&amp;list={quote(lid)}#spell-workspace" class="btn {"btn-primary" if lid == active_id else "btn-subtle"} btn-sm">{"Viewing" if lid == active_id else "View / Edit"}</a>'
            f'<a href="/export/spells/html?list={quote(lid)}" class="btn btn-subtle btn-sm">Print</a>'
            f'<a href="/export/spells/pdf?list={quote(lid)}" class="btn btn-subtle btn-sm">PDF</a>'
            f'<a href="/export/spells/json?list={quote(lid)}" class="btn btn-subtle btn-sm">JSON</a>'
            f'{reset_or_del}'
            f'</div></td></tr>'
        )

    # Selected spell list workspace
    workspace_html = ""
    if active_id:
        active_meta = game.spell_list_meta.get(active_id) or {
            "id": active_id,
            "name": active_id.replace("_", " ").title(),
            "description": "",
            "origin": "custom",
            "has_override": False,
            "source": "",
        }
        active_name = active_meta.get("name") or active_id.replace("_", " ").title()
        active_desc = active_meta.get("description", "")
        active_levels = game.spells.get(active_id) or {}
        all_lv_keys = sorted(active_levels.keys(), key=lambda x: int(x) if str(x).isdigit() else 999)
        total_active_spells = sum(len(v) for v in active_levels.values() if isinstance(v, list))

        lv_filter = selected_level.strip()
        if lv_filter and lv_filter not in all_lv_keys:
            lv_filter = ""
        q_clean = query.strip()
        q_cf = q_clean.casefold()

        # Check if editing an existing spell
        editing_obj: dict[str, str] | None = None
        editing_lv = ""
        if edit_spell and edit_level in active_levels:
            for sp in active_levels[edit_level]:
                if str(sp.get("name", "")).strip().casefold() == edit_spell.strip().casefold():
                    editing_obj = sp
                    editing_lv = edit_level
                    break

        edit_panel_html = ""
        if editing_obj is not None:
            lv_opts = "".join(
                f'<option value="{lv}"{" selected" if str(lv) == str(editing_lv) else ""}>Level {lv}{" (Cantrip / Orison)" if lv == 0 else ""}</option>'
                for lv in range(0, 10)
            )
            edit_panel_html = f"""
            <div class="spell-editor-panel" id="spell-editor">
              <div style="display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
                <h3 style="margin:0;font-size:1.05rem;">Edit Spell: {e(editing_obj["name"])}</h3>
                <a href="/spells?sid={sid_q}&amp;list={quote(active_id)}#spell-workspace" class="btn btn-subtle btn-sm">Cancel Edit</a>
              </div>
              <form method="post" action="/action/save_spell">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="list_id" value="{e(active_id)}">
                <input type="hidden" name="original_name" value="{e(editing_obj['name'])}">
                <input type="hidden" name="original_level" value="{e(editing_lv)}">
                <div class="form-grid-4" style="margin-bottom:10px;">
                  <div class="field">
                    <label>Spell Name</label>
                    <input type="text" name="spell_name" value="{e(editing_obj['name'])}" required maxlength="120">
                  </div>
                  <div class="field">
                    <label>Spell Level</label>
                    <select name="spell_level">{lv_opts}</select>
                  </div>
                  <div class="field">
                    <label>Range</label>
                    <input type="text" name="spell_range" value="{e(editing_obj.get('range', ''))}" maxlength="80" placeholder="e.g. 60', Touch, Self">
                  </div>
                  <div class="field">
                    <label>Duration</label>
                    <input type="text" name="spell_duration" value="{e(editing_obj.get('duration', ''))}" maxlength="80" placeholder="e.g. 1 turn/lvl, Instant">
                  </div>
                </div>
                <div class="field" style="margin-bottom:10px;">
                  <label>Description</label>
                  <textarea name="spell_desc" rows="2" maxlength="1200" style="width:100%;font-family:inherit;">{e(editing_obj.get('desc', ''))}</textarea>
                </div>
                <div class="action-row">
                  <button type="submit" class="btn btn-primary btn-sm">Save Spell Changes</button>
                  <a href="/spells?sid={sid_q}&amp;list={quote(active_id)}#spell-workspace" class="btn btn-subtle btn-sm">Cancel</a>
                </div>
              </form>
            </div>
            """

        add_lv_default = lv_filter if lv_filter.isdigit() else (all_lv_keys[0] if all_lv_keys else "1")
        add_lv_opts = "".join(
            f'<option value="{lv}"{" selected" if str(lv) == str(add_lv_default) else ""}>Level {lv}{" (Cantrip / Orison)" if lv == 0 else ""}</option>'
            for lv in range(0, 10)
        )

        # Level tabs
        tab_items = [
            f'<a href="/spells?sid={sid_q}&amp;list={quote(active_id)}#spell-workspace" class="spell-level-tab{" active" if not lv_filter else ""}">All ({total_active_spells})</a>'
        ]
        for lv_k in all_lv_keys:
            cnt = len(active_levels.get(lv_k) or [])
            lbl = f"L0 ({cnt})" if lv_k == "0" else f"L{lv_k} ({cnt})"
            tab_items.append(
                f'<a href="/spells?sid={sid_q}&amp;list={quote(active_id)}&amp;level={quote(lv_k)}#spell-workspace" '
                f'class="spell-level-tab{" active" if lv_filter == lv_k else ""}">{lbl}</a>'
            )

        # Filtered grouped spell tables
        groups_html = []
        shown_total = 0
        for lv_k in all_lv_keys:
            if lv_filter and lv_k != lv_filter:
                continue
            sp_list = active_levels.get(lv_k) or []
            if q_cf:
                sp_list = [
                    sp
                    for sp in sp_list
                    if q_cf in str(sp.get("name", "")).casefold()
                    or q_cf in str(sp.get("desc", "")).casefold()
                    or q_cf in str(sp.get("range", "")).casefold()
                ]
            if not sp_list:
                continue
            shown_total += len(sp_list)
            rows_html = []
            for sp in sp_list:
                sp_name = str(sp.get("name", ""))
                edit_href = (
                    f"/spells?sid={sid_q}&amp;list={quote(active_id)}"
                    f"&amp;edit_level={quote(lv_k)}&amp;edit_spell={quote(sp_name)}#spell-editor"
                )
                rows_html.append(
                    f'<tr>'
                    f'<td style="white-space:nowrap;"><strong>{e(sp_name)}</strong></td>'
                    f'<td class="mono" style="font-size:0.8rem;white-space:nowrap;">{e(sp.get("range", "") or "—")}</td>'
                    f'<td class="mono" style="font-size:0.8rem;white-space:nowrap;">{e(sp.get("duration", "") or "—")}</td>'
                    f'<td style="font-size:0.86rem;color:var(--ink-2);">{e(sp.get("desc", ""))}</td>'
                    f'<td style="text-align:right;white-space:nowrap;">'
                    f'<div class="spell-action-group">'
                    f'<a href="{edit_href}" class="btn btn-subtle btn-sm">Edit</a>'
                    f'<form method="post" action="/action/delete_spell" style="display:inline;">'
                    f'<input type="hidden" name="sid" value="{e(sid)}">'
                    f'<input type="hidden" name="list_id" value="{e(active_id)}">'
                    f'<input type="hidden" name="spell_level" value="{e(lv_k)}">'
                    f'<input type="hidden" name="spell_name" value="{e(sp_name)}">'
                    f'<button type="submit" class="btn btn-danger btn-sm">Delete</button>'
                    f'</form></div></td></tr>'
                )
            heading = f"Level 0 — Cantrips &amp; Orisons" if lv_k == "0" else f"Level {e(lv_k)} Spells"
            groups_html.append(
                f'<div class="spell-level-group">'
                f'<div class="spell-level-head"><span>{heading}</span><span>{len(sp_list)} spell{"s" if len(sp_list) != 1 else ""}</span></div>'
                f'<div style="overflow-x:auto;">'
                f'<table class="data-table">'
                f'<thead><tr><th>Spell</th><th>Range</th><th>Duration</th><th>Description</th><th style="text-align:right;">Actions</th></tr></thead>'
                f'<tbody>{"".join(rows_html)}</tbody>'
                f'</table></div></div>'
            )

        if not groups_html:
            groups_html.append(
                '<p style="font-size:0.9rem;color:var(--ink-muted);margin:12px 0;">'
                + (
                    f'No spells match "{e(q_clean)}".'
                    if q_clean
                    else "This spell list currently has no spells. Use Add New Spell below to populate it."
                )
                + "</p>"
            )

        raw_json_text = game.export_spell_list_json(active_id) or "{}"
        header_reset_btn = ""
        if active_meta.get("has_override"):
            header_reset_btn = (
                f'<form method="post" action="/action/delete_spell_list" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="list_id" value="{e(active_id)}">'
                f'<button type="submit" class="btn btn-subtle btn-sm">Reset to Default</button></form>'
            )
        elif active_meta.get("origin") == "custom":
            header_reset_btn = (
                f'<form method="post" action="/action/delete_spell_list" style="display:inline;">'
                f'<input type="hidden" name="sid" value="{e(sid)}">'
                f'<input type="hidden" name="list_id" value="{e(active_id)}">'
                f'<button type="submit" class="btn btn-danger btn-sm">Delete List</button></form>'
            )

        workspace_html = f"""
        <section class="section-block" id="spell-workspace">
          <div class="section-header">
            <div>
              <h2 style="display:inline-flex;align-items:center;gap:10px;flex-wrap:wrap;">
                {e(active_name)} Spell List {_spell_origin_badge(active_meta)}
              </h2>
              <div class="section-meta">
                ID: <span class="mono">{e(active_id)}</span> · {total_active_spells} spell{"s" if total_active_spells != 1 else ""} · {e(active_meta.get("source", ""))}
                {(' · ' + e(active_desc)) if active_desc else ''}
              </div>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
              <a href="/export/spells/html?list={quote(active_id)}" class="btn btn-primary btn-sm">Printable HTML</a>
              <a href="/export/spells/html?list={quote(active_id)}&amp;print_mode=ink_saver" class="btn btn-subtle btn-sm">Ink-Saver Print</a>
              <a href="/export/spells/pdf?list={quote(active_id)}" class="btn btn-subtle btn-sm">PDF</a>
              <a href="/export/spells/pdf?list={quote(active_id)}&amp;print_mode=ink_saver" class="btn btn-subtle btn-sm">Ink-Saver PDF</a>
              <a href="/export/spells/json?list={quote(active_id)}" class="btn btn-subtle btn-sm">Export JSON</a>
              {header_reset_btn}
            </div>
          </div>

          {edit_panel_html}

          <details class="spell-fold">
            <summary>Add New Spell to {e(active_name)}</summary>
            <div class="spell-fold-body">
              <form method="post" action="/action/save_spell">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="list_id" value="{e(active_id)}">
                <div class="form-grid-4" style="margin-bottom:10px;">
                  <div class="field">
                    <label>Spell Name</label>
                    <input type="text" name="spell_name" required maxlength="120" placeholder="e.g. Arcane Eye">
                  </div>
                  <div class="field">
                    <label>Spell Level</label>
                    <select name="spell_level">{add_lv_opts}</select>
                  </div>
                  <div class="field">
                    <label>Range</label>
                    <input type="text" name="spell_range" maxlength="80" placeholder="e.g. 60', Touch, Self">
                  </div>
                  <div class="field">
                    <label>Duration</label>
                    <input type="text" name="spell_duration" maxlength="80" placeholder="e.g. 1 turn/lvl, Instant">
                  </div>
                </div>
                <div class="field" style="margin-bottom:10px;">
                  <label>Description</label>
                  <textarea name="spell_desc" rows="2" maxlength="1200" style="width:100%;font-family:inherit;" placeholder="Brief rules effect, saving throw, and area..."></textarea>
                </div>
                <button type="submit" class="btn btn-primary btn-sm">Add Spell</button>
              </form>
            </div>
          </details>

          <details class="spell-fold">
            <summary>Edit List Metadata &amp; Clone “{e(active_name)}”</summary>
            <div class="spell-fold-body">
              <div class="form-grid">
                <form method="post" action="/action/update_spell_list_meta">
                  <input type="hidden" name="sid" value="{e(sid)}">
                  <input type="hidden" name="list_id" value="{e(active_id)}">
                  <div class="field" style="margin-bottom:8px;">
                    <label>Display Name</label>
                    <input type="text" name="name" value="{e(active_name)}" required maxlength="80">
                  </div>
                  <div class="field" style="margin-bottom:8px;">
                    <label>Description</label>
                    <input type="text" name="description" value="{e(active_desc)}" maxlength="500" placeholder="Short tradition summary">
                  </div>
                  <button type="submit" class="btn btn-subtle btn-sm">Save Metadata</button>
                </form>
                <form method="post" action="/action/clone_spell_list">
                  <input type="hidden" name="sid" value="{e(sid)}">
                  <input type="hidden" name="source_id" value="{e(active_id)}">
                  <div class="field" style="margin-bottom:8px;">
                    <label>Clone as New ID</label>
                    <input type="text" name="new_id" required pattern="[a-z0-9][a-z0-9_-]*" placeholder="e.g. {e(active_id)}_homebrew">
                  </div>
                  <div class="field" style="margin-bottom:8px;">
                    <label>New Display Name</label>
                    <input type="text" name="new_name" maxlength="80" placeholder="e.g. {e(active_name)} (House Rules)">
                  </div>
                  <button type="submit" class="btn btn-subtle btn-sm">Clone List</button>
                </form>
              </div>
            </div>
          </details>

          <details class="spell-fold">
            <summary>View / Bulk-Edit Raw JSON ({e(active_id)}.json)</summary>
            <div class="spell-fold-body">
              <p style="font-size:0.84rem;color:var(--ink-2);margin-top:0;">Edit the complete JSON for <strong>{e(active_name)}</strong> below and click Save Raw JSON. Saving writes to the custom overlay folder without altering core SRD or plugin files.</p>
              <form method="post" action="/action/save_spell_list_json">
                <input type="hidden" name="sid" value="{e(sid)}">
                <input type="hidden" name="override_id" value="{e(active_id)}">
                <textarea name="spell_list_json" class="code-editor" aria-label="Raw JSON for {e(active_name)} spell list" style="min-height:280px;">{e(raw_json_text)}</textarea>
                <div class="action-row">
                  <button type="submit" class="btn btn-primary btn-sm">Save Raw JSON</button>
                  <a href="/export/spells/json?list={quote(active_id)}" class="btn btn-subtle btn-sm">Download .json</a>
                </div>
              </form>
            </div>
          </details>

          <div class="spell-toolbar">
            <div class="spell-level-tabs">{''.join(tab_items)}</div>
            <form method="get" action="/spells" class="inline-form" style="gap:6px;">
              <input type="hidden" name="sid" value="{e(sid)}">
              <input type="hidden" name="list" value="{e(active_id)}">
              <input type="hidden" name="level" value="{e(lv_filter)}">
              <input type="text" name="q" value="{e(q_clean)}" placeholder="Filter spells..." aria-label="Filter spells" style="width:190px;min-height:32px;padding:4px 8px;">
              <button type="submit" class="btn btn-subtle btn-sm">Search</button>
              {f'<a href="/spells?sid={sid_q}&amp;list={quote(active_id)}#spell-workspace" class="btn btn-subtle btn-sm">Clear</a>' if q_clean else ''}
            </form>
          </div>

          {''.join(groups_html)}
        </section>
        """

    body = f"""
    <section class="masthead" style="grid-template-columns:minmax(0,1.4fr) minmax(0,0.8fr);">
      <div>
        <div class="masthead-kicker">Grimoire &amp; Tradition Manager · Custom JSON Overlays</div>
        <h1>Spell Lists</h1>
        <p class="masthead-lead">View, search, edit, clone, import, export, and create spell lists across all core, plugin, and custom traditions. Edits save safely to a writable overlay directory (<span class="mono">{e(game.custom_spells_dir.name)}/</span>) so core SRD and plugin files stay untouched and can always be reset.</p>
        <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
          <a href="/export/spells/html" class="btn btn-primary">Printable All Lists</a>
          <a href="/export/spells/html?print_mode=ink_saver" class="btn btn-subtle">Ink-Saver Print</a>
          <a href="/export/spells/pdf" class="btn btn-subtle">PDF (All Lists)</a>
          <a href="/export/spells/pdf?print_mode=ink_saver" class="btn btn-subtle">Ink-Saver PDF</a>
          <a href="/export/spells/json" class="btn btn-subtle">Export All (JSON)</a>
          <a href="/extensions?sid={sid_q}" class="btn btn-subtle">Data &amp; Plugins</a>
          <a href="/?sid={sid_q}" class="btn btn-subtle">Back to Generator</a>
        </div>
      </div>
      <div class="masthead-art">
        <img src="{GEAR_IMG}" class="ext-art" alt="Line-art sketch of adventuring gear including scroll and spell supplies" referrerpolicy="no-referrer">
      </div>
    </section>

    <section class="section-block" style="margin-bottom:24px;">
      <div class="section-header">
        <h2>Loaded Spell Lists ({len(sorted_ids)})</h2>
        <span class="section-meta">Select any tradition to inspect or edit its spells.</span>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead><tr><th>Tradition</th><th>ID</th><th>Source</th><th>Levels</th><th class="num-col">Spells</th><th style="text-align:right;">Actions</th></tr></thead>
          <tbody>{''.join(dir_rows) or '<tr><td colspan="6">No spell lists loaded.</td></tr>'}</tbody>
        </table>
      </div>
    </section>

    <div class="form-grid" style="margin-bottom:24px;">
      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Create New Spell List</h2>
          <span class="section-meta">Start blank or clone an existing list</span>
        </div>
        <form method="post" action="/action/create_spell_list">
          <input type="hidden" name="sid" value="{e(sid)}">
          <div class="form-grid" style="margin-bottom:10px;">
            <div class="field">
              <label>List ID (lowercase)</label>
              <input type="text" name="list_id" required pattern="[a-z0-9][a-z0-9_-]*" placeholder="e.g. warlock">
            </div>
            <div class="field">
              <label>Display Name</label>
              <input type="text" name="name" required maxlength="80" placeholder="e.g. Warlock">
            </div>
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label>Description</label>
            <input type="text" name="description" maxlength="500" placeholder="Short summary of this spell tradition">
          </div>
          <div class="field" style="margin-bottom:12px;">
            <label>Optional Base Template (Clone Spells From)</label>
            <select name="clone_from">{''.join(clone_options)}</select>
          </div>
          <button type="submit" class="btn btn-primary">Create Spell List</button>
        </form>
      </section>

      <section class="section-block" style="margin-bottom:0;">
        <div class="section-header">
          <h2>Import Spell List (JSON)</h2>
          <span class="section-meta">Upload a <span class="mono">.json</span> file or paste JSON below</span>
        </div>
        <form method="post" action="/action/import_spell_list" enctype="multipart/form-data">
          <input type="hidden" name="sid" value="{e(sid)}">
          <div class="form-grid" style="margin-bottom:10px;">
            <div class="field">
              <label>Override ID (optional)</label>
              <input type="text" name="override_id" pattern="([a-z0-9][a-z0-9_-]*)?" placeholder="Required only for level-only JSON">
            </div>
            <div class="field">
              <label>Override Name (optional)</label>
              <input type="text" name="override_name" maxlength="80" placeholder="Uses JSON name if blank">
            </div>
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label>Upload .json File (optional)</label>
            <input type="file" name="spell_file" accept=".json,application/json">
          </div>
          <div class="field" style="margin-bottom:10px;">
            <label>Or Paste JSON (wrapped, plugin single-list, or full bundle)</label>
            <textarea name="spell_list_json" class="code-editor" style="min-height:130px;" placeholder="{e(SAMPLE_SPELL_LIST_JSON)}"></textarea>
          </div>
          <button type="submit" class="btn btn-primary">Import Spell List</button>
        </form>
      </section>
    </div>

    {workspace_html}
    """
    return layout("Spell Lists", "spells", sid, body, notice)


def render_spell_list_print_html(
    game: GameData,
    list_id: str = "",
    print_mode: str = "standard",
) -> str:
    """Standalone archival US Letter printable HTML view for one or all spell lists (zero JS)."""
    is_ink_saver = print_mode == "ink_saver"
    body_cls = ' class="ink-saver"' if is_ink_saver else ""
    target_id = list_id.strip().lower()

    if target_id:
        list_ids = [target_id] if target_id in game.spells else []
        meta = game.spell_list_meta.get(target_id) or {}
        doc_title = f"{meta.get('name') or target_id.replace('_', ' ').title()} Spell List"
        q_part = f"?list={quote(target_id)}"
        q_amp = f"{q_part}&amp;"
    else:
        list_ids = game.ordered_spell_list_ids()
        doc_title = "Complete Spell Lists Grimoire"
        q_part = ""
        q_amp = "?"

    total_all_spells = sum(
        len(v) for lid in list_ids for v in (game.spells.get(lid) or {}).values() if isinstance(v, list)
    )

    articles: list[str] = []
    for idx, lid in enumerate(list_ids):
        meta = game.spell_list_meta.get(lid) or {}
        lname = str(meta.get("name") or lid.replace("_", " ").title())
        ldesc = str(meta.get("description") or "")
        lsource = str(meta.get("source") or "")
        levels = game.spells.get(lid) or {}
        lv_keys = sorted(levels.keys(), key=lambda x: int(x) if str(x).isdigit() else 999)
        total_sp = sum(len(levels[k]) for k in lv_keys if isinstance(levels.get(k), list))
        lv_summary = ", ".join(f"L{k}: {len(levels[k])}" for k in lv_keys if levels.get(k)) or "Empty"

        sections: list[str] = []
        for lv_k in lv_keys:
            sp_list = levels.get(lv_k) or []
            if not sp_list:
                continue
            heading = (
                f"Level 0 — Cantrips &amp; Orisons ({len(sp_list)})"
                if str(lv_k) == "0"
                else f"Level {e(lv_k)} Spells ({len(sp_list)})"
            )
            rows = "".join(
                f'<tr>'
                f'<td style="width:20%;white-space:nowrap;"><strong>{e(sp.get("name", ""))}</strong></td>'
                f'<td class="mono" style="width:12%;white-space:nowrap;font-size:0.72rem;">{e(sp.get("range", "") or "—")}</td>'
                f'<td class="mono" style="width:14%;white-space:nowrap;font-size:0.72rem;">{e(sp.get("duration", "") or "—")}</td>'
                f'<td style="font-size:0.75rem;line-height:1.35;">{e(sp.get("desc", ""))}</td>'
                f'</tr>'
                for sp in sp_list
            )
            sections.append(
                f'<div class="cs-block spell-print-section">'
                f'<div class="cs-block-title">{heading}</div>'
                f'<table class="spell-print-table">'
                f'<thead><tr><th>Spell</th><th>Range</th><th>Duration</th><th>Description</th></tr></thead>'
                f'<tbody>{rows}</tbody>'
                f'</table></div>'
            )

        if not sections:
            sections.append('<p style="font-size:0.86rem;color:var(--ink-muted);">No spells recorded in this spell list.</p>')

        break_cls = " spell-print-page-break" if idx > 0 else ""
        articles.append(
            f'<article class="spell-print-sheet{break_cls}">'
            f'<div class="po-header">'
            f'<div>'
            f'<div class="cs-name" style="font-size:1.55rem;">{e(lname)} Spell List</div>'
            f'<div class="cs-meta">'
            f'ID: <span class="mono">{e(lid)}</span>'
            f'{(" · " + e(lsource)) if lsource else ""}'
            f'{("<br>" + e(ldesc)) if ldesc else ""}'
            f'</div></div>'
            f'<div class="cs-xp-box" style="min-width:170px;">'
            f'Total Spells: {total_sp}<br>'
            f'Levels: {e(lv_summary)}<br>'
            f'Origin: {e(str(meta.get("origin", "custom")).title())}'
            f'</div></div>'
            f'{"".join(sections)}'
            f'<div class="cs-footer">'
            f'<span>Basic Fantasy RPG · {e(lname)} Spell List</span>'
            f'<span>{total_sp} spell{"s" if total_sp != 1 else ""} · Print Mode: {"Ink-Saver B&W" if is_ink_saver else "Standard"}</span>'
            f'</div></article>'
        )

    other_mode_href = (
        f"/export/spells/html{q_part}"
        if is_ink_saver
        else f"/export/spells/html{q_amp}print_mode=ink_saver"
    )
    other_mode_lbl = "Standard Print" if is_ink_saver else "Ink-Saver B&W"
    pdf_href = f"/export/spells/pdf{q_amp}print_mode=ink_saver" if is_ink_saver else f"/export/spells/pdf{q_part}"
    pdf_other_href = f"/export/spells/pdf{q_part}" if is_ink_saver else f"/export/spells/pdf{q_amp}print_mode=ink_saver"
    pdf_other_lbl = "Standard PDF" if is_ink_saver else "Ink-Saver PDF"

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>{e(doc_title)} — Basic Fantasy Spell Lists</title>
  <style>{CSS}</style>
</head>
<body{body_cls} style="background:#FFFFFF;padding:16px;">
  <div class="sheet-toolbar">
    <div>
      <strong>{e(doc_title)}</strong><br>
      <span style="font-size:0.84rem;color:var(--ink-2);">
        {len(list_ids)} list{"s" if len(list_ids) != 1 else ""} · {total_all_spells} total spell{"s" if total_all_spells != 1 else ""} · {'Ink-Saver B&W Mode' if is_ink_saver else 'Standard Archival Mode'}
      </span>
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
      <a href="{other_mode_href}" class="btn btn-subtle btn-sm">{other_mode_lbl}</a>
      <a href="{pdf_href}" class="btn btn-primary btn-sm">Download PDF</a>
      <a href="{pdf_other_href}" class="btn btn-subtle btn-sm">{pdf_other_lbl}</a>
      <span class="mono" style="font-size:0.78rem;color:var(--ink-muted);margin-left:6px;">Ctrl+P / Cmd+P to print</span>
    </div>
  </div>
  {''.join(articles) or '<article class="spell-print-sheet"><p>Spell list not found.</p></article>'}
</body>
</html>"""



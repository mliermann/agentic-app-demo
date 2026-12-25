"""Extensible JSON-driven random table handler for character backgrounds and general tables."""

from __future__ import annotations

import random
import re
from typing import Any, Callable

SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
INLINE_DICE_RE = re.compile(r"\[\[(\d+)d(\d+)([+-]\d+)?\]\]")
RANGE_RE = re.compile(r"^\s*(\d+)\s*[-–]\s*(\d+)\s*$")
VALID_CHECK_TYPES = {"ability_check", "x_in_6", "reaction", "custom"}
ABILITY_ABBRS = {"STR", "INT", "WIS", "DEX", "CON", "CHA"}


class RandomTableHandler:
    """Validates, rolls, and formats extensible JSON-defined random table sets."""

    @staticmethod
    def resolve_inline_dice(text: str, rng: random.Random) -> str:
        """Replace [[NdM]] or [[NdM+K]] tokens inside entry text using rng."""

        def _repl(match: re.Match[str]) -> str:
            count = max(1, min(100, int(match.group(1))))
            sides = max(2, min(1000, int(match.group(2))))
            mod = int(match.group(3) or 0)
            total = sum(rng.randint(1, sides) for _ in range(count)) + mod
            return str(total)

        return INLINE_DICE_RE.sub(_repl, text)

    @classmethod
    def _normalize_entry(cls, raw_entry: Any, idx: int, key: str) -> dict[str, Any]:
        if isinstance(raw_entry, str):
            text = raw_entry.strip()
            if not text:
                raise ValueError(f"Table '{key}' entry {idx} cannot be empty.")
            return {"text": text, "weight": 1}

        if not isinstance(raw_entry, dict):
            raise ValueError(f"Table '{key}' entry {idx} must be a string or object.")

        text = str(raw_entry.get("text", "")).strip()
        if not text:
            raise ValueError(f"Table '{key}' entry {idx} missing non-empty 'text'.")

        weight: int | None = None
        if "weight" in raw_entry and raw_entry["weight"] is not None:
            raw_w = raw_entry["weight"]
            if isinstance(raw_w, bool) or not isinstance(raw_w, int) or raw_w < 1:
                raise ValueError(f"Table '{key}' entry {idx} invalid weight: {raw_w!r}")
            weight = raw_w
        elif "range" in raw_entry and raw_entry["range"] is not None:
            m = RANGE_RE.match(str(raw_entry["range"]))
            if not m:
                raise ValueError(f"Table '{key}' entry {idx} invalid range: {raw_entry['range']!r}")
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi < lo:
                raise ValueError(f"Table '{key}' entry {idx} range high < low: {raw_entry['range']!r}")
            weight = hi - lo + 1
        elif "min" in raw_entry and "max" in raw_entry:
            lo, hi = raw_entry["min"], raw_entry["max"]
            if isinstance(lo, bool) or isinstance(hi, bool) or not isinstance(lo, int) or not isinstance(hi, int) or hi < lo:
                raise ValueError(f"Table '{key}' entry {idx} invalid min/max bounds.")
            weight = hi - lo + 1
        else:
            weight = 1

        normalized: dict[str, Any] = {"text": text, "weight": weight}
        if "range" in raw_entry and raw_entry["range"] is not None:
            normalized["range"] = str(raw_entry["range"]).strip()

        if "skill_bonus" in raw_entry and raw_entry["skill_bonus"] is not None:
            if not isinstance(raw_entry["skill_bonus"], str):
                raise ValueError(f"Table '{key}' entry {idx} 'skill_bonus' must be a string.")
            sb = raw_entry["skill_bonus"].strip()
            if len(sb) > 240:
                raise ValueError(f"Table '{key}' entry {idx} 'skill_bonus' exceeds 240 chars.")
            if sb:
                normalized["skill_bonus"] = sb

        if "mechanical_effect" in raw_entry and raw_entry["mechanical_effect"] is not None:
            raw_me = raw_entry["mechanical_effect"]
            if not isinstance(raw_me, dict):
                raise ValueError(f"Table '{key}' entry {idx} 'mechanical_effect' must be a JSON object.")
            check_type = str(raw_me.get("check_type") or "custom").strip().lower()
            if check_type not in VALID_CHECK_TYPES:
                raise ValueError(f"Table '{key}' entry {idx} invalid check_type: {check_type!r}")
            me: dict[str, Any] = {"check_type": check_type}
            raw_abs = raw_me.get("abilities")
            if raw_abs is not None:
                if not isinstance(raw_abs, list):
                    raise ValueError(f"Table '{key}' entry {idx} 'mechanical_effect.abilities' must be a list.")
                clean_abs: list[str] = []
                for ab in raw_abs:
                    code = str(ab).strip().upper()
                    if code not in ABILITY_ABBRS:
                        raise ValueError(f"Table '{key}' entry {idx} unknown ability '{ab}' in mechanical_effect.")
                    if code not in clean_abs:
                        clean_abs.append(code)
                if clean_abs:
                    me["abilities"] = clean_abs
            if "bonus" in raw_me and raw_me["bonus"] is not None:
                bval = raw_me["bonus"]
                if isinstance(bval, bool) or not isinstance(bval, int) or not (-5 <= bval <= 10):
                    raise ValueError(f"Table '{key}' entry {idx} invalid mechanical_effect.bonus: {bval!r} (expected -5..10).")
                me["bonus"] = bval
            if "chance_in_6" in raw_me and raw_me["chance_in_6"] is not None:
                cval = raw_me["chance_in_6"]
                if isinstance(cval, bool) or not isinstance(cval, int) or not (1 <= cval <= 5):
                    raise ValueError(f"Table '{key}' entry {idx} invalid mechanical_effect.chance_in_6: {cval!r} (expected 1..5).")
                me["chance_in_6"] = cval
            if "note" in raw_me and raw_me["note"] is not None:
                if not isinstance(raw_me["note"], str):
                    raise ValueError(f"Table '{key}' entry {idx} 'mechanical_effect.note' must be a string.")
                note_txt = raw_me["note"].strip()
                if len(note_txt) > 240:
                    raise ValueError(f"Table '{key}' entry {idx} 'mechanical_effect.note' exceeds 240 chars.")
                if note_txt:
                    me["note"] = note_txt
            normalized["mechanical_effect"] = me
        return normalized

    @classmethod
    def validate_table_set(cls, raw: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize a JSON random table set definition."""
        if not isinstance(raw, dict):
            raise ValueError("Random table set must be a JSON object.")

        tid = str(raw.get("id", "")).strip().lower()
        name = str(raw.get("name", "")).strip()
        if not SAFE_KEY_RE.match(tid):
            raise ValueError(f"Invalid random table id '{tid}'.")
        if not name:
            raise ValueError(f"Random table '{tid}' missing required 'name'.")

        purpose = str(raw.get("purpose") or "general").strip().lower()
        if not SAFE_KEY_RE.match(purpose):
            raise ValueError(f"Random table '{tid}' has invalid purpose '{purpose}'.")

        raw_tables = raw.get("tables")
        if not isinstance(raw_tables, list) or not raw_tables:
            raise ValueError(f"Random table '{tid}' must define a non-empty 'tables' list.")

        seen_keys: set[str] = set()
        normalized_tables: list[dict[str, Any]] = []
        for idx, tdef in enumerate(raw_tables):
            if not isinstance(tdef, dict):
                raise ValueError(f"Random table '{tid}' entry {idx} in 'tables' must be an object.")
            key = str(tdef.get("key", "")).strip().lower()
            if not SAFE_KEY_RE.match(key):
                raise ValueError(f"Random table '{tid}' has invalid sub-table key '{key}'.")
            if key in seen_keys:
                raise ValueError(f"Random table '{tid}' has duplicate sub-table key '{key}'.")
            seen_keys.add(key)

            label = str(tdef.get("label") or key.replace("_", " ").title()).strip()
            raw_chance = tdef.get("chance_pct", 100)
            if isinstance(raw_chance, bool) or not isinstance(raw_chance, int) or not (1 <= raw_chance <= 100):
                raise ValueError(f"Table '{key}' invalid chance_pct: {raw_chance!r}")

            raw_entries = tdef.get("entries")
            if not isinstance(raw_entries, list) or not raw_entries:
                raise ValueError(f"Table '{key}' must define a non-empty 'entries' list.")

            entries = [cls._normalize_entry(ent, e_idx, key) for e_idx, ent in enumerate(raw_entries)]
            normalized_tables.append(
                {
                    "key": key,
                    "label": label,
                    "chance_pct": raw_chance,
                    "entries": entries,
                }
            )

        include_default = purpose in ("character_notes", "character_background")
        include_in_notes = bool(raw.get("include_in_notes", include_default))
        button_label = str(raw.get("button_label") or f"Roll {name}").strip()
        optional_flag = bool(raw.get("optional", purpose == "secondary_skill"))

        out: dict[str, Any] = {
            "id": tid,
            "name": name,
            "purpose": purpose,
            "description": str(raw.get("description") or "").strip(),
            "button_label": button_label,
            "include_in_notes": include_in_notes,
            "optional": optional_flag,
            "tables": normalized_tables,
        }
        if raw.get("source"):
            out["source"] = str(raw["source"])
        return out

    @classmethod
    def roll_entry(cls, table_def: dict[str, Any], rng: random.Random) -> str:
        """Pick an entry from a single normalized or raw sub-table respecting weights."""
        raw_entries = table_def.get("entries") or []
        if not raw_entries:
            return ""
        texts: list[str] = []
        weights: list[int] = []
        for idx, ent in enumerate(raw_entries):
            if isinstance(ent, str):
                texts.append(ent)
                weights.append(1)
            elif isinstance(ent, dict):
                texts.append(str(ent.get("text", "")))
                w = ent.get("weight", 1)
                weights.append(int(w) if isinstance(w, int) and not isinstance(w, bool) and w >= 1 else 1)
        if not texts:
            return ""
        picked = rng.choices(texts, weights=weights, k=1)[0]
        return cls.resolve_inline_dice(picked, rng)

    @classmethod
    def roll_entry_rich(cls, table_def: dict[str, Any], rng: random.Random) -> dict[str, Any] | None:
        """Pick an entry and preserve optional skill_bonus / mechanical_effect metadata."""
        raw_entries = table_def.get("entries") or []
        if not raw_entries:
            return None
        items: list[dict[str, Any]] = []
        weights: list[int] = []
        for ent in raw_entries:
            if isinstance(ent, str):
                items.append({"text": ent})
                weights.append(1)
            elif isinstance(ent, dict):
                items.append(ent)
                w = ent.get("weight", 1)
                weights.append(int(w) if isinstance(w, int) and not isinstance(w, bool) and w >= 1 else 1)
        if not items:
            return None
        picked = dict(rng.choices(items, weights=weights, k=1)[0])
        out: dict[str, Any] = {"text": cls.resolve_inline_dice(str(picked.get("text", "")), rng)}
        if picked.get("skill_bonus"):
            out["skill_bonus"] = str(picked["skill_bonus"])
        if isinstance(picked.get("mechanical_effect"), dict):
            out["mechanical_effect"] = dict(picked["mechanical_effect"])
        return out

    @classmethod
    def roll_table_set(cls, table_set: dict[str, Any], rng: random.Random) -> dict[str, Any]:
        """Roll every sub-table in a validated table set and return {key: rolled_value}."""
        results: dict[str, Any] = {}
        is_secondary = str(table_set.get("purpose") or "").strip().lower() == "secondary_skill"
        for tdef in table_set.get("tables", []):
            chance = int(tdef.get("chance_pct", 100))
            if chance < 100 and rng.randint(1, 100) > chance:
                continue
            if is_secondary:
                rich = cls.roll_entry_rich(tdef, rng)
                if rich and rich.get("text"):
                    if rich.get("skill_bonus") or rich.get("mechanical_effect"):
                        results[str(tdef["key"])] = rich
                    else:
                        results[str(tdef["key"])] = rich["text"]
            else:
                val = cls.roll_entry(tdef, rng)
                if val:
                    results[str(tdef["key"])] = val
        # Allow {{subtable_key}} cross-references if any rolled value references an earlier/sibling key
        for k, v in list(results.items()):
            if isinstance(v, str) and "{{" in v:
                for ref_k, ref_v in results.items():
                    if ref_k != k:
                        rep = ref_v.get("text", "") if isinstance(ref_v, dict) else str(ref_v)
                        v = v.replace(f"{{{{{ref_k}}}}}", rep)
                results[k] = v
            elif isinstance(v, dict) and "{{" in str(v.get("text", "")):
                txt = str(v["text"])
                for ref_k, ref_v in results.items():
                    if ref_k != k:
                        rep = ref_v.get("text", "") if isinstance(ref_v, dict) else str(ref_v)
                        txt = txt.replace(f"{{{{{ref_k}}}}}", rep)
                v["text"] = txt
        return results

    @classmethod
    def extract_secondary_skills(cls, table_set: dict[str, Any], rolled_data: dict[str, Any]) -> list[dict[str, Any]]:
        """Normalize rolled secondary-skill records into structured sheet/export dicts."""
        if not isinstance(rolled_data, dict) or not rolled_data:
            return []
        src_id = str(table_set.get("id") or "")
        src_name = str(table_set.get("name") or src_id.replace("_", " ").title())
        table_labels = {
            str(t.get("key", "")): str(t.get("label") or str(t.get("key", "")).replace("_", " ").title())
            for t in (table_set.get("tables") or [])
        }
        items: list[dict[str, Any]] = []
        seen: set[str] = set()
        for tdef in table_set.get("tables") or []:
            key = str(tdef.get("key", ""))
            val = rolled_data.get(key)
            if not val:
                continue
            seen.add(key)
            if isinstance(val, dict):
                txt = str(val.get("text") or "").strip()
                if not txt:
                    continue
                items.append(
                    {
                        "source_id": src_id,
                        "source_name": src_name,
                        "key": key,
                        "label": table_labels.get(key, key.replace("_", " ").title()),
                        "text": txt,
                        "skill_bonus": str(val.get("skill_bonus") or "").strip(),
                        "mechanical_effect": dict(val["mechanical_effect"]) if isinstance(val.get("mechanical_effect"), dict) else None,
                    }
                )
            else:
                txt = str(val).strip()
                if txt:
                    items.append(
                        {
                            "source_id": src_id,
                            "source_name": src_name,
                            "key": key,
                            "label": table_labels.get(key, key.replace("_", " ").title()),
                            "text": txt,
                            "skill_bonus": "",
                            "mechanical_effect": None,
                        }
                    )
        for key, val in rolled_data.items():
            if key in seen or not val:
                continue
            if isinstance(val, dict):
                txt = str(val.get("text") or "").strip()
                if not txt:
                    continue
                items.append(
                    {
                        "source_id": src_id,
                        "source_name": src_name,
                        "key": str(key),
                        "label": str(key).replace("_", " ").title(),
                        "text": txt,
                        "skill_bonus": str(val.get("skill_bonus") or "").strip(),
                        "mechanical_effect": dict(val["mechanical_effect"]) if isinstance(val.get("mechanical_effect"), dict) else None,
                    }
                )
            else:
                txt = str(val).strip()
                if txt:
                    items.append(
                        {
                            "source_id": src_id,
                            "source_name": src_name,
                            "key": str(key),
                            "label": str(key).replace("_", " ").title(),
                            "text": txt,
                            "skill_bonus": "",
                            "mechanical_effect": None,
                        }
                    )
        return items

    @classmethod
    def format_notes(cls, table_set: dict[str, Any], rolled_data: dict[str, Any]) -> list[str]:
        """Format rolled output into labeled display lines using table metadata."""
        if not isinstance(rolled_data, dict) or not rolled_data:
            return []
        lines: list[str] = []
        seen: set[str] = set()

        def _fmt_val(v: Any) -> str:
            if isinstance(v, dict):
                txt = str(v.get("text") or "").strip()
                sb = str(v.get("skill_bonus") or "").strip()
                if txt and sb:
                    return f"{txt} ({sb})"
                return txt
            return str(v)

        for tdef in table_set.get("tables", []):
            key = str(tdef.get("key", ""))
            label = str(tdef.get("label") or key.replace("_", " ").title())
            val = rolled_data.get(key)
            if val:
                txt = _fmt_val(val)
                if txt:
                    lines.append(f"{label}: {txt}")
                seen.add(key)
        # Preserve any extra legacy keys stored on older characters
        for key, val in rolled_data.items():
            if key not in seen and val:
                txt = _fmt_val(val)
                if txt:
                    lines.append(f"{str(key).replace('_', ' ').title()}: {txt}")
        return lines


def build_table_set_plugin_hooks(
    table_set: dict[str, Any],
) -> tuple[Callable[[random.Random], dict[str, Any]], Callable[[dict[str, Any], random.Random], list[str]]]:
    """Build (roller_fn, note_hook_fn) callbacks backed by RandomTableHandler."""
    validated = RandomTableHandler.validate_table_set(table_set)
    table_id = validated["id"]
    is_secondary = str(validated.get("purpose") or "").strip().lower() == "secondary_skill"

    def _roller(rng: random.Random) -> dict[str, Any]:
        return RandomTableHandler.roll_table_set(validated, rng)

    def _note_hook(character: dict[str, Any], _rng: random.Random) -> list[str]:
        if is_secondary:
            return []
        rolled = (character.get("plugin_data") or {}).get(table_id)
        if not isinstance(rolled, dict) or not rolled:
            return []
        return RandomTableHandler.format_notes(validated, rolled)

    return _roller, _note_hook

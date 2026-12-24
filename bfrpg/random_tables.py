"""Extensible JSON-driven random table handler for character backgrounds and general tables."""

from __future__ import annotations

import random
import re
from typing import Any, Callable

SAFE_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
INLINE_DICE_RE = re.compile(r"\[\[(\d+)d(\d+)([+-]\d+)?\]\]")
RANGE_RE = re.compile(r"^\s*(\d+)\s*[-–]\s*(\d+)\s*$")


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

        out: dict[str, Any] = {
            "id": tid,
            "name": name,
            "purpose": purpose,
            "description": str(raw.get("description") or "").strip(),
            "button_label": button_label,
            "include_in_notes": include_in_notes,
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
    def roll_table_set(cls, table_set: dict[str, Any], rng: random.Random) -> dict[str, Any]:
        """Roll every sub-table in a validated table set and return {key: rolled_value}."""
        results: dict[str, Any] = {}
        for tdef in table_set.get("tables", []):
            chance = int(tdef.get("chance_pct", 100))
            if chance < 100 and rng.randint(1, 100) > chance:
                continue
            val = cls.roll_entry(tdef, rng)
            if val:
                results[str(tdef["key"])] = val
        # Allow {{subtable_key}} cross-references if any rolled value references an earlier/sibling key
        for k, v in list(results.items()):
            if isinstance(v, str) and "{{" in v:
                for ref_k, ref_v in results.items():
                    if ref_k != k:
                        v = v.replace(f"{{{{{ref_k}}}}}", str(ref_v))
                results[k] = v
        return results

    @classmethod
    def format_notes(cls, table_set: dict[str, Any], rolled_data: dict[str, Any]) -> list[str]:
        """Format rolled output into labeled display lines using table metadata."""
        if not isinstance(rolled_data, dict) or not rolled_data:
            return []
        lines: list[str] = []
        seen: set[str] = set()
        for tdef in table_set.get("tables", []):
            key = str(tdef.get("key", ""))
            label = str(tdef.get("label") or key.replace("_", " ").title())
            val = rolled_data.get(key)
            if val:
                lines.append(f"{label}: {val}")
                seen.add(key)
        # Preserve any extra legacy keys stored on older characters
        for key, val in rolled_data.items():
            if key not in seen and val:
                lines.append(f"{str(key).replace('_', ' ').title()}: {val}")
        return lines


def build_table_set_plugin_hooks(
    table_set: dict[str, Any],
) -> tuple[Callable[[random.Random], dict[str, Any]], Callable[[dict[str, Any], random.Random], list[str]]]:
    """Build (roller_fn, note_hook_fn) callbacks backed by RandomTableHandler."""
    validated = RandomTableHandler.validate_table_set(table_set)
    table_id = validated["id"]

    def _roller(rng: random.Random) -> dict[str, Any]:
        return RandomTableHandler.roll_table_set(validated, rng)

    def _note_hook(character: dict[str, Any], _rng: random.Random) -> list[str]:
        rolled = (character.get("plugin_data") or {}).get(table_id)
        if not isinstance(rolled, dict) or not rolled:
            return []
        return RandomTableHandler.format_notes(validated, rolled)

    return _roller, _note_hook

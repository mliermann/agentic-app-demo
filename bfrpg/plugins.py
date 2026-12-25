"""Plugin discovery, generic JSON plugin factory, and safe hot-loading for Basic Fantasy Folio."""

from __future__ import annotations

import importlib.util
import inspect
import json
import random
import re
from pathlib import Path
from typing import Any, Callable

from .random_tables import RandomTableHandler, build_table_set_plugin_hooks

SAFE_PLUGIN_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
LEVEL_RANGE_RE = re.compile(r"^\s*(\d+)\s*(?:[-–]\s*(\d+))?\s*$")
VALID_ARMOR_CATEGORIES = {"none", "leather", "metal"}
ABILITY_ABBRS = {"STR", "INT", "WIS", "DEX", "CON", "CHA"}


def validate_cantrip_slots_def(raw: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Validate and expand cantrip_slots.json into {spell_type_or_default: {level_str: slot_count}}."""
    if not isinstance(raw, dict):
        raise ValueError("cantrip_slots.json must be a JSON object.")

    def _expand_tier_map(tier_map: Any, label: str) -> dict[str, int]:
        if tier_map is None:
            return {}
        if not isinstance(tier_map, dict):
            raise ValueError(f"cantrip_slots.json '{label}' must be a JSON object.")
        out: dict[str, int] = {}
        for k, v in tier_map.items():
            if isinstance(v, bool) or not isinstance(v, int) or not (0 <= v <= 10):
                raise ValueError(f"cantrip_slots.json '{label}.{k}' must be an integer 0..10.")
            m = LEVEL_RANGE_RE.match(str(k))
            if not m:
                raise ValueError(f"cantrip_slots.json invalid level/range key '{k}' in '{label}'.")
            lo = int(m.group(1))
            hi = int(m.group(2)) if m.group(2) is not None else lo
            if lo < 1 or hi > 20 or hi < lo:
                raise ValueError(f"cantrip_slots.json level range '{k}' in '{label}' must be within 1..20.")
            for lv in range(lo, hi + 1):
                out[str(lv)] = v
        return out

    result: dict[str, dict[str, int]] = {}
    if "default_by_level" in raw and raw["default_by_level"] is not None:
        exp = _expand_tier_map(raw["default_by_level"], "default_by_level")
        if exp:
            result["default"] = exp
    if "by_spell_type" in raw and raw["by_spell_type"] is not None:
        by_st = raw["by_spell_type"]
        if not isinstance(by_st, dict):
            raise ValueError("cantrip_slots.json 'by_spell_type' must be a JSON object.")
        for st, tiers in by_st.items():
            st_key = str(st).strip().lower()
            if not SAFE_PLUGIN_ID_RE.match(st_key):
                raise ValueError(f"cantrip_slots.json invalid spell_type key '{st}'.")
            exp = _expand_tier_map(tiers, f"by_spell_type.{st_key}")
            if exp:
                result[st_key] = exp
    return result


def validate_quasi_class_def(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a declarative quasi-class overlay JSON object."""
    if not isinstance(data, dict):
        raise ValueError("Quasi-class definition must be a JSON object.")
    raw_id = str(data.get("id") or "").strip().lower()
    if not raw_id or not SAFE_PLUGIN_ID_RE.match(raw_id):
        raise ValueError(f"Invalid quasi-class 'id': {data.get('id')!r}.")
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError(f"Quasi-class '{raw_id}' missing required 'name'.")

    raw_surcharge = data.get("xp_surcharge_pct", 0)
    if isinstance(raw_surcharge, bool) or not isinstance(raw_surcharge, int) or not (0 <= raw_surcharge <= 100):
        raise ValueError(
            f"Quasi-class '{raw_id}' invalid 'xp_surcharge_pct': {raw_surcharge!r} (expected integer 0..100)."
        )

    def _str_list(field: str, *, lower: bool = True) -> list[str]:
        raw = data.get(field, [])
        if raw is None:
            return []
        if not isinstance(raw, list):
            raise ValueError(f"Quasi-class '{raw_id}' field '{field}' must be a JSON array.")
        out: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, str):
                raise ValueError(f"Quasi-class '{raw_id}' field '{field}' entries must be strings.")
            clean = item.strip()
            if lower:
                clean = clean.lower()
            key = clean.casefold()
            if clean and key not in seen:
                out.append(clean)
                seen.add(key)
        return out

    def _ability_bounds(field: str) -> dict[str, int]:
        raw = data.get(field, {})
        if raw is None:
            return {}
        if not isinstance(raw, dict):
            raise ValueError(f"Quasi-class '{raw_id}' field '{field}' must be a JSON object.")
        out: dict[str, int] = {}
        for k, v in raw.items():
            ab = str(k).strip().upper()
            if ab not in ABILITY_ABBRS:
                raise ValueError(f"Quasi-class '{raw_id}' field '{field}' unknown ability '{k}'.")
            if isinstance(v, bool) or not isinstance(v, int) or not (3 <= v <= 18):
                raise ValueError(f"Quasi-class '{raw_id}' field '{field}.{ab}' must be an integer 3..18.")
            out[ab] = v
        return out

    allowed_base_classes = _str_list("allowed_base_classes", lower=True)
    bonus_weapons = _str_list("bonus_weapons", lower=True)
    armor_additions = _str_list("allowed_armor_additions", lower=True)
    for cat in armor_additions:
        if cat not in VALID_ARMOR_CATEGORIES:
            raise ValueError(
                f"Quasi-class '{raw_id}' invalid armor category '{cat}' in 'allowed_armor_additions'."
            )
    features = _str_list("features", lower=False)
    ability_min = _ability_bounds("ability_min")
    ability_max = _ability_bounds("ability_max")

    raw_override = data.get("equipment_restrictions_override", {})
    if raw_override is None:
        raw_override = {}
    if not isinstance(raw_override, dict):
        raise ValueError(f"Quasi-class '{raw_id}' field 'equipment_restrictions_override' must be a JSON object.")
    allow_shield = raw_override.get("allow_shield")
    if allow_shield is not None and not isinstance(allow_shield, bool):
        raise ValueError(
            f"Quasi-class '{raw_id}' field 'equipment_restrictions_override.allow_shield' must be boolean or null."
        )
    ignore_wr = raw_override.get("ignore_weapon_restriction_for_bonus", True)
    if not isinstance(ignore_wr, bool):
        raise ValueError(
            f"Quasi-class '{raw_id}' field 'equipment_restrictions_override.ignore_weapon_restriction_for_bonus' must be boolean."
        )

    normalized: dict[str, Any] = {
        "id": raw_id,
        "name": name,
        "source": str(data.get("source") or "").strip(),
        "description": str(data.get("description") or "").strip(),
        "allowed_base_classes": allowed_base_classes,
        "ability_min": ability_min,
        "ability_max": ability_max,
        "xp_surcharge_pct": raw_surcharge,
        "bonus_weapons": bonus_weapons,
        "allowed_armor_additions": armor_additions,
        "equipment_restrictions_override": {
            "allow_shield": allow_shield,
            "ignore_weapon_restriction_for_bonus": ignore_wr,
        },
        "features": features,
    }
    return normalized


class PluginRegistry:
    """Collects extensions registered by enabled JSON plugin bundles and Python plugins."""

    def __init__(self) -> None:
        self.races: dict[str, dict[str, Any]] = {}
        self.classes: dict[str, dict[str, Any]] = {}
        self.quasi_classes: dict[str, dict[str, Any]] = {}
        self.encounters: dict[str, dict[str, Any]] = {}
        self.hit_dice_overrides: dict[str, tuple[int, str]] = {}
        self.starter_packs: dict[str, dict[str, Any]] = {}
        self.extra_gear: list[dict[str, Any]] = []
        self.extra_weapons: list[dict[str, Any]] = []
        self.spells: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self.cantrip_slot_rules: dict[str, dict[str, int]] = {}
        self.random_tables: dict[str, dict[str, Any]] = {}
        self.background_rollers: list[dict[str, Any]] = []
        self.note_hooks: list[tuple[str, Callable[..., list[str]]]] = []
        self.roll_methods: list[dict[str, Any]] = []

    def register_race(self, race: dict[str, Any]) -> None:
        if isinstance(race, dict) and race.get("id") and race.get("name"):
            self.races[str(race["id"])] = dict(race)

    def register_class(self, cls_data: dict[str, Any]) -> None:
        if isinstance(cls_data, dict) and cls_data.get("id") and cls_data.get("name"):
            self.classes[str(cls_data["id"])] = dict(cls_data)

    def register_quasi_class(self, qc_data: dict[str, Any]) -> None:
        validated = validate_quasi_class_def(qc_data)
        self.quasi_classes[validated["id"]] = validated

    def register_encounter(self, encounter: dict[str, Any]) -> None:
        if isinstance(encounter, dict) and encounter.get("id") and encounter.get("name"):
            self.encounters[str(encounter["id"])] = dict(encounter)

    def register_hit_dice_override(self, class_id: str, hit_die: int, source: str = "Plugin") -> None:
        cid = str(class_id).strip().lower()
        try:
            hd = int(hit_die)
        except (TypeError, ValueError):
            return
        if cid and 4 <= hd <= 20:
            self.hit_dice_overrides[cid] = (hd, str(source))

    def register_starter_pack(self, class_id: str, pack: dict[str, Any]) -> None:
        if isinstance(pack, dict):
            self.starter_packs[str(class_id)] = dict(pack)

    def register_spells(self, spell_type: str, level: int | str, spells: list[dict[str, Any]]) -> None:
        st = str(spell_type)
        lv = str(level)
        self.spells.setdefault(st, {})[lv] = [dict(sp) for sp in spells if isinstance(sp, dict)]

    def register_cantrip_slots(self, spell_type: str, level_map: dict[str, int]) -> None:
        st = str(spell_type).strip().lower()
        target = self.cantrip_slot_rules.setdefault(st, {})
        for lv, cnt in level_map.items():
            target[str(lv)] = int(cnt)

    def register_weapon(self, weapon: dict[str, Any]) -> None:
        if isinstance(weapon, dict) and weapon.get("id") and weapon.get("name"):
            self.extra_weapons.append(dict(weapon))

    def register_gear(self, item: dict[str, Any]) -> None:
        if isinstance(item, dict) and item.get("id") and item.get("name"):
            self.extra_gear.append(dict(item))

    def register_background_roller(
        self,
        plugin_id: str,
        label: str,
        fn: Callable[..., dict[str, Any]],
        *,
        optional: bool = False,
        opt_in_label: str = "",
        clear_label: str = "",
        eligible_fn: Callable[..., bool] | None = None,
    ) -> None:
        self.background_rollers.append(
            {
                "plugin_id": plugin_id,
                "label": label,
                "fn": fn,
                "optional": bool(optional),
                "opt_in_label": str(opt_in_label or label),
                "clear_label": str(clear_label or "Clear"),
                "eligible_fn": eligible_fn,
            }
        )

    def register_note_hook(self, plugin_id: str, fn: Callable[..., list[str]]) -> None:
        self.note_hooks.append((plugin_id, fn))

    def register_random_table(self, table_set: dict[str, Any]) -> None:
        validated = RandomTableHandler.validate_table_set(table_set)
        tid = validated["id"]
        self.random_tables[tid] = validated
        is_secondary = str(validated.get("purpose") or "").strip().lower() == "secondary_skill"
        if validated.get("include_in_notes") or is_secondary:
            roller_fn, note_hook_fn = build_table_set_plugin_hooks(validated)
            self.background_rollers = [br for br in self.background_rollers if br.get("plugin_id") != tid]
            self.note_hooks = [nh for nh in self.note_hooks if nh[0] != tid]
            elig_fn = (lambda c, _g: int(c.get("level", 1)) > 0) if is_secondary else None
            self.register_background_roller(
                tid,
                validated.get("button_label") or f"Roll {validated['name']}",
                roller_fn,
                optional=bool(validated.get("optional", is_secondary)),
                opt_in_label=f"Include {validated['name']}" if is_secondary else "",
                clear_label="Clear" if is_secondary else "Clear",
                eligible_fn=elig_fn,
            )
            if not is_secondary:
                self.register_note_hook(tid, note_hook_fn)

    def register_roll_method(self, method: dict[str, Any]) -> None:
        if isinstance(method, dict) and method.get("id") and method.get("label"):
            self.roll_methods.append(dict(method))


def _positional_param_count(fn: Callable[..., Any]) -> int | None:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 1
    count = 0
    for param in sig.parameters.values():
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            return None
        if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            count += 1
    return count


def invoke_background_roller(
    fn: Callable[..., dict[str, Any]],
    rng: random.Random,
    character: dict[str, Any] | None = None,
    game: Any = None,
) -> dict[str, Any]:
    """Invoke a plugin background roller, passing (character, game) when accepted."""
    n = _positional_param_count(fn)
    if n is None or n >= 3:
        return fn(rng, character, game)
    if n == 2:
        return fn(rng, character)
    return fn(rng)


def invoke_note_hook(
    fn: Callable[..., list[str]],
    character: dict[str, Any],
    rng: random.Random,
    game: Any = None,
) -> list[str]:
    """Invoke a plugin note hook, passing game when accepted."""
    n = _positional_param_count(fn)
    if n is None or n >= 3:
        return fn(character, rng, game)
    return fn(character, rng)


def is_roller_eligible(
    roller: dict[str, Any],
    character: dict[str, Any] | None,
    game: Any = None,
) -> bool:
    """Return True if a background roller applies to the given character/class."""
    elig = roller.get("eligible_fn")
    if not callable(elig) or character is None:
        return True
    n = _positional_param_count(elig)
    try:
        if n is None or n >= 2:
            return bool(elig(character, game))
        return bool(elig(character))
    except Exception:
        return False


class JsonSupplementPlugin:
    """Runtime plugin instance synthesized from a declarative JSON plugin bundle."""

    def __init__(
        self,
        info: dict[str, Any],
        races: list[dict[str, Any]],
        classes: list[dict[str, Any]],
        spells: dict[str, dict[str, list[dict[str, Any]]]],
        starter_packs: dict[str, dict[str, Any]],
        weapons: list[dict[str, Any]],
        gear: list[dict[str, Any]],
        roll_methods: list[dict[str, Any]],
        encounters: list[dict[str, Any]] | None = None,
        hit_dice_overrides: dict[str, int] | None = None,
        random_tables: list[dict[str, Any]] | None = None,
        quasi_classes: list[dict[str, Any]] | None = None,
        cantrip_slots: dict[str, dict[str, int]] | None = None,
    ) -> None:
        self.info = info
        self.races = races
        self.classes = classes
        self.quasi_classes = quasi_classes or []
        self.encounters = encounters or []
        self.hit_dice_overrides = hit_dice_overrides or {}
        self.random_tables = random_tables or []
        self.spells = spells
        self.cantrip_slots = cantrip_slots or {}
        self.starter_packs = starter_packs
        self.weapons = weapons
        self.gear = gear
        self.roll_methods = roll_methods

    def provides_summary(self) -> str:
        parts: list[str] = []
        if self.races:
            parts.append(f"{len(self.races)} race{'s' if len(self.races) != 1 else ''}")
        if self.classes:
            parts.append(f"{len(self.classes)} class{'es' if len(self.classes) != 1 else ''}")
        if self.quasi_classes:
            n_qc = len(self.quasi_classes)
            parts.append(f"{n_qc} quasi-class{'es' if n_qc != 1 else ''}")
        if self.encounters:
            parts.append(f"{len(self.encounters)} encounter{'s' if len(self.encounters) != 1 else ''}")
        if self.random_tables:
            n_rt = len(self.random_tables)
            parts.append(f"{n_rt} random table set{'s' if n_rt != 1 else ''}")
        if self.hit_dice_overrides:
            parts.append(f"{len(self.hit_dice_overrides)} HD overrides")
        if self.spells:
            n_books = len(self.spells)
            parts.append(f"{n_books} spell list{'s' if n_books != 1 else ''}")
        if self.cantrip_slots:
            parts.append("0-level cantrip slots")
        if self.starter_packs:
            parts.append(f"{len(self.starter_packs)} pack{'s' if len(self.starter_packs) != 1 else ''}")
        if self.weapons:
            parts.append(f"{len(self.weapons)} weapon{'s' if len(self.weapons) != 1 else ''}")
        if self.gear:
            parts.append(f"{len(self.gear)} gear item{'s' if len(self.gear) != 1 else ''}")
        if self.roll_methods:
            parts.append(f"{len(self.roll_methods)} roll method{'s' if len(self.roll_methods) != 1 else ''}")
        return ", ".join(parts) if parts else "No content"

    def register(self, registry: PluginRegistry) -> None:
        """Register every declared entity into the central PluginRegistry."""
        default_source = f"Plugin: {self.info.get('name', self.info.get('id', 'JSON Plugin'))}"
        for race in self.races:
            item = dict(race)
            item.setdefault("source", default_source)
            registry.register_race(item)
        for cls_data in self.classes:
            item = dict(cls_data)
            item.setdefault("source", default_source)
            registry.register_class(item)
        for qc_data in self.quasi_classes:
            item = dict(qc_data)
            if not item.get("source"):
                item["source"] = default_source
            registry.register_quasi_class(item)
        for encounter in self.encounters:
            item = dict(encounter)
            item.setdefault("source", default_source)
            registry.register_encounter(item)
        for table_set in self.random_tables:
            item = dict(table_set)
            item.setdefault("source", default_source)
            registry.register_random_table(item)
        for class_id, hd in self.hit_dice_overrides.items():
            registry.register_hit_dice_override(class_id, hd, source=default_source)
        for spell_type, levels_map in self.spells.items():
            if not isinstance(levels_map, dict):
                continue
            for level, spell_list in levels_map.items():
                if isinstance(spell_list, list):
                    registry.register_spells(spell_type, level, spell_list)
        for spell_type, level_map in self.cantrip_slots.items():
            if isinstance(level_map, dict):
                registry.register_cantrip_slots(spell_type, level_map)
        for class_id, pack in self.starter_packs.items():
            registry.register_starter_pack(class_id, pack)
        for weapon in self.weapons:
            registry.register_weapon(weapon)
        for item in self.gear:
            registry.register_gear(item)
        for method in self.roll_methods:
            registry.register_roll_method(method)


class JsonPluginFactory:
    """Generic factory that reads a directory of JSON files and produces a JsonSupplementPlugin.

    Expected directory layout inside ``plugins/<plugin_id>/``:
      - ``plugin.json``               (required manifest: id, name, version, description, author)
      - ``races/*.json``              (optional race definitions, same schema as data/races/*.json)
      - ``classes/*.json``            (optional class definitions, same schema as data/classes/*.json)
      - ``quasi_classes/*.json``      (optional declarative quasi-class archetype overlays)
      - ``encounters/*.json``         (optional encounter definitions, same schema as data/encounters/*.json)
      - ``random_tables/*.json``      (optional extensible random table sets for backgrounds or general use)
      - ``random_tables.json``        (optional JSON array of random table sets)
      - ``hit_dice_overrides.json``   (optional {class_id: hit_die_int} overrides)
      - ``spells.json``               (optional {spell_type: {level: [spell_dicts]}})
      - ``starter_packs.json``  (optional {class_id: pack_dict})
      - ``weapons.json``        (optional [weapon_dicts])
      - ``gear.json``           (optional [gear_dicts])
      - ``roll_methods.json``   (optional [roll_method_dicts])
    """

    @staticmethod
    def _read_json_file(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _safe_child(bundle_dir: Path, *parts: str) -> Path:
        target = bundle_dir.joinpath(*parts).resolve()
        base = bundle_dir.resolve()
        if base not in target.parents and target != base:
            raise ValueError(f"Unsafe path outside plugin bundle: {target}")
        return target

    @classmethod
    def _load_entity_dir(
        cls, bundle_dir: Path, subdir: str, kind: str
    ) -> list[dict[str, Any]]:
        folder = cls._safe_child(bundle_dir, subdir)
        if not folder.exists() or not folder.is_dir():
            return []
        entities: list[dict[str, Any]] = []
        for json_file in sorted(folder.glob("*.json")):
            if json_file.name.startswith("_"):
                continue
            resolved = json_file.resolve()
            if folder.resolve() not in resolved.parents:
                continue
            data = cls._read_json_file(resolved)
            if not isinstance(data, dict):
                raise ValueError(f"{subdir}/{json_file.name} must contain a JSON object.")
            if not data.get("id") or not data.get("name"):
                raise ValueError(f"{subdir}/{json_file.name} missing required 'id' or 'name'.")
            if kind == "class":
                levels = data.get("levels")
                if not isinstance(levels, dict) or not levels:
                    raise ValueError(f"{subdir}/{json_file.name} must define a non-empty 'levels' object.")
            if kind == "random_table":
                data = RandomTableHandler.validate_table_set(data)
            if kind == "quasi_class":
                data = validate_quasi_class_def(data)
            entities.append(data)
        return entities

    @classmethod
    def from_directory(cls, bundle_dir: Path) -> JsonSupplementPlugin:
        """Instantiate a JsonSupplementPlugin from a plugin bundle directory."""
        manifest_path = cls._safe_child(bundle_dir, "plugin.json")
        if not manifest_path.exists():
            raise FileNotFoundError(f"Missing plugin.json in {bundle_dir.name}")

        raw_manifest = cls._read_json_file(manifest_path)
        if not isinstance(raw_manifest, dict):
            raise ValueError("plugin.json must contain a JSON object.")

        default_id = bundle_dir.name
        plugin_id = str(raw_manifest.get("id") or default_id).strip()
        if not SAFE_PLUGIN_ID_RE.match(plugin_id):
            raise ValueError(f"Invalid plugin id '{plugin_id}' in {bundle_dir.name}/plugin.json.")

        info: dict[str, Any] = {
            "id": plugin_id,
            "name": str(raw_manifest.get("name") or plugin_id.replace("_", " ").title()),
            "version": str(raw_manifest.get("version") or "1.0"),
            "description": str(raw_manifest.get("description") or ""),
            "author": str(raw_manifest.get("author") or "Custom"),
        }

        races = cls._load_entity_dir(bundle_dir, "races", "race")
        classes = cls._load_entity_dir(bundle_dir, "classes", "class")
        quasi_classes = cls._load_entity_dir(bundle_dir, "quasi_classes", "quasi_class")
        encounters = cls._load_entity_dir(bundle_dir, "encounters", "encounter")
        random_tables = cls._load_entity_dir(bundle_dir, "random_tables", "random_table")

        rt_list_path = cls._safe_child(bundle_dir, "random_tables.json")
        if rt_list_path.exists():
            raw_rt = cls._read_json_file(rt_list_path)
            if not isinstance(raw_rt, list):
                raise ValueError("random_tables.json must contain a JSON array of table set objects.")
            for item in raw_rt:
                random_tables.append(RandomTableHandler.validate_table_set(item))

        spells: dict[str, dict[str, list[dict[str, Any]]]] = {}
        spells_path = cls._safe_child(bundle_dir, "spells.json")
        if spells_path.exists():
            raw_spells = cls._read_json_file(spells_path)
            if not isinstance(raw_spells, dict):
                raise ValueError("spells.json must contain an object keyed by spell_type.")
            spells = raw_spells

        cantrip_slots: dict[str, dict[str, int]] = {}
        cs_path = cls._safe_child(bundle_dir, "cantrip_slots.json")
        if cs_path.exists():
            cantrip_slots = validate_cantrip_slots_def(cls._read_json_file(cs_path))

        starter_packs: dict[str, dict[str, Any]] = {}
        packs_path = cls._safe_child(bundle_dir, "starter_packs.json")
        if packs_path.exists():
            raw_packs = cls._read_json_file(packs_path)
            if not isinstance(raw_packs, dict):
                raise ValueError("starter_packs.json must contain an object keyed by class_id.")
            starter_packs = raw_packs

        weapons: list[dict[str, Any]] = []
        weapons_path = cls._safe_child(bundle_dir, "weapons.json")
        if weapons_path.exists():
            raw_weapons = cls._read_json_file(weapons_path)
            if not isinstance(raw_weapons, list):
                raise ValueError("weapons.json must contain a JSON array.")
            weapons = raw_weapons

        gear: list[dict[str, Any]] = []
        gear_path = cls._safe_child(bundle_dir, "gear.json")
        if gear_path.exists():
            raw_gear = cls._read_json_file(gear_path)
            if not isinstance(raw_gear, list):
                raise ValueError("gear.json must contain a JSON array.")
            gear = raw_gear

        roll_methods: list[dict[str, Any]] = []
        rm_path = cls._safe_child(bundle_dir, "roll_methods.json")
        if rm_path.exists():
            raw_rm = cls._read_json_file(rm_path)
            if not isinstance(raw_rm, list):
                raise ValueError("roll_methods.json must contain a JSON array.")
            roll_methods = raw_rm

        hit_dice_overrides: dict[str, int] = {}
        hd_path = cls._safe_child(bundle_dir, "hit_dice_overrides.json")
        if hd_path.exists():
            raw_hd = cls._read_json_file(hd_path)
            if not isinstance(raw_hd, dict):
                raise ValueError("hit_dice_overrides.json must contain an object mapping class_id to hit die integer.")
            for cid, val in raw_hd.items():
                if not isinstance(val, int) or isinstance(val, bool) or not (4 <= val <= 20):
                    raise ValueError(f"hit_dice_overrides.json invalid hit die for '{cid}': {val!r}")
                hit_dice_overrides[str(cid).strip().lower()] = val

        return JsonSupplementPlugin(
            info=info,
            races=races,
            classes=classes,
            spells=spells,
            starter_packs=starter_packs,
            weapons=weapons,
            gear=gear,
            roll_methods=roll_methods,
            encounters=encounters,
            hit_dice_overrides=hit_dice_overrides,
            random_tables=random_tables,
            quasi_classes=quasi_classes,
            cantrip_slots=cantrip_slots,
        )


def read_enabled_plugins(config_path: Path) -> set[str]:
    if not config_path.exists():
        return set()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        return {str(pid) for pid in data.get("enabled_plugins", [])}
    except Exception:
        return set()


def write_enabled_plugins(config_path: Path, enabled: set[str]) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"enabled_plugins": sorted(enabled)}
    config_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def discover_and_load_plugins(
    plugins_dir: Path, config_path: Path
) -> tuple[list[dict[str, Any]], PluginRegistry]:
    """Discover both JSON plugin bundles (plugins/<id>/plugin.json) and Python plugins (plugins/*.py)."""
    enabled = read_enabled_plugins(config_path)
    registry = PluginRegistry()
    discovered: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    if not plugins_dir.exists():
        return discovered, registry

    # 1. Declarative JSON plugin bundles instantiated via JsonPluginFactory
    for entry in sorted(plugins_dir.iterdir()):
        if not entry.is_dir() or entry.name.startswith("_") or entry.name.startswith("."):
            continue
        manifest = entry / "plugin.json"
        if not manifest.exists():
            continue

        dir_id = entry.name
        meta: dict[str, Any] = {
            "id": dir_id,
            "name": dir_id.replace("_", " ").title(),
            "version": "1.0",
            "description": "",
            "author": "Custom",
            "file": f"{entry.name}/plugin.json",
            "kind": "JSON Bundle",
            "provides": "",
            "enabled": dir_id in enabled,
            "error": None,
        }
        try:
            plugin = JsonPluginFactory.from_directory(entry)
            meta.update(plugin.info)
            meta["provides"] = plugin.provides_summary()
            meta["enabled"] = meta["id"] in enabled or dir_id in enabled
            if meta["enabled"]:
                plugin.register(registry)
        except Exception as exc:
            meta["error"] = f"{type(exc).__name__}: {exc}"
        seen_ids.add(meta["id"])
        discovered.append(meta)

    # 2. Behavioral Python plugins (for procedural hooks, custom dice rollers, etc.)
    for path in sorted(plugins_dir.glob("*.py")):
        if path.name.startswith("_"):
            continue
        plugin_id = path.stem
        meta = {
            "id": plugin_id,
            "name": plugin_id.replace("_", " ").title(),
            "version": "1.0",
            "description": "",
            "author": "Custom",
            "file": path.name,
            "kind": "Python Hook",
            "provides": "Hooks",
            "enabled": plugin_id in enabled,
            "error": None,
        }
        try:
            spec = importlib.util.spec_from_file_location(f"bfrpg_plugin_{plugin_id}", path)
            if spec is None or spec.loader is None:
                raise RuntimeError("Could not build module spec")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            info = getattr(module, "PLUGIN_INFO", None)
            if isinstance(info, dict):
                meta["id"] = str(info.get("id", plugin_id))
                meta["name"] = str(info.get("name", meta["name"]))
                meta["version"] = str(info.get("version", meta["version"]))
                meta["description"] = str(info.get("description", ""))
                meta["author"] = str(info.get("author", "Custom"))
                if info.get("provides"):
                    meta["provides"] = str(info["provides"])
                meta["enabled"] = meta["id"] in enabled or plugin_id in enabled

            if meta["id"] in seen_ids:
                continue
            if meta["enabled"]:
                register_fn = getattr(module, "register", None)
                if callable(register_fn):
                    register_fn(registry)
        except Exception as exc:
            meta["error"] = f"{type(exc).__name__}: {exc}"
        discovered.append(meta)

    return discovered, registry

"""Thread-safe loader for JSON rules, races, classes, equipment, spells, encounters, and plugins."""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from .plugins import PluginRegistry, discover_and_load_plugins, validate_quasi_class_def
from .random_tables import RandomTableHandler

SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")


class GameData:
    """In-memory snapshot of all BFRPG rules, JSON definitions, and active plugins."""

    def __init__(
        self,
        root_dir: Path,
        data_dir: Path | None = None,
        plugins_dir: Path | None = None,
        storage_dir: Path | None = None,
        plugins_config: Path | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.root_dir = Path(root_dir)

        env_data = os.environ.get("BFRPG_DATA_DIR")
        env_plugins = os.environ.get("BFRPG_PLUGINS_DIR")
        env_storage = os.environ.get("BFRPG_STORAGE_DIR")
        env_plugins_cfg = os.environ.get("BFRPG_PLUGINS_CONFIG")

        self.data_dir = Path(data_dir or env_data or (self.root_dir / "data"))
        self.plugins_dir = Path(plugins_dir or env_plugins or (self.root_dir / "plugins"))
        self.storage_dir = Path(storage_dir or env_storage or self.data_dir)

        # Base (potentially ConfigMap read-only) JSON directories
        self.races_dir = self.data_dir / "races"
        self.classes_dir = self.data_dir / "classes"
        self.encounters_dir = self.data_dir / "encounters"
        self.random_tables_dir = self.data_dir / "random_tables"

        # Writable overlay directories for user-added JSON definitions
        if self.storage_dir.resolve() != self.data_dir.resolve():
            self.custom_data_dir = self.storage_dir / "custom_data"
            self.custom_races_dir = self.custom_data_dir / "races"
            self.custom_classes_dir = self.custom_data_dir / "classes"
            self.custom_encounters_dir = self.custom_data_dir / "encounters"
            self.custom_random_tables_dir = self.custom_data_dir / "random_tables"
            self.custom_quasi_classes_dir = self.custom_data_dir / "quasi_classes"
        else:
            self.custom_data_dir = self.data_dir
            self.custom_races_dir = self.races_dir
            self.custom_classes_dir = self.classes_dir
            self.custom_encounters_dir = self.encounters_dir
            self.custom_random_tables_dir = self.random_tables_dir
            self.custom_quasi_classes_dir = self.data_dir / "quasi_classes"

        if plugins_config is not None:
            self.plugins_config = Path(plugins_config)
        elif env_plugins_cfg:
            self.plugins_config = Path(env_plugins_cfg)
        elif self.storage_dir.resolve() != self.data_dir.resolve():
            self.plugins_config = self.storage_dir / "plugins_config.json"
            seed_cfg = self.data_dir / "plugins_config.json"
            if not self.plugins_config.exists() and seed_cfg.exists():
                try:
                    self.plugins_config.parent.mkdir(parents=True, exist_ok=True)
                    self.plugins_config.write_text(seed_cfg.read_text(encoding="utf-8"), encoding="utf-8")
                except OSError:
                    self.plugins_config = seed_cfg
        else:
            self.plugins_config = self.data_dir / "plugins_config.json"

        self.rules: dict[str, Any] = {}
        self.equipment: dict[str, Any] = {}
        self.spells: dict[str, Any] = {}
        self.cantrip_slot_rules: dict[str, dict[str, int]] = {}
        self.names: dict[str, Any] = {}
        self.magic_items: dict[str, Any] = {}
        self.races: dict[str, dict[str, Any]] = {}
        self.classes: dict[str, dict[str, Any]] = {}
        self.quasi_classes: dict[str, dict[str, Any]] = {}
        self.encounters: dict[str, dict[str, Any]] = {}
        self.random_tables: dict[str, dict[str, Any]] = {}
        self.race_files: dict[str, str] = {}
        self.class_files: dict[str, str] = {}
        self.quasi_class_files: dict[str, str] = {}
        self.encounter_files: dict[str, str] = {}
        self.random_table_files: dict[str, str] = {}
        self.plugins_meta: list[dict[str, Any]] = []
        self.registry: PluginRegistry = PluginRegistry()
        self.active_hit_dice_source: str | None = None
        self.load_errors: list[str] = []

        self.reload()

    def _load_entity_folder(
        self,
        folder: Path,
        target: dict[str, dict[str, Any]],
        file_map: dict[str, str],
        kind_label: str,
        default_prefix: str,
    ) -> None:
        if not folder.exists():
            return
        for path in sorted(folder.glob("*.json")):
            obj = self._read_json(path, None)
            if isinstance(obj, dict) and obj.get("id") and obj.get("name"):
                eid = str(obj["id"])
                obj.setdefault("source", f"{default_prefix}{path.name}")
                target[eid] = obj
                file_map[eid] = path.name
            elif obj is not None:
                self.load_errors.append(f"{kind_label} file {path.name} missing required 'id' or 'name'.")

    def reload(self) -> None:
        with self._lock:
            self.load_errors = []
            self.rules = self._read_json(self.data_dir / "rules.json", {})
            self.equipment = self._read_json(
                self.data_dir / "equipment.json",
                {"armor": [], "shields": [], "weapons": [], "gear": [], "starter_packs": {}},
            )
            self.spells = self._read_json(self.data_dir / "spells.json", {})
            self.names = self._read_json(self.data_dir / "names.json", {})
            self.magic_items = self._read_json(self.data_dir / "magic_items.json", {})

            self.races = {}
            self.race_files = {}
            self._load_entity_folder(self.races_dir, self.races, self.race_files, "Race", "JSON: data/races/")
            if self.custom_races_dir.resolve() != self.races_dir.resolve():
                self._load_entity_folder(
                    self.custom_races_dir, self.races, self.race_files, "Custom race", "Custom JSON: "
                )

            self.classes = {}
            self.class_files = {}
            self._load_entity_folder(self.classes_dir, self.classes, self.class_files, "Class", "JSON: data/classes/")
            if self.custom_classes_dir.resolve() != self.classes_dir.resolve():
                self._load_entity_folder(
                    self.custom_classes_dir, self.classes, self.class_files, "Custom class", "Custom JSON: "
                )

            self.encounters = {}
            self.encounter_files = {}
            self._load_entity_folder(
                self.encounters_dir, self.encounters, self.encounter_files, "Encounter", "JSON: data/encounters/"
            )
            if self.custom_encounters_dir.resolve() != self.encounters_dir.resolve():
                self._load_entity_folder(
                    self.custom_encounters_dir, self.encounters, self.encounter_files, "Custom encounter", "Custom JSON: "
                )

            self.random_tables = {}
            self.random_table_files = {}
            rt_sources: list[tuple[Path, str]] = [(self.random_tables_dir, "JSON: data/random_tables/")]
            if self.custom_random_tables_dir.resolve() != self.random_tables_dir.resolve():
                rt_sources.append((self.custom_random_tables_dir, "Custom JSON: "))
            for rt_folder, rt_prefix in rt_sources:
                if rt_folder.exists():
                    for path in sorted(rt_folder.glob("*.json")):
                        obj = self._read_json(path, None)
                        if obj is None:
                            continue
                        try:
                            validated = RandomTableHandler.validate_table_set(obj)
                            validated.setdefault("source", f"{rt_prefix}{path.name}")
                            self.random_tables[validated["id"]] = validated
                            self.random_table_files[validated["id"]] = path.name
                        except Exception as exc:
                            self.load_errors.append(f"Random table file {path.name}: {exc}")

            self.quasi_classes = {}
            self.quasi_class_files = {}
            if self.custom_quasi_classes_dir.exists() and self.custom_quasi_classes_dir.is_dir():
                for path in sorted(self.custom_quasi_classes_dir.glob("*.json")):
                    obj = self._read_json(path, None)
                    if obj is None:
                        continue
                    try:
                        validated = validate_quasi_class_def(obj)
                        if not validated.get("source"):
                            validated["source"] = f"Custom JSON: {path.name}"
                        self.quasi_classes[validated["id"]] = validated
                        self.quasi_class_files[validated["id"]] = path.name
                    except Exception as exc:
                        self.load_errors.append(f"Quasi-class file {path.name}: {exc}")

            self.plugins_meta, self.registry = discover_and_load_plugins(
                self.plugins_dir, self.plugins_config
            )

            # Register any custom/core random tables that hook into character notes or secondary skills if not overridden by plugins
            for rtid, rt_data in self.random_tables.items():
                if rtid not in self.registry.random_tables and (
                    rt_data.get("include_in_notes") or rt_data.get("purpose") == "secondary_skill"
                ):
                    self.registry.register_random_table(rt_data)

            # Merge plugin-registered races, classes, quasi-classes, encounters, random tables, gear, weapons, starter packs
            for rid, race in self.registry.races.items():
                race.setdefault("source", "Python Plugin")
                self.races[rid] = race
            for cid, cls_data in self.registry.classes.items():
                cls_data.setdefault("source", "Python Plugin")
                self.classes[cid] = cls_data
            for qcid, qc_data in self.registry.quasi_classes.items():
                qc_data.setdefault("source", "Plugin")
                self.quasi_classes[qcid] = qc_data
            for eid, enc_data in self.registry.encounters.items():
                enc_data.setdefault("source", "Plugin")
                self.encounters[eid] = enc_data
            for rtid, rt_data in self.registry.random_tables.items():
                rt_data.setdefault("source", "Plugin")
                self.random_tables[rtid] = rt_data
            for cid, pack in self.registry.starter_packs.items():
                self.equipment.setdefault("starter_packs", {})[cid] = pack
            if self.registry.extra_weapons:
                self.equipment.setdefault("weapons", []).extend(self.registry.extra_weapons)
            if self.registry.extra_gear:
                self.equipment.setdefault("gear", []).extend(self.registry.extra_gear)
            for st, levels_map in self.registry.spells.items():
                target_st = self.spells.setdefault(st, {})
                for lv, spell_list in levels_map.items():
                    target_st[lv] = spell_list
            self.cantrip_slot_rules = {
                st: dict(lv_map) for st, lv_map in self.registry.cantrip_slot_rules.items()
            }

            # Apply plugin hit-dice overrides (e.g. AD&D Hit Dice plugin) across core and supplement classes
            self.active_hit_dice_source = None
            for cid, (hd_val, src_label) in self.registry.hit_dice_overrides.items():
                self.active_hit_dice_source = src_label
                if cid in self.classes:
                    self.classes[cid]["hit_die"] = hd_val
                    self.classes[cid]["ignore_race_hd_cap"] = True
                    self.classes[cid]["hit_die_override_source"] = src_label

            # Ensure roll methods include plugin roll methods without duplicating IDs
            existing_rm = {m["id"] for m in self.rules.get("roll_methods", [])}
            for rm in self.registry.roll_methods:
                if rm["id"] not in existing_rm:
                    self.rules.setdefault("roll_methods", []).append(rm)

            # Allow plugin-added classes on eligible races (honoring optional class.allowed_races)
            for rid, race in self.races.items():
                allowed = list(race.get("allowed_classes", []))
                for cid, cls_data in self.registry.classes.items():
                    cls_allowed_races = cls_data.get("allowed_races")
                    if cls_allowed_races is None or rid in cls_allowed_races:
                        if cid not in allowed:
                            allowed.append(cid)
                race["allowed_classes"] = allowed

    def _read_json(self, path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            self.load_errors.append(f"Failed to read {path.name}: {exc}")
            return default

    def save_custom_race(self, raw_json: str) -> tuple[bool, str]:
        try:
            obj = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            return False, f"Invalid JSON syntax: {exc}"
        if not isinstance(obj, dict):
            return False, "Race definition must be a JSON object."
        rid = str(obj.get("id", "")).strip().lower()
        name = str(obj.get("name", "")).strip()
        if not SAFE_ID_RE.match(rid):
            return False, "Race 'id' must match lowercase letters, digits, underscores, or hyphens."
        if not name:
            return False, "Race 'name' is required."

        obj.setdefault("description", "")
        obj.setdefault("ability_min", {})
        obj.setdefault("ability_max", {})
        obj.setdefault("max_hit_die", 8)
        obj.setdefault("allowed_classes", ["fighter", "thief", "cleric", "magic_user"])
        obj.setdefault("xp_bonus_pct", 0)
        obj.setdefault("base_languages", ["Common"])
        obj.setdefault(
            "saving_throw_bonuses",
            {
                "death_ray_poison": 0,
                "magic_wands": 0,
                "paralysis_petrify": 0,
                "dragon_breath": 0,
                "spells": 0,
            },
        )
        obj.setdefault("attack_bonuses", {"melee": 0, "ranged": 0})
        obj.setdefault("initiative_bonus", 0)
        obj.setdefault("ac_bonus_vs_large", 0)
        obj.setdefault("weapon_restrictions", "none")
        obj.setdefault("traits", [])
        obj.setdefault("source", f"Custom JSON: {rid}.json")

        with self._lock:
            self.custom_races_dir.mkdir(parents=True, exist_ok=True)
            target = (self.custom_races_dir / f"{rid}.json").resolve()
            if target.parent != self.custom_races_dir.resolve():
                return False, "Invalid race ID path."
            target.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
            self.reload()
        return True, f"Saved custom race '{name}' to {rid}.json."

    def save_custom_class(self, raw_json: str) -> tuple[bool, str]:
        try:
            obj = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            return False, f"Invalid JSON syntax: {exc}"
        if not isinstance(obj, dict):
            return False, "Class definition must be a JSON object."
        cid = str(obj.get("id", "")).strip().lower()
        name = str(obj.get("name", "")).strip()
        if not SAFE_ID_RE.match(cid):
            return False, "Class 'id' must match lowercase letters, digits, underscores, or hyphens."
        if not name:
            return False, "Class 'name' is required."

        obj.setdefault("description", "")
        obj.setdefault("hit_die", 6)
        obj.setdefault("prime_requisites", ["STR"])
        obj.setdefault("armor_allowed", ["none", "leather"])
        obj.setdefault("shield_allowed", False)
        obj.setdefault("weapon_restriction", "none")
        obj.setdefault("turn_undead", False)
        obj.setdefault("spellcaster", None)
        obj.setdefault("features", [])
        obj.setdefault("source", f"Custom JSON: {cid}.json")
        if not isinstance(obj.get("levels"), dict) or "1" not in obj["levels"]:
            obj["levels"] = {
                "1": {
                    "xp": 0,
                    "attack_bonus": 1,
                    "saves": {
                        "death_ray_poison": 12,
                        "magic_wands": 13,
                        "paralysis_petrify": 14,
                        "dragon_breath": 15,
                        "spells": 16,
                    },
                    "spells_l1": 0,
                }
            }

        with self._lock:
            self.custom_classes_dir.mkdir(parents=True, exist_ok=True)
            target = (self.custom_classes_dir / f"{cid}.json").resolve()
            if target.parent != self.custom_classes_dir.resolve():
                return False, "Invalid class ID path."
            target.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
            self.reload()
        return True, f"Saved custom class '{name}' to {cid}.json."

    def delete_custom_race(self, rid: str) -> tuple[bool, str]:
        if rid in {"human", "dwarf", "elf", "halfling"}:
            return False, "Core SRD races cannot be deleted."
        if not SAFE_ID_RE.match(rid):
            return False, "Invalid race ID."
        with self._lock:
            target = (self.custom_races_dir / f"{rid}.json").resolve()
            if target.exists() and target.parent == self.custom_races_dir.resolve():
                target.unlink()
                self.reload()
                return True, f"Removed {rid}.json."
        return False, "Custom race file not found."

    def delete_custom_class(self, cid: str) -> tuple[bool, str]:
        if cid in {"cleric", "fighter", "magic_user", "thief", "fighter_magic_user", "magic_user_thief"}:
            return False, "Core SRD classes cannot be deleted."
        if not SAFE_ID_RE.match(cid):
            return False, "Invalid class ID."
        with self._lock:
            target = (self.custom_classes_dir / f"{cid}.json").resolve()
            if target.exists() and target.parent == self.custom_classes_dir.resolve():
                target.unlink()
                self.reload()
                return True, f"Removed {cid}.json."
        return False, "Custom class file not found."

    def save_custom_encounter(self, raw_json: str) -> tuple[bool, str]:
        try:
            obj = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            return False, f"Invalid JSON syntax: {exc}"
        if not isinstance(obj, dict):
            return False, "Encounter definition must be a JSON object."
        eid = str(obj.get("id", "")).strip().lower()
        name = str(obj.get("name", "")).strip()
        if not SAFE_ID_RE.match(eid):
            return False, "Encounter 'id' must match lowercase letters, digits, underscores, or hyphens."
        if not name:
            return False, "Encounter 'name' is required."

        obj.setdefault("category", "human")
        obj.setdefault("weight", 10)
        obj.setdefault("terrains", ["road", "clear", "hills"])
        obj.setdefault("summary", "")
        obj.setdefault("alignment_weights", {"Lawful": 20, "Neutral": 60, "Chaotic": 20})
        obj.setdefault("reaction_mod", 0)
        obj.setdefault(
            "scale_tiers",
            {
                "small": {"group_dice": "1d4+2", "label": "Small Band"},
                "standard": {"group_dice": "2d6+2", "label": "Traveling Group"},
                "large": {"group_dice": "4d6+4", "label": "Large Company"},
            },
        )
        if not isinstance(obj.get("base_units"), list) or not obj["base_units"]:
            obj["base_units"] = [
                {
                    "role": "Member",
                    "count_expr": "remaining",
                    "ac": 12,
                    "ac_desc": 7,
                    "hd": "1",
                    "hp_avg": 4,
                    "attack": "+0 (Club or Spear 1d6)",
                    "move": "30' (10')",
                    "morale": 7,
                    "save_as": "NM",
                    "xp": 13,
                    "equipment": "Travel clothes, pack, basic weapon",
                }
            ]
        obj.setdefault("leaders", [])
        obj.setdefault("mounts_and_vehicles", [])
        obj.setdefault("activities", ["Traveling along the route."])
        obj.setdefault("motives", ["Seeking safety, coin, or supplies."])
        obj.setdefault("hooks", ["Carries a rumor about a nearby landmark."])
        obj.setdefault("treasure_notes", ["Modest coin and travel supplies."])
        obj.setdefault("source", f"Custom JSON: {eid}.json")

        with self._lock:
            self.custom_encounters_dir.mkdir(parents=True, exist_ok=True)
            target = (self.custom_encounters_dir / f"{eid}.json").resolve()
            if target.parent != self.custom_encounters_dir.resolve():
                return False, "Invalid encounter ID path."
            target.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")
            self.reload()
        return True, f"Saved custom encounter '{name}' to {eid}.json."

    def delete_custom_encounter(self, eid: str) -> tuple[bool, str]:
        if not SAFE_ID_RE.match(eid):
            return False, "Invalid encounter ID."
        with self._lock:
            target = (self.custom_encounters_dir / f"{eid}.json").resolve()
            if target.exists() and target.parent == self.custom_encounters_dir.resolve():
                target.unlink()
                self.reload()
                return True, f"Removed {eid}.json."
        return False, "Custom encounter file not found."

    def save_custom_random_table(self, raw_json: str) -> tuple[bool, str]:
        try:
            obj = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            return False, f"Invalid JSON syntax: {exc}"
        try:
            validated = RandomTableHandler.validate_table_set(obj)
        except ValueError as exc:
            return False, str(exc)
        tid = validated["id"]
        if not SAFE_ID_RE.match(tid):
            return False, "Random table 'id' must match lowercase letters, digits, underscores, or hyphens."
        validated.setdefault("source", f"Custom JSON: {tid}.json")

        with self._lock:
            self.custom_random_tables_dir.mkdir(parents=True, exist_ok=True)
            target = (self.custom_random_tables_dir / f"{tid}.json").resolve()
            if target.parent != self.custom_random_tables_dir.resolve():
                return False, "Invalid random table ID path."
            target.write_text(json.dumps(validated, indent=2) + "\n", encoding="utf-8")
            self.reload()
        return True, f"Saved custom random table '{validated['name']}' to {tid}.json."

    def delete_custom_random_table(self, tid: str) -> tuple[bool, str]:
        if not SAFE_ID_RE.match(tid):
            return False, "Invalid random table ID."
        with self._lock:
            target = (self.custom_random_tables_dir / f"{tid}.json").resolve()
            if target.exists() and target.parent == self.custom_random_tables_dir.resolve():
                target.unlink()
                self.reload()
                return True, f"Removed {tid}.json."
        return False, "Custom random table file not found."

    def armor_map(self) -> dict[str, dict[str, Any]]:
        return {a["id"]: a for a in self.equipment.get("armor", [])}

    def shield_map(self) -> dict[str, dict[str, Any]]:
        return {s["id"]: s for s in self.equipment.get("shields", [])}

    def weapon_map(self) -> dict[str, dict[str, Any]]:
        return {w["id"]: w for w in self.equipment.get("weapons", [])}

    def gear_map(self) -> dict[str, dict[str, Any]]:
        return {g["id"]: g for g in self.equipment.get("gear", [])}

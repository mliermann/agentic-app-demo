"""Balanced random party generator for Basic Fantasy RPG (3-10 characters, levels 1-20)."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timezone
from typing import Any

from .data_loader import GameData
from .rules import create_random_character, generate_random_name

# Role balance targeting ~40-60% fighters, ~20-30% spellcasters, remainder thieves & specialists.
PARTY_ROLE_TABLE: dict[int, dict[str, int]] = {
    3: {"fighter": 1, "spellcaster": 1, "specialist": 1},
    4: {"fighter": 2, "spellcaster": 1, "specialist": 1},
    5: {"fighter": 3, "spellcaster": 1, "specialist": 1},
    6: {"fighter": 3, "spellcaster": 2, "specialist": 1},
    7: {"fighter": 4, "spellcaster": 2, "specialist": 1},
    8: {"fighter": 4, "spellcaster": 2, "specialist": 2},
    9: {"fighter": 5, "spellcaster": 2, "specialist": 2},
    10: {"fighter": 5, "spellcaster": 3, "specialist": 2},
}

ROLE_ORDER: tuple[str, ...] = ("fighter", "spellcaster", "specialist")

DEFAULT_ROLE_RATIO: dict[str, int] = {
    "fighter": 5,
    "spellcaster": 2,
    "specialist": 2,
}

ROLE_LABELS = {
    "fighter": "Fighter / Martial",
    "spellcaster": "Spellcaster",
    "specialist": "Thief & Specialist",
}


def get_class_role(cls_data: dict[str, Any]) -> str:
    """Classify a BFRPG class into 'fighter', 'spellcaster', or 'specialist'."""
    explicit = str(cls_data.get("role", "")).strip().lower()
    if explicit in ("fighter", "martial"):
        return "fighter"
    if explicit in ("spellcaster", "caster", "magic", "cleric", "divine", "arcane"):
        return "spellcaster"
    if explicit in ("specialist", "thief", "rogue", "scout"):
        return "specialist"

    # Fallback inference for custom JSON classes without an explicit role field
    if cls_data.get("thief_skills"):
        return "specialist"
    if cls_data.get("spellcaster"):
        return "spellcaster"
    if int(cls_data.get("hit_die", 6)) >= 8:
        return "fighter"
    return "specialist"


def normalize_role_ratio(role_ratio: dict[str, Any] | None) -> dict[str, int]:
    """Clamp role ratio weights to 0..20 and fall back to DEFAULT_ROLE_RATIO if all zero/missing."""
    if not role_ratio:
        return dict(DEFAULT_ROLE_RATIO)
    cleaned: dict[str, int] = {}
    for role in ROLE_ORDER:
        try:
            val = int(role_ratio.get(role, 0))
        except (TypeError, ValueError):
            val = 0
        cleaned[role] = max(0, min(20, val))
    if sum(cleaned.values()) <= 0:
        return dict(DEFAULT_ROLE_RATIO)
    return cleaned


def party_role_counts(size: int, role_ratio: dict[str, Any] | None = None) -> dict[str, int]:
    """Return role counts summing to party size (3-10), honoring optional custom composition weights.

    When ``role_ratio`` is omitted or matches ``DEFAULT_ROLE_RATIO`` (5:2:2), returns the classic
    ``PARTY_ROLE_TABLE`` allocation. Otherwise distributes slots via largest-remainder
    apportionment, assigning exactly 0 slots to any role with weight 0.
    """
    clamped = max(3, min(10, int(size)))
    if role_ratio is None:
        return dict(PARTY_ROLE_TABLE[clamped])
    ratio = normalize_role_ratio(role_ratio)
    if ratio == DEFAULT_ROLE_RATIO:
        return dict(PARTY_ROLE_TABLE[clamped])

    total_weight = sum(ratio.values())
    counts: dict[str, int] = {}
    remainders: list[tuple[float, int, str]] = []
    assigned = 0
    for idx, role in enumerate(ROLE_ORDER):
        w = ratio[role]
        if w <= 0:
            counts[role] = 0
            continue
        exact = (w / total_weight) * clamped
        base = int(exact)
        counts[role] = base
        assigned += base
        remainders.append((exact - base, -idx, role))

    leftover = clamped - assigned
    remainders.sort(reverse=True)
    for i in range(leftover):
        _, _, role = remainders[i % len(remainders)]
        counts[role] += 1
    return counts


def _role_class_pools(game: GameData) -> dict[str, list[str]]:
    pools: dict[str, list[str]] = {"fighter": [], "spellcaster": [], "specialist": []}
    for cid, cls_data in game.classes.items():
        role = get_class_role(cls_data)
        pools[role].append(cid)
    return pools


def generate_party(
    game: GameData,
    size: int = 5,
    min_level: int = 1,
    max_level: int = 3,
    method: str = "4d6_drop_lowest",
    include_magic_items: bool = True,
    rng: random.Random | None = None,
    house_rules: dict[str, Any] | None = None,
    role_ratio: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a balanced random adventuring party with full character sheets (levels 1-20)."""
    rng = rng or random.Random()
    size = max(3, min(10, int(size)))
    lo = max(1, min(20, int(min_level)))
    hi = max(1, min(20, int(max_level)))
    if lo > hi:
        lo, hi = hi, lo

    effective_ratio = normalize_role_ratio(role_ratio)
    counts = party_role_counts(size, role_ratio=effective_ratio)
    pools = _role_class_pools(game)
    all_cids = list(game.classes.keys())

    # Assemble role list in classic marching order (frontline, casters, specialists)
    role_slots: list[str] = (
        ["fighter"] * counts["fighter"]
        + ["spellcaster"] * counts["spellcaster"]
        + ["specialist"] * counts["specialist"]
    )

    members: list[dict[str, Any]] = []
    used_names: set[str] = set()
    used_classes_by_role: dict[str, list[str]] = {"fighter": [], "spellcaster": [], "specialist": []}

    for role in role_slots:
        pool = pools.get(role) or all_cids
        # Prefer variety inside each role before repeating classes
        unused = [cid for cid in pool if cid not in used_classes_by_role[role]]
        pick_pool = unused if unused else pool
        chosen_cid = rng.choice(pick_pool)
        used_classes_by_role[role].append(chosen_cid)

        member_level = rng.randint(lo, hi)
        char = create_random_character(
            game,
            rng=rng,
            method=method,
            level=member_level,
            allowed_class_ids=[chosen_cid],
            include_magic_items=include_magic_items,
            house_rules=house_rules,
        )

        # Avoid duplicate names inside the same party
        attempts = 0
        while char["name"] in used_names and attempts < 10:
            char["name"] = generate_random_name(
                char["race_id"], game, rng, current_name=char["name"], include_surname=True
            )
            attempts += 1
        used_names.add(char["name"])
        char["party_role"] = role
        members.append(char)

    percentages = {
        role: round((counts[role] / size) * 100)
        for role in ROLE_ORDER
    }

    level_label = f"Level {lo}" if lo == hi else f"Levels {lo}-{hi}"
    return {
        "id": uuid.uuid4().hex[:10],
        "name": f"Adventuring Company ({size} · {level_label})",
        "size": size,
        "min_level": lo,
        "max_level": hi,
        "roll_method": method,
        "house_rules": dict(house_rules or {}),
        "role_ratio": effective_ratio,
        "counts": counts,
        "percentages": percentages,
        "members": members,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def build_party_from_members(
    members: list[dict[str, Any]],
    game: GameData,
    name: str = "Saved Roster Party",
) -> dict[str, Any]:
    """Construct a party bundle (counts, percentages, level span) from an existing list of characters."""
    size = len(members)
    counts = {"fighter": 0, "spellcaster": 0, "specialist": 0}
    levels: list[int] = []
    annotated: list[dict[str, Any]] = []

    for m in members:
        copy = dict(m)
        cls_data = game.classes.get(copy.get("class_id", "fighter"), {})
        role = copy.get("party_role")
        if role not in counts:
            role = get_class_role(cls_data)
            copy["party_role"] = role
        counts[role] += 1
        levels.append(max(1, min(20, int(copy.get("level", 1)))))
        annotated.append(copy)

    lo = min(levels) if levels else 1
    hi = max(levels) if levels else 1
    percentages = {
        role: (round((counts[role] / size) * 100) if size > 0 else 0)
        for role in ROLE_ORDER
    }
    level_label = f"Level {lo}" if lo == hi else f"Levels {lo}-{hi}"
    clean_name = (name or "").strip() or f"Saved Roster Party ({size} · {level_label})"

    return {
        "id": uuid.uuid4().hex[:10],
        "name": clean_name,
        "size": size,
        "min_level": lo,
        "max_level": hi,
        "roll_method": "saved_roster",
        "role_ratio": dict(counts) if sum(counts.values()) > 0 else dict(DEFAULT_ROLE_RATIO),
        "counts": counts,
        "percentages": percentages,
        "members": annotated,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }

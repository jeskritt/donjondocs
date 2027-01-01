"""
AI Helper Docstring
Purpose: Database-backed catalog & Bestiary Ability Extractor service for the 5e Monster Forge. Queries `GlobalWeapon`, `GlobalArmor`, `GlobalSpell`, `list_monster_templates`, and lazily mines & deduplicates thousands of license-clean Traits, Special Actions, Bonus Actions, Reactions, and Legendary Actions from seeded SRD 5.1/5.2, Kobold Press (ToB 1–3, Creature Codex), Level Up: A5e, UM5, and Voidrunner bestiaries.
Interactions:
- `app.services.global_items_service`: reads `GlobalWeapon`, `GlobalArmor`, `GlobalSpell`, `GlobalAbility`.
- `app.services.stat_block_library`: `extract_ability_stat_block`, `list_monster_templates`.
- `app.services.library_browser_service`: `ALL_5E_KEY`, `FIVE_E_CATALOG_STYLES`, `resolve_styles_for_key`.
- `app.ui.components.monster_forge.*`: powers the Equipment, Armor, Spell, Template, and Bestiary Ability drawers.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.char_sheet import GlobalAbility, GlobalArmor, GlobalSpell, GlobalWeapon
from app.rule_systems import FIVE_E_CATALOG_STYLES, SheetStyle, short_label_for_style
from app.schemas.monster_forge import FeatureSection, MonsterFeature
from app.services.creature_parser import parse_stat_block
from app.services.global_items_service import list_abilities, list_armor, list_spells, list_weapons
from app.services.library_browser_service import ALL_5E_KEY, resolve_styles_for_key
from app.services.stat_block_library import extract_ability_stat_block, list_monster_templates
from app.user_context import UserContext

# Default combined fantasy 5e selector key
FANTASY_5E_KEY = "__fantasy_5e__"
FANTASY_5E_STYLES: tuple[SheetStyle, ...] = (
    SheetStyle.DND5E,
    SheetStyle.DND5E_2024,
    SheetStyle.A5E,
)

FORGE_CATALOG_SYSTEM_OPTIONS: dict[str, str] = {
    FANTASY_5E_KEY: "Fantasy 5e (D&D '14 / '24 + A5e)",
    ALL_5E_KEY: "All 5e Systems (Fantasy + Sci-Fi/Modern)",
    SheetStyle.DND5E.value: "D&D 5e (2014 / SRD 5.1)",
    SheetStyle.DND5E_2024.value: "D&D 5e (2024 / SRD 5.2)",
    SheetStyle.A5E.value: "Level Up: Advanced 5e",
    SheetStyle.UM5.value: "Ultramodern5",
    SheetStyle.VOIDRUNNER.value: "Voidrunner",
    SheetStyle.GENEFUNK.value: "GeneFunk 2090",
    SheetStyle.CARBON.value: "Carbon 2185",
}


def resolve_forge_styles(system_key: str) -> list[SheetStyle]:
    if system_key == FANTASY_5E_KEY:
        return list(FANTASY_5E_STYLES)
    if system_key == ALL_5E_KEY:
        return list(FIVE_E_CATALOG_STYLES)
    return resolve_styles_for_key(system_key)


# ---------------------------------------------------------------------------
# Bestiary Ability Extractor (SRD 5.1/5.2, Kobold Press, A5e, UM5, Voidrunner)
# ---------------------------------------------------------------------------

_SECTION_HDR_RE = re.compile(r"^#{2,4}\s+(.+?)\s*$")
_FEAT_LINE_RE = re.compile(r"^\*{2,3}\s*([^*.]+?)(?:\s*\(([^)]+)\))?\.?\s*\*{2,3}\s*(.+)$")
_BASIC_ATK_RE = re.compile(
    r"^\*?(?:Melee or Ranged|Melee|Ranged)\s+(?:Weapon\s+|Spell\s+)?Attack(?:\s+Roll)?\s*:",
    re.IGNORECASE,
)
_DC_RE = re.compile(r"\bDC\s+(\d{1,2})\b")

# Boilerplate or line-wrap fragments to exclude from extracted ability ingredients
_SKIP_NAMES: frozenset[str] = frozenset({
    "multiattack",
    "spellcasting",
    "innate spellcasting",
    "shared spellcasting",
    "psionics",
    "legendary actions",
    "legendary resistance",
    "minion",
    "minion (optional)",
    "minion(optional)",
    "overrun",
    "shove",
    "disarm",
    "grab on",
    "knockdown",
    "grapple",
    "detect",
    "move",
    "attack",
    "tail attack",
    "claw attack",
    "bite attack",
    "constitution saving throw",
    "dexterity saving throw",
    "strength saving throw",
    "wisdom saving throw",
    "intelligence saving throw",
    "charisma saving throw",
})


@dataclass(frozen=True)
class ExtractedBestiaryAbility:
    """One deduplicated monster trait/action/bonus/reaction/legendary mined from seeded 5e bestiaries."""

    id: str
    name: str
    section: FeatureSection
    recharge: str
    description: str
    source_monster: str
    source_cr: str
    source_book: str
    source_group: str  # "SRD 5e" | "Kobold Press" | "Level Up: A5e" | "Sci-Fi / Modern 5e"
    creature_type: str
    monster_count: int = 1
    creature_types: tuple[str, ...] = ()
    is_general: bool = False
    source_cr_float: float = -1.0


_CANONICAL_TYPE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Aberration", re.compile(r"\baberrations?\b", re.IGNORECASE)),
    ("Beast", re.compile(r"\bbeasts?\b", re.IGNORECASE)),
    ("Celestial", re.compile(r"\bcelestials?\b", re.IGNORECASE)),
    ("Construct", re.compile(r"\bconstructs?\b", re.IGNORECASE)),
    ("Dragon", re.compile(r"\bdragons?\b", re.IGNORECASE)),
    ("Elemental", re.compile(r"\belementals?\b", re.IGNORECASE)),
    ("Fey", re.compile(r"\bfey\b", re.IGNORECASE)),
    ("Fiend", re.compile(r"\bfiends?\b", re.IGNORECASE)),
    ("Giant", re.compile(r"\bgiants?\b", re.IGNORECASE)),
    ("Humanoid", re.compile(r"\bhumanoids?\b", re.IGNORECASE)),
    ("Monstrosity", re.compile(r"\bmonstrosit(?:y|ies)\b", re.IGNORECASE)),
    ("Ooze", re.compile(r"\boozes?\b", re.IGNORECASE)),
    ("Plant", re.compile(r"\bplants?\b", re.IGNORECASE)),
    ("Undead", re.compile(r"\bundead\b", re.IGNORECASE)),
)
_STAT_TYPE_LINE_RE = re.compile(
    r"\*(?:Tiny|Small|Medium|Large|Huge|Gargantuan)[^*\n]{1,100}\*",
    re.IGNORECASE,
)


def extract_canonical_creature_type(raw_type: str = "", stat_md: str = "") -> str:
    """Resolve a monster's canonical 5e Creature Type from metadata or its stat-block type line."""
    for candidate in (raw_type or "",):
        if candidate.strip():
            for canonical, pat in _CANONICAL_TYPE_PATTERNS:
                if pat.search(candidate):
                    return canonical
    if stat_md:
        head = stat_md[:600]
        m = _STAT_TYPE_LINE_RE.search(head)
        line = m.group(0) if m else head[:240]
        for canonical, pat in _CANONICAL_TYPE_PATTERNS:
            if pat.search(line):
                return canonical
    return ""


def parse_bestiary_cr_float(cr: str) -> float:
    """Convert a CR string like `'1/4'`, `'5'`, `'12 (8,400 XP)'` to a sortable float (`-1.0` if unknown)."""
    s = (cr or "").strip()
    if not s:
        return -1.0
    m = re.match(r"^(\d+\s*/\s*\d+|\d+(?:\.\d+)?)", s)
    if not m:
        return -1.0
    tok = m.group(1).replace(" ", "")
    if "/" in tok:
        num, den = tok.split("/", 1)
        try:
            d = float(den)
            return float(num) / d if d else -1.0
        except ValueError:
            return -1.0
    try:
        return float(tok)
    except ValueError:
        return -1.0


BESTIARY_SORT_OPTIONS: dict[str, str] = {
    "popular": "Most Iconic",
    "active_first": "Active Type First",
    "name_asc": "Name (A → Z)",
    "name_desc": "Name (Z → A)",
    "cr_asc": "Source CR (Low → High)",
    "cr_desc": "Source CR (High → Low)",
}


def filter_and_sort_bestiary_abilities(
    rows: Sequence[ExtractedBestiaryAbility],
    *,
    query: str = "",
    source: str = "__all__",
    section: str = "__all__",
    creature_type_filter: str = "__all__",
    active_creature_type: str = "",
    sort_by: str = "popular",
    query_matcher: Any = None,
) -> list[ExtractedBestiaryAbility]:
    """Filter and sort deduplicated Bestiary Abilities by source, section, creature type (or General), query, and sort mode."""
    q = (query or "").strip().lower()
    active_ct = (active_creature_type or "").strip()
    out: list[ExtractedBestiaryAbility] = []
    for r in rows:
        if source != "__all__" and r.source_group != source:
            continue
        if section != "__all__" and r.section != section:
            continue
        if creature_type_filter == "__general__":
            if not r.is_general:
                continue
        elif creature_type_filter == "__active_and_general__":
            if not (r.is_general or (active_ct and active_ct in r.creature_types)):
                continue
        elif creature_type_filter != "__all__":
            if r.is_general or creature_type_filter not in r.creature_types:
                continue
        if q:
            if query_matcher is not None:
                if not query_matcher(r, q):
                    continue
            else:
                hay = f"{r.name} {r.description} {r.source_monster} {r.creature_type} {' '.join(r.creature_types)} {r.source_book}".lower()
                if not all(tok in hay for tok in q.split()):
                    continue
        out.append(r)

    if sort_by == "name_asc":
        out.sort(key=lambda x: (x.name.lower(), -x.monster_count))
    elif sort_by == "name_desc":
        out.sort(key=lambda x: x.name.lower(), reverse=True)
    elif sort_by == "cr_asc":
        out.sort(key=lambda x: (1 if x.source_cr_float < 0 else 0, x.source_cr_float, x.name.lower()))
    elif sort_by == "cr_desc":
        out.sort(key=lambda x: (1 if x.source_cr_float < 0 else 0, -x.source_cr_float, x.name.lower()))
    elif sort_by == "active_first":
        def _active_rank(x: ExtractedBestiaryAbility) -> tuple[int, int, str]:
            if active_ct and active_ct in x.creature_types and not x.is_general:
                tier = 0
            elif x.is_general:
                tier = 1
            elif active_ct and active_ct in x.creature_types:
                tier = 1
            else:
                tier = 2
            return (tier, -x.monster_count, x.name.lower())

        out.sort(key=_active_rank)
    else:
        out.sort(key=lambda x: (-x.monster_count, x.name.lower()))
    return out


def _classify_source_group(source_system: str, source_book: str) -> str:
    bk = (source_book or "").lower()
    if "kobold" in bk or "tome of beasts" in bk or "creature codex" in bk:
        return "Kobold Press"
    if source_system == SheetStyle.A5E.value or bk.startswith("a5e"):
        return "Level Up: A5e"
    if source_system in (SheetStyle.DND5E.value, SheetStyle.DND5E_2024.value) or "srd" in bk:
        return "SRD 5e"
    return "Sci-Fi / Modern 5e"


_MULTI_CHALLENGE_RE = re.compile(r"(?im)^\s*>?\s*[-*]?\s*\*\*(?:Challenge|CR)\*\*")


def extract_abilities_from_stat_block(
    body_md: str,
    *,
    monster_name: str,
    source_cr: str = "",
    source_book: str = "",
    source_system: str = "",
    creature_type: str = "",
) -> list[ExtractedBestiaryAbility]:
    """Pure parser that extracts clean non-boilerplate monster abilities from a single 5e Markdown stat block."""
    if not body_md or not body_md.strip():
        return []
    # Skip legacy concatenated multi-monster dumps (e.g. Wolf in allies_library.json)
    if len(_MULTI_CHALLENGE_RE.findall(body_md)) > 1:
        return []

    if not creature_type:
        meta = parse_stat_block(body_md)
        creature_type = (meta.get("creature_type") or "").split(",")[0].strip()

    src_group = _classify_source_group(source_system, source_book)
    lines = [re.sub(r"^\s*>?\s*", "", ln).rstrip() for ln in body_md.splitlines()]

    in_body = False
    section: FeatureSection = "trait"
    out: list[ExtractedBestiaryAbility] = []

    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("___"):
            continue
        plain_low = s.replace("*", "").lstrip("- ").lower()
        if plain_low.startswith(("challenge", "cr ")):
            in_body = True
            continue
        m_sec = _SECTION_HDR_RE.match(s)
        if m_sec:
            h_low = m_sec.group(1).strip().lower()
            if "legendary" in h_low:
                section = "legendary_action"
                in_body = True
                continue
            if "lair" in h_low:
                section = "lair_action"
                in_body = True
                continue
            if "bonus action" in h_low:
                section = "bonus_action"
                in_body = True
                continue
            if "reaction" in h_low:
                section = "reaction"
                in_body = True
                continue
            if "action" in h_low:
                section = "action"
                in_body = True
                continue
            if "trait" in h_low:
                section = "trait"
                in_body = True
                continue
            if "prepared / innate" in h_low or "combat" in h_low:
                in_body = False
                continue

        if not in_body:
            continue

        m_feat = _FEAT_LINE_RE.match(s)
        if not m_feat:
            continue
        f_name = m_feat.group(1).strip().rstrip(".")
        f_usage = (m_feat.group(2) or "").strip()
        f_desc = m_feat.group(3).strip()
        f_low = f_name.lower()

        if len(f_name) < 2 or len(f_name) > 56 or len(f_desc) < 24:
            continue
        if f_low in _SKIP_NAMES or "saving throw" in f_low or f_low.startswith("minion"):
            continue
        if "can be used as minions" in f_desc.lower() or re.search(r"decreases its ac to \d+", f_desc, re.IGNORECASE):
            continue
        if f_desc.startswith("Attack:"):
            continue
        # Skip plain basic weapon/natural attacks (keep special save/rider attacks or breath weapons)
        if section == "action" and _BASIC_ATK_RE.match(f_desc) and "saving throw" not in f_desc.lower() and "condition" not in f_desc.lower():
            continue
        # Skip malformed SRD line-wrap fragments starting with lowercase/punctuation
        if not f_name[0].isupper() or "," in f_name:
            continue

        slug = re.sub(r"[^a-z0-9]+", "_", f"{section}_{f_low}").strip("_")
        out.append(
            ExtractedBestiaryAbility(
                id=f"bestiary:{slug}",
                name=f_name,
                section=section,
                recharge=f_usage,
                description=f_desc,
                source_monster=monster_name,
                source_cr=source_cr,
                source_book=source_book or short_label_for_style(source_system),
                source_group=src_group,
                creature_type=creature_type,
            )
        )
    return out


_RESKIN_STOPWORDS: frozenset[str] = frozenset({
    "adult", "ancient", "young", "greater", "lesser", "elder", "giant", "dire",
    "elite", "horde", "heroic", "tiny", "small", "medium", "large", "huge",
    "gargantuan", "undead", "swarm", "master", "lord", "king", "queen",
})
_PDF_HYPHEN_RE = re.compile(r"\b([a-z]{2,})-\s+([a-z]{2,})\b")
_FOUNDRY_ITEM_RE = re.compile(r"\s*/item\s+", re.IGNORECASE)


def _pluralize_phrase(phrase: str) -> str:
    p = phrase.strip()
    if not p:
        return "these creatures"
    low = p.lower()
    if low.endswith(("s", "x", "z", "ch", "sh")):
        return f"{p}es"
    if low.endswith("y") and len(p) >= 2 and low[-2] not in "aeiou":
        return f"{p[:-1]}ies"
    return f"{p}s"


_GENERIC_SUBJECT_NOUNS: frozenset[str] = frozenset({
    "target", "creature", "attacker", "enemy", "ally", "character", "player",
    "caster", "spellcaster", "victim", "opponent", "foe", "humanoid", "beast",
    "object", "item", "weapon", "armor", "shield", "spell", "attack", "effect",
    "damage", "area", "ground", "air", "water", "surface", "light", "darkness",
    "cloud", "fog", "wall", "space", "line", "cone", "sphere", "cube", "save",
    "saving throw", "check", "roll", "first", "next", "last", "second", "third",
    "other", "triggering", "original", "affected", "chosen", "charmed", "frightened",
    "grappled", "restrained", "poisoned", "paralyzed", "stunned", "prone", "blinded",
    "deafened", "unconscious", "swallowed", "dead", "slain", "fallen", "wounded",
    "moving", "attacking", "defending", "nearest", "closest", "same", "new", "old",
    "remaining", "following", "rest", "end", "start", "beginning", "result", "total",
    "number", "amount", "maximum", "minimum", "half", "duration", "range", "radius",
    "distance", "direction", "route", "path", "way", "time", "round", "turn",
    "minute", "hour", "day", "encounter", "battle", "combat", "game", "world",
    "plane", "sun", "moon", "night", "dawn", "dusk", "lair", "terrain", "cover",
    "disease", "curse", "poison", "venom", "acid", "fire", "cold", "lightning",
    "thunder", "necrotic", "radiant", "psychic", "force", "bludgeoning", "piercing",
    "slashing", "magic", "energy", "power", "ability", "trait", "feature", "action",
    "reaction", "bonus action", "condition", "swarm", "group", "party", "creature's",
    "target's", "attacker's", "ally's", "enemy's", "character's",
})

_SELF_SUBJECT_VERB_RE = re.compile(
    r"\bthe\s+([a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,})?)\s+"
    r"(?:has|is|can|can't|can’t|gains|deals|makes|takes|moves|uses|casts|exhales|"
    r"emits|speaks|targets|chooses|rolls|adds|regains|doesn't|doesn’t|does\s+not|"
    r"ignores|suffers|drops|stands|becomes|transforms|teleports|pushes|pulls|"
    r"grapples|hits|attacks|strikes|breathes|sees|hears|knows|must|may|gets|"
    r"heals|loses|spends|expends|ends|starts|finishes|dies|leaves|enters|scores|"
    r"automatically|magically|immediately|also)\b",
    re.IGNORECASE,
)
_SELF_SUBJECT_POSS_RE = re.compile(
    r"\bthe\s+([a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,})?)(?:'s|’s)\s+"
    r"(?:vision|speed|ac|armor|attack|attacks|melee|ranged|weapon|weapons|hit\s+points|"
    r"spellcasting|turn|turns|space|reach|size|body|skin|scales|claws|bite|gaze|"
    r"breath|aura|presence|frightful|voice|allies|ally|choice|hands|eyes|save|"
    r"saving|damage|strength|dexterity|constitution|intelligence|wisdom|charisma)\b",
    re.IGNORECASE,
)


def _detect_self_subject_nouns(text: str) -> list[str]:
    """Detect monster-specific self-referential nouns like `'assassin'` or `'yeti'` inside 5e ability prose."""
    found: list[str] = []
    seen: set[str] = set()
    for pat in (_SELF_SUBJECT_VERB_RE, _SELF_SUBJECT_POSS_RE):
        for m in pat.finditer(text):
            phrase = m.group(1).strip()
            low = phrase.lower()
            if low in seen or low in _GENERIC_SUBJECT_NOUNS:
                continue
            words = low.split()
            if any(w in _GENERIC_SUBJECT_NOUNS for w in words):
                continue
            if any(w in ("a", "an", "the", "of", "in", "on", "to", "for", "with", "from", "by", "or", "and", "that", "this", "its", "their", "his", "her") for w in words):
                continue
            seen.add(low)
            found.append(phrase)
    return found


def reskin_monster_text(
    text: str,
    source_monster: str,
    target_monster_name: str,
    *,
    use_live_tokens: bool = False,
) -> str:
    """Replace source-monster references (singular, plural, possessive, with/without articles, and self-subjects) cleanly."""
    cleaned = _PDF_HYPHEN_RE.sub(r"\1\2", text or "")
    cleaned = _FOUNDRY_ITEM_RE.sub(" ", cleaned)

    src_name = (source_monster or "").strip()
    target_base = (target_monster_name or "").strip().lower()
    if use_live_tokens:
        target_the_low = "{the_name}"
        target_the_cap = "{The_name}"
        target_pl_low = "{names}"
        target_pl_cap = "{Names}"
    else:
        target_the_low = f"the {target_base}" if target_base else "this creature"
        target_the_cap = target_the_low[0].upper() + target_the_low[1:]
        target_pl_low = _pluralize_phrase(target_base) if target_base else "these creatures"
        target_pl_cap = target_pl_low[0].upper() + target_pl_low[1:]

    # Build candidate phrases from longest to shortest (source_monster + detected self-subjects)
    candidates: list[str] = []
    seen_c: set[str] = set()

    def _add_cand(c: str) -> None:
        cl = c.strip().lower()
        if cl and cl not in seen_c:
            seen_c.add(cl)
            candidates.append(c.strip())

    if src_name:
        _add_cand(src_name)
        tokens = src_name.split()
        for start in range(1, len(tokens)):
            suffix = " ".join(tokens[start:])
            if len(suffix) >= 4 and suffix.lower() not in _RESKIN_STOPWORDS:
                _add_cand(suffix)
        if len(tokens) == 2 and len(tokens[0]) >= 5 and tokens[0].lower() not in _RESKIN_STOPWORDS:
            _add_cand(tokens[0])

    # Also detect self-referential monster nouns that differ from the title (e.g. "The yeti's vision" on Abominable Snowman, or "The assassin deals")
    for subj in _detect_self_subject_nouns(cleaned):
        _add_cand(subj)

    candidates.sort(key=len, reverse=True)

    def _pick_case(m: re.Match, low_val: str, cap_val: str) -> str:
        s = m.group(0)
        return cap_val if (s and s[0].isupper()) else low_val

    for cand in candidates:
        esc = re.escape(cand)
        # 1. Article + possessive ("the assassin's", "an ammo waster’s")
        cleaned = re.sub(
            rf"\b(?:the|an?)\s+{esc}(?:'s|’s)\b",
            lambda m: _pick_case(m, f"{target_the_low}'s", f"{target_the_cap}'s"),
            cleaned,
            flags=re.IGNORECASE,
        )
        # 2. Article + singular ("the assassin", "an ammo waster", "a dragon")
        cleaned = re.sub(
            rf"\b(?:the|an?)\s+{esc}\b",
            lambda m: _pick_case(m, target_the_low, target_the_cap),
            cleaned,
            flags=re.IGNORECASE,
        )
        # 3. Plural with or without "the" ("Ammo wasters", "the assassins")
        cleaned = re.sub(
            rf"\b(?:the\s+)?{esc}(?:es|s)\b",
            lambda m: (
                _pick_case(m, f"the {target_pl_low}", f"The {target_pl_low}")
                if m.group(0).lower().startswith("the ")
                else _pick_case(m, target_pl_low, target_pl_cap)
            ),
            cleaned,
            flags=re.IGNORECASE,
        )
        # 4. Bare possessive ("Charix's", "Assassin's")
        cleaned = re.sub(
            rf"\b{esc}(?:'s|’s)\b",
            lambda m: _pick_case(m, f"{target_the_low}'s", f"{target_the_cap}'s"),
            cleaned,
            flags=re.IGNORECASE,
        )
        # 5. Bare exact source monster name ("Charix can be...", "Ammo Waster gains...")
        if src_name and cand.lower() == src_name.lower():
            cleaned = re.sub(
                rf"\b{esc}\b",
                lambda m: _pick_case(m, target_the_low, target_the_cap),
                cleaned,
                flags=re.IGNORECASE,
            )

    return cleaned


def adapt_bestiary_ability_for_monster(
    ability: ExtractedBestiaryAbility,
    target_monster_name: str,
    *,
    sync_dc_to_cr: bool = True,
) -> MonsterFeature:
    """Convert an extracted bestiary ability into a `MonsterFeature` with live `{the_name}` reskinning."""
    text = reskin_monster_text(
        ability.description,
        ability.source_monster,
        target_monster_name,
        use_live_tokens=True,
    )

    if sync_dc_to_cr:
        text = _DC_RE.sub("DC {ac_dc}", text)

    return MonsterFeature(
        section=ability.section,
        name=ability.name,
        recharge=ability.recharge,
        text_template=text,
        source_label=f"{ability.source_book} ({ability.source_monster})",
        is_custom=True,
    )


# In-process cache keyed by global 5e GlobalAbility row count
_BESTIARY_ABILITY_CACHE: dict[str, Any] = {"count": -1, "items": []}


async def list_bestiary_abilities(
    session: AsyncSession,
    user: UserContext,
) -> list[ExtractedBestiaryAbility]:
    """Return deduplicated license-clean monster abilities extracted from all seeded 5e-family bestiaries."""
    source_vals = [s.value for s in FIVE_E_CATALOG_STYLES]
    cnt_stmt = (
        select(func.count())
        .select_from(GlobalAbility)
        .where(GlobalAbility.source.in_(source_vals))
        .where(GlobalAbility.owner_id.is_(None))
    )
    total_count = int((await session.execute(cnt_stmt)).scalar_one() or 0)
    if _BESTIARY_ABILITY_CACHE["count"] == total_count and _BESTIARY_ABILITY_CACHE["items"]:
        return list(_BESTIARY_ABILITY_CACHE["items"])

    rows = await list_abilities(session, FIVE_E_CATALOG_STYLES, owner_id=None)
    # Deduplicate by (normalized_name, section), keeping the clearest/richest description & counting occurrences
    by_key: dict[tuple[str, FeatureSection], ExtractedBestiaryAbility] = {}
    counts: dict[tuple[str, FeatureSection], int] = {}
    type_sets: dict[tuple[str, FeatureSection], set[str]] = {}

    for row in rows:
        info = extract_ability_stat_block(row)
        stat_md = (info.get("stat_block_md") or "").strip()
        ally_type = str(info.get("ally_type") or "")
        if not stat_md or ally_type in ("Malice", "Trait", "Vehicle", "Drone", ""):
            continue
        cr_str = str(info.get("cr") or "")
        a5e_m = info.get("a5e_monster") or {}
        raw_ct = str(a5e_m.get("creature_type") or info.get("creature_type") or "")
        ctype = extract_canonical_creature_type(raw_ct, stat_md)
        extracted = extract_abilities_from_stat_block(
            stat_md,
            monster_name=row.name,
            source_cr=cr_str,
            source_book=row.reference or "",
            source_system=row.source or "",
            creature_type=ctype,
        )
        for ab in extracted:
            key = (ab.name.lower(), ab.section)
            counts[key] = counts.get(key, 0) + 1
            if ctype:
                type_sets.setdefault(key, set()).add(ctype)
            prev = by_key.get(key)
            if prev is None:
                by_key[key] = ab
            elif prev.source_group != "SRD 5e" and ab.source_group == "SRD 5e" and len(ab.description) >= 35:
                # Prefer clean canonical SRD wording when identical trait exists across many books
                by_key[key] = ab

    final: list[ExtractedBestiaryAbility] = []
    for key, ab in by_key.items():
        c = counts.get(key, 1)
        ctypes = tuple(sorted(type_sets.get(key) or ()))
        is_gen = len(ctypes) > 2 or len(ctypes) == 0
        display_ct = "General" if is_gen else ", ".join(ctypes)
        final.append(
            ExtractedBestiaryAbility(
                id=ab.id,
                name=ab.name,
                section=ab.section,
                recharge=ab.recharge,
                description=ab.description,
                source_monster=ab.source_monster,
                source_cr=ab.source_cr,
                source_book=ab.source_book,
                source_group=ab.source_group,
                creature_type=display_ct,
                monster_count=c,
                creature_types=ctypes,
                is_general=is_gen,
                source_cr_float=parse_bestiary_cr_float(ab.source_cr),
            )
        )
    # Sort most widely used iconic traits first, then alphabetically
    final.sort(key=lambda x: (-x.monster_count, x.name.lower()))
    _BESTIARY_ABILITY_CACHE["count"] = total_count
    _BESTIARY_ABILITY_CACHE["items"] = final
    return list(final)


# ---------------------------------------------------------------------------
# Equipment, Armor, Spell & Template Catalog Loaders for the Forge UI
# ---------------------------------------------------------------------------


async def list_forge_weapons(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return deduplicated weapon dicts from `GlobalWeapon` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalWeapon] = await list_weapons(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for r in rows:
        key = ((r.name or "").strip().lower(), (r.damage or "").strip().lower(), r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "type": r.type or "",
                "damage": r.damage or "1d6",
                "damage_type": r.damage_type or "slashing",
                "range": r.range or "",
                "notes": r.notes or "",
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_armor(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return deduplicated armor & shield dicts from `GlobalArmor` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalArmor] = await list_armor(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for r in rows:
        key = ((r.name or "").strip().lower(), r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "type": r.type or "",
                "armor_class": r.armor_class or "",
                "base_ac": r.base_ac,
                "dex_cap": r.dex_cap,
                "is_shield": bool(r.is_shield),
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_spells(
    session: AsyncSession,
    system_key: str,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return spell dicts from `GlobalSpell` for the selected 5e system scope."""
    styles = resolve_forge_styles(system_key)
    rows: Sequence[GlobalSpell] = await list_spells(session, styles, owner_id=user.id)
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for r in rows:
        lvl = str(r.level or "0").strip()
        key = ((r.name or "").strip().lower(), lvl, r.source or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "id": r.id,
                "name": r.name,
                "level": lvl,
                "school": r.school or "",
                "casting_time": r.casting_time or "",
                "range": r.range or "",
                "duration": r.duration or "",
                "concentration": bool(r.concentration),
                "ritual": bool(r.ritual),
                "rare": bool(getattr(r, "rare", False)),
                "description": r.description or "",
                "source": r.source or "",
                "source_short": short_label_for_style(r.source or ""),
                "reference": r.reference or "",
            }
        )
    return out


async def list_forge_templates(
    session: AsyncSession,
    user: UserContext,
) -> list[dict[str, Any]]:
    """Return all 5e-family System Monster Templates & Adversary Traits."""
    return await list_monster_templates(
        session,
        FIVE_E_CATALOG_STYLES,
        owner_id=user.id,
        primary_style=SheetStyle.DND5E,
    )

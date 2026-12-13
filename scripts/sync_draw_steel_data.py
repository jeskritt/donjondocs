"""Offline generator that normalizes SteelCompendium/data-unified JSON into `data/draw_steel/*.json`.

Source: https://github.com/SteelCompendium/data-unified (en/unified/json/)
License: DRAW STEEL Creator License (MCDM Productions, LLC).

Usage:
    python scripts/sync_draw_steel_data.py

Downloads the `main` branch ZIP archive in a single HTTP request (avoiding GitHub API
rate limits), cleans `scc.v1:` cross-reference links into standard Markdown, and writes
normalized DonjonDocs JSON catalogs under `data/draw_steel/`.
"""

from __future__ import annotations

import io
import json
import re
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

ZIP_URL = "https://github.com/SteelCompendium/data-unified/archive/refs/heads/main.zip"
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "draw_steel"
STYLE_NAME = "Draw Steel"

_SCC_LINK_RE = re.compile(r"\[([^\]]+)\]\(scc\.v1:[^)]+\)")
_INT_RE = re.compile(r"([+-]?\d+)")

_BOOK_LABELS: dict[str, str] = {
    "mcdm.heroes.v1": "Draw Steel: Heroes",
    "mcdm.monsters.v1": "Draw Steel: Monsters",
    "mcdm.summoner.v1": "Draw Steel: Summoner",
    "mcdm.beastheart.v1": "Draw Steel: Beastheart",
    "mcdm.delian-tomb.v1": "Delian Tomb",
    "mcdm.road-to-broadhurst.v1": "Road to Broadhurst",
}

_ACTION_NORMALIZE: dict[str, str] = {
    "main action": "Main Action",
    "action": "Main Action",
    "maneuver": "Maneuver",
    "free maneuver": "Free Maneuver",
    "triggered": "Triggered Action",
    "triggered action": "Triggered Action",
    "free triggered": "Free Triggered Action",
    "free triggered action": "Free Triggered Action",
    "move action": "Move Action",
    "move": "Move Action",
    "no action": "No Action",
    "villain action": "Villain Action",
}


def clean_scc(text: str | None) -> str:
    """Replace SteelCompendium `[label](scc.v1:...)` links with clean Markdown text."""
    if not text:
        return ""
    return _SCC_LINK_RE.sub(r"\1", str(text)).strip()


def book_from_scc(scc: str | None) -> str:
    if not scc:
        return "Draw Steel: Heroes"
    prefix = str(scc).split("/", 1)[0].strip()
    return _BOOK_LABELS.get(prefix, prefix or "Draw Steel: Heroes")


def parse_signed_int(val: object) -> int:
    if val is None or val == "":
        return 0
    if isinstance(val, int):
        return val
    m = _INT_RE.search(str(val))
    return int(m.group(1)) if m else 0


def normalize_action_type(raw: str | None) -> str:
    cleaned = clean_scc(raw)
    if not cleaned:
        return ""
    return _ACTION_NORMALIZE.get(cleaned.lower(), cleaned)


def extract_level_from_path(parts: tuple[str, ...]) -> int | None:
    for part in parts:
        m = re.match(r"^level-(\d+)$", part.lower())
        if m:
            return int(m.group(1))
        m_ech = re.match(r"^(\d+)(?:st|nd|rd|th)-echelon$", part.lower())
        if m_ech:
            return int(m_ech.group(1))
    return None


def titleize_slug(slug: str) -> str:
    return " ".join(w.capitalize() for w in slug.replace("_", "-").split("-") if w)


def extract_effects_markdown(raw: dict) -> str:
    """Extract clean Markdown body from a SteelCompendium feature/trait JSON record."""
    blocks: list[str] = []
    effects = raw.get("effects")
    if isinstance(effects, list):
        for eff in effects:
            if not isinstance(eff, dict):
                continue
            etext = clean_scc(eff.get("effect"))
            ename = clean_scc(eff.get("name"))
            if etext:
                if ename and ename.lower() != "effect":
                    blocks.append(f"**{ename}:** {etext}")
                else:
                    blocks.append(etext)
            if eff.get("roll") or eff.get("tier1") or eff.get("tier2") or eff.get("tier3"):
                lines = []
                if eff.get("roll"):
                    lines.append(f"**{clean_scc(eff.get('roll'))}:**")
                if eff.get("tier1"):
                    lines.append(f"- **≤ 11:** {clean_scc(eff['tier1'])}")
                if eff.get("tier2"):
                    lines.append(f"- **12–16:** {clean_scc(eff['tier2'])}")
                if eff.get("tier3"):
                    lines.append(f"- **17+:** {clean_scc(eff['tier3'])}")
                if lines:
                    blocks.append("\n".join(lines))
    if blocks:
        return "\n\n".join(blocks)
    md_meta = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    return clean_scc(raw.get("content") or md_meta.get("content"))


def scc_from_record(data: dict) -> str:
    scc = data.get("scc")
    if not scc and isinstance(data.get("metadata"), dict):
        meta_scc = data["metadata"].get("scc")
        if isinstance(meta_scc, list) and meta_scc:
            scc = meta_scc[0]
        elif isinstance(meta_scc, str):
            scc = meta_scc
    return str(scc or "")


def parse_ability_record(
    raw: dict,
    *,
    category: str,
    level: int | None,
    reference: str,
    fallback_kind: str = "",
) -> dict | None:
    """Convert a SteelCompendium ability JSON dict into a GlobalCard payload."""
    name = clean_scc(raw.get("name") or raw.get("metadata", {}).get("item_name"))
    if not name:
        return None

    md_meta = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    cost = clean_scc(raw.get("cost") or md_meta.get("cost"))
    ability_kind = clean_scc(raw.get("ability_type") or md_meta.get("ability_type") or fallback_kind)
    if not ability_kind:
        if cost:
            ability_kind = "Heroic"
        elif "free strike" in name.lower():
            ability_kind = "Free Strike"
    if not cost and ability_kind == "Signature":
        cost = "Signature"

    action_type = normalize_action_type(
        raw.get("usage") or md_meta.get("action_type") or md_meta.get("usage")
    )
    keywords = [clean_scc(k) for k in (raw.get("keywords") or md_meta.get("keywords") or []) if clean_scc(k)]
    distance = clean_scc(raw.get("distance") or md_meta.get("distance"))
    target = clean_scc(raw.get("target") or md_meta.get("target"))
    trigger = clean_scc(raw.get("trigger") or md_meta.get("trigger"))
    flavor = clean_scc(raw.get("flavor") or md_meta.get("flavor"))

    power_roll = ""
    tier1 = ""
    tier2 = ""
    tier3 = ""
    effect_blocks: list[str] = []
    spend_blocks: list[str] = []

    effects = raw.get("effects")
    if isinstance(effects, list):
        for eff in effects:
            if not isinstance(eff, dict):
                continue
            if eff.get("roll") or eff.get("tier1") or eff.get("tier2") or eff.get("tier3"):
                if not power_roll:
                    power_roll = clean_scc(eff.get("roll"))
                    tier1 = clean_scc(eff.get("tier1"))
                    tier2 = clean_scc(eff.get("tier2"))
                    tier3 = clean_scc(eff.get("tier3"))
                else:
                    # Secondary power roll in the same ability — keep in Markdown body.
                    extra = [f"**{clean_scc(eff.get('roll'))}:**"]
                    if eff.get("tier1"):
                        extra.append(f"- **≤ 11:** {clean_scc(eff['tier1'])}")
                    if eff.get("tier2"):
                        extra.append(f"- **12–16:** {clean_scc(eff['tier2'])}")
                    if eff.get("tier3"):
                        extra.append(f"- **17+:** {clean_scc(eff['tier3'])}")
                    effect_blocks.append("\n".join(extra))
            if eff.get("trigger") and not trigger:
                trigger = clean_scc(eff.get("trigger"))
            if eff.get("effect"):
                ename = clean_scc(eff.get("name")) or "Effect"
                etext = clean_scc(eff.get("effect"))
                ecost = clean_scc(eff.get("cost"))
                if ecost or ename.lower().startswith("spend"):
                    label = f"**{ename} ({ecost}):**" if ecost and ecost.lower() not in ename.lower() else f"**{ename}:**"
                    spend_blocks.append(f"{label} {etext}")
                else:
                    effect_blocks.append(f"**{ename}:** {etext}")

    body_md = "\n\n".join(effect_blocks)
    if not body_md and not power_roll:
        body_md = clean_scc(raw.get("content") or md_meta.get("content"))

    return {
        "card_type": "ability",
        "subtype": action_type or "Main Action",
        "category": category,
        "title": name,
        "level": level,
        "cost": cost,
        "tags": keywords,
        "meta": {
            "ability_kind": ability_kind,
            "action_type": action_type,
            "distance": distance,
            "target": target,
            "trigger": trigger,
            "power_roll": power_roll,
            "tier1": tier1,
            "tier2": tier2,
            "tier3": tier3,
            "spend": "\n\n".join(spend_blocks),
            "flavor": flavor,
        },
        "body_md": body_md,
        "reference": reference,
    }


_ORG_NORMALIZE: dict[str, str] = {
    "minion": "minion",
    "horde": "horde",
    "platoon": "platoon",
    "elite": "elite",
    "leader": "leader",
    "solo": "solo",
    "retainer": "retainer",
    "companion": "retainer",
}


def parse_monster_ev(raw_ev: object, org: str) -> tuple[int, int | None]:
    """Parse Draw Steel EV strings like '6', '3 for 4 minions', or '60'.

    Returns `(ev, ev_per_four)` where `ev_per_four` is set for minions.
    """
    txt = clean_scc(str(raw_ev or ""))
    nums = [int(n) for n in re.findall(r"\d+", txt)]
    if not nums:
        return (0, None)
    ev_val = nums[0]
    if org == "minion" or "minion" in txt.lower():
        return (ev_val, ev_val)
    return (ev_val, None)


def render_monster_markdown(data: dict, *, org: str, role: str, level: int, ev_display: str) -> str:
    """Format a Draw Steel monster JSON stat block into clean, scannable Markdown."""
    name = clean_scc(data.get("name")) or "Monster"
    keywords = ", ".join(clean_scc(k) for k in (data.get("keywords") or []) if clean_scc(k))
    org_lbl = org.title()
    subtitle_bits = [f"Level {level} {org_lbl}" + (f" {role}" if role else "")]
    if ev_display:
        subtitle_bits.append(f"EV {ev_display}")
    if keywords:
        subtitle_bits.append(keywords)

    stamina = clean_scc(str(data.get("stamina") or ""))
    speed = clean_scc(str(data.get("speed") or 5))
    movement = clean_scc(str(data.get("movement") or ""))
    spd_str = f"{speed} ({movement})" if movement else speed
    size = clean_scc(str(data.get("size") or "1M"))
    stability = clean_scc(str(data.get("stability") or 0))
    free_strike = clean_scc(str(data.get("free_strike") or 0))

    imms = ", ".join(clean_scc(x) for x in (data.get("immunities") or []) if clean_scc(x))
    weaks = ", ".join(clean_scc(x) for x in (data.get("weaknesses") or []) if clean_scc(x))
    with_cap = clean_scc(data.get("with_captain"))

    def _fmt_stat(v: object) -> str:
        n = parse_signed_int(v)
        return f"+{n}" if n >= 0 else str(n)

    lines = [
        f"> ## {name}",
        f"> *{' • '.join(subtitle_bits)}*",
        "> ___",
        f"> - **Stamina** {stamina} • **Size** {size} • **Speed** {spd_str} • **Stability** {stability} • **Free Strike** {free_strike}",
    ]
    if imms:
        lines.append(f"> - **Immunities** {imms}")
    if weaks:
        lines.append(f"> - **Weaknesses** {weaks}")
    if with_cap:
        lines.append(f"> - **With Captain** {with_cap}")
    lines.extend([
        "> ___",
        "> | M | A | R | I | P |",
        "> |:---:|:---:|:---:|:---:|:---:|",
        f"> | {_fmt_stat(data.get('might'))} | {_fmt_stat(data.get('agility'))} | {_fmt_stat(data.get('reason'))} | {_fmt_stat(data.get('intuition'))} | {_fmt_stat(data.get('presence'))} |",
        "> ___",
    ])

    for feat in data.get("features") or []:
        if not isinstance(feat, dict):
            continue
        fname = clean_scc(feat.get("name"))
        if not fname:
            continue
        ab_type = clean_scc(feat.get("ability_type"))
        cost = clean_scc(feat.get("cost"))
        usage = normalize_action_type(feat.get("usage"))
        hdr_bits = [b for b in (ab_type, cost, usage) if b]
        hdr = f"> ### {fname}" + (f" *({' • '.join(hdr_bits)})*" if hdr_bits else "")
        lines.append(hdr)
        kws = ", ".join(clean_scc(k) for k in (feat.get("keywords") or []) if clean_scc(k))
        dist = clean_scc(feat.get("distance"))
        tgt = clean_scc(feat.get("target"))
        meta_line = " • ".join(b for b in (kws, dist, tgt) if b)
        if meta_line:
            lines.append(f"> *{meta_line}*")
        if feat.get("trigger"):
            lines.append(f"> **Trigger:** {clean_scc(feat.get('trigger'))}")
        for eff in feat.get("effects") or []:
            if not isinstance(eff, dict):
                continue
            if eff.get("roll") or eff.get("tier1") or eff.get("tier2") or eff.get("tier3"):
                if eff.get("roll"):
                    lines.append(f"> **{clean_scc(eff.get('roll'))}:**")
                if eff.get("tier1"):
                    lines.append(f"> - **≤ 11:** {clean_scc(eff['tier1'])}")
                if eff.get("tier2"):
                    lines.append(f"> - **12–16:** {clean_scc(eff['tier2'])}")
                if eff.get("tier3"):
                    lines.append(f"> - **17+:** {clean_scc(eff['tier3'])}")
            if eff.get("effect"):
                en = clean_scc(eff.get("name"))
                et = clean_scc(eff.get("effect"))
                ec = clean_scc(eff.get("cost"))
                prefix_lbl = f"**{en} ({ec}):** " if en and ec else (f"**{en}:** " if en else "")
                lines.append(f"> {prefix_lbl}{et}")
        lines.append(">")
    return "\n".join(lines).strip()


def parse_monster_statblock(data: dict, *, family: str, ref: str) -> dict | None:
    """Convert a SteelCompendium monster statblock JSON into a `GlobalAbility` catalog entry."""
    name = clean_scc(data.get("name"))
    if not name:
        return None
    raw_org = clean_scc(data.get("organization")).lower()
    org = _ORG_NORMALIZE.get(raw_org, "platoon")
    role = clean_scc(data.get("role"))
    level = max(1, parse_signed_int(data.get("level") or 1))
    ev_raw = clean_scc(str(data.get("ev") or ""))
    ev, ev_per_four = parse_monster_ev(ev_raw, org)
    stamina = max(1, parse_signed_int(data.get("stamina") or 10))
    speed = max(0, parse_signed_int(data.get("speed") or 5))
    stability = parse_signed_int(data.get("stability") or 0)
    free_strike = max(0, parse_signed_int(data.get("free_strike") or 0))
    size = clean_scc(str(data.get("size") or "1M")) or "1M"
    imms = ", ".join(clean_scc(x) for x in (data.get("immunities") or []) if clean_scc(x))
    weaks = ", ".join(clean_scc(x) for x in (data.get("weaknesses") or []) if clean_scc(x))
    with_cap = clean_scc(data.get("with_captain"))
    has_va = any(
        "villain action" in clean_scc(f.get("ability_type")).lower()
        or "villain action" in clean_scc(f.get("name")).lower()
        for f in (data.get("features") or [])
        if isinstance(f, dict)
    )
    stat_md = render_monster_markdown(data, org=org, role=role, level=level, ev_display=ev_raw or str(ev))
    return {
        "name": name,
        "description": f"Lvl {level} {org.title()}{' ' + role if role else ''} • EV {ev_raw or ev} • Stamina {stamina}",
        "reference": ref,
        "features": {
            "ally_type": "Monster",
            "stat_block_only": True,
            "stat_block_md": stat_md,
            "ds_monster": {
                "organization": org,
                "role": role,
                "level": level,
                "ev": ev,
                "ev_per_four": ev_per_four,
                "stamina": stamina,
                "speed": speed,
                "stability": stability,
                "size": size,
                "free_strike": free_strike,
                "immunities": imms,
                "weaknesses": weaks,
                "with_captain": with_cap,
                "monster_family": family,
                "has_villain_actions": has_va or org in {"leader", "solo"},
                "turns_per_round": 2 if org == "solo" else 1,
            },
        },
    }


def parse_dynamic_terrain(data: dict, *, ref: str) -> dict | None:
    """Convert a SteelCompendium Dynamic Terrain JSON into a `GlobalAbility` entry."""
    name = clean_scc(data.get("name"))
    if not name:
        return None
    level = max(1, parse_signed_int(data.get("level") or 1))
    ev = max(0, parse_signed_int(data.get("ev") or 0))
    role = clean_scc(data.get("role") or data.get("kind") or "Hazard")
    stamina = max(0, parse_signed_int(data.get("stamina") or 0))
    size = clean_scc(str(data.get("size") or "1M")) or "1M"
    content_md = clean_scc(data.get("content"))
    if not content_md:
        feat_lines = [f"> ## {name}", f"> *Level {level} Dynamic Terrain ({role}) • EV {ev}*", "> ___"]
        for f in data.get("features") or []:
            if isinstance(f, dict) and f.get("name"):
                body = clean_scc(f.get("body")) or extract_effects_markdown(f)
                feat_lines.append(f"> ### {clean_scc(f.get('name'))}")
                if body:
                    feat_lines.append(f"> {body}")
        content_md = "\n".join(feat_lines)
    return {
        "name": f"{name} (Terrain)" if name.lower() in {"snare", "pit"} else name,
        "description": f"Lvl {level} Dynamic Terrain ({role}) • EV {ev}",
        "reference": ref,
        "features": {
            "ally_type": "Dynamic Terrain",
            "stat_block_only": True,
            "stat_block_md": content_md,
            "ds_monster": {
                "organization": "terrain",
                "role": role,
                "level": level,
                "ev": ev,
                "ev_per_four": None,
                "stamina": stamina,
                "speed": 0,
                "stability": 0,
                "size": size,
                "free_strike": 0,
                "immunities": "",
                "weaknesses": "",
                "with_captain": "",
                "monster_family": "",
                "has_villain_actions": False,
                "turns_per_round": 1,
            },
        },
    }


def parse_malice_set(data: dict, *, family: str, ref: str) -> dict | None:
    """Convert a SteelCompendium `<family>-malice.json` into a `GlobalAbility` Malice set."""
    name = clean_scc(data.get("name")) or f"{family} Malice"
    if not name.lower().endswith("malice"):
        name = f"{name} Malice"
    entries: list[dict] = []
    for feat in data.get("features") or []:
        if not isinstance(feat, dict):
            continue
        fname = clean_scc(feat.get("name"))
        if not fname:
            continue
        cost_str = clean_scc(feat.get("cost"))
        cost_num = parse_signed_int(cost_str)
        body = clean_scc(feat.get("body")) or extract_effects_markdown(feat)
        entries.append(
            {
                "name": fname,
                "cost": cost_str or (f"{cost_num} Malice" if cost_num else "Malice"),
                "cost_num": max(0, cost_num),
                "body_md": body,
            }
        )
    if not entries:
        return None
    return {
        "name": name,
        "description": f"{family} Malice Features ({len(entries)})",
        "reference": ref,
        "features": {
            "ally_type": "Malice",
            "stat_block_only": True,
            "monster_family": family,
            "malice_features": entries,
        },
    }


def write_catalog(filename: str, kind: str, items: list[dict]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Deduplicate deterministically while preserving rich entries.
    if kind == "cards":
        dedup: dict[tuple[str, str, str], dict] = {}
        for item in items:
            key = (
                str(item.get("card_type", "")).lower(),
                str(item.get("category", "")).lower(),
                str(item.get("title", "")).lower(),
            )
            dedup[key] = item
        final_items = sorted(
            dedup.values(),
            key=lambda x: (
                str(x.get("card_type", "")),
                str(x.get("category", "")),
                x.get("level") if x.get("level") is not None else 0,
                str(x.get("title", "")),
            ),
        )
    else:
        dedup_name: dict[str, dict] = {}
        for item in items:
            dedup_name[str(item.get("name", "")).lower()] = item
        final_items = sorted(dedup_name.values(), key=lambda x: str(x.get("name", "")))

    payload = {
        "style": STYLE_NAME,
        "kind": kind,
        "items": final_items,
    }
    path = OUT_DIR / filename
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(final_items):4d} entries -> {path.relative_to(OUT_DIR.parents[1])}")


def main() -> None:
    print(f"Downloading {ZIP_URL} ...")
    req = urllib.request.Request(ZIP_URL, headers={"User-Agent": "donjondocs-sync/1.0"})
    raw_bytes = urllib.request.urlopen(req, timeout=60).read()
    zf = zipfile.ZipFile(io.BytesIO(raw_bytes))

    prefix = "data-unified-main/en/unified/json/"
    json_files = [
        name for name in zf.namelist()
        if name.startswith(prefix) and name.endswith(".json")
    ]
    print(f"Found {len(json_files)} unified JSON files in archive.")

    classes: list[dict] = []
    skills: list[dict] = []
    abilities: list[dict] = []
    features: list[dict] = []
    kits: list[dict] = []
    perks: list[dict] = []
    titles: list[dict] = []
    complications: list[dict] = []
    treasures: list[dict] = []
    monsters: list[dict] = []
    dynamic_terrain: list[dict] = []
    malice_sets: list[dict] = []

    class_verify: list[tuple[str, int, int, int, str]] = []

    for zname in sorted(json_files):
        rel = zname[len(prefix):]
        parts = tuple(rel.split("/"))
        top = parts[0]

        # Skip narrative/non-combat chapters.
        if top in {"chapter", "movement", "negotiation", "religion", "rule", "condition", "culture", "career", "project"}:
            continue

        try:
            data = json.loads(zf.read(zname).decode("utf-8"))
        except Exception as exc:
            print(f"WARN: failed to parse {rel}: {exc}")
            continue

        if not isinstance(data, dict):
            continue

        scc = scc_from_record(data)
        ref = book_from_scc(scc)
        name = clean_scc(data.get("name"))

        if top == "class" and name:
            start_stam = int(data.get("starting_stamina") or 18)
            per_lvl = int(data.get("stamina_per_level") or 6)
            recov = int(data.get("recoveries") or 8)
            prim = ", ".join(clean_scc(p) for p in (data.get("primary_characteristics") or []))
            potency = clean_scc(data.get("strong_potency"))
            class_verify.append((name, start_stam, per_lvl, recov, potency))
            classes.append(
                {
                    "name": name,
                    "description": clean_scc(data.get("flavor")),
                    "reference": ref,
                    "hit_dice": f"{start_stam} (+{per_lvl}/lvl)",
                    "primary_ability": prim or "Might",
                    "saving_throws": f"Recoveries: {recov}",
                    "proficiencies": f"Potency: {potency}" if potency else "",
                }
            )

        elif top == "skill" and name and len(parts) >= 3:
            group = titleize_slug(parts[1])
            if group.lower() == "group":
                continue
            skills.append(
                {
                    "name": name,
                    "example_uses": clean_scc(data.get("content")),
                    "specialties": "",
                    "attribute": group,
                    "reference": ref,
                }
            )

        elif top == "kit" and name:
            kit_type = clean_scc(data.get("kit_type")) or "Martial"
            sig_ab = data.get("signature_ability") if isinstance(data.get("signature_ability"), dict) else None
            sig_title = clean_scc(sig_ab.get("name")) if sig_ab else ""
            kit_meta = {
                "kit_type": kit_type,
                "equipment_text": clean_scc(data.get("equipment_text")),
                "stamina_bonus": parse_signed_int(data.get("stamina_bonus")),
                "speed_bonus": parse_signed_int(data.get("speed_bonus")),
                "stability_bonus": parse_signed_int(data.get("stability_bonus")),
                "disengage_bonus": parse_signed_int(data.get("disengage_bonus")),
                "melee_damage_bonus": clean_scc(data.get("melee_damage_bonus")),
                "ranged_damage_bonus": clean_scc(data.get("ranged_damage_bonus")),
                "melee_distance_bonus": parse_signed_int(data.get("melee_distance_bonus")),
                "ranged_distance_bonus": parse_signed_int(data.get("ranged_distance_bonus")),
                "area_bonus": parse_signed_int(data.get("area_bonus")),
                "signature_ability_title": sig_title,
                "flavor": clean_scc(data.get("flavor")),
            }
            lines = []
            if kit_meta["flavor"]:
                lines.append(f"*{kit_meta['flavor']}*")
            if kit_meta["equipment_text"]:
                lines.append(f"**Equipment:** {kit_meta['equipment_text']}")
            bonus_bits = []
            if kit_meta["stamina_bonus"]:
                bonus_bits.append(f"Stamina +{kit_meta['stamina_bonus']}/echelon")
            if kit_meta["speed_bonus"]:
                bonus_bits.append(f"Speed +{kit_meta['speed_bonus']}")
            if kit_meta["stability_bonus"]:
                bonus_bits.append(f"Stability +{kit_meta['stability_bonus']}")
            if kit_meta["disengage_bonus"]:
                bonus_bits.append(f"Disengage +{kit_meta['disengage_bonus']}")
            if kit_meta["melee_damage_bonus"]:
                bonus_bits.append(f"Melee Damage {kit_meta['melee_damage_bonus']}")
            if kit_meta["ranged_damage_bonus"]:
                bonus_bits.append(f"Ranged Damage {kit_meta['ranged_damage_bonus']}")
            if kit_meta["melee_distance_bonus"]:
                bonus_bits.append(f"Melee Distance +{kit_meta['melee_distance_bonus']}")
            if kit_meta["ranged_distance_bonus"]:
                bonus_bits.append(f"Ranged Distance +{kit_meta['ranged_distance_bonus']}")
            if kit_meta["area_bonus"]:
                bonus_bits.append(f"Area +{kit_meta['area_bonus']}")
            if bonus_bits:
                lines.append("**Bonuses:** " + " • ".join(bonus_bits))
            if sig_title:
                lines.append(f"**Signature Ability:** {sig_title}")

            kits.append(
                {
                    "card_type": "kit",
                    "subtype": kit_type,
                    "category": "Kit",
                    "title": name,
                    "level": None,
                    "cost": "",
                    "tags": [kit_type, "Kit"],
                    "meta": kit_meta,
                    "body_md": "\n\n".join(lines),
                    "reference": ref,
                }
            )
            if sig_ab:
                ab_card = parse_ability_record(
                    sig_ab,
                    category=f"Kit: {name}",
                    level=1,
                    reference=ref,
                    fallback_kind="Kit",
                )
                if ab_card:
                    abilities.append(ab_card)

        elif top == "ancestry" and name:
            # Extract signature and purchased traits from ancestry JSON when structured,
            # plus keep an ancestry overview card if no sub-traits are embedded.
            traits = data.get("traits") or data.get("features") or []
            added_any = False
            if isinstance(traits, list):
                for tr in traits:
                    if not isinstance(tr, dict):
                        continue
                    tname = clean_scc(tr.get("name"))
                    if not tname:
                        continue
                    tcost = clean_scc(tr.get("cost") or tr.get("points"))
                    tbody = clean_scc(tr.get("content") or tr.get("effect") or tr.get("description"))
                    features.append(
                        {
                            "card_type": "ancestry_trait",
                            "subtype": "Signature Trait" if not tcost else "Purchased Trait",
                            "category": f"Ancestry: {name}",
                            "title": tname,
                            "level": None,
                            "cost": f"{tcost} pt" if tcost and tcost.isdigit() else tcost,
                            "tags": [name, "Ancestry"],
                            "meta": {},
                            "body_md": tbody,
                            "reference": ref,
                        }
                    )
                    added_any = True
            if not added_any:
                # Parse headings inside `content` for Signature Trait & Purchased Traits.
                content = clean_scc(data.get("content"))
                sections = re.split(r"\n(?=#{4,6}\s+)", content)
                for sec in sections:
                    m_hdr = re.match(r"^#{4,6}\s+(.+?)\s*\n(.*)$", sec.strip(), flags=re.DOTALL)
                    if not m_hdr:
                        continue
                    hdr = m_hdr.group(1).strip()
                    body = m_hdr.group(2).strip()
                    if not body or hdr.lower().startswith("on ") or "names" in hdr.lower():
                        continue
                    m_pts = re.search(r"\((\d+\s+Points?)\)", hdr, flags=re.IGNORECASE)
                    is_sig = hdr.lower().startswith("signature trait")
                    clean_title = re.sub(r"^Signature Trait:\s*", "", hdr, flags=re.IGNORECASE)
                    clean_title = re.sub(r"\s*\(\d+\s+Points?\)\s*$", "", clean_title, flags=re.IGNORECASE).strip()
                    cost_lbl = m_pts.group(1) if m_pts else ("Signature" if is_sig else "")
                    if is_sig or m_pts:
                        features.append(
                            {
                                "card_type": "ancestry_trait",
                                "subtype": "Signature Trait" if is_sig else "Purchased Trait",
                                "category": f"Ancestry: {name}",
                                "title": clean_title,
                                "level": None,
                                "cost": cost_lbl,
                                "tags": [name, "Ancestry"],
                                "meta": {},
                                "body_md": body,
                                "reference": ref,
                            }
                        )

        elif top == "perk" and name:
            perk_group = clean_scc(data.get("perk_type") or data.get("group"))
            if not perk_group and "perk." in scc:
                seg = scc.split("perk.", 1)[1].split("/", 1)[0]
                perk_group = titleize_slug(seg)
            perks.append(
                {
                    "card_type": "perk",
                    "subtype": perk_group or "Perk",
                    "category": perk_group or "General",
                    "title": name,
                    "level": None,
                    "cost": "",
                    "tags": [t for t in [perk_group, "Perk"] if t],
                    "meta": {},
                    "body_md": clean_scc(data.get("content")),
                    "reference": ref,
                }
            )

        elif top == "title" and name:
            ech = extract_level_from_path(parts)
            if ech is None:
                m_e = re.search(r"(\d+)(?:st|nd|rd|th)", str(data.get("echelon") or scc))
                ech = int(m_e.group(1)) if m_e else None
            ech_label = f"{ech} Echelon" if ech else "Title"
            if ech in (1, 2, 3, 4):
                ech_label = {1: "1st Echelon", 2: "2nd Echelon", 3: "3rd Echelon", 4: "4th Echelon"}[ech]
            titles.append(
                {
                    "card_type": "title",
                    "subtype": ech_label,
                    "category": ech_label,
                    "title": name,
                    "level": ech,
                    "cost": "",
                    "tags": [ech_label, "Title"],
                    "meta": {"prerequisite": clean_scc(data.get("prerequisite"))},
                    "body_md": clean_scc(data.get("content")),
                    "reference": ref,
                }
            )

        elif top == "complication" and name:
            complications.append(
                {
                    "card_type": "complication",
                    "subtype": "Complication",
                    "category": "Complication",
                    "title": name,
                    "level": None,
                    "cost": "",
                    "tags": ["Complication"],
                    "meta": {},
                    "body_md": clean_scc(data.get("content")),
                    "reference": ref,
                }
            )

        elif top == "treasure" and name:
            ech = extract_level_from_path(parts)
            sub_slug = parts[2] if len(parts) >= 4 else parts[1]
            sub_map = {
                "consumable": "Consumable",
                "trinket": "Trinket",
                "leveled": "Leveled Treasure",
                "artifact": "Artifact",
            }
            subtype = sub_map.get(sub_slug.lower(), titleize_slug(sub_slug))
            ech_label = {1: "1st Echelon", 2: "2nd Echelon", 3: "3rd Echelon", 4: "4th Echelon"}.get(ech, subtype)
            keywords = [clean_scc(k) for k in (data.get("keywords") or []) if clean_scc(k)]
            treasures.append(
                {
                    "card_type": "treasure",
                    "subtype": subtype,
                    "category": ech_label,
                    "title": name,
                    "level": ech,
                    "cost": "",
                    "tags": keywords or [subtype],
                    "meta": {"echelon": ech, "treasure_kind": subtype},
                    "body_md": clean_scc(data.get("content")),
                    "reference": ref,
                }
            )

        elif top == "monster":
            family = titleize_slug(parts[1]) if len(parts) >= 2 else "Monster"
            if "statblock" in parts:
                m_entry = parse_monster_statblock(data, family=family, ref=ref)
                if m_entry:
                    monsters.append(m_entry)
            elif "malice" in parts[-1].lower():
                mal_entry = parse_malice_set(data, family=family, ref=ref)
                if mal_entry:
                    malice_sets.append(mal_entry)

        elif top == "dynamic-terrain":
            if data.get("type") in {"dynamic-terrain", "terrain", "feature"} or data.get("ev") is not None or data.get("features"):
                dt_entry = parse_dynamic_terrain(data, ref=ref)
                if dt_entry:
                    dynamic_terrain.append(dt_entry)

        elif top == "feature":
            if len(parts) >= 3 and parts[1] == "ability":
                origin_slug = parts[2]
                cat = "Common" if origin_slug == "common" else titleize_slug(origin_slug)
                lvl = extract_level_from_path(parts)
                ab_card = parse_ability_record(data, category=cat, level=lvl, reference=ref)
                if ab_card:
                    abilities.append(ab_card)
            elif len(parts) >= 4 and parts[1] == "trait" and name:
                ancestry_name = titleize_slug(parts[2])
                tcost = clean_scc(data.get("cost"))
                features.append(
                    {
                        "card_type": "ancestry_trait",
                        "subtype": "Purchased Trait" if tcost else "Signature Trait",
                        "category": f"Ancestry: {ancestry_name}",
                        "title": name,
                        "level": None,
                        "cost": tcost or "Signature",
                        "tags": [ancestry_name, "Ancestry"],
                        "meta": {},
                        "body_md": extract_effects_markdown(data),
                        "reference": ref,
                    }
                )
            elif len(parts) >= 3 and name:
                origin_slug = parts[1]
                cat = titleize_slug(origin_slug)
                lvl = extract_level_from_path(parts)
                if data.get("feature_type") == "ability":
                    ab_card = parse_ability_record(data, category=cat, level=lvl, reference=ref)
                    if ab_card:
                        abilities.append(ab_card)
                else:
                    features.append(
                        {
                            "card_type": "feature",
                            "subtype": "Passive",
                            "category": cat,
                            "title": name,
                            "level": lvl,
                            "cost": clean_scc(data.get("cost")),
                            "tags": [cat, "Feature"],
                            "meta": {},
                            "body_md": extract_effects_markdown(data),
                            "reference": ref,
                        }
                    )

    # Always ensure canonical Free Strike cards exist in Common abilities for hero seeding.
    existing_ab_titles = {a["title"].lower() for a in abilities}
    if "melee free strike" not in existing_ab_titles:
        abilities.append(
            {
                "card_type": "ability",
                "subtype": "Main Action",
                "category": "Common",
                "title": "Melee Free Strike",
                "level": 1,
                "cost": "Free Strike",
                "tags": ["Charge", "Melee", "Strike", "Weapon"],
                "meta": {
                    "ability_kind": "Free Strike",
                    "action_type": "Main Action",
                    "distance": "Melee 1",
                    "target": "One creature or object",
                    "trigger": "",
                    "power_roll": "Power Roll + Might or Agility",
                    "tier1": "2 + M or A damage",
                    "tier2": "5 + M or A damage",
                    "tier3": "7 + M or A damage",
                    "spend": "",
                    "flavor": "A quick, reliable strike with your weapon or fists.",
                },
                "body_md": "",
                "reference": "Draw Steel: Heroes",
            }
        )
    if "ranged free strike" not in existing_ab_titles:
        abilities.append(
            {
                "card_type": "ability",
                "subtype": "Main Action",
                "category": "Common",
                "title": "Ranged Free Strike",
                "level": 1,
                "cost": "Free Strike",
                "tags": ["Ranged", "Strike", "Weapon"],
                "meta": {
                    "ability_kind": "Free Strike",
                    "action_type": "Main Action",
                    "distance": "Ranged 5",
                    "target": "One creature or object",
                    "trigger": "",
                    "power_roll": "Power Roll + Might or Agility",
                    "tier1": "2 + M or A damage",
                    "tier2": "4 + M or A damage",
                    "tier3": "6 + M or A damage",
                    "spend": "",
                    "flavor": "A quick ranged shot or thrown weapon strike.",
                },
                "body_md": "",
                "reference": "Draw Steel: Heroes",
            }
        )

    # Always include Basic Malice Features from Draw Steel: Monsters p.13.
    malice_sets.append(
        {
            "name": "Basic Malice",
            "description": "Universal Malice Features available to all monsters",
            "reference": "Draw Steel: Monsters",
            "features": {
                "ally_type": "Malice",
                "stat_block_only": True,
                "monster_family": "Basic",
                "malice_features": [
                    {
                        "name": "Brutal Effectiveness",
                        "cost": "3 Malice",
                        "cost_num": 3,
                        "body_md": "At the start of any monster's turn, the monster digs into the enemy's weak spot. The next ability the monster uses with a potency has that potency increased by 1.",
                    },
                    {
                        "name": "Malicious Strike",
                        "cost": "5+ Malice",
                        "cost_num": 5,
                        "body_md": "At the start of any monster's turn, their next strike deals extra damage to one target equal to the monster's highest characteristic score (+1 per additional Malice spent, up to 3× highest characteristic). Can't be used two rounds in a row.",
                    },
                ],
            },
        }
    )

    print("\n--- Class Stats Verification ---")
    for row in sorted(class_verify):
        print(f"  {row[0]:14s} start={row[1]:2d} +{row[2]}/lvl  recov={row[3]:2d}  potency={row[4]}")

    print("\n--- Writing Normalized Catalogs ---")
    write_catalog("classes.json", "classes", classes)
    write_catalog("skills.json", "skills", skills)
    write_catalog("cards_abilities.json", "cards", abilities)
    write_catalog("cards_features.json", "cards", features)
    write_catalog("cards_kits.json", "cards", kits)
    write_catalog("cards_perks.json", "cards", perks)
    write_catalog("cards_titles.json", "cards", titles)
    write_catalog("cards_complications.json", "cards", complications)
    write_catalog("cards_treasures.json", "cards", treasures)
    write_catalog("monsters.json", "abilities", monsters)
    write_catalog("dynamic_terrain.json", "abilities", dynamic_terrain)
    write_catalog("malice_features.json", "abilities", malice_sets)


if __name__ == "__main__":
    main()

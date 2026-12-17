"""Extract & sync Step 2 official Level Up: A5e catalogs (Destinies, Maneuvers, Spells & Rare Spells).

Updates / produces:
- data/a5e/destinies.json            (+10 official GPG Annual 2022–2023 destinies)
- data/a5e/combat_maneuvers.json     (+8 missing AG core/basic maneuvers from Foundry)
- data/a5e/maneuvers_pets.json       (14 Beast Unity maneuvers from Pets & Sidekicks)
- data/a5e/spells.json               (+3 missing AG base spells + Pactweaver class tags)
- data/a5e/spells_rare_ag.json       (154 official AG Rare Spells from Foundry, rare=True)
- data/a5e/spells_ddg.json           (12 Dungeon Delver's Guide spells + Amber Prince's Shocking Grasp rare)
- data/a5e/spells_planestrider.json  (13 Planestrider's Journal spells + 3 embedded Rare variants)
- data/a5e/spells_gpg.json           (tags official Pactweaver GPG spells)
- data/a5e/spells_sott.json          (Secrets of the Tome Ch. 4: 91 new spells + ~440 Rare variants, rare=True)
"""

from __future__ import annotations

import glob
import json
import re
import sys
from pathlib import Path
import pymupdf as fitz

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sync_a5e_foundry import (
    FOUNDRY_PACKS,
    STYLE_A5E,
    format_maneuver,
    format_spell,
)
from sync_a5e_pdfs import clean_pdf_text, extract_page_columns

PDF_BASE = Path(r"G:\My Drive\RPG\DnD 5e\3rd Party\Level Up")
OUT_A5E = REPO_ROOT / "data" / "a5e"

_FOUNDRY_CLASS_MAP = {
    "artificer": "Artificer",
    "bard": "Bard",
    "cleric": "Cleric",
    "druid": "Druid",
    "herald": "Herald",
    "pactweaver": "Pactweaver",
    "ranger": "Ranger",
    "sorcerer": "Sorcerer",
    "warlock": "Warlock",
    "wielder": "Wielder",
    "witch": "Witch",
    "wizard": "Wizard",
    "elementalistair": "Elementalist (Air)",
    "elementalistearth": "Elementalist (Earth)",
    "elementalistfire": "Elementalist (Fire)",
    "elementalistwater": "Elementalist (Water)",
}

# Official Pactweaver Base Spell List (Secrets of the Tome pp. 53-54)
PACTWEAVER_BASE_SPELLS = {
    # Cantrips
    "altered strike", "guidance", "mage hand", "message", "poltergeist fling",
    "prestidigitation", "sacred flame", "spare the dying", "thaumaturgy",
    # Level 1
    "ceremony", "comprehend languages", "detect evil and good", "detect magic",
    "find familiar", "identify", "protection from evil and good", "unseen servant",
    "fey tongue",  # GPG
    # Level 2
    "augury", "detect thoughts", "gentle repose", "mental grip", "see invisibility",
    "spiritual weapon", "magic map",  # DDG
    "abstraction", "subliminal messenger",  # GPG
    # Level 3
    "anti-undeath shell", "clairvoyance", "counterspell", "death scream",
    "dispel magic", "magic circle", "nondetection", "sending", "speak with dead",
    "spirit guardians", "tongues", "unseen worker",
    "compulsive urge", "eavesdrop",  # GPG
    # Level 4
    "ancestral ward", "arcane eye", "banishment", "death ward", "divination",
    "life beyond life", "locate creature", "mindshield", "phantasmal killer",
    "private sanctum", "arcane mirror",  # DDG
    # Level 5
    "antilife shell", "awaken", "dispel evil and good", "hallow", "scrying",
    # Level 6
    "find the path", "forbiddance", "guards and wards", "instant summons",
    "magic jar", "speak with spirit", "true seeing",
    # Level 7
    "call the dead", "etherealness", "sequester", "symbol",
    # Level 8
    "antipathy/sympathy", "glibness", "mind blank",
    # Level 9
    "astral projection", "foresight", "imprisonment", "strength of the dead",
    "antimagic zone",  # DDG
}


def _normalize_classes_str(raw: str) -> str:
    if not raw:
        return ""
    seen: list[str] = []
    for part in raw.replace(";", ",").split(","):
        tok = part.strip()
        if not tok:
            continue
        mapped = _FOUNDRY_CLASS_MAP.get(tok.lower().replace(" ", ""), tok.title())
        if mapped not in seen:
            seen.append(mapped)
    return ", ".join(seen)


def _add_pactweaver_if_listed(spell_item: dict, base_name: str | None = None) -> None:
    key = (base_name or spell_item["name"]).strip().lower()
    if key in PACTWEAVER_BASE_SPELLS:
        cur = _normalize_classes_str(spell_item.get("classes") or "")
        parts = [p.strip() for p in cur.split(",") if p.strip()]
        if "Pactweaver" not in parts:
            parts.append("Pactweaver")
        spell_item["classes"] = ", ".join(parts)


def _norm_key(s: str) -> str:
    s = (s or "").lower().strip()
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2013", "-").replace("\u2014", "-")
    s = re.sub(r"\s+", " ", s)
    return s


def _reflow_paragraphs(lines: list[str]) -> str:
    """Join wrapped PDF column lines into clean paragraphs while preserving bold lead-ins and bullets."""
    if not lines:
        return ""
    paras: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            joined = " ".join(buf)
            joined = re.sub(r"([a-z])-\s+([a-z])", r"\1\2", joined)
            joined = re.sub(r"\s{2,}", " ", joined).strip()
            if joined:
                paras.append(joined)
            buf.clear()

    para_start_re = re.compile(
        r"^(?:•|[-–]\s|\d+\s+Round|\d+\+?\s+Rounds|"
        r"Cast at Higher Levels\.|At Higher Levels\.|"
        r"Rare:|"
        r"[A-Z][A-Za-z'’ \-]{1,36}\.\s+[A-Z]|"
        r"Table:\s|"
        r"“)"
    )
    for ln in lines:
        s = ln.strip()
        if not s:
            _flush()
            continue
        if para_start_re.match(s) and buf:
            _flush()
        buf.append(s)
        # Flush closing quote line
        if s.endswith("”") and len(buf) <= 4 and buf[0].startswith("“"):
            _flush()
    _flush()
    return "\n\n".join(paras)


# ---------------------------------------------------------------------------
# 1. Official GPG Destinies (Annual 2022 & Annual 2023)
# ---------------------------------------------------------------------------


def sync_destinies() -> int:
    path = OUT_A5E / "destinies.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    # Keep original AG destinies, replace/append GPG destinies idempotently
    base_items = [x for x in payload["items"] if x.get("reference") == "A5e AG"]

    gpg_destinies = [
        {
            "name": "Prophecy",
            "description": "You are tangled in the threads of a prophecy foretold by the Fate Spinner, her cults, or another powerful prescient entity. This prophecy may promise you great riches and immense power, or it may threaten you with visions of a grim death. Nonetheless, you live each day with the knowledge that your destiny is both greater than yourself, and out of your hands. Consult with the Narrator to come up with a prophecy suitable to the setting and campaign.",
            "src_inspiration": "Foresight. You know in your very being that all things follow naturally from one another in a deterministic pattern, and that by planning in the present you secure the future. You gain inspiration when enacting plans for the future or when a course of action you set in motion pays off in the long run.\n\nMake a plan that snatches victory from the jaws of defeat, make a fool of a foe by remaining one step ahead of them, supply your allies with vital information, sow false or deceptive information among your foes, lay the groundwork for something that won't pay off until potentially well after the end of your life.",
            "inspiration_feat": "Preordained Fate. Your death is already prophesied; anything that arrives sooner is merely an invigorating taste of what's to come. When you have 0 hit points at the end of another creature's turn, you can spend your inspiration to gain 1 hit point. When you do, move your position in initiative to immediately after that creature's turn, and take your turn normally.",
            "fullfillment": "Total Clarity. It all makes sense. The prophecy that's followed you all your life has come together and now you are freed from the bonds of fate.\n\nIf the fulfillment of this prophecy results in your death, you get one final chance to alter the prophecy before you pass; treat this as equivalent to a wish spell, which you utter with your dying breath before passing on, impossible to resurrect.\n\nIf you survive the fulfillment of the prophecy, you gain a new lease on life. Having broken free from the tightest shackles of all, your will has been forged to be unbendable. While you have inspiration, you automatically succeed on saving throws against effects that would cause you to become charmed, confused, frightened, stunned, or paralyzed.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Slayer",
            "description": "There are many in the world who fight terrible evils to protect others. They battle back the clutching hand of death for another day, then enjoy a well-earned, peaceful retirement. For the Slayer, however, these battles are their calling—whether they like it or not. Such people may be fated to battle a powerful being and their minions, a specific kind of monster, like werewolves, or an entire category of creature, such as the undead. Consult with the Narrator to come up with a foe suitable to the setting and campaign.",
            "src_inspiration": "War of Attrition. You gain Inspiration whenever you strike a blow against an especially powerful creature related to your destiny (but not necessarily your specific destined foe).\n\nForce the powerful enemy's retreat, obtain an item important to their defeat, gain a significant insight into their location or intentions, defeat one of their trusted lieutenants.",
            "inspiration_feat": "Slayer's Gift. Fighting the creatures of darkness hones both your mental and physical prowess. After you roll an ability check, attack roll, or saving throw but before you know the outcome, you may spend your inspiration to add a +5 bonus to that roll.",
            "fullfillment": "Eyes of the Slayer. You have stared the darkness in the eye and now few can meet your gaze. While you are not incapacitated, you can use a bonus action to fix any hostile creature within 20 feet of you with an unsettling look, seeming to stare into its very soul. The creature makes a Wisdom saving throw with a DC equal to your passive Intimidation score. On a failure, it is frightened until the end of its next turn. On a success, it is immune to this ability for 24 hours.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Darkness",
            "description": "Darkness is not good or evil, it is that which obscures. Darkness is the unknown and the fear of discovery. Darkness is a veil, a barrier that can mask the predator or guard the innocent from what they can't understand. Those with a destiny of darkness tend to be mysterious, shifty, and are only comfortable behind multiple layers of lies and manipulations. They are often arrogant, but not cruel—after all, only they know what lies behind the veil and it is their duty to guard such knowledge from prying eyes and unprepared minds.",
            "src_inspiration": "Obfuscation. You draw inspiration from learning and keeping secrets or using those secrets for your own ends. You gain inspiration whenever you learn hidden or forbidden information and when you manipulate others.\n\nLearn a hidden truth, manipulate someone into doing something to your benefit they wouldn't normally do, keep something hidden against harsh scrutiny to your betterment or the betterment of others.",
            "inspiration_feat": "Misdirection. You know how to twist eyes and ears away from the truth. Whenever you or an ally you can see fails a Deception check, you can use your reaction to spend your inspiration and undo any consequences of that failed check.",
            "fullfillment": "Shadowy Figure. Prying eyes find you obscured by shifting shadows. You gain an expertise die on Stealth checks. In addition, you are considered lightly obscured by dim light while in areas of bright light. While in areas of dim light you are considered heavily obscured, as if you were in an area of darkness.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Death",
            "description": "All things end. This is right, this is nature. Death is a part of life, defending others often requires death, and unnaturally extended lives often require ending. Those with a destiny of death are deliverers of finality. There may be a specific person or type of creature they are devoted to ending, or it may be life in general.",
            "src_inspiration": "Endings. You draw inspiration from the ending of lives, specifically lives of greater import whose ending is felt by others. You gain inspiration whenever you are directly responsible for ending the life of something meaningful, whether it's that of a particularly powerful monster or a more abstract \"life\", such as the practice of a time-honored tradition.\n\nKill or participate in killing a creature with CR equal to or higher than your class level, end an established organization, stop a long-standing tradition, break something ancient.",
            "inspiration_feat": "Death-Scent. You are intricately familiar with the cycle of life and death and its many interruptions. As a bonus action, you can spend your inspiration to detect the location of either undead creatures or inanimate corpses within 60 feet of yourself. You learn the CR of any undead you detect in this way, as well as two of the following for a single undead (chosen after learning their location and CR): resistances, immunities, vulnerabilities, what languages it speaks, or its Armor Class.\n\nYou learn the general cause of death for any corpse you detect with this ability, its CR in life, and its creature type. You also gain advantage on all Medicine checks to examine a corpse you have detected in this way if you choose to exhume and study it.",
            "fullfillment": "Deathly Aura. You are an end-bringer, a frightful harbinger of the inevitable when you want to be. As an action, you can spend your inspiration to emit a deathly aura in a 30-foot radius around yourself that remains for a number of rounds equal to your proficiency bonus. Whenever a creature enters your deathly aura for the first time on their turn or starts their turn there they must make a Wisdom saving throw with a DC equal to 10 + your Constitution bonus + your proficiency bonus. On a failed save, creatures are frightened of you until your deathly aura ends. In addition, all creatures that enter your deathly aura or start their turn there make death saving throws and Constitution saving throws at disadvantage.\n\nWhen you activate this ability, you can choose a number of creatures equal to your proficiency modifier to exclude from this effect.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Fire",
            "description": "Fire can be put to work, but it has no goal in mind, no plans for the future beyond spreading and burning bright. Fire is impulsive, destructive, and beautiful. Those with a destiny of fire tend to be rabble rousers and instigators, brash and bold. They take up causes as burning beacons, only to abandon them once passions have cooled. They are beings of passion and wrath, and they often love and care deeply while leaving nought but ashes in their wakes.",
            "src_inspiration": "Passion. You draw inspiration from ignited passions in yourself and others. You gain inspiration whenever you passionately adopt a new love, cause, or interest, and whenever you rally others to do the same.\n\nDevote yourself to a new cause, become passionately enraged at something new, rally a large number of NPCs to fight, fall deeply in love.",
            "inspiration_feat": "Ignite. Your passions ignite and your current obsession possesses you. You may spend your inspiration as a reaction to ignite a skill, spell school, or combat tradition of your choice for a number of rounds equal to your proficiency modifier. Any check made in an ignited skill, and any spell attack roll made for an ignited spell school or attack roll made as part of a combat maneuver from an ignited combat tradition gains an expertise die. You can end this effect early without spending an action.",
            "fullfillment": "Blazing Soul. You are the heart of the inferno, a cackling spark that sets the world ablaze. You are immune to fire damage. When you activate your Ignite feature, you can choose to literally cloak yourself in flame for the same duration. Unattended objects within 5 feet catch fire, you shed light as a torch, and any weapon or spell attack you make during this time deals an additional 4 (2d4) fire damage.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Ice",
            "description": "The ice is quiet, a still and solemn thing content to merely be. Ice is uncaring, stubborn, and somber. Those with a destiny of ice are harsh and calculating, slow and purposeful. They tend towards the distant and the calm, unnerved by the bustle of activity and reassured by isolation and stillness. They are beings of cold calculation and unwavering ideals, bulwarks against change who work to keep the world as it is.",
            "src_inspiration": "Frigid Stillness. You draw inspiration from contemplation and stillness. You gain inspiration whenever you spend extended time alone tending to your own quiet interests.\n\nComplete a complicated or difficult task on your own, finish crafting a complex item, spend at least 24 hours in relative isolation and silence.",
            "inspiration_feat": "Chill Emotions. Your mind is set and steady and you can easily center yourself even amidst chaos. As an action, you may spend your inspiration to immediately end the charmed, confused, frightened, and rattled conditions on yourself.",
            "fullfillment": "Glacial Soul. You are the core of the glacier, an unshiftable constant chill. You are immune to cold damage. Whenever you use your Chill Emotions inspiration feature you can choose to become encased in impervious ice until the beginning of your next turn. While this feature is active, you are immune to all damage but cannot take any actions, bonus actions, or reactions.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Light",
            "description": "Light is that which reveals and purifies, merciless and true. Light exposes and tears away at all deception until only the bare and naked reality is left shivering at the universe's attention. Truth is the highest calling, a purifying radiance that burns away lies and leaves only what is real. Those with a destiny of light tend to be straightforward and direct, interested in justice and what is right. They rarely care about any consequences of their prying or the complexities of situations, only that the raw unfiltered truth and reality is revealed for all to see.",
            "src_inspiration": "Revelation. You draw inspiration from uncovering and exposing lies or secrets. You gain inspiration whenever you uncover a lie that someone went to great lengths to hide.\n\nPublicly reveal a lie or scandal, solve a mystery, crack a code, expose corruption, or learn lost information.",
            "inspiration_feat": "Truth Seeking. You know how to uncover the hidden and discern the truth. Whenever you fail an Insight or Perception check, you can use your reaction to spend your inspiration and learn any information that would have been gained by succeeding on the check.",
            "fullfillment": "Illuminating Figure. Your prying eyes see past even the most tightly woven lies. You gain an expertise die on Insight checks and on all checks to find hidden enemies and see through illusions.",
            "reference": "A5e GPG 2022",
        },
        {
            "name": "Return to Glory",
            "description": "Some adventurers hang up their swords and put away their spellbooks, only to find that they have to take them up again. This may be a story of fulfilling one's true potential, achieving a glory always longed for, or even one of redemption and penance for a past life of violence or treachery.\n\nSpecial Feature — Former Self: Upon character creation, also create a version of your character that represents who they once were, up to 10 levels higher than whatever your adventure starts at.",
            "src_inspiration": "Memory. You are both haunted and driven by who you once were. You gain inspiration whenever you score a critical with an ability check your former self had proficiency in, or overcome something that you could not in your past adventures.\n\nDefeat a foe who you had previously lost to, face a fear you developed from your previous life adventuring, restore (or destroy) an item, relationship, or group that was iconic of your old adventures, subvert or fulfill the expectations of someone who knew you before.",
            "inspiration_feat": "Things Remembered. As a reaction, you may spend your inspiration to use the proficiency bonus and ability score of your former self to make a single attack roll, ability check, or saving throw.",
            "fullfillment": "Reborn. You have either found your stride again, or decided who you once were is not who you will be again. Either way, you are the stuff of legends. You gain a +1 bonus on all attack rolls, ability checks, and saving throws.\n\nIn addition, you may use Things Remembered twice per long rest without using inspiration. If you reach a level equal to or surpassing your Former Self, you can use that feature to instead gain a +5 to the roll before you know the outcome as your excellence shines through.",
            "reference": "A5e GPG 2023",
        },
        {
            "name": "Preservation",
            "description": "The last remaining guardian of a sacred location, the keeper of an important relic, the only practitioner of an endangered tradition. Those with the Preservation destiny are the last bastion against something significant disappearing from the world. The reason and nature of what they are protecting can take many shapes, but one thing is certain: without them, it will be lost forever. Work with your Narrator to define the nature of what you are trying to protect.",
            "src_inspiration": "Save and Protect. You understand the importance of protecting the knowledge of those who came before you, their traditions and their creations. You gain inspiration whenever you help preserve something ancient.\n\nRecover a scroll of lost knowledge, practice an endangered language, protect an important historic or religious site, preserve an ancient relic, learn a custom or technique of an old society.",
            "inspiration_feat": "Preserved Lore. Your experience with maintaining ancient traditions and customs can help you remember the strangest bits of knowledge. Whenever you or an ally you can see fails an Arcana, Culture, History, Nature, or Religion roll, you can use a reaction to learn any information that would have been gained from a successful check.",
            "fullfillment": "It Will Remain. Your efforts have been rewarded with a place of strength and followers to maintain it and carry on your legacy. You gain a grade 5 stronghold (at no cost, but which you are unable to sell) that is appropriate to your preservation efforts, such as a library, menagerie, sacred grove, temple, or training hall. Your stronghold also has a garrison with a number of soldiers equal to your stronghold's staff level instead of half that number. Finally, you can grant the benefits of your stronghold feat to one ally that has spent at least a week at your stronghold (changeable once per long rest).",
            "reference": "A5e GPG 2023",
        },
        {
            "name": "Foundation",
            "description": "Characters with the Foundation destiny wish to create something new, something big, something important; and to do it from scratch. This can mean founding a city, starting a large organization, or even their very own culture. What's important is that it didn't exist before they arrived, and it will continue to do so long after they are gone. The world will be changed, at least in some way, and it will have been thanks to them.",
            "src_inspiration": "If You Build It. You draw inspiration by causing enduring change.\n\nEstablish an alliance, craft a rare spell or magic item, take an apprentice, create or build an enduring structure such as a statue or building, invest in a business, neighborhood, or promising individual, start a family (found or otherwise).",
            "inspiration_feat": "I've Got a Dream. You have developed a great deal of personal magnetism in the pursuit of your vision. If you or a friendly creature you can hear fails a Persuasion check, you can spend your inspiration to succeed instead. Note that this does not necessarily get you everything you wanted out of the conversation or negotiation, but does mean that the other creature is inclined to view you and your goals favorably.",
            "fullfillment": "They Will Come. You gain a grade 5 stronghold (at no cost, but which you are unable to sell) connected to the lasting change you want to make in the world, such as a castle, guildhouse, laboratory, or workshop. Your passion has also inspired others: you gain one additional free follower for every 5 class levels you have. These followers are dedicated to your cause, and if they leave your service or die, you can replace them for no cost upon returning to your stronghold.",
            "reference": "A5e GPG 2023",
        },
    ]

    all_items = base_items + gpg_destinies
    all_items.sort(key=lambda x: x["name"].lower())
    payload["items"] = all_items
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {path.relative_to(REPO_ROOT)}: {len(all_items)} destinies ({len(base_items)} AG + {len(gpg_destinies)} GPG)")
    return len(all_items)


# ---------------------------------------------------------------------------
# 2. Combat Maneuvers (AG gap + Pets & Sidekicks Beast Unity)
# ---------------------------------------------------------------------------


def sync_maneuvers() -> tuple[int, int]:
    # 2a. Fill missing AG core/basic maneuvers in combat_maneuvers.json from Foundry
    cm_path = OUT_A5E / "combat_maneuvers.json"
    cm_payload = json.loads(cm_path.read_text(encoding="utf-8"))
    existing_names = {x["name"].strip().lower() for x in cm_payload["items"]}

    added = 0
    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "maneuvers" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        if (d.get("system") or {}).get("source") != "adventurersGuide":
            continue
        nm = d["name"].strip()
        if nm.lower() in existing_names:
            continue
        item = format_maneuver(d, "A5e AG")
        # Normalize basic maneuver naming cleanly
        if item["tier"] == "0":
            item["tradition"] = "Basic"
        cm_payload["items"].append(item)
        existing_names.add(nm.lower())
        added += 1

    cm_payload["items"].sort(key=lambda x: (x.get("tradition", ""), int(x.get("tier") or 0), x["name"].lower()))
    cm_path.write_text(json.dumps(cm_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {cm_path.relative_to(REPO_ROOT)}: {len(cm_payload['items'])} maneuvers (+{added} AG gap)")

    # 2b. Extract Beast Unity Combat Tradition (14 maneuvers) from Pets & Sidekicks pp. 45-47
    doc = fitz.open(PDF_BASE / "Lvl-Up_PetsSidekicks-Digital-08012025.pdf")
    raw_lines: list[str] = []
    for pg in (45, 46, 47):
        for ln in extract_page_columns(doc[pg - 1]):
            s = clean_pdf_text(ln).strip()
            if s in {"Chapter 3: Character Options", "Pets & Sidekicks"}:
                continue
            if s == "Class Features":
                break
            raw_lines.append(s)
    doc.close()

    # Trim intro before first maneuver ("Bounding Charge (1 point)")
    start_idx = next(i for i, ln in enumerate(raw_lines) if ln.startswith("Bounding Charge"))
    man_lines = raw_lines[start_idx:]

    hdr_re = re.compile(r"^(.+?)\s*\((\d+)\s*points?\)$", re.I)
    meta_re = re.compile(r"^(\d+)(?:st|nd|rd|th)\s+degree\s+Beast\s+Unity\s+(.+)$", re.I)

    beast_unity: list[dict] = []
    i = 0
    while i < len(man_lines):
        m = hdr_re.match(man_lines[i])
        if m and i + 1 < len(man_lines) and meta_re.match(man_lines[i + 1]):
            name = m.group(1).strip()
            exertion = m.group(2).strip()
            mm = meta_re.match(man_lines[i + 1])
            tier = mm.group(1).strip()
            act_raw = mm.group(2).strip()
            is_stance = "stance" in act_raw.lower()
            act_low = act_raw.lower()
            if "bonus action" in act_low:
                act_code = "BA"
            elif "reaction" in act_low:
                act_code = "R"
            else:
                act_code = "A"
            if is_stance:
                act_code = f"{act_code} (Stance)"
            i += 2
            body: list[str] = []
            while i < len(man_lines):
                if hdr_re.match(man_lines[i]) and i + 1 < len(man_lines) and meta_re.match(man_lines[i + 1]):
                    break
                body.append(man_lines[i])
                i += 1
            beast_unity.append({
                "name": name,
                "tier": tier,
                "tradition": "Beast Unity",
                "exertion": exertion,
                "activation": act_code,
                "description": _reflow_paragraphs(body),
                "reference": "A5e Pets & Sidekicks",
            })
        else:
            i += 1

    pets_m_path = OUT_A5E / "maneuvers_pets.json"
    pets_m_payload = {"style": STYLE_A5E, "kind": "combat_maneuvers", "items": beast_unity}
    pets_m_path.write_text(json.dumps(pets_m_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {pets_m_path.relative_to(REPO_ROOT)}: {len(beast_unity)} Beast Unity maneuvers")
    return len(cm_payload["items"]), len(beast_unity)


# ---------------------------------------------------------------------------
# 3. Spells: AG gap + AG Rare + DDG + Planestrider + GPG Pactweaver tags + SotT
# ---------------------------------------------------------------------------


def _format_foundry_spell_clean(d: dict, ref_book: str, *, force_rare: bool = False) -> dict:
    item = format_spell(d, ref_book)
    item["classes"] = _normalize_classes_str(item.get("classes") or "")
    is_rare = force_rare or bool((d.get("system") or {}).get("rare", False))
    if is_rare:
        item["rare"] = True
    return item


def _parse_standard_spell_block(name: str, lines: list[str], ref_book: str) -> tuple[dict, list[dict]]:
    """Parse a standard A5e spell block (Planestrider / Secrets of the Tome) + any embedded Rare variants."""
    # First non-empty line is level/school e.g. "4th-level (evocation; arcane, acid)" or "Cantrip (evocation; earth, fire)"
    # Sometimes wraps across 2 lines until ')'
    idx = 0
    hdr_parts = []
    while idx < len(lines):
        hdr_parts.append(lines[idx])
        joined = " ".join(hdr_parts)
        idx += 1
        if ")" in joined:
            break
    hdr = " ".join(hdr_parts)
    lvl = "0"
    if re.match(r"cantrip", hdr, re.I):
        lvl = "0"
    else:
        ml = re.match(r"(\d+)(?:st|nd|rd|th)-level", hdr, re.I)
        if ml:
            lvl = ml.group(1)
    ms_out = re.match(
        r"^(?:Cantrip|\d+(?:st|nd|rd|th)-level)\s+(abjuration|conjuration|divination|enchantment|evocation|illusion|necromancy|transmutation)\s*\(",
        hdr,
        re.I,
    )
    if ms_out:
        school = ms_out.group(1).strip().title()
        msec_in = re.search(r"\(([^)]+)\)", hdr)
        sec_tags = msec_in.group(1).strip() if msec_in else ""
    else:
        ms = re.search(r"\(([^;)]+)", hdr)
        school = ms.group(1).strip().title() if ms else ""
        msec = re.search(r";\s*([^)]+)\)", hdr)
        sec_tags = msec.group(1).strip() if msec else ""

    # Parse metadata lines (Classes:, Casting Time:, Range:, Target:, Area:, Components:, Duration:, Saving Throw:)
    meta_keys = (
        "Classes:", "Casting Time:", "Range:", "Target:", "Target / Area:",
        "Area:", "Components:", "Duration:", "Saving Throw:",
    )
    meta: dict[str, str] = {}
    cur_key: str | None = None
    while idx < len(lines):
        ln = lines[idx]
        matched_key = None
        for k in meta_keys:
            if ln.startswith(k):
                matched_key = k
                break
        if matched_key:
            cur_key = matched_key[:-1]
            meta[cur_key] = ln[len(matched_key):].strip()
            idx += 1
            continue
        # Continuation line of multi-line metadata (e.g. Classes wrapping onto 2nd line, Components, Saving Throw)
        if cur_key and idx < len(lines):
            # Stop continuation if line looks like prose body
            if cur_key in {"Classes", "Components", "Target", "Area", "Target / Area", "Saving Throw", "Duration", "Range", "Casting Time"}:
                if (
                    len(ln) < 65
                    and not ln.endswith(".")
                    and not re.match(r"^(?:You |When |A |An |The |This |Up to |Each |Choose |Make |Target|For the |Until |With |In |On |At |If |Dark |Light |Creatures )", ln)
                    and (
                        (cur_key == "Classes" and re.match(r"^[a-z, ]+$", ln.lower()))
                        or (cur_key == "Components" and ")" in ln and "(" not in ln)
                        or (cur_key == "Saving Throw" and len(ln.split()) <= 5 and ln[0].islower())
                        or (cur_key in {"Target", "Area", "Target / Area"} and len(ln.split()) <= 8 and ln[0].islower())
                    )
                ):
                    meta[cur_key] = (meta[cur_key] + " " + ln).strip()
                    idx += 1
                    continue
        break

    body_lines = lines[idx:]
    classes_str = _normalize_classes_str(meta.get("Classes") or "")
    casting_time = meta.get("Casting Time") or "1 action"
    ritual = "ritual" in casting_time.lower() or "ritual" in hdr.lower()
    range_str = meta.get("Range") or ""
    components = meta.get("Components") or ""
    duration = meta.get("Duration") or "Instantaneous"
    concentration = "concentration" in duration.lower()
    target_area = meta.get("Target / Area") or meta.get("Target") or meta.get("Area") or ""
    save_str = meta.get("Saving Throw") or ""

    # Separate embedded "Rare: <Name>. <Text>" variants while keeping them in description too
    full_body = _reflow_paragraphs(body_lines)

    header_md = []
    if classes_str:
        header_md.append(f"**Classes:** {classes_str}")
    if sec_tags:
        header_md.append(f"**Spell Schools:** {school} ({sec_tags})" if school else f"**Spell Schools:** {sec_tags}")
    if target_area:
        header_md.append(f"**Target / Area:** {target_area}")
    if components:
        header_md.append(f"**Components:** {components}")
    if save_str:
        header_md.append(f"**Saving Throw:** {save_str}")

    desc_md = ("  \n".join(header_md) + "\n\n" + full_body) if header_md else full_body

    base_item = {
        "name": name,
        "level": lvl,
        "school": school,
        "classes": classes_str,
        "casting_time": casting_time,
        "range": range_str,
        "components": components,
        "duration": duration,
        "ritual": ritual,
        "concentration": concentration,
        "rare": False,
        "description": desc_md,
        "reference": ref_book,
    }
    _add_pactweaver_if_listed(base_item)

    # Extract embedded Rare: variants as standalone rare=True entries
    embedded_rares: list[dict] = []
    for rm in re.finditer(r"(?:^|\n\n)Rare:\s*([^.\n]+)\.\s*(.+?)(?=(?:\n\nRare:|\Z))", full_body, re.S):
        r_name = rm.group(1).strip()
        r_text = rm.group(2).strip()
        if not r_name or not r_text:
            continue
        r_desc = (
            f"**Rare Spell Variant of *{name}*.**"
            + (f"  \n**Classes:** {base_item['classes']}" if base_item["classes"] else "")
            + (f"  \n**Components:** {components}" if components else "")
            + f"\n\n{r_text}"
        )
        embedded_rares.append({
            "name": r_name,
            "level": lvl,
            "school": school,
            "classes": base_item["classes"],
            "casting_time": casting_time,
            "range": range_str,
            "components": components,
            "duration": duration,
            "ritual": ritual,
            "concentration": concentration,
            "rare": True,
            "description": r_desc,
            "reference": ref_book,
        })

    return base_item, embedded_rares


def sync_all_spells() -> dict[str, int]:
    counts: dict[str, int] = {}

    # 3a. AG base spells gap + Pactweaver tags in data/a5e/spells.json
    ag_path = OUT_A5E / "spells.json"
    ag_payload = json.loads(ag_path.read_text(encoding="utf-8"))
    ag_existing = {_norm_key(x["name"]) for x in ag_payload["items"]}

    ag_added = 0
    ag_rare_items: list[dict] = []
    ddg_items: list[dict] = []

    for f in sorted(glob.glob(str(FOUNDRY_PACKS / "spells" / "**" / "*.json"), recursive=True)):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        sys_d = d.get("system") or {}
        src = sys_d.get("source") or ""
        if src == "adventurersGuide":
            if sys_d.get("rare"):
                nk = _norm_key(d["name"])
                # Three DDG rare spells were tagged adventurersGuide in Foundry
                if nk in {
                    "amber prince's shocking grasp",
                    "finor's imprisoning skeletal hands",
                    "vornift's ecstatic conjure aberration",
                }:
                    it = _format_foundry_spell_clean(d, "A5e DDG", force_rare=True)
                    ddg_items.append(it)
                else:
                    it = _format_foundry_spell_clean(d, "A5e AG", force_rare=True)
                    ag_rare_items.append(it)
            else:
                if _norm_key(d["name"]) not in ag_existing:
                    it = _format_foundry_spell_clean(d, "A5e AG")
                    it["rare"] = False
                    ag_payload["items"].append(it)
                    ag_existing.add(_norm_key(d["name"]))
                    ag_added += 1
        elif src == "dungeonDelversGuide":
            it = _format_foundry_spell_clean(d, "A5e DDG")
            it["rare"] = bool(sys_d.get("rare", False))
            _add_pactweaver_if_listed(it)
            ddg_items.append(it)

    for it in ag_payload["items"]:
        it["classes"] = _normalize_classes_str(it.get("classes") or "")
        _add_pactweaver_if_listed(it)
    ag_payload["items"].sort(key=lambda x: x["name"].lower())
    ag_path.write_text(json.dumps(ag_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    counts["spells_ag"] = len(ag_payload["items"])
    print(f"Updated {ag_path.relative_to(REPO_ROOT)}: {len(ag_payload['items'])} spells (+{ag_added} AG gap, Pactweaver tagged)")

    # Backfill missing classes on Foundry Rare Spells (AG + DDG) from AG/DDG/GPG base spells
    gpg_path = OUT_A5E / "spells_gpg.json"
    gpg_payload = json.loads(gpg_path.read_text(encoding="utf-8"))
    all_base_for_rare = sorted(
        [(sp["name"], sp) for sp in ag_payload["items"] + ddg_items + gpg_payload["items"] if not sp.get("rare")],
        key=lambda kv: -len(kv[0]),
    )
    _RARE_BASE_OVERRIDES = {
        "alton's learned palate": "create food and water",
        "amber prince's shocking grasp": "shocking grasp",
        "celestial's gift": "lesser restoration",
        "crystal pillar": "shield",
        "delayed blast": "fireball",
        "dismissal": "dispel evil and good",
        "finor's imprisoning skeletal hands": "skeletal hands",
        "forceful grasp": "arcane hand",
        "furious strike": "true strike",
        "greater arcane lock": "arcane lock",
        "hallucinatory domicile": "hallucinatory terrain",
        "icy displeasure": "banishment",
        "improved identify": "identify",
        "mighty wind": "gust of wind",
        "resounding thunderwave": "thunderwave",
        "vornift's ecstatic conjure aberration": "conjure aberration",
        "witlock's incriminating trace magic aura": "trace magic aura",
    }
    _RARE_CLASS_FALLBACKS = {
        "rynian's potent sufferer's pact": "Cleric, Herald",
    }

    def _inherit_ag_rare_classes(sp_item: dict) -> None:
        nk = _norm_key(sp_item["name"])
        matched_base = None
        if nk in _RARE_BASE_OVERRIDES:
            target = _RARE_BASE_OVERRIDES[nk]
            matched_base = next((b for bn, b in all_base_for_rare if _norm_key(bn) == target), None)
        if matched_base is None:
            for bn, b in all_base_for_rare:
                bn_k = _norm_key(bn)
                if nk.endswith(" " + bn_k) or nk.endswith("’" + bn_k) or nk == bn_k or bn_k in nk:
                    matched_base = b
                    break
        if matched_base is not None:
            if not (sp_item.get("classes") or "").strip():
                sp_item["classes"] = matched_base.get("classes") or ""
            _add_pactweaver_if_listed(sp_item, base_name=matched_base["name"])
        if not (sp_item.get("classes") or "").strip() and nk in _RARE_CLASS_FALLBACKS:
            sp_item["classes"] = _RARE_CLASS_FALLBACKS[nk]

    for it in ag_rare_items:
        _inherit_ag_rare_classes(it)
    for it in ddg_items:
        if it.get("rare"):
            _inherit_ag_rare_classes(it)

    # Write AG Rare Spells
    ag_rare_items.sort(key=lambda x: x["name"].lower())
    ag_rare_path = OUT_A5E / "spells_rare_ag.json"
    ag_rare_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": ag_rare_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counts["spells_rare_ag"] = len(ag_rare_items)
    print(f"Wrote {ag_rare_path.relative_to(REPO_ROOT)}: {len(ag_rare_items)} AG Rare Spells")

    # Write DDG Spells
    ddg_items.sort(key=lambda x: (bool(x.get("rare")), x["name"].lower()))
    ddg_path = OUT_A5E / "spells_ddg.json"
    ddg_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": ddg_items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counts["spells_ddg"] = len(ddg_items)
    print(f"Wrote {ddg_path.relative_to(REPO_ROOT)}: {len(ddg_items)} DDG spells (incl. Amber Prince's Shocking Grasp)")

    # 3b. Tag Pactweaver base spells in data/a5e/spells_gpg.json
    gpg_path = OUT_A5E / "spells_gpg.json"
    gpg_payload = json.loads(gpg_path.read_text(encoding="utf-8"))
    for it in gpg_payload["items"]:
        _add_pactweaver_if_listed(it)
    gpg_path.write_text(json.dumps(gpg_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Updated {gpg_path.relative_to(REPO_ROOT)}: tagged Pactweaver GPG spells")

    # 3c. Extract Planestrider's Journal Spells (pp. 46-51)
    ps_doc = fitz.open(PDF_BASE / "LU_Planestriders_Journal_1.0.pdf")
    ps_lines: list[str] = []
    for pg in range(46, 52):
        for ln in extract_page_columns(ps_doc[pg - 1]):
            s = clean_pdf_text(ln).strip()
            if s in {
                "Planestrider's Journal",
                "Planestrider’s Journal",
                "Chapter 1: People of the Planes | Spells",
                "Chapter 1: People of the Planes\u2002|\u2002Spells",
                "Spectacular Spells",
            } or "People of the Planes" in s and "Spells" in s:
                continue
            ps_lines.append(s)
    ps_doc.close()

    # Remove the Rapid Evolution sidebar callout box lines if interleaved
    lvl_line_re = re.compile(
        r"^(?:Cantrip|\d+(?:st|nd|rd|th)-level)(?:\s+(?:spell|abjuration|conjuration|divination|enchantment|evocation|illusion|necromancy|transmutation))?\s*\(",
        re.I,
    )
    ps_starts = [i - 1 for i in range(1, len(ps_lines)) if lvl_line_re.match(ps_lines[i])]
    ps_items: list[dict] = []
    ps_rares: list[dict] = []
    for idx_pos, start in enumerate(ps_starts):
        end = ps_starts[idx_pos + 1] if idx_pos + 1 < len(ps_starts) else len(ps_lines)
        sp_name = ps_lines[start].strip()
        block = ps_lines[start + 1 : end]
        # Clean the tiny Rapid Evolution size-note sidebar cleanly if present
        cleaned_block = [
            ln for ln in block
            if not ln.startswith("When any effect increases a creature's size to Huge")
            and not ln.startswith("its new height cannot exceed")
            and not ln.startswith("height for its new size category")
            and not ln.startswith("tall Large-sized creature targeted")
            and not ln.startswith("evolution becomes 15 feet tall")
            and not ln.startswith("size past Titanic add 20 feet")
            and not ln.startswith("additional weight determined")
        ]
        # Clean Exposure of Drunath table into clean readable markdown
        if sp_name == "Exposure of Drunath":
            tbl_idx = next((j for j, x in enumerate(cleaned_block) if x.startswith("Table: Exposure of Drunath")), None)
            if tbl_idx is not None:
                cleaned_block = cleaned_block[:tbl_idx] + [
                    "Table: Exposure of Drunath — 1: Ragdrian Total Eclipse (Extreme heat and high gravity; disadvantage on saves against extreme heat and no expertise dice). 2–9: Double Suns (Extreme heat). 10: True Night (Extreme cold). 11–19: Double Suns (Extreme heat). 20: Scarian Total Eclipse (Low gravity)."
                ]
        base_sp, emb_rares = _parse_standard_spell_block(sp_name, cleaned_block, "A5e Planestrider")
        ps_items.append(base_sp)
        ps_rares.extend(emb_rares)

    ps_all = ps_items + ps_rares
    ps_path = OUT_A5E / "spells_planestrider.json"
    ps_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": ps_all}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counts["spells_planestrider_base"] = len(ps_items)
    counts["spells_planestrider_rare"] = len(ps_rares)
    print(f"Wrote {ps_path.relative_to(REPO_ROOT)}: {len(ps_items)} base + {len(ps_rares)} rare Planestrider spells")

    # 3d. Build unified base-spell lookup table for inheriting Secrets of the Tome Rare Spell stats
    base_lookup: dict[str, dict] = {}
    for src_list in (
        ag_payload["items"],
        ddg_items,
        gpg_payload["items"],
        json.loads((OUT_A5E / "spells_moar.json").read_text(encoding="utf-8"))["items"],
        ps_items,
    ):
        for sp in src_list:
            if not sp.get("rare"):
                base_lookup.setdefault(_norm_key(sp["name"]), sp)

    # 3e. Extract Secrets of the Tome Chapter 4 (pp. 102-190)
    sott_doc = fitz.open(PDF_BASE / "Secrets_of_the_Tome.pdf")
    sott_toc = sott_doc.get_toc()
    toc_lvl5 = [
        clean_pdf_text(t).strip()
        for l, t, pg in sott_toc
        if 101 <= pg <= 190 and l == 5 and not t.startswith("_")
    ]

    # Collect visual column-ordered lines across pp. 102-190 (filtering running headers/single letter headers)
    sott_lines: list[str] = []
    for pg in range(102, 191):
        for ln in extract_page_columns(sott_doc[pg - 1]):
            s = clean_pdf_text(ln).strip()
            if not s:
                continue
            if s in {"Secrets of the Tome", "Chapter 4: Spells"}:
                continue
            # Single-letter alphabetical section headers ("A", "B", ..., "Z")
            if len(s) == 1 and s.isalpha() and s.isupper():
                continue
            sott_lines.append(s)
    sott_doc.close()

    # Start right at the first spell ("Accelerando Rare Spell:")
    first_idx = next(i for i, ln in enumerate(sott_lines) if ln.startswith("Accelerando Rare Spell:"))
    sott_lines = sott_lines[first_idx:]

    # Identify all entry boundaries:
    # Type 1: "<Base Spell> Rare Spell:" (possibly split across 2 lines before "Rare Spell:"!)
    # Type 2: New spell title line followed by "(Cantrip|\d+(st|nd|rd|th)-level)...("
    rare_hdr_re = re.compile(r"^(.+?)\s+Rare\s+Spell:\s*(.*)$")

    entries: list[tuple[str, int, int, str]] = []  # (kind, start_idx, meta_start_idx, extra)
    # First scan for markers
    markers: list[tuple[int, str, str, int]] = []  # (line_idx, kind, title_or_base, body_start_idx)
    i = 0
    while i < len(sott_lines):
        ln = sott_lines[i]
        # Check "<Base> Rare Spell:" on one line
        m_rare = rare_hdr_re.match(ln)
        if m_rare and not ln.startswith("Rare:"):
            base_part = m_rare.group(1).strip()
            rest = m_rare.group(2).strip()
            # Sometimes the base spell name wrapped from previous line? Check if rest is empty and next line(s) are the rare name
            markers.append((i, "rare", base_part, i + 1 if not rest else i))
            i += 1
            continue
        # Check if THIS line is "Rare Spell:" or ends with "Rare Spell:" with previous line part of base spell
        if ln.startswith("Rare Spell:") and i > 0:
            base_part = sott_lines[i - 1].strip()
            markers.append((i - 1, "rare", base_part, i + 1))
            i += 1
            continue
        # Check standard new spell: current line is level/school line!
        if lvl_line_re.match(ln) and i > 0:
            # Handle 2-line spell title? Usually 1 line, rarely 2 short Title Case lines
            title_idx = i - 1
            sp_title = sott_lines[title_idx].strip()
            # Check if previous line was also part of a wrapped title (rare, e.g. no punctuation, short, not ending body)
            if (
                title_idx > 0
                and len(sp_title) < 28
                and not sott_lines[title_idx - 1].endswith((".", "!", "?", "”", ")"))
                and not re.match(r"^(?:Classes|Casting|Range|Area|Target|Components|Duration|Saving|Rare:|Cast at|At Higher|\d+\s+Round)", sott_lines[title_idx - 1])
                and len(sott_lines[title_idx - 1]) < 32
                and sott_lines[title_idx - 1][0].isupper()
                and not any(mk[0] == title_idx - 1 for mk in markers)
            ):
                # Check if combined title appears in TOC
                cand = f"{sott_lines[title_idx - 1].strip()} {sp_title}"
                if any(_norm_key(cand) == _norm_key(t) for t in toc_lvl5):
                    title_idx = title_idx - 1
                    sp_title = cand
            markers.append((title_idx, "new", sp_title, i))
            i += 1
            continue
        i += 1

    # Also handle rare spells whose "<Base> Rare Spell:" header wrapped over 2 lines (e.g., "Antipathy/Sympathy\nRare Spell:" already caught above,
    # or "Protection from Evil and\nGood Rare Spell:" -> check against base_lookup/TOC!)
    fixed_markers: list[tuple[int, str, str, int]] = []
    for idx_m, (start_i, kind, label, body_i) in enumerate(markers):
        if kind == "rare" and _norm_key(label) not in base_lookup and start_i > 0:
            prev_ln = sott_lines[start_i - 1].strip()
            cand = f"{prev_ln} {label}"
            if _norm_key(cand) in base_lookup or any(_norm_key(t).startswith(_norm_key(cand) + " rare spell:") for t in toc_lvl5):
                start_i = start_i - 1
                label = cand
        fixed_markers.append((start_i, kind, label, body_i))
    markers = fixed_markers

    sott_new_spells: list[dict] = []
    sott_rare_spells: list[dict] = []
    sott_embedded_rares: list[dict] = []

    # Pass 1: parse all brand-new spells first so they join base_lookup (in case any standalone rare references a SotT spell!)
    raw_rares: list[tuple[str, list[str]]] = []
    for idx_m, (start_i, kind, label, body_i) in enumerate(markers):
        end_i = markers[idx_m + 1][0] if idx_m + 1 < len(markers) else len(sott_lines)
        block = sott_lines[body_i:end_i]
        if kind == "new":
            # Special case: Conjure Aberration in SotT p. 120 includes a stat block? Wait — check if embedded summon table/text exists
            base_sp, emb_rares = _parse_standard_spell_block(label, block, "A5e SotT")
            sott_new_spells.append(base_sp)
            sott_embedded_rares.extend(emb_rares)
            base_lookup.setdefault(_norm_key(label), base_sp)
        else:
            # Rare spell: check if name was on the same line after "Rare Spell:"
            m_same = rare_hdr_re.match(sott_lines[start_i])
            if m_same and m_same.group(2).strip():
                block = [m_same.group(2).strip()] + sott_lines[start_i + 1 : end_i]
            raw_rares.append((label, block))

    # Build a TOC map for exact rare spell names (helps cleanly split multi-line rare spell titles from prose!)
    toc_rare_by_base: dict[str, list[str]] = {}
    for t in toc_lvl5:
        mt = re.match(r"^(.+?)\s+Rare\s+Spell:\s*(.+)$", t)
        if mt:
            b_k = _norm_key(mt.group(1))
            r_nm = re.sub(r"([a-z])([A-Z])", r"\1 \2", mt.group(2).strip())  # fix occasional TOC missing space like OrigamiAnimal
            # preserve Mc/Mac/De or contractions? Only fix when 2+ lowercase before capital and not O' etc.
            r_nm = mt.group(2).strip()
            toc_rare_by_base.setdefault(b_k, []).append(r_nm)

    # Alias map for occasional slight spelling diffs in SotT headers vs AG base spell names
    base_aliases = {
        "blindness/deafness": "blindness/deafness",
        "calm emotions": "calm emotions",
        "conjure animals": "conjure animals",
        "enlarge/reduce": "enlarge/reduce",
        "protection from energy": "protection from energy",
        "antipathy/sympathy": "antipathy/sympathy",
        "dispel evil and good": "dispel evil and good",
        "protection from evil and good": "protection from evil and good",
        "detect evil and good": "detect evil and good",
        "bestow curse": "bestow curse",
        "speak with animals": "speak with animals",
        "speak with dead": "speak with dead",
        "speak with plants": "speak with plants",
        "conjure minor elementals": "conjure minor elementals",
        "conjure woodland beings": "conjure woodland beings",
        "conjure woodland being": "conjure woodland beings",
        "floating disc": "floating disk",
        "crushing haymaker": "crushing haymaker",
        "greater restoration": "greater restoration",
        "lesser restoration": "lesser restoration",
        "locate animals or plants": "locate animals or plants",
        "power word kill": "power word kill",
        "power word stun": "power word stun",
        "power word heal": "power word heal",
        "telepathic bond": "telepathic bond",
        "hero's feast": "heroes' feast",
        "heroes’ feast": "heroes' feast",
        "hunter's mark": "hunter's mark",
        "ray of enfeeblement": "ray of enfeeblement",
        "true seeing": "true seeing",
        "writhing transformation": "writhing transformation",
        "wormway": "wormway",
    }

    unmatched_bases: list[str] = []
    for base_label, block in raw_rares:
        if not block:
            continue
        # Extract the rare spell name (1 or 2 title lines before the opening quote or prose sentence)
        # Use TOC rare names for this base spell if available to nail multi-line titles!
        bk = _norm_key(base_label)
        bk_resolved = base_aliases.get(bk, bk)

        rare_name = ""
        body_start = 1
        # Try matching 1, 2, or 3 joined lines against TOC rare titles for this base spell
        toc_cands = toc_rare_by_base.get(bk, [])
        matched_toc = False
        for take in (1, 2, 3):
            if take <= len(block):
                joined = " ".join(x.strip() for x in block[:take])
                joined_nospace = re.sub(r"\s+", "", _norm_key(joined))
                for tc in toc_cands:
                    if re.sub(r"\s+", "", _norm_key(tc)) == joined_nospace:
                        rare_name = joined
                        body_start = take
                        matched_toc = True
                        break
            if matched_toc:
                break

        if not matched_toc:
            # Heuristic: take first line, and second line if it's clearly a title continuation (no period, short, title-case, not starting with quote or prose)
            title_parts = [block[0].strip()]
            body_start = 1
            while body_start < len(block) and body_start < 3:
                nxt = block[body_start].strip()
                if (
                    not nxt.startswith("“")
                    and not nxt.startswith('"')
                    and not nxt.endswith(".")
                    and len(nxt) <= 40
                    and not re.match(r"^(?:You |When |A |An |The |This |In |On |At |If |For |While |Rather |Your |Each |Choose |Targets? |Creatures? |Instead )", nxt)
                    and nxt[0].isupper()
                ):
                    title_parts.append(nxt)
                    body_start += 1
                else:
                    break
            rare_name = " ".join(title_parts)

        rare_name = re.sub(r"\s{2,}", " ", rare_name).strip()
        body_text = _reflow_paragraphs(block[body_start:])

        base_sp = base_lookup.get(bk_resolved)
        if base_sp is None:
            # Try fuzzy fallback: strip punctuation/spaces
            compact = re.sub(r"[^a-z0-9]", "", bk_resolved)
            for k, v in base_lookup.items():
                if re.sub(r"[^a-z0-9]", "", k) == compact:
                    base_sp = v
                    break
        if base_sp is None:
            unmatched_bases.append(f"{base_label} -> {rare_name}")
            lvl, school, classes, cast, rng, comp, dur, rit, conc = ("0", "", "", "1 action", "", "", "Instantaneous", False, False)
            base_display = base_label
        else:
            lvl = base_sp.get("level", "0")
            school = base_sp.get("school", "")
            classes = base_sp.get("classes", "")
            cast = base_sp.get("casting_time", "1 action")
            rng = base_sp.get("range", "")
            comp = base_sp.get("components", "")
            dur = base_sp.get("duration", "Instantaneous")
            rit = bool(base_sp.get("ritual", False))
            conc = bool(base_sp.get("concentration", False))
            base_display = base_sp["name"]

        desc_parts = [f"**Rare Spell Variant of *{base_display}*.**"]
        if classes:
            desc_parts.append(f"**Classes:** {classes}")
        if comp:
            desc_parts.append(f"**Components:** {comp}")
        desc_md = "  \n".join(desc_parts) + ("\n\n" + body_text if body_text else "")

        sott_rare_spells.append({
            "name": rare_name,
            "level": lvl,
            "school": school,
            "classes": classes,
            "casting_time": cast,
            "range": rng,
            "components": comp,
            "duration": dur,
            "ritual": rit,
            "concentration": conc,
            "rare": True,
            "description": desc_md,
            "reference": "A5e SotT",
        })

    # Combine & deduplicate SotT spells cleanly (preserve order: new spells + rare variants)
    sott_all: list[dict] = []
    seen_sott: set[str] = set()
    for sp in sott_new_spells + sott_embedded_rares + sott_rare_spells:
        k = _norm_key(sp["name"])
        if k in seen_sott:
            continue
        seen_sott.add(k)
        sott_all.append(sp)

    sott_all.sort(key=lambda x: (bool(x.get("rare")), x["name"].lower()))
    sott_path = OUT_A5E / "spells_sott.json"
    sott_path.write_text(
        json.dumps({"style": STYLE_A5E, "kind": "spells", "items": sott_all}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    counts["spells_sott_new"] = len(sott_new_spells)
    counts["spells_sott_embedded_rare"] = len(sott_embedded_rares)
    counts["spells_sott_standalone_rare"] = len(sott_rare_spells)
    counts["spells_sott_total"] = len(sott_all)

    print(
        f"Wrote {sott_path.relative_to(REPO_ROOT)}: {len(sott_all)} total "
        f"({len(sott_new_spells)} new + {len(sott_embedded_rares)} embedded rare + {len(sott_rare_spells)} standalone rare)"
    )
    if unmatched_bases:
        print(f"WARNING — Unmatched SotT rare base spells ({len(unmatched_bases)}):")
        for u in unmatched_bases[:30]:
            print("  -", u)

    # Cross-check against SotT TOC lvl5!
    extracted_keys = {_norm_key(x["name"]) for x in sott_all}
    extracted_compact = {re.sub(r"[^a-z0-9]", "", _norm_key(x["name"])) for x in sott_all}
    missing_from_toc = []
    for t in toc_lvl5:
        mt = re.match(r"^.+?\s+Rare\s+Spell:\s*(.+)$", t)
        target_name = mt.group(1).strip() if mt else t.strip()
        if re.sub(r"[^a-z0-9]", "", _norm_key(target_name)) not in extracted_compact:
            missing_from_toc.append(t)
    print(f"SotT TOC cross-check: {len(toc_lvl5)} TOC entries, {len(missing_from_toc)} missing")
    for m in missing_from_toc[:25]:
        print("  MISSING TOC:", m)

    return counts


def main() -> None:
    sync_destinies()
    sync_maneuvers()
    sync_all_spells()


if __name__ == "__main__":
    main()

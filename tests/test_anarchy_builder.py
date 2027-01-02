"""Unit tests for Shadowrun: Anarchy 2.0 schema and pure builder."""

import json
from pathlib import Path

from app.builders import get_builder
from app.rule_systems import SheetStyle
from app.schemas.registry import parse_character
from app.schemas.shadowrun_anarchy import (
    AmpEffect,
    AmpType,
    AnarchyArmor,
    AnarchyCharacter,
    AnarchyEquipmentItem,
    AnarchySkill,
    AnarchySpecialization,
    AnarchySpell,
    AnarchyWeapon,
    Metatype,
    ShadowAmp,
    WoundMonitor,
)


def _sample_runner(**overrides) -> AnarchyCharacter:
    base = dict(
        name="Razor",
        metatype=Metatype.ORK,
        strength=3,
        agility=4,
        willpower=2,
        logic=2,
        charisma=3,
        edge_current=3,
        edge_base=3,
        keywords=["Ork", "Seattle", "Street Samurai", "Lone Star", "Low Lifestyle"],
        skills=[
            AnarchySkill(
                name="Athletics",
                category="General",
                rating=3,
                attribute="STR",
                alt_attributes=["AGI"],
                specializations=[AnarchySpecialization(name="ranged defense", attribute="AGI")],
            ),
            AnarchySkill(
                name="Ranged Weapons",
                category="Fighting",
                rating=5,
                attribute="AGI",
                specializations=[AnarchySpecialization(name="rifles", attribute="AGI")],
            ),
            AnarchySkill(
                name="Close Combat",
                category="Fighting",
                rating=3,
                attribute="AGI",
                specializations=[AnarchySpecialization(name="unarmed", attribute="AGI")],
            ),
        ],
        shadow_amps=[
            ShadowAmp(
                name="Cybernetic Eyes",
                amp_type=AmpType.CYBERWARE,
                rating=8,
                essence_cost=1.0,
                effects=[AmpEffect(kind="rr_skill", target="Ranged Weapons", value=1)],
            ),
            ShadowAmp(
                name="Wired Reflexes",
                amp_type=AmpType.CYBERWARE,
                rating=6,
                essence_cost=1.0,
            ),
            ShadowAmp(
                name="Reflex Recorders",
                amp_type=AmpType.BIOWARE,
                rating=4,
                essence_cost=0.5,
                effects=[AmpEffect(kind="rr_spec", target="unarmed", value=1)],
            ),
            ShadowAmp(
                name="Customized Shotgun",
                amp_type=AmpType.EQUIPMENT,
                rating=2,
                essence_cost=0.0,
                effects=[AmpEffect(kind="rr_spec", target="rifles", value=1)],
            ),
        ],
        weapons=[
            AnarchyWeapon(name="Unarmed", weapon_type="Unarmed", dv="STR"),
            AnarchyWeapon(name="Knife", weapon_type="Weapon", dv="STR+1"),
            AnarchyWeapon(name="Shotgun", weapon_type="Weapon", dv="8"),
        ],
        armor=[
            AnarchyArmor(name="Kevlar Vest", rating=3, slot="main"),
            AnarchyArmor(name="Armored Clothes", rating=1, slot="alternate"),
        ],
        equipment=[
            AnarchyEquipmentItem(name="Fake SIN", cost=2500),
        ],
    )
    base.update(overrides)
    return AnarchyCharacter(**base)


def test_builder_dispatch_and_no_phb_toggle():
    c = _sample_runner()
    vd = get_builder(c).build()
    assert vd["system_family"] == "sra2"
    assert vd["style_flags"]["show_phb_toggle"] is False
    assert vd["top_bar"]["metatype"] == "Ork"
    assert vd["top_bar"]["racial_quality"] == "Low-light vision"


def test_essence_and_cumulative_penalties():
    c = _sample_runner()
    vd = get_builder(c).build()
    # 6.0 - (1.0 + 1.0 + 0.5) = 3.5 -> Essence <= 5 (-1 magic) and <= 4 (-1 healing)
    assert vd["essence"]["current"] == 3.5
    assert vd["essence"]["display"] == "3.5"
    assert any("1 hit on magic" in p for p in vd["essence"]["penalties"])
    assert any("1 hit on healing" in p for p in vd["essence"]["penalties"])
    assert vd["essence"]["is_critical"] is False

    # Heavy chrome (5.5 essence lost -> 0.5 remaining -> <=1 social disadvantage + critical)
    heavy = _sample_runner(
        shadow_amps=[
            ShadowAmp(name=f"Chrome {i}", amp_type=AmpType.CYBERWARE, rating=1, essence_cost=1.0)
            for i in range(5)
        ] + [ShadowAmp(name="Bio", amp_type=AmpType.BIOWARE, rating=2, essence_cost=0.5)]
    )
    vd_heavy = get_builder(heavy).build()
    assert vd_heavy["essence"]["current"] == 0.5
    assert vd_heavy["essence"]["is_critical"] is True
    assert any("2 hits on magic" in p for p in vd_heavy["essence"]["penalties"])
    assert any("2 hits on healing" in p for p in vd_heavy["essence"]["penalties"])
    assert any("social Tests" in p for p in vd_heavy["essence"]["penalties"])


def test_skill_dice_pools_and_rr_stacking_cap():
    c = _sample_runner()
    vd = get_builder(c).build()
    by_name = {s["name"]: s for s in vd["skills"]}

    # Athletics: 3 + STR(3) = 6; ranged defense: 3 + 2 + AGI(4) = 9
    assert by_name["Athletics"]["dp"] == 6
    assert by_name["Athletics"]["specializations"][0]["dp"] == 9

    # Ranged Weapons: 5 + AGI(4) = 9, RR=1 (smartlink); rifles: 5 + 2 + 4 = 11, RR=2 (smartlink + stock)
    assert by_name["Ranged Weapons"]["dp"] == 9
    assert by_name["Ranged Weapons"]["rr"] == 1
    assert by_name["Ranged Weapons"]["specializations"][0]["dp"] == 11
    assert by_name["Ranged Weapons"]["specializations"][0]["rr"] == 2

    # Close Combat (unarmed): 3 + 2 + 4 = 9, RR=1
    assert by_name["Close Combat"]["specializations"][0]["dp"] == 9
    assert by_name["Close Combat"]["specializations"][0]["rr"] == 1

    # RR must cap at 3 even if stacked beyond 3
    capped = _sample_runner(
        shadow_amps=[
            ShadowAmp(
                name="Overstacked",
                amp_type=AmpType.CYBERWARE,
                rating=10,
                essence_cost=1.0,
                effects=[
                    AmpEffect(kind="rr_attr", target="AGI", value=2),
                    AmpEffect(kind="rr_skill", target="Ranged Weapons", value=2),
                    AmpEffect(kind="rr_spec", target="rifles", value=2),
                ],
            )
        ]
    )
    rw = next(s for s in get_builder(capped).build()["skills"] if s["name"] == "Ranged Weapons")
    assert rw["rr"] == 3
    assert rw["specializations"][0]["rr"] == 3


def test_wound_thresholds_boxes_and_stim_patch():
    c = _sample_runner(
        shadow_amps=[
            ShadowAmp(
                name="Aluminum Bone Lacing",
                amp_type=AmpType.CYBERWARE,
                rating=5,
                essence_cost=1.0,
                effects=[
                    AmpEffect(kind="light_wound_box", value=1),
                    AmpEffect(kind="unarmed_dv_bonus", value=1),
                ],
            ),
            ShadowAmp(
                name="Dermal Plating",
                amp_type=AmpType.CYBERWARE,
                rating=2,
                essence_cost=1.0,
                effects=[AmpEffect(kind="armor_bonus", value=1)],
            ),
        ],
        wounds=WoundMonitor(light=[True, False], serious=[True], incapacitated=False, stim_patch_active=False),
    )
    vd = get_builder(c).build()
    # +1 light box -> 3 total light boxes, preserving checked state
    assert vd["wounds"]["light_boxes"] == [True, False, False]
    assert vd["wounds"]["status_text"] == "1 Serious"
    assert vd["wounds"]["status_severity"] == "danger"

    # Thresholds with STR=3, amp armor +1, Main armor 3 (total +4), Mental WIL=2
    thr = {row["label"]: row for row in vd["wounds"]["thresholds"]}
    assert thr["No armor (+1 Amp)"]["light"] == 4
    assert thr["Main armor (Kevlar Vest 3)"]["light"] == 7
    assert thr["Main armor (Kevlar Vest 3)"]["serious"] == 10
    assert thr["Main armor (Kevlar Vest 3)"]["incap"] == 13
    assert thr["Mental"]["light"] == 2

    # Unarmed DV evaluates STR(3) + 1 (Aluminum Bone Lacing) = 4; Knife STR+1 = 4
    weapons = {w["name"]: w for w in vd["weapons"]}
    assert weapons["Unarmed"]["dv_computed"] == "4"
    assert weapons["Knife"]["dv_computed"] == "4"
    assert weapons["Shotgun"]["dv_computed"] == "8"

    # Stim patch suppresses serious Disadvantage severity from danger -> warning
    c.wounds.stim_patch_active = True
    vd_stim = get_builder(c).build()
    assert vd_stim["wounds"]["status_severity"] == "warning"
    assert "Stim patch active" in vd_stim["wounds"]["penalty_note"]


def test_nuyen_audit_and_example_kestrel_parses():
    example_path = Path(__file__).resolve().parents[1] / "examples" / "Kestrel (SRA2).json"
    envelope = json.loads(example_path.read_text(encoding="utf-8"))
    style = SheetStyle(envelope["style"])
    parsed = parse_character(style, envelope["character_data"])
    assert isinstance(parsed, AnarchyCharacter)

    vd = get_builder(parsed).build()
    assert vd["essence"]["current"] == 4.0  # 2 cyberware amps (-2.0)
    assert len(vd["wounds"]["light_boxes"]) == 3  # Aluminum Bone Lacing
    assert vd["nuyen_audit"]["total"] > 0
    assert len(vd["risk_table"]) == 4


def test_awakened_flag_and_sustained_spell_count():
    mage = _sample_runner(
        shadow_amps=[ShadowAmp(name="Awakened", amp_type=AmpType.AWAKENED, rating=5)],
        spells=[
            AnarchySpell(name="Invisibility", category="Illusion", duration="S", sustained_active=True),
            AnarchySpell(name="Heal", category="Health", duration="I", sustained_active=False),
        ],
    )
    vd = get_builder(mage).build()
    assert vd["style_flags"]["is_awakened"] is True
    assert vd["sustained_spell_count"] == 1


def test_weapon_dv_supports_any_attribute_and_astral_unarmed():
    mage = _sample_runner(
        strength=2,
        willpower=4,
        shadow_amps=[
            ShadowAmp(
                name="Aluminum Bone Lacing",
                amp_type=AmpType.CYBERWARE,
                rating=5,
                essence_cost=1.0,
                effects=[AmpEffect(kind="unarmed_dv_bonus", value=1)],
            ),
        ],
        weapons=[
            AnarchyWeapon(name="Unarmed", weapon_type="Unarmed", dv="STR"),
            AnarchyWeapon(name="Unarmed (Astral)", weapon_type="Unarmed", dv="Wil", notes="Astral Combat"),
            AnarchyWeapon(name="Weapon Focus", weapon_type="Weapon", dv="wil+1"),
        ],
    )
    vd = get_builder(mage).build()
    weapons = {w["name"]: w for w in vd["weapons"]}

    # Physical Unarmed gets STR(2) + Bone Lacing(+1) = 3 with (STR) formula
    assert weapons["Unarmed"]["dv_computed"] == "3"
    assert weapons["Unarmed"]["dv_formula"] == "STR"

    # Astral Unarmed evaluates WIL(4), ignores physical Bone Lacing bonus, normalizes formula to WIL
    assert weapons["Unarmed (Astral)"]["dv_computed"] == "4"
    assert weapons["Unarmed (Astral)"]["dv_formula"] == "WIL"

    # Arbitrary attribute offset formula works too
    assert weapons["Weapon Focus"]["dv_computed"] == "5"
    assert weapons["Weapon Focus"]["dv_formula"] == "WIL+1"


def test_amp_rr_spec_surfaces_without_purchased_specialization():
    runner = _sample_runner(
        agility=3,
        logic=2,
        skills=[
            AnarchySkill(
                name="Stealth",
                category="General",
                rating=3,
                attribute="AGI",
                alt_attributes=["LOG"],
                specializations=[AnarchySpecialization(name="palming", attribute="AGI")],
            ),
            AnarchySkill(
                name="Ranged Weapons",
                category="Fighting",
                rating=2,
                attribute="AGI",
                specializations=[],
            ),
            AnarchySkill(
                name="Cracking",
                category="Technical",
                rating=0,
                attribute="LOG",
                alt_attributes=["WIL"],
                specializations=[],
            ),
        ],
        shadow_amps=[
            ShadowAmp(
                name="Infiltration Kit",
                amp_type=AmpType.EQUIPMENT,
                rating=2,
                effects=[AmpEffect(kind="rr_spec", target="Stealth (lockpicking)", value=1)],
            ),
            ShadowAmp(
                name="Smartgun",
                amp_type=AmpType.EQUIPMENT,
                rating=3,
                effects=[AmpEffect(kind="rr_spec", target="pistols", value=1)],
            ),
            ShadowAmp(
                name="MCT 360",
                amp_type=AmpType.CYBERDECK,
                rating=6,
                effects=[AmpEffect(kind="rr_spec", target="brute force", value=1)],
            ),
            ShadowAmp(
                name="Raccoon Mentor Spirit",
                amp_type=AmpType.QUALITY,
                rating=4,
                effects=[AmpEffect(kind="rr_spec", target="palming", value=1)],
            ),
            ShadowAmp(
                name="Odd Gadget",
                amp_type=AmpType.EQUIPMENT,
                rating=1,
                effects=[AmpEffect(kind="rr_spec", target="Matrix", value=1)],
            ),
        ],
    )
    vd = get_builder(runner).build()
    by_name = {s["name"]: s for s in vd["skills"]}

    # Purchased spec 'palming' gets RR 1 on its specialization row and is NOT duplicated in amp_rr_specs
    stealth = by_name["Stealth"]
    assert len(stealth["specializations"]) == 1
    assert stealth["specializations"][0]["name"] == "palming"
    assert stealth["specializations"][0]["rr"] == 1
    assert len(stealth["amp_rr_specs"]) == 1
    lock_row = stealth["amp_rr_specs"][0]
    assert lock_row["name"] == "lockpicking"
    assert lock_row["attribute"] == "AGI"
    assert lock_row["dp"] == 6  # Stealth 3 + AGI 3 (no +2 spec bonus)
    assert lock_row["rr"] == 1
    assert lock_row["sources"] == ["Infiltration Kit"]

    # Bare canonical spec 'pistols' resolves under Ranged Weapons automatically
    ranged = by_name["Ranged Weapons"]
    assert len(ranged["amp_rr_specs"]) == 1
    assert ranged["amp_rr_specs"][0]["name"] == "pistols"
    assert ranged["amp_rr_specs"][0]["dp"] == 5  # Ranged 2 + AGI 3
    assert ranged["amp_rr_specs"][0]["rr"] == 1

    # Rating 0 skill still surfaces Amp RR sub-row with DP = 0 + attribute (no +2),
    # AND Cyberdeck unlocks cybercombat (WIL) under Cracking without duplicating
    cracking = by_name["Cracking"]
    cracking_amps = {a["name"]: a for a in cracking["amp_rr_specs"]}
    assert "brute force" in cracking_amps
    assert cracking_amps["brute force"]["attribute"] == "LOG"
    assert cracking_amps["brute force"]["dp"] == 2  # Cracking 0 + LOG 2
    assert cracking_amps["brute force"]["rr"] == 1
    assert "cybercombat" in cracking_amps
    assert cracking_amps["cybercombat"]["attribute"] == "WIL"
    assert cracking_amps["cybercombat"]["dp"] == 2  # Cracking 0 + WIL 2
    assert cracking_amps["cybercombat"]["badge"] == "Deck"

    # Ambiguous unqualified 'Matrix' lands in unmatched_amp_rr rather than disappearing
    assert len(vd["unmatched_amp_rr"]) == 1
    assert vd["unmatched_amp_rr"][0]["target"] == "Matrix"
    assert vd["unmatched_amp_rr"][0]["rr"] == 1

    # Switching Stealth to LOG updates lockpicking's attribute & DP (lockpicking allows AGI/LOG)
    runner.skills[0].attribute = "LOG"
    vd_log = get_builder(runner).build()
    stealth_log = next(s for s in vd_log["skills"] if s["name"] == "Stealth")
    assert stealth_log["amp_rr_specs"][0]["attribute"] == "LOG"
    assert stealth_log["amp_rr_specs"][0]["dp"] == 5  # Stealth 3 + LOG 2

    # Buying lockpicking as a +2 specialization moves it cleanly into specializations with no duplicate
    runner.skills[0].specializations.append(AnarchySpecialization(name="lockpicking", attribute="AGI"))
    vd_bought = get_builder(runner).build()
    stealth_bought = next(s for s in vd_bought["skills"] if s["name"] == "Stealth")
    assert stealth_bought["amp_rr_specs"] == []
    lock_spec = next(sp for sp in stealth_bought["specializations"] if sp["name"] == "lockpicking")
    assert lock_spec["dp"] == 8  # Stealth 3 + AGI 3 + 2
    assert lock_spec["rr"] == 1


def test_awakened_and_cyberdeck_realm_unlocked_sub_rows():
    # Full Magician -> Close Combat auto-shows astral combat (WIL) without +2
    mage = _sample_runner(
        agility=3,
        willpower=4,
        skills=[
            AnarchySkill(name="Close Combat", category="Fighting", rating=0, attribute="AGI", alt_attributes=["WIL"]),
            AnarchySkill(name="Cracking", category="Technical", rating=2, attribute="LOG", alt_attributes=["WIL"]),
        ],
        shadow_amps=[
            ShadowAmp(
                name="Awakened (Full Magician)",
                amp_type=AmpType.AWAKENED,
                rating=5,
                body_md="Astral perception & projection, Sorcery, and Conjuring.",
            ),
            ShadowAmp(
                name="MCT 360 (Cyberdeck)",
                amp_type=AmpType.CYBERDECK,
                rating=11,
                effects=[AmpEffect(kind="rr_skill", target="Cracking", value=1)],
            ),
        ],
    )
    vd = get_builder(mage).build()
    by_name = {s["name"]: s for s in vd["skills"]}

    cc = by_name["Close Combat"]
    assert len(cc["amp_rr_specs"]) == 1
    assert cc["amp_rr_specs"][0]["name"] == "astral combat"
    assert cc["amp_rr_specs"][0]["attribute"] == "WIL"
    assert cc["amp_rr_specs"][0]["dp"] == 4  # 0 + WIL 4 (no +2)
    assert cc["amp_rr_specs"][0]["rr"] == 0
    assert cc["amp_rr_specs"][0]["badge"] == "Awakened"

    cracking = by_name["Cracking"]
    assert len(cracking["amp_rr_specs"]) == 1
    assert cracking["amp_rr_specs"][0]["name"] == "cybercombat"
    assert cracking["amp_rr_specs"][0]["attribute"] == "WIL"
    assert cracking["amp_rr_specs"][0]["dp"] == 6  # 2 + WIL 4 (no +2)
    assert cracking["amp_rr_specs"][0]["rr"] == 1  # inherits Cracking skill RR 1
    assert cracking["amp_rr_specs"][0]["badge"] == "Deck"

    # Pure physical Adept (no Astral Perception) does NOT auto-show astral combat
    adept = _sample_runner(
        skills=[AnarchySkill(name="Close Combat", category="Fighting", rating=3, attribute="AGI", alt_attributes=["WIL"])],
        shadow_amps=[
            ShadowAmp(
                name="Awakened (Adept)",
                amp_type=AmpType.AWAKENED,
                rating=1,
                body_md="Channels mana into Adept Powers.",
            ),
        ],
    )
    adept_cc = next(s for s in get_builder(adept).build()["skills"] if s["name"] == "Close Combat")
    assert adept_cc["amp_rr_specs"] == []


def test_reference_sub_use_zero_bonus_and_zero_nuyen_cost():
    base = _sample_runner(
        strength=2,
        agility=4,
        skills=[
            AnarchySkill(
                name="Athletics",
                category="General",
                rating=0,
                attribute="STR",
                alt_attributes=["AGI"],
                specializations=[],
            )
        ],
    )
    base_cost = get_builder(base).build()["nuyen_audit"]["skills"]

    with_ref = _sample_runner(
        strength=2,
        agility=4,
        skills=[
            AnarchySkill(
                name="Athletics",
                category="General",
                rating=0,
                attribute="STR",
                alt_attributes=["AGI"],
                specializations=[AnarchySpecialization(name="ranged defense", attribute="AGI", bonus=0)],
            )
        ],
    )
    vd = get_builder(with_ref).build()
    ath = vd["skills"][0]
    assert ath["dp"] == 2  # 0 + STR 2
    assert ath["specializations"][0]["dp"] == 4  # 0 + AGI 4 (no +2)
    assert ath["specializations"][0]["bonus"] == 0
    # Reference sub-use (bonus=0) must NOT add 2,500¥ to Nuyen audit
    assert vd["nuyen_audit"]["skills"] == base_cost

# DonjonDocs

**A home for your tabletop characters, monsters, encounters, and campaign domains.**

DonjonDocs is a self-hosted web app that keeps your **D&D 5e (2024 & 2014)**, **Level Up: Advanced 5e**, **Shadowdark RPG**, **Ultramodern5**, **Voidrunner**, **GeneFunk 2090**, **Carbon 2185**, **Shadowrun: Anarchy 2.0**, **Draw Steel**, and **Daggerheart (Core + Hope & Fear)** characters — plus your **System Library**, **Creature Catalog & System Bestiary**, **Combat Tracker**, and collaborative **Domains** (Bastions, Strongholds, and Towns) — in one tidy place. Run it on your laptop for game night or host it for your group, sign your friends in, and put the paper sheets and scattered spreadsheets away.

![DonjonDocs Character Sheet](docs/images/a5e_char_top.png)

*Explore all 44 views — grouped by game system — in the **[Screenshot Gallery](docs/gallery.md)**: Dashboard & System Picker; Daggerheart Sheet, Cards/Loadout, Battle Points & Spotlight/Fear Play Mode; Draw Steel Encounter Builder, Alternating Play Mode & Malice Drawer; 5e/A5e Sheets, Upgraded Spell & Rare Spell Library Picker, D&D 2024 Weapon Mastery, Cross-System/Source-Book Pickers, Kobold Press Bestiaries with Elite/Minion Scaling & Cross-System Templates, UM5 Adversary Traits & Multi-System Combat Tracker; Shadowrun: Anarchy 2.0 Narrative Combat Tracker; Unified System Library (Spells, Maneuvers, Magic Items, Weapons, Armor, Vehicles & Starships, Shadow Amps, Cards); System Bestiary & Templates/Malice Browser; **5e Monster Forge** (Forge of Foes CR 0–30 Scaling, Equipment Pull-In, Bestiary Ability Extractor & Spellcasting Builder); Multi-System Floating Dice Roller; 2-column PHB Creature Catalog with First-Class Minion Roles; Domains Tracker; and the Admin Panel.*

## What it is

A *living* digital tabletop workspace. Update an attribute and your skills, saves, AC, attack bonuses, spell DCs, dice pools, or wound thresholds recalculate immediately in memory while coalesced background saves keep the UI snappy even over remote databases. Click a checkbox and a spell slot or wound box is marked. Drag handles let you reorder sheet lists, inventory containers, encounter rosters, and domain cards. Hit **Short Rest**, **Long Rest**, or **New Run** and the right things refresh.

Beyond the sheet, every character has tabs for **Allies & Stat Blocks** (pets, companions, wildshape forms, vehicles, drones, spirits, contacts) and **Notes** (session logs, plot hooks, backstory). Both panes accept Markdown — 5e-family sheets even include a per-character **PHB style** switch (saved to the database) that redraws them like an open Player's Handbook (parchment, serif body, small-caps headings).

Next to your characters sit a global floating **Dice Roller** and four campaign tools:
- **Multi-System Floating Dice Roller** — pop-up non-blocking tray in the top bar that auto-selects the active page's ruleset and lets you switch in one click between a Foundry-style **d20 / 5e** polyhedral tray (left/right-click die builder, smart `KH`/`KL`, 1-click cycling `Crit 20 → 19+ → 18+`), **Shadowrun: Anarchy 2.0** (Risk Dice `2×` hits, `RR 0–3`, Glitch scale), **Draw Steel** (`2d10` Power Rolls, Edges/Banes, Nat 19–20 Crits, quick `1d10 Init`/`1d3`), and **Daggerheart** (`2d12` Hope/Fear Duality Dice & GM `1d20`), with a DB-persisted 25-roll history and 1-click Re-roll.
- **System Library (`/library`)** — browse ~21,400 seeded rulebook entries across all 11 systems (plus an **All 5e Systems** cross-system view) with system-adaptive granular tabs for **Options & Feats** (**3,354** Heritages/Origins/Genomes/Births, Cultures, Backgrounds, Ladders, Archetypes/Subclasses, Feats/Boons, and Class Features with cascading System, Type, Class, Category, and Source Book filters), **Spells / Vigor / Psionics / Hacks / Exploits**, **Combat Maneuvers**, **Weapons**, **Armor**, **Magic Items**, **Cybernetics / Augmentations**, **Shadow Amps**, **Items & Gear**, **Vehicles / Starships / Drones / Mounts**, **Classes & Destinies**, and **Cards** (**Draw Steel** & **Daggerheart** official cards + custom DM rewards, group sharing, and JSON card pack import/export).
- **Creature Catalog, System Bestiary & 5e Monster Forge (`/creatures` & `/creatures/forge`)** — three catalog tabs (**User Catalog** with 1- or 2-column PHB rendering & explicit Minion/Horde/Elite roles, **System Bestiary** with ~5,100 seeded stat blocks, and **Templates & Malice** with 156 Monster Templates/Traits + 64 Draw Steel Malice sets) paired with the dedicated **5e Monster Forge** studio: *Forge of Foes* (CC-BY 4.0) live CR 0–30 scaling, Tactical Role & Difficulty Dials, cross-system 5e weapon/armor/spell pull-in with CR damage tweaking, Custom CR-scaling powers & AoE builder, a cached **Bestiary Ability Extractor** (~6,900+ deduplicated SRD, Kobold Press & A5e abilities with live name reskinning), Spellcasting Builder (Innate & Spell Slots), and lossless blueprint re-editing.
- **Combat Tracker & Encounter Builder (`/combat`)** — organize encounters into Adventure Groups, balance fights with a live multi-system **Combat Difficulty Calculator** (5e cross-system calculators, Shadowdark 1:1 LV, **Draw Steel** ES/EV budgets & Victories scaling, and **Daggerheart** SRD p.37 Battle Points), stage hidden waves and Keep PC rosters, and run system-native play modes: turn-based initiative (5e/Shadowdark/SRA2), **Draw Steel** alternating side-activation turns with Director's Malice & Minion Squads, or **Daggerheart** initiative-free **Spotlight & GM Fear Pool (0–12)** scenes with pinned Environments, Dynamic Countdowns, and Threshold Damage.
- **Domains Tracker (`/domains`)** — manage **D&D 2024 Bastions**, **Level Up A5e Strongholds**, **Organic Towns Settlements**, **MCDM Strongholds & Followers**, **MCDM Kingdoms & Warfare**, and custom holdings with template-seeded stat pills, collapsible/custom card groups, drag-and-drop cards, 4-tier sharing, and live conflict-free collaborative editing.

## A Flexible Character Builder — Not a Rigid Validator

DonjonDocs is a **catalog-backed character builder** designed to speed up character creation without ever locking you into a rigid rules engine:
- **Smart defaults out of the box:** Create & edit modals offer searchable autocomplete for your system's Heritages/Species/Origins/Genomes, Cultures, Backgrounds, and class-filtered Archetypes/Subclasses. Inside the sheet, **Add from Catalog** defaults **Match my character** ON so Class Features, Archetypes, Heritages, Cultures, and Backgrounds automatically narrow to your current build (while keeping class-agnostic archetypes like Ultramodern5's open to every class).
- **Zero-friction customization & homebrew:** DonjonDocs is *not* a rules-enforcing validator. Every picker accepts custom free-text, **Match my character** toggles off in one click, and every ability score, bonus, extra feat, or spellcasting stat can be freely overridden — whether your GM awards bonus abilities, you mix options across books and 5e systems, or you build an **Eldritch Knight whose spellcasting stat is Charisma instead of Intelligence**.

---

## Quick Start: Run It on Your Laptop for Game Night

You only need **Python 3.11+** (3.14 recommended) and **Git**. Whoever is hosting runs steps 1–5 once (~3 minutes); players just open a browser on their laptop, tablet, or phone.

### 1. Clone and create a virtual environment

```bash
git clone https://github.com/jeskritt/donjondocs.git
cd donjondocs
python -m venv .venv
```

Activate the virtual environment:

```powershell
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### 2. Create your `.env` file

Copy the example config:

```powershell
# Windows
copy .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Generate **two different** random secret keys and paste them into `.env` for `SECRET_KEY` and `STORAGE_SECRET`:

```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(64)); print('STORAGE_SECRET=' + secrets.token_urlsafe(64))"
```

Everything else in `.env.example` works out of the box for local play (SQLite database at `./donjondocs.db`, `DEBUG=true`, open registration).

### 3. Initialize the database

```bash
alembic upgrade head
```

*(On first startup, DonjonDocs automatically loads all bundled rulebook tables from `data/` into the empty database.)*

### 4. Create your admin account

```bash
python cli.py create-user --username gamemaster --email gm@example.com --password "YourPassword123!" --role admin
```

### 5. Start the server and play

```bash
python main.py
```

Open **http://localhost:8080** in your browser and sign in!

> **Want to see populated sheets or encounters right away?**
> Go to **Characters → Import** and upload one of the sample sheets in `examples/`:
> - `examples/Vespera Ashveil (Daggerheart).json` (Daggerheart Core + Hope & Fear — Level 2 Emberkin Duneborne Warlock / Pact of the Endless w/ Vampire Transformation, 5 Loadout Dread/Grace cards, 1 Vault card, Abstract Gold & Patron ally)
> - `examples/Ser Kaelen (Draw Steel).json` (Draw Steel — Level 2 Human Censor / Exorcist with Shining Armor kit, pinned Ability cards, Perk, Title & Treasure)
> - `examples/Torak Vermil.json` (Level Up: Advanced 5e — Level 5 Fighter)
> - `examples/Marcus Hale (UM5 Armoury).json` (Ultramodern5 — Level 5 Grounder w/ Armoury gear, Modular Weapon & drone/vehicle)
> - `examples/Nadia Chen (UM5 Freediver).json` (Ultramodern5 / NeuroSpasta — Level 5 Freediver w/ Dive Talents, Programs, SEED & Buzz-Bot)
> - `examples/Vex Takahashi (GeneFunk).json` (GeneFunk 2090 — Level 5 Codehacker)
> - `examples/Sora Vance (Carbon 2185).json` (Carbon 2185 — Level 5 Hacker / Robomancer)
> - `examples/Kestrel (SRA2).json` (Shadowrun: Anarchy 2.0 — Combat Decker)
>
> Or go to **Combat Tracker → Import (.json)** to load a ready-to-run Adventure Pack:
> - `examples/Sunken_Oasis_Ambush.daggerheart.adventure.json` (Daggerheart Core + Hope & Fear — 4 Tier 2 Heroes vs. Entombed Empress, Skin Beetles Horde, Stonemason Minions, Landshark, Basilisk, Vast Desert Environment, Loop & Dynamic Countdowns, and Hidden Solo Wave)
> - `examples/Queen_Bargnot_Throne_Room.draw_steel.adventure.json` (Draw Steel — 4 Heroes vs. Queen Bargnot, Goblin Minion Squads, Hidden Wave & Snare Tripwire)
> - `examples/Hound_Master_Ambush.adventure.json` (D&D 5e — Roadside Ambush w/ Initiative Groups)

### Sharing on Wi-Fi for table play (LAN)

Want players at the table to connect from their own laptops or tablets on your home Wi-Fi?

1. Find your laptop's local IP address (e.g., `192.168.1.42`):
   - **Windows:** run `ipconfig` and look for *IPv4 Address* under your Wi-Fi adapter.
   - **macOS / Linux:** run `ifconfig` or `hostname -I`.
2. Open `.env` and add that IP to `ALLOWED_HOSTS` (otherwise the host-header security check will reject non-localhost connections):
   ```dotenv
   ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.42
   ```
   *(For casual local-only play while `DEBUG=true`, `ALLOWED_HOSTS=*` also works — never use `*` when `DEBUG=false`.)*
3. Restart `python main.py` and share **`http://192.168.1.42:8080`** with your table. Players can register their own accounts at `/register`, or you can create accounts for them under **Admin → Admin Panel**.
4. *(Windows firewall prompt)* If Windows Defender asks whether to allow Python on Private networks, click **Allow** so devices on your Wi-Fi can reach port `8080`.

### Updating later (`git pull`)

When you pull new updates or new rulebook data later:

```bash
pip install -r requirements.txt
alembic upgrade head
python main.py
```

Then sign in as an admin, open **Admin → Admin Panel**, and click **Reseed Global Data** to pull any new or updated rulebook items into your existing database without touching your characters.

---

## Supported Game Systems & Highlights

| Combat Tracker (Play Mode) | Domains Tracker (Organic Towns / Bastions / Strongholds) |
| :---: | :---: |
| ![Combat Tracker Play Mode](docs/images/combat_tracker.png) | ![Domains Tracker](docs/images/domains_town.png) |

| D&D 5e (2024) Weapon Mastery & Tooltips | 2-Column PHB Creature Catalog |
| :---: | :---: |
| ![D&D 2024 Weapon Mastery](docs/images/weapon_mastery.png) | ![2-Column PHB Creature Catalog](docs/images/creature_catalog_2col.png) |

*See all 39 screenshots — organized by game system — in the **[Screenshot Gallery](docs/gallery.md)**.*

### Eleven rulesets across ten system cards

**5e-family sheets** (multiclass-aware, catalog-backed character builder with searchable Heritage/Culture/Background/Archetype autocomplete and smart character-aware **Add from Catalog** pickers for class features, feats, ladders, and origins, live AC/save/skill/spell-DC math with customizable casting stats, HP `+/-` & slider, death saves, short/long rests, optional per-weapon **Ammo / Magazine / Qty Tracker** with auto-detected firearm capacities and linked inventory reloads, collapsible **Inventory Groups & Containers** for both physical bags/packs/cases and logical categories like consumables, recipes, scrolls, or camping gear, per-item equipment editing):
- **D&D 5e (2024 & 2014)** — pick **2024 Rules (SRD 5.2)** or **2014 Rules (SRD 5.1)** right in the New Character dialog. 2024 sheets include **Weapon Mastery** tracking (`Ma` toggle column, class-scaled `Masteries X / Y` counter, Mastery badges with hover rule tooltips), `Species` labels, updated 2024 tools/gear/mounts/vehicles, **207** SRD 5.2 character options & class features, and revised SRD 5.2 spells & **326** monsters/beasts; 2014 ships with **215** SRD 5.1 options & class features, the full **SRD 5.1 bestiary (317 monsters + 5 Half-Dragon templates)**, plus **1,557 Kobold Press OGL 1.0a monsters** across *Tome of Beasts*, *Creature Codex*, *Tome of Beasts 2*, and *Tome of Beasts 3* (each cleanly tagged by Source Book and cross-mixable across all 5e-family systems).
- **Level Up: Advanced 5e (A5e)** — tactical 5e with Strife, Fatigue, Combat Maneuvers, and Exertion, backed by **1,913 character options & class features across all 22 classes** (Heritages, Paragon Gifts, Cultures, Backgrounds, Feats, Synergy Feats, Archetypes, Prestige Classes, and Core Class Features across *Adventurer's Guide*, *Dungeon Delver's Guide*, *Gate Pass Gazette Annuals 2022–2025*, *Planestrider's Journal*, *Adventures in ZEITGEIST*, *Secrets of the Tome*, *Pets & Sidekicks*, *Manual of Adventurous Resources Complete*, and *Martial Artistry*), **900+ monsters** (*Monstrous Menagerie I & II* including Elite, Horde, Heroic, and Variant stat blocks), all **14 official MM1 & MM2 Monster Templates**, official **A5e Elite** & **A5e Horde** scaling, **470+ Combat Maneuvers**, and **1,290+ Spells**, all searchable by **Source Book** and mixable across compatible 5e systems.
- **Shadowdark RPG** — minimalist OSR layout with proficiency bonus hidden and single-currency GP tracking.
- **Ultramodern5 (UM5)** — sci-fi/modern 5e spanning *Martial Manual* (**17** refreshed classes, **181** Apex Talents, Ladders, Archetypes, Feats, Epic Boons, and Apex Backgrounds), *REDUX 1.2* (*Magus*, *Techie*, *Occultist* Ladder, Dark Magic Archetypes & Feats), *NeuroSpasta* (*Freediver*, Diving Knacks, Births, Backgrounds, Archetypes, Dive Talents, Programs, SEEDs/Firewalls, and robotics — **20/20 classes** and **384** total options), *UM5-Xenobestiary* (**406** adversaries, aliens, robots, mechs & vehicles plus **129** attachable **Adversary Traits / Templates** and **Minion** mode right in the Combat Tracker picker), *UM5-Armoury* (weapons with 2024 Mastery, Modular Weapon Markdown templates, armour/mechs, cybernetics, drones, and vehicles), and *Desert Power*, plus a per-character optional **2024 Weapon Mastery** toggle (UM5-2024 class defaults, editable cap, and hover tooltips including `Precision` & `Unique`), a unified **Magic & Hacking** tab, opt-in **Cybernetic / SEED / Firewall** ability seeding right from **Equipment → Items → Add from Library**, the optional **7th "Vigor" attribute** (auto-enabled by Vigor casters like the Magus), and Vigor-powered **DARK** magic (vessel/river/VR pool).
- **Voidrunner** — sci-fi expansion of Level Up: A5e with all 5 psionic/sci-fi classes, **326** character options & class features across *Voidrunner's Codex* and *Alpha Star Magazine* #1–#2, credits (`cr`), futuristic gear/cyberware/starships/vehicles (with opt-in **Cyberware** ability seeding from the Items picker), Strife/maneuvers, **Voidrunner's Alien Bestiary** (with variants), and a dedicated **Psionics** power pool.
- **GeneFunk 2090** — biopunk/cyberpunk 5e (Core Rulebook + *Genetic Enhancements* + *Shadows of Korea* Part 5, OGL 1.0a) with `Genome` labels, **226** character options & class features (Genomes, Backgrounds, Feats, 65 Genetic Enhancements, Subclasses, and core Class Features incl. Samurai Bujutsu Training), 20 custom skills (`Computers`, `Drive`, `Streetwise`, sciences), Satoshi (`シ`) currency, metric movement (`9 m`), automatic **Damage Reduction (DR)** (equipped armor vs non-stacking Dermal Weave + misc), toggleable **Extra Senses**, a dedicated **Upgrades** tab (`Bioware` / `Cybernetic` / `Daemon`, `X / 8` cap with cosmetic exemption + opt-in **Abilities (`Upgrade`)** seeding), **Hacking** slots & 165 Level 1–5 hacks, **Cadre & Mosaic Score**, plus **91 OGL 1.0a NPCs**, the **Legendary NPC** template, and Daemon AI / Bot / Vehicle stat blocks.
- **Carbon 2185** — cyberpunk 5e (Core Rulebook + *Cities Sourcebook* + *Interlinked*, OGL 1.0a) with `TEC` & `PEO` abilities, 3 named saving throws (`Fortitude`, `Reflex`, `Mind`), 27 skills, 10-level proficiency progression, `Origin` labels, **83** character options & class features (Origins, Backgrounds, Subclasses, and Class Features), Wonlongs (`₩`) currency, **Ballistic DR** (supporting stacking armor + *Tungsten Armored Bodyform*), a dedicated **Augmentations** tab (Tiers 0–5 across 7 body slots with automatic **Blood Toxicity** tracking, status alerts, and opt-in **Abilities (`Augmentation`)** seeding), **Botnet** Hacking & 14 Standard/Expert Exploits, **Street & Corporate Influence**, **Vice & Careers**, plus Robomancer companions, vehicles, and bestiary stat blocks.

**Non-5e sheets:**
- **Shadowrun: Anarchy 2.0** — narrative cyberpunk-fantasy d6 dice-pool system built on its own dedicated schema, builder, and dark-mode layout:
  - 5 Attributes (`STR`, `AGI`, `WIL`, `LOG`, `CHA`) with metatype caps (`Human`, `Elf`, `Dwarf`, `Ork`, `Troll`), **Edge** tracker + **New Run** reset, **Essence** auto-calculation with cumulative penalty alerts, and a **Nuyen (`¥`)** character-value audit.
  - 14 grouped Skills with inline `+2` **Specializations**, dual-attribute switching, and auto-aggregated **Risk Reduction (`RR 0–3`)** alongside the Risk Dice & Glitch reference table.
  - Discrete **Condition Monitor** (Light / Serious / Incapacitated boxes + **Stim Patch** toggle) and precalculated Physical & Mental **Wound Thresholds**.
  - Unified **Shadow Amps** (Cyberware, Bioware, Adept Powers, Qualities, Mentor Spirits, Equipment, **Cyberdecks**, **Vehicles**, **Drones**, and **Contacts**) — prebuilt catalog items include **editable Markdown stat-block templates** copied locally onto your runner so you can customize mods and upgrades freely.
  - **Weapons & Spells** with dynamic `STR+X` DV evaluation, color-coded range pills, optional inline **Ammo / Magazine / Qty tracking**, collapsible **Equipment Groups & Containers**, and a play-time **Sustained** spell toggle.
- **Draw Steel** — tactical heroic fantasy (*Heroes*, *Summoner*, and *Beastheart*) with 5 Characteristics (`Might`, `Agility`, `Reason`, `Intuition`, `Presence`), Potency, Winded/Dying negative Stamina, Recoveries & Catch Breath, Heroic Resources, Surges, Kits/Enchantments/Wards, 57 grouped skills, Downtime Projects, 1,877 seeded ability/perk/title/treasure cards, and a two-column alternating side-initiative Combat Tracker with Director's Malice pool, Monster Family Malice features, unified Minion Squads, and Villain Actions.
- **Daggerheart (Core + Hope & Fear / SRD 2.0)** — heroic narrative fantasy built on the shared modular Card System:
  - All **13 classes** (9 Core + Hope & Fear's **Assassin**, **Brawler**, **Warlock**, and **Witch**), **26 Subclasses**, **24 Ancestries** (incl. Mixed Ancestry & Elemental Kin), **15 Communities**, **6 Transformations**, **24 Beastforms**, and **16 Martial Stances**.
  - **Cards & Loadout** tab + inline **Active Loadout** strip on the sheet: **210 seeded Domain Cards** across all **10 Domains** (including Hope & Fear's **Dread**), enforcing the official **5-card Loadout cap**, unlimited **Vault** with 1-click **Recall Cost** Stress swaps, permanent **Heritage & Features** cards, inline **Card Tokens**, and full custom/DM-shared card authoring via `/cards`.
  - **6 Character Traits** with tier-advancement marks, upward-marked **Hit Points**, **Stress** (with Vulnerable warning), **Armor Slots**, **Hope & Scars**, auto-calculated **Minor / Major / Severe Damage Thresholds** + interactive **Take Damage** modal, **Proficiency**-scaled Weapons & Armor auto-fill (312 weapons, 69 armor, 240 loot & consumables), **Abstract Gold** (`Handfuls`, `Bags`, `Chests`, plus optional `Coins` with 10-to-1 rollover & borrowing), **Experiences**, **Class Resource** & **Ranger Companion** trackers, and official 2-move **Short / Long Rest** Downtime dialogs.
  - **GM Tools & Spotlight Combat Tracker:** **264 seeded Adversaries** (129 Core SRD + 135 Hope & Fear) and **47 Environments** (19 Core SRD + 28 Hope & Fear), live **Battle Points (`3×PCs + 2`)** encounter calculator with official adjustments, initiative-free **Spotlight** board (Heroes vs. Adversaries), sticky **GM Fear Pool (0–12)** with Scene Fear Spend Guide & Reference drawer, pinned **Active Scene Environments** with 1-click `Spend X Fear` buttons, **Standard / Loop / Dynamic (Progress & Consequence) Countdowns** & Hope & Fear **Shared Pools**, **Minor / Major / Severe** Threshold Damage modal, **Minion (X)** overflow defeat math, **Horde** half-HP alerts, **Relentless (X)**, **Slow**, **Evolution**, and optional **PC Action Tokens**.

### Allies, Stat Blocks & Notes
- Every character has **Allies & Stat Blocks** and **Notes** tabs backed by Markdown.
- Adding an Ally seeds a ready-to-edit stat-block template tailored to the system: Monster & Vehicle/Mech templates on 5e-family sheets (Vehicle hidden on Shadowdark), and Contact, Spirit, Drone, Vehicle, and NPC/Threat templates on Shadowrun: Anarchy 2.0 sheets.
- Toggle **PHB style** on 5e-family sheets to render Allies and Notes in Player's Handbook typography.

### Creature Catalog (`/creatures`)
- Build your own bestiary with **Monster (5e)**, **A5e Monster**, **Cyberpunk 5e NPC (DR)**, **Shadowdark Monster**, **Daggerheart Adversary**, **Daggerheart Environment**, **Vehicle**, or **Shadowrun Threat** stat-block templates — or click **Clone from Library** / **Seed from System Library** to pull any built-in monster, adversary, or vehicle from DonjonDocs' seeded system libraries (optionally baking 5e **Minion / Horde / Elite** scaling and cross-system **Templates / Traits** straight into the Markdown) to homebrew, customize, or port to another system.
- Includes PHB styling, dedicated single-creature viewer pages (`/creatures/{id}`), and a 1-column / 2-column layout toggle.
- Keep creatures private or flip **Public** to share read-only with your group (anyone can one-click **Copy** a public creature into their own editable catalog).
- Paste a stat block and click **Update from stat block** to auto-extract name, size, type, and CR.
- Search/filter by name, type, or size, and export/import single creatures as JSON.

### Combat Tracker & Encounter Builder (`/combat`)
- Organize encounters into collapsible **Adventure Groups** with cross-group drag-and-drop ordering and single-encounter or full **Adventure Pack** JSON export/import.
- New, copied, and duplicated encounters open in **Setup Mode** (`?mode=setup`) to import player characters (auto-extracting PC levels), add Creature Catalog / System Stat Block monsters with **cross-system** and **Source Book** filters, a unified 5e-family **Minion / Scaling** selector (`Normal`, `1-HP Minion (4:1)`, `UM5 Minion (3:1, auto 4:1 with Drone trait)`, `MCDM Minion (Flee, Mortals! 5/8/10:1)`, `A5e Horde (40%/20%)`, `A5e Elite (2× CR)`), and a cross-system **Template Source** catalog (**149 templates & traits** across SRD 5.1 Half-Dragons, A5e MM1/MM2 templates, UM5 Adversary Traits, and GeneFunk Legendary NPCs — live-computing AC, HP, CR, resistances/immunities/vulnerabilities, and appended stat-block Markdown), group enemies into shared initiative packs, mark persistent **Keep** combatants (for **Copy Keeps Only → New Encounter**), and stage hidden waves.
- **Multi-System Combat Difficulty Calculator** (Setup Mode & `GET /api/combat/{id}/difficulty`): defaults to each encounter's rule system while letting 5e-family systems switch live among **D&D 2014 (DMG XP & Multipliers)**, **D&D 2014 (Xanathar's Solo & Multiple Monsters)**, **D&D 2024 (SRD 5.2 XP Budget)**, **Level Up: A5e / Voidrunner** (MoMe Appendix D + MoMe II **Elite**, **Horde**, and **Heroic** monster rules & Ally `CR × 3`), and **Forge of Foes (Lazy Encounter Benchmark)** — with proportional Minion & Horde CR/XP/body-count weighting across all five calculators (including **1-HP Minions**, **UM5 / Drone Minions**, **A5e Hordes**, and **MCDM *Flee, Mortals!* Minions** for custom/Creature Catalog stat blocks). Also includes **Shadowdark RPG**'s 1:1 Monster Level calculator, automatic roster vs. custom party controls, Hidden Waves toggle, and per-combatant **Party / Enemy / Exclude** overrides (e.g. counting a neutral guard on the party's side or excluding monsters fighting each other). Shadowrun: Anarchy 2.0 hides the calculator cleanly.
- Opening an existing encounter defaults straight to **Play Mode** with drag-to-reorder turn order, **Roll Missing** / guarded **Roll All** initiative, Quick HP with Bloodied & **Concentration DC** alerts (or discrete SRA2 wound monitors), auto-expiring timed conditions, and standalone pop-out stat blocks (`/combat/statblock/{encounter_id}/{combatant_id}`).
- Optimistic debounced saves keep turn-by-turn clicks instantaneous even over remote Postgres databases.

### Domains Tracker — Bastions, Strongholds, Towns & MCDM (`/domains`)
- Track **D&D 2024 Bastions**, **Level Up A5e Strongholds**, **Organic Towns Settlements**, **MCDM Strongholds & Followers** (Keep/Tower/Temple/Establishment/Castle stats, Retainers, Artisans, Warfare Units), **MCDM Kingdoms & Warfare** (Organization Size, Power Die, Dev Points, 4 Domain Skills, 3 Defenses, Officer Titles, Domain Powers, Warfare Unit Cards), and **Custom Domains** using starter templates and quick-add Markdown card skeletons.
- Organize cards into collapsible **Card Groups** (preset & custom — e.g., *Facilities*, *Buildings*, *Upgrades*, *Followers & Retainers*, *Units (Warfare)*, *Officers & Titles*, *Factions & Intrigue*) with cross-group drag-and-drop, customizable header stat pills (`+/-` counters), and structured card metadata (`Category`, `Level`, `Cost`, `Upkeep`, `Qty`, `Status`, Markdown tables & notes).
- **4-tier sharing:** Keep domains **Private**, make them **Viewable by All**, or invite teammates by username as **Can View** or **Can Edit** (with one-click **Copy to My Domains** and JSON export/import preserving all groups and cards).
- **Conflict-free collaborative editing:** Per-card database rows let teammates edit different cards simultaneously with zero collisions; live in-process sync pushes updates across open tabs with `"Live:"` and `"Editing:"` presence badges; atomic `version` checks catch same-card collisions (`409 Conflict`) and open a side-by-side **Conflict Resolution Dialog** so no edits are silently overwritten.

### Yours to host
- Single SQLite file (`donjondocs.db`) locally, or PostgreSQL in production (e.g. Render).
- Role-based accounts (`admin`, `premium`, `standard`), self-registration toggle (`ALLOW_REGISTRATION`), and zero external analytics or third-party logins.

---

## Managing Your Group

### Through the Web Admin Panel (`/admin/users`)

Sign in as an admin and open **Admin → Admin Panel** in the sidebar (or **Admin Panel** in the top bar):
- **User Management:** create users, edit username/email/role, reset passwords, or deactivate/reactivate accounts.
- **Rule Data Reseed:** inspect seeded rulebook row counts per game system and click **Reseed Global Data** to idempotently load updated `data/` catalogs without modifying any user-owned data.
- **Database Backup Download:** export a JSON backup directly from the Admin panel (protected by admin password re-entry, a 2/hour rate limit, audit logging, and an **"Exclude password hashes"** option checked by default). Database restore stays CLI-only for safety.

### Through the CLI

```bash
python cli.py create-user --username alice --email alice@example.com --password "Pass123!" --role standard
python cli.py list-users
python cli.py set-role --email alice@example.com --role admin
python cli.py reset-password --email alice@example.com --new-password "NewPass123!"
```

### Roles

| Role | Access |
|------|--------|
| **admin** | Full access to all characters, user management, data reseed, and verified backups |
| **premium** | Create, edit, and manage own characters (unlimited) |
| **standard** | Create, edit, and manage own characters (up to 25) |

### Backups & Restore (CLI)

Snapshot all user-owned data (users, characters, allies, notes, character cards, creatures, combat adventures/encounters, domains/groups/cards/shares, and custom global items/cards) to a portable JSON file (`BACKUP_VERSION = 8`):

```bash
python cli.py backup                                            # writes to ./backups/donjondocs-<UTC>.json
python cli.py backup --exclude-passwords                        # omits password hashes (reset passwords after fresh restore)
python cli.py restore --input <file> --dry-run                  # validate without writing
python cli.py restore --input <file>                            # merge by primary key (default)
python cli.py restore --input <file> --mode replace --yes       # destructive: wipes user data first
```

Full backups contain hashed passwords — treat them as secrets. See [`docs/operations.md`](docs/operations.md) for the file format, merge vs. replace semantics, and restore procedures.

---

## For Developers

Open source under the GNU AGPL-3.0 (see License below). Contributions, bug reports, and pull requests are welcome. Built with FastAPI, NiceGUI 4, Pydantic v2, Alembic, and async SQLAlchemy — no frontend build step required.

```bash
# Unit & integration tests (in-memory SQLite, skips Playwright)
pytest tests/ -v

# Clean-environment CI run via nox (Python 3.14)
nox

# Separate Playwright browser E2E suite (opt-in)
nox -s e2e
```

Detailed docs live in [`docs/`](docs/):

| Document | Contents |
|----------|----------|
| [Architecture](docs/architecture.md) | Stack, layer diagram, character sheets, Creature Catalog, Combat Tracker, Domains, DebouncedSaver |
| [Database](docs/database.md) | Tables, ER diagram, character/combat/domain schemas |
| [Dependencies](docs/dependencies.md) | Module graph & pip-tools lockfile workflow |
| [Deployment](docs/deployment.md) | Env vars, Alembic migrations, Render + Supabase guide, self-hosting |
| [Development](docs/development.md) | CLI reference, running tests, JSON catalog ingestion, migrations |
| [NiceGUI](docs/nicegui.md) | NiceGUI 4 patterns, `DebouncedSaver`, `DomainSyncHub`, sanctioned exceptions |
| [Operations](docs/operations.md) | Backup & restore CLI (v6), Admin Panel backups, schema-version safety |
| [RBAC](docs/rbac.md) | Roles, auth flow, service-layer authorization, Domains 4-tier sharing matrix |
| [Screenshot Gallery](docs/gallery.md) | Visual tour organized by system across all 11 rulesets, Combat Trackers, Domains, and Admin Panel |

## License

This project contains both source code and game data, which are licensed separately.

### Source Code
The source code for DonjonDocs is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See the [`LICENSE`](LICENSE) file for details.

If you modify this application and offer it as a service over a network, you must make the source code of your modified version available to your users under the same AGPL-3.0 license.

### Game Data
The game mechanics, rules, and trademarks referenced by the bundled data files (under `data/`) are the property of their respective creators and are **NOT** covered by the AGPL-3.0 license:
- **D&D 5e (2014 & 2024)** content is provided under the Wizards of the Coast [Systems Reference Document 5.1](https://dnd.wizards.com/resources/systems-reference-document) and [System Reference Document 5.2](https://www.dndbeyond.com/srd) (CC-BY-4.0).
- **Kobold Press** (*Tome of Beasts* 2016/2023, *Creature Codex*, *Tome of Beasts 2*, and *Tome of Beasts 3* via Open5e, `data/dnd5e/OGL_KOBOLD.txt`), **Level Up: Advanced 5e**, **Ultramodern5** (*Martial Manual*, *REDUX 1.2*, *UM5-Xenobestiary*, *UM5-Armoury*, *Desert Power*, & *NeuroSpasta*, Dias Ex Machina Games), **Voidrunner** (*Voidrunner's Codex* & *Alpha Star Magazine*), **GeneFunk 2090** (*Core Rulebook*, *Genetic Enhancements*, & *Shadows of Korea*, CRISPR Monkey Studios), and **Carbon 2185** (*Core Rulebook*, *Cities Sourcebook*, & *Interlinked*, Dragon Turtle Games) content is provided under the Open Game License v1.0a (`OGL.txt` / `OGL_KOBOLD.txt` in each catalog folder).
- **Draw Steel** (*Heroes*, *Summoner*, and *Beastheart*) content under `data/draw_steel/` is included under the [DRAW STEEL Creator License](https://mcdm.gg/ds-license) (normalized from [SteelCompendium/data-unified](https://github.com/SteelCompendium/data-unified)). DonjonDocs is an independent product published under the DRAW STEEL Creator License and is not affiliated with MCDM Productions, LLC. DRAW STEEL © 2024 MCDM Productions, LLC.
- **Daggerheart** (*Core SRD* and *Hope & Fear* / SRD 2.0) content under `data/daggerheart/` is included under the Darrington Press Community Gaming License (DPCGL). This product includes materials from the Daggerheart System Reference Document 2.0, © Critical Role, LLC. under the terms of the Darrington Press Community Gaming (DPCGL) License.
- **Shadowdark RPG** and **Shadowrun: Anarchy 2.0** bundled data files contain only concise mechanical reference stats and blank/template layouts for personal play; all respective trademarks and game rules belong to their copyright holders.

# Component dependencies

- [Module graph](#module-graph)
- [Narrative](#narrative)
- [Dependency management (pinned lockfile workflow)](#dependency-management-pinned-lockfile-workflow)
- [Dependency risks (tracked)](#dependency-risks-tracked)

## Module graph

```mermaid
flowchart TD
  subgraph entry
    main["main.py"]
  end

  subgraph api["app/api"]
    auth_r["auth_routes / user_routes"]
    char_r["character_routes / addons"]
    cr_r["creature_routes"]
    cb_r["combat_routes"]
    dom_r["domain_routes"]
    deps["deps.py"]
  end

  subgraph ui["app/ui"]
    mw["middleware.AuthMiddleware"]
    pages["pages/* (characters, creatures, combat, domains, admin)"]
    sync["debounced_saver & domain_sync"]
    cmps["components/{sheet, sheet_anarchy, combat, domains}/*"]
  end

  subgraph services["app/services"]
    auth_s["auth / user / admin"]
    char_s["character / ally / note / global_items"]
    cr_s["creature_service + parser + io"]
    cb_s["combat_service + engine + parser + io"]
    dom_s["domain_service + templates + io"]
    bk_s["backup_service + markdown_sanitize"]
  end

  subgraph schemas["app/schemas"]
    sc_all["char_sheet / anarchy / creature / combat / domain"]
  end

  subgraph builders["app/builders"]
    bld["base + 8 rule-system builders"]
  end

  subgraph models["app/models"]
    mdl["user / character / addons / creature / combat / domain / global_*"]
  end

  main --> mw
  main --> pages
  main --> api
  api --> deps
  api --> services
  pages --> services
  pages --> sync
  pages --> cmps
  pages --> bld
  cmps --> services
  cmps --> sync
  services --> schemas
  services --> models
  bld --> schemas
```

## Narrative

- **Builders depend only on schemas.** Pure schema → view-model transformations with zero DB access, covering all 11 `SheetStyle` values (`dnd5e`, `a5e`, `shadowdark`, `um5`, `voidrunner`, `genefunk`, `carbon`, `shadowrun_anarchy`, `draw_steel`, `daggerheart`).
- **Services depend on models + schemas, never on UI or API.** All DB reads/writes, RBAC, and Optimistic Concurrency Control live here.
- **API routes are thin HTTP wrappers** translating `ServiceError` subclasses via the central `service_error_handler`.
- **UI pages & components** delegate all persistence to `app/services/*` and use `app/ui/debounced_saver.py` (characters & combat) and `app/ui/domain_sync.py` (collaborative domains). `tests/test_phase2_layering.py` enforces that `app/ui/` never imports `sqlalchemy`, `app.cli`, or private `app.services._*`.
- **NiceGUI 4** (`>=4.2,<5` in `requirements.in`) drives the server-rendered reactive UI with `make_sortable()` drag-and-drop and `nh3` server-side Markdown sanitization.

## Dependency management (pinned lockfile workflow)

Dependencies use **pip-tools**. Edit intent in `requirements.in`, `requirements-dev.in`, or `requirements-e2e.in`; regenerate the pinned `requirements*.txt` lockfiles on **Python 3.14** (never hand-edit `.txt` lockfiles):

```bash
pip install pip-tools
pip-compile --strip-extras requirements.in     -o requirements.txt
pip-compile --strip-extras requirements-dev.in -o requirements-dev.txt
pip-compile --strip-extras requirements-e2e.in -o requirements-e2e.txt
```

CI runs `nox` against clean virtual environments built strictly from those lockfiles (`.github/workflows/tests.yml`), and `nox -s e2e` runs the Playwright browser suite.

## Dependency risks (tracked)

- **Python 3.14 `DeprecationWarning`s:** Standing upstream Python 3.14 `DeprecationWarning`s that are intentionally filtered in `pytest.ini` (not actionable via upgrades) should remain tracked until upstream libraries release fixes.
- **`meteorjson` (transitive via `nicegui>=4.2`):** NiceGUI 4.2 replaced `orjson` with Trail of Bits' patched fork `meteorjson` following the December 2026 unpatched `orjson` CVEs. Trail of Bits committed to security maintenance for `meteorjson` through **May 31, 2027** — track NiceGUI's upstream migration off `meteorjson` before that EOL date.
- **CI advisory scanning:** `.github/workflows/tests.yml` runs `pip-audit` against both PyPI and OSV for `requirements.txt` on every PR and push to `main`.

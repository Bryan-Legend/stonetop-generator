# Category icons

White-on-transparent SVGs from [game-icons.net](https://game-icons.net/)
(CC BY 3.0 — credit Lorc, Delapouite, Carl Olsen, and other authors as noted
on each icon’s page).

CSS (`.book-icon`) recolors the white fills to the wiki accent (`--accent`).

Do not commit PDF-extracted bitmaps here; those are replaced by these assets.

## Threat-type icons

Book I anchors an icon above each threat type's move list, but the
placeholder exports empty. These stand in for it:

| File | game-icons.net source |
|---|---|
| `affliction.svg` | Lorc, *virus* |
| `beast.svg` | (shared with the bestiary) |
| `institution.svg` | Delapouite, *greek-temple* |
| `macguffin.svg` | Lorc, *gems* |
| `magical-entity.svg` | Lorc, *magic-swirl* |
| `rabble.svg` | Lorc, *rally-the-troops* |
| `villain.svg` | Lorc, *cowled* |
| `wildcard.svg` | Delapouite, *card-joker* |

## Block-title icons

The books print no icon on a discovery or a move; the build sets these
before the title (`DISCOVERY_ICON_HTML` / `MOVE_ICON_HTML` in
`generator/structure.py`), where a hazard's icon stands. A playbook sheet's
move cards carry none.

| File | game-icons.net source |
|---|---|
| `discovery.svg` | Lorc, *swap-bag* |
| `move.svg` | Delapouite, *rolling-dices* |

## Major arcana emblems (`arcana/`)

The handouts print a drawing on the front of each major arcanum; those are
the books' artwork and are not published. An emblem from game-icons.net
(CC BY 3.0) stands in its place — `arcana/<page-slug>.svg`, picked up by
`_arcana_art_html()` in `generator/arcana.py` when the file exists.

| File | game-icons.net source |
|---|---|
| `major-staff-of-the-lidless-orb.svg` | Lorc, *wizard-staff* |
| `major-twisted-spear.svg` | Lorc, *stone-spear* |
| `major-demonhide-cloak.svg` | Lucas, *cloak* |
| `major-norubas-ice-sphere.svg` | Lorc, *frozen-orb* |
| `major-mindgem.svg` | Lorc, *cut-diamond* |
| `major-whispering-rocks.svg` | Delapouite, *stone-pile* |
| `major-blood-quenched-sword.svg` | Lorc, *bloody-sword* |
| `major-shield-of-the-wisent-witch.svg` | Willdabeast, *round-shield* |
| `major-hectumel-codex.svg` | Lorc, *evil-book* |
| `major-red-scepter.svg` | Lorc, *crystal-wand* |
| `major-ring-of-daagon.svg` | Delapouite, *ring* |
| `major-rune-laden-scales.svg` | Lorc, *scale-mail* |
| `major-blackwood-fetishes.svg` | Lorc, *voodoo-doll* |
| `major-storm-markings.svg` | Lorc, *lightning-branches* |
| `major-ineffable-words.svg` | Lorc, *sonic-shout* |
| `major-redwood-effigy.svg` | Delapouite, *totem* |
| `major-hungering-maw-of-hlad.svg` | Lorc, *carnivore-mouth* |
| `major-azure-hand.svg` | Lorc, *magic-palm* |

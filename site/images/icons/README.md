# Category icons

SVGs, filled with the wiki's gold gradient (`#gold` in each file), from [game-icons.net](https://game-icons.net/)
(CC BY 3.0 — credit Lorc, Delapouite, Carl Olsen, and other authors as noted
on each icon’s page).

The gradient replaces the originals' white fill; the book theme turns it
to an ink gradient in CSS (`.book-icon`).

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

## Minor arcana emblems (`arcana/`)

The same, for the sixty-four minor arcana: `arcana/minor-<slug>.svg`, shown
on the card's front and on the minor arcana index.

| File | game-icons.net source |
|---|---|
| `minor-aalz-galts-sudden-sinkhole.svg` | Lorc, *earth-crack* |
| `minor-aetherium-spear.svg` | Delapouite, *spear-feather* |
| `minor-baleful-utterance.svg` | Lorc, *screaming* |
| `minor-bittersweet-elixir.svg` | Lorc, *bubbling-bowl* |
| `minor-bronze-protector.svg` | Lorc, *robot-golem* |
| `minor-call-of-the-hunt.svg` | Lorc, *wolf-head* |
| `minor-chimeric-transmogrification.svg` | Delapouite, *griffin-symbol* |
| `minor-cold-mind-iron-body.svg` | Delapouite, *prayer-beads* |
| `minor-convocation-of-the-soil.svg` | Lorc, *rune-stone* |
| `minor-dancing-wind-spirit.svg` | Delapouite, *flute* |
| `minor-darkwalker-cloak.svg` | Delapouite, *animal-hide* |
| `minor-fear-of-the-flame.svg` | Delapouite, *rolled-cloth* |
| `minor-fetchs-mask.svg` | Lorc, *third-eye* |
| `minor-ffyrnig-tonic.svg` | Lorc, *stone-sphere* |
| `minor-flaming-sword.svg` | Lorc, *relic-blade* |
| `minor-flying-cloak.svg` | Lorc, *wing-cloak* |
| `minor-goldleaf-cloak.svg` | Delapouite, *oak-leaf* |
| `minor-groundskimmer.svg` | Delapouite, *sailboat* |
| `minor-hand-of-aals-sannan.svg` | DarkZaitzev, *severed-hand* |
| `minor-heliors-shining-ring.svg` | Lorc, *fire-ring* |
| `minor-horn-of-storms.svg` | Lorc, *hunting-horn* |
| `minor-ice-weaving.svg` | Delapouite, *ice-spell-cast* |
| `minor-impudent-polymorph.svg` | Delapouite, *covered-jar* |
| `minor-laoj-daveths-galvanic-infusion.svg` | Lorc, *bottled-bolt* |
| `minor-little-friend.svg` | Lorc, *imp* |
| `minor-make-pliant-the-stone.svg` | Caro Asercion, *windchimes* |
| `minor-mantle-wraiths.svg` | Lorc, *spectre* |
| `minor-moonstone.svg` | Lorc, *crystal-shine* |
| `minor-nerth-serpents-vigor.svg` | Lorc, *snake* |
| `minor-old-mothers-wine.svg` | Lorc, *wine-glass* |
| `minor-opening-the-way.svg` | Lorc, *magic-portal* |
| `minor-peacebond.svg` | Lorc, *sword-tie* |
| `minor-plaster-of-joining.svg` | Delapouite, *broken-pottery* |
| `minor-preserving-runes.svg` | Lorc, *hourglass* |
| `minor-revealing-light.svg` | Lorc, *fire-bowl* |
| `minor-runes-of-creation.svg` | Lorc, *cubeforce* |
| `minor-sanctifying-mark.svg` | Lorc, *holy-symbol* |
| `minor-satchel-of-plenty.svg` | Lorc, *knapsack* |
| `minor-searing-touch.svg` | Lorc, *glowing-hands* |
| `minor-shattering-words-of-aalz-childric.svg` | Lorc, *shatter* |
| `minor-shell-game-of-souls.svg` | Lorc, *triple-shells* |
| `minor-sigil-of-authority.svg` | Delapouite, *power-ring* |
| `minor-song-of-the-dool-trees.svg` | Lorc, *evil-tree* |
| `minor-staff-of-magnetism.svg` | Lorc, *magnet-blast* |
| `minor-sublime-words.svg` | Lorc, *mirror-mirror* |
| `minor-the-angry-little-god.svg` | Delapouite, *colombian-statue* |
| `minor-the-brooms-lullaby.svg` | Delapouite, *broom* |
| `minor-the-drowning-scale.svg` | Delapouite, *tribal-pendant* |
| `minor-the-eye-opened.svg` | Lorc, *skeleton-key* |
| `minor-the-fiery-veil.svg` | Lorc, *fire-wave* |
| `minor-the-flesh-is-like-clay.svg` | Lorc, *fleshy-mass* |
| `minor-the-green-lords-shade.svg` | Lorc, *stag-head* |
| `minor-the-silver-branch.svg` | Lorc, *tree-branch* |
| `minor-the-six-locks-of-sajua.svg` | Lorc, *padlock* |
| `minor-the-sylvan-web.svg` | Delapouite, *tree-roots* |
| `minor-the-tomb-bogs-mark.svg` | Skoll, *hasty-grave* |
| `minor-thunderbolt-bow.svg` | Lorc, *lightning-bow* |
| `minor-thunderous-bellow.svg` | Lorc, *shouting* |
| `minor-truth-seeds.svg` | Delapouite, *plant-seed* |
| `minor-unliving-chimera.svg` | Lorc, *cauldron* |
| `minor-void-elemental.svg` | Lorc, *vortex* |
| `minor-ward-of-still-waters.svg` | Lorc, *magnet* |
| `minor-wishing-candles.svg` | Delapouite, *candles* |
| `minor-witch-bottle.svg` | Lorc, *spiral-bottle* |

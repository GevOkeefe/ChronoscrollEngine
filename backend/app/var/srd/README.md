# Rules reference data

Taken from `5e-database/src` in <https://github.com/neepster/dnd5eloot> (commit
`15e699a9f20d59525cfc0ac55594412d27da436d`), which bundles
<https://github.com/5e-bits/5e-database>.

## Changes from the source

- Removed link-only fields (`url`, `image` and other `/api/...` addresses). Where a
  link was the only record of a prerequisite, its name was kept.
- Added to the 2014 files the records only the 2024 ones had: the "unaligned"
  alignment, three languages and the "range" weapon property.
- Deleted files that repeated others: proficiencies, equipment categories, and the 2024
  ability scores, alignments, conditions, damage types, languages, magic schools,
  skills and weapon properties.

## Licence

The database is MIT licensed (`LICENSE.md`). Its README states that the underlying
game material is released under the Open Gaming License 1.0a. It comes from the
System Reference Document by Wizards of the Coast, who also publish SRD 5.1
(`2014/`) and SRD 5.2 (`2024/`) under CC-BY-4.0. Keep this notice and the licence
with the data if you share the app.

## Where each file is used

Every file appears in the in-game **Rulebook** (`rules/reference.py`). A test fails if
a file is not read. Some are also used by the game itself:

| File | Also used for |
|---|---|
| `Monsters` | Creatures in fights: statistics, attacks, breath weapons, loot, XP |
| `Spells` | Spells up to level 3, their descriptions and damage types |
| `Equipment` (both editions) | Weapons and armor, item descriptions |
| `Magic-Items` | Descriptions, healing potions, rare loot |
| `Weapon-Properties`, `Weapon-Mastery-Properties` | Weapon descriptions |
| `Skills`, `Conditions`, `Ability-Scores`, `Languages`, `Alignments` | Descriptions on the sheet |
| `Classes`, `Levels`, `Features`, `Subclasses` | Class features shown on the sheet |
| `Races`, `Subraces`, `Traits` | Race traits shown on the sheet and in character creation |

`Backgrounds`, `Feats`, `Damage-Types`, `Magic-Schools`, `Rules` and `Rule-Sections`
appear only in the Rulebook.

# Characters

Creating a hero, what each class can do, companions, rests, levels and death. Back to the [README](../../README.md).

- [Creating a character](#creating-a-character)
- [Background feats](#background-feats)
- [Character sheet and class abilities](#character-sheet-and-class-abilities)
- [Companions](#companions)
- [Resting](#resting)
- [What rests restore](#what-rests-restore)
- [Experience and levels](#experience-and-levels)
- [Death](#death)

## Creating a character

The creator has five steps: **Identity, Abilities, Choices, Equipment, Review**. Open them in
any order; each shows what it still needs, and nothing is saved until **Enter the adventure**.

- **Suggested for a …** fills the Abilities, Choices or Equipment step for your class, replacing
  what was chosen there. The two most important abilities follow the "Quick Build" advice of the
  2014 Basic Rules; the skills, spells and gear are this game's own picks.
- **Review** shows the finished character sheet, worked out by the server, before you commit.

Pick race and subrace, class and subclass (12 classes), level 1-5, background,
alignment, skills, languages, weapon masteries and spells.

- **Ability scores** are rolled by the server (4d6, drop the lowest). You may roll up to
  three sets, keep one, and choose which number goes to which ability.
- **Starting wealth** is 50 gp. Buy equipment with it; the change stays as money.
  A potion of healing costs the whole 50 gp, and the costliest armor is above the budget.

## Background feats

| Background | Feat |
|---|---|
| Acolyte | Magic Initiate (Cleric) |
| Criminal, Sailor | Alert |
| Sage | Magic Initiate (Wizard) |
| Soldier, Folk Hero | Savage Attacker |
| Outlander | Magic Initiate (Druid) |
| Merchant, Entertainer, Noble | Skilled |

Acolyte, Criminal, Sage and Soldier follow the
[D&D Beyond free rules](https://www.dndbeyond.com/sources/dnd/free-rules/character-origins).
The other six backgrounds are not in those rules, so their feats are this game's choice.

- **Magic Initiate:** pick two cantrips, one level 1 spell and the casting ability. The
  level 1 spell can be cast once per long rest without a slot, even by non-casters.
- **Savage Attacker:** once per turn, weapon damage dice are rolled twice; the better counts.
- **Skilled:** three more skill proficiencies (tools are not modelled).
- **Alert:** adds the proficiency bonus to initiative, and (a house rule) to Perception
  when listening for attackers during a rest. The initiative swap is not modelled.

## Character sheet and class abilities

The sheet keeps health, key figures and everything that runs out (spell slots and class
resources) in view, with tabs for **Stats** (abilities, saves, skills, proficiencies,
languages), **Combat** (attacks and class abilities), **Spells**, **Features** and
**Bag**. On a narrow screen, switch between Story, Character and Party at the top.

| Class | Resource (comes back on) | What using it does here |
|---|---|---|
| Barbarian | Rage, 2 then 3 (long rest) | Until the fight ends: +2 damage with Strength melee attacks, advantage on Strength checks and saves, half physical damage, but no spells. Not in heavy armor |
| Bard | Bardic Inspiration (long; short from level 5) | An ally adds 1d6 (1d8 at 5) to their next check, save or weapon attack |
| Cleric | Channel Divinity from 2 (short) | Turn Undead: those failing a save lose their next turn; from level 5 those of challenge 1/2 or less are destroyed |
| Druid | Wild Shape from 2 (short) | Temporary HP of four times your level (no change of statistics) |
| Fighter | Second Wind (short), Action Surge from 2 (short) | Heal 1d10 + level; take one more action |
| Monk | Ki from 2 (short) | Flurry of Blows (two strikes), Patient Defense, or from 5 a Stunning Strike |
| Paladin | Lay on Hands, 5 × level (long); spell slots from 2 | Heal any amount from the pool, or spend 5 to end one disease or poison; no disease takes hold from level 3; Divine Smite spends a slot with an attack (1d8 more against undead and fiends) |
| Sorcerer | Sorcery points from 2 (long) | Recover a used slot, turn a slot into points, or from 3 pay for metamagic |
| Wizard | Arcane Recovery (long) | Recover used slots totalling half your level |

Rangers, rogues and warlocks have no separate counter (warlock slots return on a short
rest). In a fight you may use one **bonus action** each turn, before or after your action; see
[Your turn](combat.md#your-turn-action-bonus-action-ready). Counts follow the 2014 class tables.

### Features that always work

| Class | What the server does |
|---|---|
| Barbarian | From 2 **Danger Sense** (advantage on DEX saves) and **Reckless Attack**, chosen next to the weapon: advantage on your Strength melee attacks, and on attacks against you until your next turn. From 5 your speed is 10 feet higher |
| Bard | From 2 **Jack of All Trades** (half your proficiency bonus on other checks and on initiative) and **Song of Rest** (whoever spends hit dice on a short rest regains 1d6 more) |
| Fighter, paladin, ranger, barbarian, monk | Two attacks with one action from 5 |
| Monk | Fists and monk weapons use DEX and deal at least 1d6. Without armor or shield, one unarmed strike more as your bonus action, if you have not spent it. From 5 **Stunning Strike**, chosen next to the weapon (1 ki, CON save). From 3 **Deflect Missiles**, see below |
| Rogue | Sneak Attack. From 2 **Hide** as a bonus action: a Stealth check against the sharpest passive Perception among the enemies. Until your next attack, spell or turn, your attack has advantage and attacks against you disadvantage. From 5 **Uncanny Dodge**: your reaction halves the first hit of each round |

- **Reactions** such as Uncanny Dodge and Protection are set to off, automatic or ask me; see
  [Reactions](combat.md#reactions). You have one a round, for spells and features together.
- **Deflect Missiles** is a reaction against arrows, bolts, thrown weapons and the like; see
  [Creatures that shoot](monsters.md#creatures-that-shoot). If you catch one (no damage is left), you can
  **throw it back** for 1 ki: an attack with your DEX that deals a monk weapon's damage. You are asked first, unless you set it otherwise.

### Heroic Inspiration

The Dungeon Master gives it for a clever plan, or for playing your character's fears, flaws and promises at a
cost. It is not the bard's Bardic Inspiration, which is a die of its own.

- **Use:** when an attack, check, saving throw or death save of yours fails, you see the roll and may roll again.
  The new roll counts, even if it is worse. With advantage only one die is rolled again. If nobody knows the
  difficulty yet, you are asked after every roll.
- You hold one at most, and keep it until you use it. The party list shows **Inspired**.
- It takes no reaction. **Reactions** on your sheet has a switch to turn the question off.
- **How it is given:** after every five actions in the players' own words, the AI model is asked whether one of
  them stands out. The server gives it to whoever that was, at most once in ten actions for each character, and never for an
  action that asks for inspiration. A human Dungeon Master has a button for it.

### Features you choose

When there is something to choose, the panel **Choose your features** opens above the sheet: right after
creation, after a new level, and once for characters made before these features existed. It explains
each option. You can play on and choose later, but not during a fight, and **a choice is final**, except
for [swaps](#swapping-a-spell-or-an-invocation).

| Choice | Who | Options |
|---|---|---|
| Fighting Style | Fighter 1, paladin and ranger 2 | Archery, Defense, Dueling, Great Weapon Fighting, Protection, Two-Weapon Fighting, as the class allows |
| Expertise | Rogue 1, bard 3 | Two of your skills: the proficiency bonus counts twice |
| Favored enemy and terrain | Ranger 1 | Told to the Dungeon Master, who can give advantage for them |
| Metamagic, two | Sorcerer 3 | Empowered, Heightened, Quickened, Twinned; one for each casting, chosen next to the spell |
| Pact Boon | Warlock 3 | Blade (any melee weapon, and it is magical), Chain (an imp, quasit, pseudodragon or sprite as familiar), Tome (three cantrips from any class) |
| Invocations, two and a third at 5 | Warlock 2 | Agonizing Blast, Armor of Shadows, Beast Speech, Beguiling Influence, Devil's Sight, Eldritch Sight, Fiendish Vigor, Mask of Many Faces, Misty Visions, and Thirsting Blade (level 5, Pact of the Blade). Once a day, with a spell slot: Thief of Five Fates (Bane), and from level 5 Mire the Mind (Slow) and Sign of Ill Omen (Bestow Curse) |

- **Two-Weapon Fighting** adds your modifier to the off-hand attack, and to the second strike of a Nick weapon you have mastered.
- **At will:** spells of an invocation cost no slot and are cast on yourself.
- **Empowered Spell** rolls the lowest damage dice again, if they show half or less.
- **Twinned Spell** needs a spell with one target; Magic Missile, Scorching Ray and Eldritch Blast are not such spells.

### Heroes with lycanthropy

Whoever carries the [curse](monsters.md#harm-that-lasts) of a werewolf or its kind can **Change shape** in a fight, as an action, once below
half their hit points. Until the fight ends they have:

| Curse | Each strike | Strength | Armor Class |
|---|---|---|---|
| Werewolf | Claws, 2d4 | 15 | +1 |
| Wereboar | Tusks, 2d6 | 17 | +1 |
| Wererat | Bite, 1d4 (with DEX if that is better) | as before | as before |
| Weretiger | Claws, 1d8 | 17 | as before |
| Werebear | Claws, 2d8 | 19 | +1 |

- Two strikes with each attack for the werewolf, weretiger and werebear, one for the others; whoever attacks twice anyway does so here too.
- **Half damage from weapons without magic**. A Strength that is higher already stays.
- **The price:** every change takes a WIS save. On a failure the beast has your next turn and strikes at somebody by chance, friend or foe.
- Remove Curse ends it all. You keep control of your character at all other times.
- In a simulation a cursed fighter won 2 points less to 11 points more often with it than without.

*Simplified:* in the rules the curse takes your character away from you under a full moon, and ordinary weapons do nothing at all.

### Swapping a spell or an invocation

Under **Spells** on your sheet, **Swap a spell** replaces one spell you know with another of your class,
once at each level from 2. Warlocks also have **Swap an invocation**, from level 3. Existing characters
can use the swap of the level they are at. It works at any time outside a fight.

- Cantrips stay, and so do spells from a subclass, a circle land, a feat or a pact.
- *Simplified:* in the rules this happens at the moment you gain the level, and only bards, rangers,
  sorcerers and warlocks swap spells. Clerics, druids, paladins and wizards prepare new ones after each
  long rest; here they swap one a level instead. A wizard loses the spell that is given up.
- A warlock who chose Beguiling Influence before swaps existed keeps it: the game did not note which
  skills it brought.

### Official subclasses

Each has the small bonus this game always gave it until the level that brings its real features. Then
those take its place, for existing characters too. Spells a character already knows are never taken away.

| Subclass | Real features |
|---|---|
| Berserker | 3: **Frenzy**, a melee attack as a bonus action from the turn after the rage began. After the fight you are exhausted |
| College of Lore | 3: **Cutting Words** (a [reaction](combat.md#reactions)): an inspiration die is taken off a creature's attack where it could spoil the hit |
| Life Domain | 1: heavy armor, domain spells, and healing spells heal 2 + the spell's level more. 2: **Preserve Life** shares five times your level in HP among those below half |
| Circle of the Land | 2: one more cantrip and **Natural Recovery** of spell slots. 3: you choose a land, which brings its spells at 3 and 5 |
| Champion | Critical hits on 19 and 20 (here from level 1) |
| Open Hand | 3: a Flurry of Blows hit knocks the target down unless it makes a DEX save |
| Oath of Devotion | 3: oath spells and a Channel Divinity for **Sacred Weapon** (Charisma modifier to hit, magical, for the fight) or **Turn the Unholy** |
| Hunter | 3: your choice of **Colossus Slayer** (1d8 more once a turn against the hurt), **Horde Breaker** (one more attack on another enemy) or **Giant Killer** (your reaction strikes back at a Large or bigger creature that attacks you hand to hand, hit or miss) |
| Thief | 3: **Fast Hands**, a potion as a bonus action |
| Draconic Bloodline | 1: Armor Class 13 + DEX without armor, and a dragon ancestor you choose |
| The Fiend | 1: bringing down an enemy gives temporary HP (Charisma modifier + level) |
| School of Evocation | 2: evocation spells are copied into the spellbook at half the cost. Its +2 spell damage stays |

**Giant Killer** is taken by the server, with your best melee weapon; with only a bow, at disadvantage. It
does not give away your hiding place, end your Invisibility or Sanctuary, or strike a creature whose body burns you.

**Exhaustion** here comes only from Frenzy, one level a fight. Level 1: disadvantage on checks and
initiative. Level 2: half speed. Level 3: disadvantage on attacks and saves, and no more Frenzy. A long
rest takes one level away.

## Companions

The **Companions** panel lists familiars, steeds, summoned creatures and allies, each
with its own Armor Class, hit points and attacks from the monster data.

| How to get one | What you get |
|---|---|
| Find Familiar | A tiny animal of your choice. A ritual: no spell slot, but 10 gp of materials. It cannot attack. |
| Find Steed | A warhorse, pony, camel, elk or mastiff (level 2 slot) |
| Animate Dead | A skeleton or zombie until the next long rest (level 3 slot, up to four) |
| Conjure Animals | 8, 4, 2 or 1 beasts depending on challenge (level 3 slot), until the fight ends or a rest |
| [Magic items](items.md#items-that-call-creatures) | Figurines, Bags of Tricks, horns and elementals, until the fight ends or a rest |
| The story | The DM, or the host, has a creature of challenge 2 or lower join a character (two each) |

Cast summoning spells from this panel; only Conjure Animals can be cast during a fight.

- **Orders:** on your turn choose what each companion does: attack, distract an enemy
  (giving you advantage on your next attack against it), or hold back. Orders are
  carried out when your turn ends.
- **Without orders** it acts on its own: it attacks a random enemy, or distracts one if
  it cannot attack. This also happens if you are down.
- Enemies can attack companions. At 0 hit points a companion is gone. A long rest heals
  the others; spells cannot heal them.

Simplified compared with the rules: companions share their owner's place in the turn
order instead of rolling initiative, and positions, concentration (except for an item's elemental), corpses for Animate
Dead and the steed's extra abilities are not tracked.

## Resting

Any player proposes a short or long rest. Everyone chooses to sleep (elves meditate) or
take a watch, then confirms; the host can start without waiting. Each watch may bring
attackers, who fit [the place](playing.md#where-the-party-is) and are no stronger than the wolves, goblins, bandits, skeletons and
(from level 3) orcs that come while the place is unknown. In a village, town, inn or temple nobody comes, except somebody killed by a
shadow or a wight who [rises](monsters.md#changing-shape-and-the-dead-that-rise). A guard who hears them wakes the party; otherwise sleepers are ambushed. An
interrupted rest restores nothing. After a long rest whoever carries a [disease or a curse](monsters.md#harm-that-lasts)
makes a saving throw against it, and mummy rot lets nobody regain hit points. Sleepers taken by [surprise](combat.md#ambush-and-surprise)
roll initiative with disadvantage.

## What rests restore

| Rest | Restores |
|---|---|
| Short | HP, only through the hit dice you spend (the box is pre-filled when you are hurt). Warlock spell slots. |
| Long | All HP, all hit dice, all spell slots, Magic Initiate's free casting and charges of magic items. |
| Long, interrupted after the first watch | The same as a short rest. |
| Short, or long interrupted on the first watch | Nothing. |

Other classes' spell slots return only on a long rest. The 16-hour wait between long
rests and resuming an interrupted rest are not modelled.

## Experience and levels

Defeating a monster, or talking your way past it, shares its XP equally among the living
party. Fleeing and surrender earn nothing.

| Level | Total XP |
|---|---|
| 2 | 300 |
| 3 | 900 |
| 4 | 2,700 |
| 5 (highest) | 6,500 |

Each monster's XP comes from the reference data. Some examples:

| Monster | Goblin | Skeleton | Wolf | Bandit | Orc | Ogre |
|---|---|---|---|---|---|---|
| XP | 50 | 50 | 50 | 25 | 100 | 450 |

When you have enough, a **Level up** panel appears (outside combat): pick any new spells.
You gain the class's fixed hit points plus Constitution, a hit die, and that level's spell
slots and features. At **level 4** every class gets an **Ability Score Improvement**: +2 to one
ability or +1 to two, with no score above 20. If that raises your Constitution modifier, your
maximum hit points go up by 1 for every level you have, as the 2014 rules say. Taking a feat
instead is an optional rule and is not offered. Thresholds, rests and hit points follow the
[D&D Beyond free rules](https://www.dndbeyond.com/sources/dnd/free-rules/rules-glossary).
Splitting XP equally is this game's choice.

## Death

**Spare the Dying** stabilises a dying ally and **Revivify** restores a dead one with
1 HP. A player whose character has died can lay them to rest and create a new one, with
fresh dice rolls; the old character's turns stay in the story.

# Monsters

How creatures fight, what their hits leave behind, and the powers and spells they use. Back to the [README](../../README.md).

- [Monsters, spells and items](#monsters-spells-and-items)
- [Conditions and monster hits](#conditions-and-monster-hits)
- [Monsters that cast spells](#monsters-that-cast-spells)
- [Reactions of creatures](#reactions-of-creatures)

## Monsters, spells and items

Reference data from the rules' System Reference Document is stored in
`backend/app/var/srd` (its [README](../../backend/app/var/srd/README.md) records the source
and licence).

- **Monsters:** the DM can bring in any of 329 creatures, up to challenge rating 2 or the
  highest character level plus 1, whichever is more. The limit is this game's own.
- **Size of a fight:** for a group, the AI may
  spend 100, 200, 300, 400 or 550 XP per character of level 1 to 5, and numbers count as in the
  [2014 Basic Rules](https://www.dndbeyond.com/sources/dnd/basic-rules-2014/building-combat-encounters):
  two creatures count one and a half times, three to six double, seven or more two and a half
  times. A party of one or two is treated more gently, one of six less so. The XP amounts were
  chosen by simulation, so that four characters seldom lose. A human DM has no limit.
- **One creature alone** may be worth one and a half times that sum: 150 XP for a single level 1
  character (an orc, not an ogre), 3300 XP for four of level 5. Some of these are meant to be hard:
  a mage still beats four level 5 characters in about half the simulated fights.
- **How they fight:** their Armor Class, hit points, saves, XP and attacks are used,
  including Multiattack (at most four attacks). A damaging breath weapon is used first;
  every conscious character saves against it, since positions are not tracked, and it
  returns on the recharge roll. Damage resistance, immunity and
  vulnerability apply to weapons and spells. Immunity to non-magical weapons only halves
  their damage here, because magic weapons are rare. Legendary
  actions, other reactions than [these](#reactions-of-creatures) and most special traits are not played out by the engine.
- **What a hit does besides damage** is read from the creature's own text; see
  [Conditions and monster hits](#conditions-and-monster-hits).
- **Creatures that cast** use their own spells; see [Monsters that cast spells](#monsters-that-cast-spells).
- **Spells:** levels 0-3 are complete. Added spells that simply deal damage on an attack
  roll or saving throw are resolved by the engine, and so are the
  [spells that last](spells.md); the rest are story effects.
- **Items:** equipment granted or found has its real statistics. Most potions, spell scrolls and many
  [magic items](items.md#wearing-things-and-magic-items) work; the rest play out in the story.
- **Descriptions:** open "About" under an item, spell or condition; hover over a skill,
  ability score or your languages.
- **Race and class text:** the character sheet and creation form show the rulebook's
  race traits and class features. It is reading material: the engine plays out only the
  app's own traits and features. Custom races, subraces and subclasses have no entry.
- **Rulebook:** the button at the top opens a searchable copy of everything: rules,
  monsters, spells, items, classes, races and more. **Stat block** beside an enemy opens
  its entry.

## Conditions and monster hits

The server applies these after a creature's hit, and asks for the saving throws itself.

| Effect | Examples | How it ends |
|---|---|---|
| More damage unless a save succeeds, sometimes half on a success | Giant spider, giant centipede, wyvern | At once. Spider poison that brings you to 0 HP leaves you stable |
| Knocked prone | Wolf, dire wolf, mastiff | You get up as your turn begins, unless something holds you |
| Paralyzed | Ghoul (not elves), ghast | A new save at the end of each of your turns |
| Poisoned | Ettercap, quasit, couatl | A new save each turn, the end of the fight, or a rest, as the creature's text says |
| Grappled, often restrained too | Crocodile, constrictor snake, giant crab | **Break free** (your action): the better of Athletics and Acrobatics against the creature's escape DC. It also ends when the creature falls or cannot act |

| Condition | What it does |
|---|---|
| Paralyzed, petrified, stunned, asleep | You can only hold back; Strength and Dexterity saves fail; attacks against you have advantage. A melee hit on someone paralyzed or asleep is critical |
| Restrained | Attacks against you have advantage; your attacks and Dexterity saves have disadvantage |
| Prone | Melee attacks against you have advantage, ranged ones disadvantage; your attacks have disadvantage |
| Blinded | Attacks against you have advantage, yours have disadvantage |
| Poisoned, frightened | Disadvantage on your attacks and checks |

Some traits count as well: **Pack Tactics** (wolves), **Martial Advantage** (hobgoblins), **Undead
Fortitude** (zombies), **Relentless** (boars), **Regeneration** (trolls; acid and fire stop it) and
**Magic Resistance**. More in [Charges and fierce creatures](#charges-and-fierce-creatures). Dwarves and stout halflings have advantage on saves against poison and take
half its damage.

Simplified compared with the rules: positions are not tracked, so any other creature that can act
counts as near for Pack Tactics and Martial Advantage. A creature with one attack a turn uses the
one with an effect: a ghoul claws. One that holds somebody keeps attacking them. A hit that brings
you to 0 HP has no further effect. A troll at 0 HP is dead. Spider poison does not leave you
paralyzed. Companions take the extra damage but have no conditions, and do not use traits. If the AI
Dungeon Master stuns or paralyzes someone, they get a Constitution save (DC 12) each turn.

Left to the story: falling unconscious from poison, and the years a ghost's visage costs.

### Creatures that shoot

About forty creatures have a bow, a crossbow, a sling or something to throw, from goblins to medusas.

- **First turn:** each of them shoots or throws once while the sides close in. Volleys follow the creature's
  own entry: a scout shoots twice, a manticore throws three spikes.
- **Afterwards** up to half of the creatures still standing (rounded down) keep shooting, if they have a real
  ranged weapon. The others, and all who throw, fight hand to hand. A lone creature always closes in.
- **Rush them:** attack an archer hand to hand, or send a companion, and it fights hand to hand for the rest
  of the fight. The Encounter panel marks those who shoot from afar.
- Arrows have disadvantage against someone prone and are no automatic critical against someone paralyzed.
- **Webs** (giant spider, ettercap): a hit restrains you. Tear free with **Break free**, a Strength check. The web stays
  when the spider dies. It spins a new one on a 5 or 6 on a d6, and throws it with disadvantage hand to hand.

- **Cut the web** is an action for yourself or an ally: Armor Class 10, 5 hit points. Fire counts double, a fire cantrip works
  as well, and blunt weapons do nothing. Only for webs that creatures throw, not for the spell.

Simplified: there are no distances, cover or ammunition.

### Charges and fierce creatures

| Trait | Creatures | What happens |
|---|---|---|
| Charge | Boar, elk, giant goat, centaur, minotaur, rhinoceros, unicorn, wereboar | In the turn in which it closes in, its blow does more damage, and a failed STR save knocks you prone (not the centaur) |
| Pounce, Trampling Charge | Lion, tiger, panther, weretiger; warhorse, elephant, gorgon, triceratops | The same without the extra damage, but it attacks once more if you are prone |
| Reckless | Berserker, minotaur | Advantage on its melee attacks; attacks against it have advantage until its next turn |
| Blood Frenzy | Sharks, quippers, sahuagin | Advantage on melee attacks against anyone who is hurt |
| Rampage | Gnoll, giant hyena | If its blow brings someone to 0 HP, it bites somebody else at once |
| A burning or acid body | Azer, salamander, fire elemental, black pudding | Whoever hits it hand to hand takes damage |
| Death Burst | Mephits, magmin | Whoever fells it hand to hand saves, or takes damage; a dust mephit blinds |
| Brave | Knight, gladiator | Advantage on saves against fear |

- **Strike first:** a creature charges once a fight. Attack it hand to hand before its turn, or hold it fast with
  Entangle, and it has no run-up. A lone centaur shoots first and charges on its next turn.
- **Keep away:** bows, spells and weapons with long reach (glaive, halberd, lance, pike, whip) avoid flames and bursts.

Simplified: nobody is pushed away, a burst does not reach others nearby (only a balor's catches everyone), spells cast
by touch count as keeping away, and acid does not eat weapons. Companions are hurt but not knocked down.

### Powers that frighten or disable

| Creature | Power | Saving throw | Effect |
|---|---|---|---|
| Mummy | Dreadful Glare, then its fist | WIS | Frightened until the end of its next turn; paralyzed too if you miss by 5 |
| Ghost | Horrifying Visage on everyone, once | WIS | Frightened, a new save each turn |
| Sea hag | Horrific Appearance on everyone, once, then its claws | WIS | Frightened, a new save each turn with disadvantage |
| Quasit | Scare on one, once | WIS | The same |
| Ghast | Stench on whoever it attacks, then its claws | CON | Poisoned until its next turn |
| Dust mephit | Blinding Breath on everyone, recharges | DEX | Blinded, a new save each turn |
| Gibbering mouther | Blinding Spittle on one, recharges, then its bites | DEX | Blinded until the end of its next turn |
| Vrock | Stunning Screech on everyone, once | CON | Stunned until the end of its next turn |

- After a successful save you are immune for the fight to that power of a mummy, ghost, sea hag or ghast.
- **Heroism** protects from fear, and someone blinded does not see a frightful sight. What lasts until the
  creature's next turn ends when it falls. Companions are not affected.
- A **duergar** spends its first turn growing: twice the weapon dice for the rest of the fight.

### Creatures that charm and hold

| Creature | What it does | Milder than the rules |
|---|---|---|
| Succubus, incubus | Charms one of you (WIS save), then kisses them each turn: 5d10+5 psychic damage, half with a CON save. Maximum HP falls by what you lose, until a long rest | Above half of your hit points a kiss leaves you at 1 HP, and it never kills outright |
| Harpy | Sings once a fight (WIS save). Whoever listens can only hold back, while the harpy attacks | The song never holds more than half of the party, rounded up, however many harpies sing |
| Dryad | Charms one of you (WIS save), then attacks the others | |
| Vampire spawn | A claw that hits takes hold of you instead of hurting. **Break free** before its next turn, or it bites: part of the damage also lowers your maximum HP until a long rest and heals the vampire. It bites the paralyzed and the restrained as well | It bites only from its next turn on, regains half as much, and lets go once it has drunk |
| Sea hag | Death Glare on someone who is frightened (WIS save), once for each of you | Takes half of your current hit points, not all of them |

A vampire, which only a human Dungeon Master can bring in, charms as well, and bites whom it has charmed.

**Charmed** means that you will not harm the creature that charmed you: you cannot attack it or aim a spell at it, and your
area spells pass it by. You can do anything else. It ends

- with a WIS save at the end of each of your turns, and another whenever you are harmed (during a song, only if somebody other
  than the singer harms you);
- when an ally spends an action on **Shake an ally**, which gives you one more save;
- when the creature falls, or cannot act any more.

After a successful save you are immune to it for the rest of the fight. Elves and half-elves have advantage on these saves,
and **Protection from Evil** keeps fiends, fey and undead from charming you (a harpy is none of them).

*Simplified:* a succubus gives no orders, so nobody has to attack their friends. By the rules only a harpy's victims save
after each turn, the other charms last a day, and nobody can be shaken out of them. Companions are neither charmed nor held.
Nobody has to walk toward a harpy, because positions are not tracked.

### A ghost that takes a body

Instead of attacking, a **ghost** reaches into one of you: a CHA save (DC 13). If you fail, it is inside. Each ghost tries it once per fight.

- **Your hero** is not yours to play meanwhile. On its turns the ghost strikes your friends with your weapon, without your proficiency
  and your class features.
- **Your friends** attack "Ghost (in Mira)", and Mira's Armor Class and hit points count. At 0 HP the ghost has to leave, and Mira is
  **knocked out but stable**. Area spells and companions pass her by, and no spell that lasts can be put on her to stop the ghost.
- **Turn Undead** drives it out at once, unharmed.
- Whoever saved or was freed is immune to that ghost from then on. **Protection from Evil** keeps it out.
- It never takes the last hero who can still act, so a character alone is safe.

Simplified: by the rules a ghost tries again on a 6 on a d6, and you can spare somebody only with a melee hit; here every attack does.

### Changing shape, and the dead that rise

- **Werewolves, wererats, wereboars, weretigers and werebears** in human form fight with weapons. Once they are hurt they spend a
  turn on changing into the hybrid. They keep their wounds; their armor and attacks change, and the bites of most of them
  carry the curse. In death they are human again.
- **They may come as animals.** What looks like a wolf, giant rat, boar, tiger or bear can be a lycanthrope, and nobody is told. Once it is
  hurt it spends a turn on changing into the hybrid, and in death it is human.
- A **wraith** calls a specter out of a character who died in this fight, once, instead of attacking (the rules allow up to seven).
- Whoever dies after a **shadow** or a **wight** brought them down comes back while the party rests: as a shadow in any rest
  (not if they were evil), as a zombie in a long one. It happens once, and not if they were brought back to life before. The
  rules count 1d4 and 24 hours instead. The character can still be revived.

### Harm that lasts

Some creatures leave more than a wound. The sheet names each harm, what it does and what ends it.

| Harm | From | What happens | How it ends |
|---|---|---|---|
| Drained life | Specter, wight, wraith, clay golem | CON save, or your maximum HP falls by the damage taken. At 0 you die. A succubus's kiss and a vampire's bite take it without a save | Long rest |
| Drained strength | Shadow | Strength falls by 1d4, without a save. At 0 you die | Any rest |
| Turning to stone | Cockatrice (bite), basilisk and medusa (gaze), gorgon (breath) | CON save, or restrained. A second save at the end of your next turn, or petrified. A medusa petrifies at once if you miss by 5 or more | Long rest |
| Infernal wound | Bearded devil, horned devil | CON save, or you lose HP as each of your turns begins, and more with every further wound | Healing magic, **Stanch the wound** (anyone's action, a Medicine check), or the end of the fight |
| Disease | Death dog and otyugh (poisoned), diseased giant rat (only magic heals you) | CON save, or ill | Lesser Restoration, Lay on Hands, or a save after each long rest; failing it lowers your maximum HP |
| Mummy rot | Mummy, mummy lord | CON save, or nothing heals you | Remove Curse, or a save after each long rest; failing it lowers your maximum HP |
| Intoxicating curse | Lamia | Disadvantage on checks and WIS saves | Any rest, Remove Curse |
| Lycanthropy | Wererats, werewolves and their kind | CON save, or cursed. You can [change shape](characters.md#heroes-with-lycanthropy) | Remove Curse, or a save after each long rest |

- **Petrified** also means half damage from everything and no poison. Creatures attack someone else. Once
  everyone standing is stone and nobody is dying, they wander off, and the party can rest.
- A human DM can **Cure lasting harm**, for a temple or a healer in the story.
- *Simplified:* in the rules stone, and what a golem takes, need Greater Restoration, and most diseases and
  curses never pass without magic; at these levels that would be the end of a character. A gaze strikes only the one the
  creature is about to attack, once a round, and the others look away without a penalty. A disease takes effect with
  each long rest rather than each day. Drained life makes nobody easier to kill outright: your full maximum counts.
- Companions suffer none of this.

### A night hag's dreams

If you flee from a **night hag**, she remembers one of you. At the next long rest she rides that sleeper's dreams:

- They gain **nothing from the rest**, and their maximum HP falls by 1d10. The others rest as usual.
- **Protection from Evil**, still active when they lie down, keeps her out. Elves do not sleep, so she cannot reach them.
- She comes on three nights at most. The first undisturbed long rest gives the lost hit points back.

*Simplified:* in the rules she comes until she is dead and takes the soul of whoever dies of it.

## Monsters that cast spells

Seventeen creatures up to challenge 6 cast, among them acolytes, cult fanatics, priests, druids, drow,
hags and mages. The server chooses the spell, so every AI model plays them alike; the DM (AI or
human) chooses only the target. Slots and uses per day run out. A human DM sees the slots that are
left beside the creature.

| In this order | Spells |
|---|---|
| Heal the worst wounded of their side, below half its hit points | Cure Wounds |
| In the first two rounds, hinder the party | Hold Person, Sleep, Entangle, Faerie Fire, Blindness, Ray of Enfeeblement |
| In the first two rounds, protect themselves | Bless, Shield of Faith, Greater Invisibility, Blur, Mirror Image |
| Then whatever hurts most on average, or their weapons | Cone of Cold, Ice Storm, Fireball, Spirit Guardians, Guiding Bolt, Inflict Wounds, Magic Missile, Thunderwave, Heat Metal, Spiritual Weapon and cantrips |
| As a reaction, one a round | Shield, Counterspell |

- The spells do what [the table of lasting spells](spells.md) says, to characters as to creatures. The
  sheet shows who cast a spell on you and how it ends.
- **Hold Person** paralyzes: a WIS save after each of your turns ends it. **Entangle** restrains: tear
  free with **Break free**, a Strength check.
- **Sleep** leaves you unconscious until you are harmed, or until someone uses their action to
  **Shake an ally**. Elves and half-elves are immune.
- **Counterspell** (mage): it stops a spell of level 2 or higher that somebody in the party casts. The slot and the
  action are lost, and the dice log says so. It cannot counter magic items, scrolls and potions, or someone
  hidden. Unless your own Counterspell is set to off, you can counter its counter, unless you have just cast a bonus-action
  spell.
- **Greater Invisibility** (mage): your attacks on it have disadvantage and its attacks have advantage until its
  concentration breaks, and nobody can counter what they cannot see. Against three or more it starts
  with a blast and vanishes on its second turn.
- Players cannot learn the spells above level 3.
- A caster concentrates like you do: harm can break the spell, and it ends when the caster falls or is
  put out of action.

Simplified: area spells reach the whole party and spare the caster's side. A creature holding someone
in its grip does not cast. Ice Storm counts as cold damage only, and Flame Strike as fire. Left to the story: Command,
Suggestion, Charm Person, Geas, Darkness, Fog Cloud, Dispel Magic, Misty Step, Fly, Sanctuary,
Barkskin, Mage Armor and most spells above level 3.

## Reactions of creatures

Creatures also have one reaction a round, read from their stat blocks:

| Creature | What it does |
|---|---|
| Knight, noble, bandit captain, gladiator and others with **Parry** | Adds to its Armor Class when that stops a weapon's hit. It does not parry spells |
| Stone giant | Catches stones from a sling |
| Casters | Shield and Counterspell, see above |
| Any that fight hand to hand | Strike once at somebody who fails to get clear when the party [flees](combat.md#reactions) |

**Ochre jellies and black puddings split** when a slashing weapon or lightning leaves them 10 hit points or more:
two smaller ones share what is left. Here a creature splits at most twice, and the new ones are worth no XP of their own.

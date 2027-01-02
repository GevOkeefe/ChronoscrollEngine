# Chronoscroll Engine

A D&D companion with an AI Dungeon Master, playable alone or with up to six people.
React + TypeScript, FastAPI, PostgreSQL. Design: [docs/BLUEPRINT.md](docs/BLUEPRINT.md).

## Run it

Needs Docker with Compose on **Linux** (the services use host networking).

```bash
cp .env.example .env      # optional
docker compose up -d --build
```

Open <http://localhost:8080>, create a game, then create your character.

```bash
docker compose logs -f api   # follow the server
docker compose down          # stop (saved games are kept)
docker compose down -v       # stop and DELETE all saved games
```

## Playing

- **Describe freely**, or declare a check, attack, spell or item. Declared actions are
  rolled by the server before the model narrates, so they behave the same with every model.
- Others join with the **join code**. If the app is opened by the computer's network address
  (not `localhost`), **Invite link** copies a link that opens the lobby with the code filled in
  (`/?code=ABCD1234`).
- **Group checks:** when the party does something together (crossing dangerous ground,
  sneaking past guards), everyone rolls, and the group succeeds if at least half pass
  ([rules](https://www.dndbeyond.com/sources/dnd/basic-rules-2014/using-ability-scores)).
  The DM can call for one, or you can pick **Skill or ability check** and **Whole
  party** (against DC 12, this game's own choice). Saving throws made together have no
  group result: each character gets their own. In a fight only saving throws can be
  shared, and characters who are down or incapacitated don't roll checks.
- The character sheet is read-only. HP, items and money change only through the story,
  spells, potions and rests.

## Accounts: keeping your characters

Without an account, your seat is remembered only by the browser. With one, you can
return to your characters from any browser or device.

- On the start page, enter a username and password and choose **Create account** (3-32
  letters, digits, `_ . -`; password at least 8 characters). No email is asked for.
- Logging in saves the seat that browser already holds. Games you create or join while
  logged in are saved too; **Save to my account** in a game links one you joined before.
- **Continue** takes your seat on the device you are using. The device that had it is
  signed out of that game and can continue it again the same way.
- Playing without an account still works. Logins last 90 days.
- **Forgotten password:** whoever runs the server sets a new random one:
  `docker compose exec api python -m app.accounts_cli USERNAME`
- A player the host removed cannot continue that seat.

**Security:** passwords are stored as salted scrypt hashes, and repeated wrong guesses
are blocked for ten minutes. The app is served over plain HTTP, so on a local network a
password can be read by someone watching the traffic: use one you use nowhere else, or
switch on [HTTPS](#https-for-friends-on-your-network). The app is not made for the open internet.

**Network trust:** the API believes the `X-Real-IP` header, which the bundled nginx
always overwrites, and listens only on `127.0.0.1`. That header decides who may start games
and who is rate-limited. If you run the API without nginx or behind another proxy, make that
proxy set it and never let clients reach port 8000 directly. The database also ships with a
well-known default password (`chronoscroll-local`) and listens on loopback only; set
`POSTGRES_PASSWORD` before the first start if other people use the computer.

**An account does not protect against losing the database** (for example
`docker compose down -v`). To copy it:
`docker compose exec -T db pg_dump -U chronoscroll -d chronoscroll > backup.sql`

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
rest). In a fight you may use one **bonus action** each turn, **before** your action,
because your action ends the turn. Counts follow the 2014 class tables.

### Features that always work

| Class | What the server does |
|---|---|
| Barbarian | From 2 **Danger Sense** (advantage on DEX saves) and **Reckless Attack**, chosen next to the weapon: advantage on your Strength melee attacks, and on attacks against you until your next turn. From 5 your speed is 10 feet higher |
| Bard | From 2 **Jack of All Trades** (half your proficiency bonus on other checks and on initiative) and **Song of Rest** (whoever spends hit dice on a short rest regains 1d6 more) |
| Fighter, paladin, ranger, barbarian, monk | Two attacks with one action from 5 |
| Monk | Fists and monk weapons use DEX and deal at least 1d6. Without armor or shield, one unarmed strike more as your bonus action, if you have not spent it. From 5 **Stunning Strike**, chosen next to the weapon (1 ki, CON save). From 3 **Deflect Missiles**, see below |
| Rogue | Sneak Attack. From 2 **Hide** as a bonus action: a Stealth check against the sharpest passive Perception among the enemies. Until your next attack, spell or turn, your attack has advantage and attacks against you disadvantage. From 5 **Uncanny Dodge**: your reaction halves the first hit of each round |

- **Reactions** such as Uncanny Dodge and Protection are taken by the server the first time they help. You
  have one a round, shared with Shield and Counterspell.
- **Deflect Missiles** is a reaction against arrows, bolts, thrown weapons and the like; see
  [Creatures that shoot](#creatures-that-shoot). Throwing a caught missile back is left out.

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

- **Two-Weapon Fighting** works with a Nick weapon you have mastered: its second strike adds your modifier.
- **At will:** spells of an invocation cost no slot and are cast on yourself.
- **Empowered Spell** rolls the lowest damage dice again, if they show half or less.
- **Twinned Spell** needs a spell with one target; Magic Missile, Scorching Ray and Eldritch Blast are not such spells.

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
| College of Lore | 3: **Cutting Words** (a switch under **Combat**, off at first): an inspiration die is taken off a creature's attack where it could spoil the hit |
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

## A human Dungeon Master

The host chooses **Dungeon Master** at the top of the page: the AI, themselves or any
player. The switch takes effect at once and can be undone at any time. The DM needs no
character; a DM who has one keeps playing it.

While a person is DM, the AI is not asked anything:

- **Players act as usual.** The server still rolls declared checks, attacks and spells.
  Each action shows "Waiting for the Dungeon Master" until it is answered. In a fight, a
  player whose described action is unanswered can't act again until the DM finishes
  their turn.
- **The DM panel** has a box for replying to an action or narrating freely, and a
  toolbox: add monsters, ask one character or the party to roll, harm, heal, give or
  take items and gold, set conditions and add companions.
  Tick **Lying in wait** to let new monsters [ambush](#ambush-and-surprise) the party; otherwise they never do.
  During a fight, creatures [hide](#hiding-and-searching) by themselves; you can still harm one nobody sees.
- **The place:** **Change** above the story sets [where the party is](#where-the-party-is), name and kind.
- **Monster picker:** search the creatures by name; each shows its challenge rating, hit
  points and armour class.
- **Whispers:** while a person is DM, the **Whispers** panel carries private messages between
  the DM and one player. The DM picks the player; a player can only whisper the DM, not other
  players. Only those two seats receive a whisper: it is never in the shared game state, the
  server log or any AI prompt, and it uses the party chat's rate limit.
- **Character sheets:** the DM panel's **Character sheets** section shows any player's full sheet,
  read-only.
- **Monster hit points:** each monster row has an amount with **−** (harm) and **+** (heal, never
  above its maximum). Only a human DM can heal monsters; the AI is never offered it.
- **No AI limits:** any monster that has an attack, at any strength (still at most eight
  standing), up to 100,000 gp at once and any damage dice the game can roll.
- **Monster turns:** the DM chooses a target, uses **Auto attack**, or has it hold back.
  **Monsters attack automatically** lets the server play every monster instead.
- **Rests, loot searches, summoning and escapes** work as before; the game writes a short
  plain account, and the DM can add to it.

Removing the DM from the game, or choosing **AI**, gives the game back to the AI. Actions
still unanswered then stay unanswered.

## How the Dungeon Master judges

The DM is told to be an impartial referee: players say what their characters try, and the
DM decides what exists and what happens. Because small models tend to agree with
players, the server also checks:

- **Invented things:** if you claim to see, find or take something, or announce that
  someone is there, and the story never mentioned it, the DM is warned. When you are
  trying to pick something up, no money or item can change hands. Creatures only you
  announced cannot be added to a fight.
- This is a check of words, not of meaning. It can miss clever phrasing, and it can
  occasionally question something reasonable that was never described. Impossible
  actions that involve no new thing (such as flying) are left to the model's judgement.

**Groups of creatures:** the DM can add up to eight at once, and mix kinds. The XP of
everything standing is capped at 100 per level 1 character, 200 at level 2, 300 at 3,
400 at 4 and 550 at 5, and several creatures count for more than their sum. A single
creature within the challenge limit may be worth half as much again. These numbers are
this game's own.

**Creatures told but forgotten:** a small model sometimes describes creatures without bringing
them into the game. If you went for a fight, or if the reply has them threaten you ("three
bugbears block the path and raise their clubs"), the model is asked once to add them; if it does
not, the server adds them itself. Creatures that sit by a fire or howl far away stay part of the
story, and so do guards doing their duty.

**Story text:** the narration carries no dice or hit points; the numbers stay in the dice
log above each reply.

## Party chat, join code and belongings

- **Party chat** is between players. The AI Dungeon Master never sees it (a human DM, who
  holds a seat, does). It works while the DM is thinking, and message text is left out of the server log. Messages are saved
  with the game; the latest 100 are shown. Each player can send 15 in 20 seconds.
- **New code** (host, under **Settings**) replaces the join code. The old one stops admitting people, and
  players already in the game stay.
- **Drop** beside an item throws it away for good, after you confirm. Your character
  must be conscious. In a fight worn things cannot be dropped.

## Wearing things and magic items

The **Bag** lists what is worn above what is only carried. **Put on** and **Take off** work at once,
without the Dungeon Master, and so does writing "I put on my chain mail" outside a fight.

- **Armor and shields count only while worn.** A new character starts out wearing what they bought, and
  characters saved before this existed wear the armor that counted for them. Armor found later must be put on.
- **One thing in each place:** armor, shield, clothes, cloak, head, eyes, neck, hands, wrists, waist and
  feet. Putting on a second swaps the two. **Up to five rings** can be worn at once (this game's own number).
- **Clothes and trinkets without magic** can be worn too, also those the story made up ("silver
  mask"): the last word of the name says where they go. The Dungeon Master sees what is worn.
- **Armor your class is not trained for is refused.** Noisy armor gives disadvantage on Stealth, and heavy
  armor takes 10 feet of speed from those too weak for it. Mithral does neither.
- **In a fight only a shield can change**, on your own turn, as your action.
- **Ordinary weapons** are chosen with each attack and need no equipping.

### Attunement

Some magic works only once you are attuned. Putting the item on (or **Attune**, for wands, staffs, stones and
some weapons) does that at once; taking it off ends it. **Three attuned items at most**, all places together, and
"by a wizard" or "by a spellcaster" is enforced. Two copies of one item do not add up.

### What magic items do

Each magic item says in one line what it does here. The numbers come from the item's own text.

| Effect | Examples |
|---|---|
| Armor Class, saves, checks | Armor +1 to +3, Ring and Cloak of Protection, Bracers of Defense, Luckstone, dragon scale mail |
| Ability scores | Gauntlets of Ogre Power, Headband of Intellect, Belts of Giant Strength, Ioun Stones. An Amulet of Health also lends maximum hit points |
| Half damage of a kind | Rings and Armor of Resistance, Ring of Warmth, Brooch of Shielding |
| Weapons | +1 to +3, Flame Tongue, Frost Brand, Sun Blade, Giant Slayer, Vicious Weapon, Bracers of Archery |
| Defence | Adamantine Armor, Cloak of Displacement, Mantle of Spell Resistance, Ring of Free Action |
| Spells and skills | Wand of the War Mage, Robe of the Archmagi, Cloak of Elvenkind, Eyes of the Eagle |

- **Charges:** choose **Use an item**, the spell, the number of charges and a target. It takes your
  action and no spell slot. The save DC and attack bonus are the item's, or yours if it names none. Works
  for wands (Magic Missiles, Fireballs, Lightning Bolts, Web, Fear, Paralysis, Binding), staffs (Healing, Fire,
  Frost, Power, the Magi, the Woodlands), Circlet of Blasting, Helm of Brilliance, Ring of the Ram, both magic
  necklaces and more. A Pearl of Power returns your highest spent slot up to level 3.
- **Charges on a hit** (Staff of Striking, Staff of Withering, Dagger of Venom) are chosen with the attack
  and spent only if it hits.
- **Charges return on a long rest**, with the item's own dice. Where the item says so, using the last one rolls
  a d20, and on a 1 the item is destroyed.
- **Other charged items** (Medallion of Thoughts, Wand of Secrets) only count their charges; the story tells
  the effect.
- **The AI cannot give away strong magic early:** common and uncommon items from level 1, rare from 3, very rare
  from 5, legendary never. Loot keeps its [own chances](#what-can-turn-up). A human DM has no limit.

### Potions

Drinking a potion, or giving it to someone, takes the action (**Use an item**). None needs concentration.

| Potion | What it does here |
|---|---|
| Healing, Greater, Superior, Supreme | 2d4+2, 4d4+4, 8d4+8 or 10d4+20 HP |
| Giant Strength (hill to storm) | Strength 21 to 29; refused if yours is as high |
| Heroism | 10 temporary HP, and +1d4 to attacks and saves |
| Speed | Haste, for one fight |
| Invisibility | Until you attack or cast, or rest |
| Resistance (ten kinds) | Half damage of that kind |
| Growth | +1d4 weapon damage, advantage on Strength checks and saves |
| Oil of Sharpness | +3 to hit and damage, with every weapon you use; not during a fight |
| Poison | 3d6 damage, and poisoned until a DC 13 CON save. In a fight the damage repeats as each of your turns begins, 1d6 less for every successful save; outside a fight it does not. You can only drink it yourself |

What lasts an hour ends with any rest. A potion does not add to the same spell, so Heroism and Bless count once.
All other potions (Flying, Climbing, Gaseous Form and so on) are used up, and the story tells their effect.

### Spell scrolls

A scroll such as "Spell Scroll (Fireball)" casts its spell without a slot and is then gone.

- The spell must be on **your class's list**; the Bag says so if it is not.
- A spell of a **higher level than your slots** needs a check with your spellcasting ability against DC 10 + the
  spell's level. On a failure the scroll is used up for nothing.
- The save DC is 13 and the attack bonus +5, or 15 and +7 for a level 3 spell. In a fight a bonus-action spell
  takes only the bonus action.
- Scrolls of reactions and of companions cannot be read, and scrolls above level 3 are left to the story.

**A wizard can copy a scroll** with **Copy into spellbook** in the Bag, outside a fight. It has to be a wizard spell
(not a cantrip) of a level you have slots for and do not know yet. It costs 50 gp per spell level and takes an
Arcana check against DC 10 + the spell's level. The scroll and the gold are gone either way. If it works, you know the
spell for good, on top of the usual number. The two hours per level it takes in the rules are left to the story.

### Cursed items

Four items carry a curse. **Nothing on the sheet or in the loot pile says so** until it strikes, or until you try to
take the item off. The Rulebook button always shows the full text.

| Item | Good for | The curse |
|---|---|---|
| Berserker Axe | +1 to hit and damage, 1 more HP per level | Disadvantage with other weapons. When an enemy hurts you, a WIS save against DC 15, or you can only attack with the axe until the fight ends |
| Demon Armor | +1 to Armor Class, unarmed strikes for 1d8 + 1 | Disadvantage on attacks against demons, and on saves against what they do |
| Armor of Vulnerability | Half damage of one kind: bludgeoning, piercing or slashing | Double damage of the other two |
| Shield of Missile Attraction | Half damage from ranged weapon attacks | Those aimed at others in the party turn toward you |

- A cursed item **cannot be taken off, swapped, dropped or sold** while it is worn.
- **Remove Curse**, from a slot or a scroll, takes it off. It stays in the pack, marked as cursed, and works as
  before if you put it on again. The Dungeon Master can also take it away in the story.
- *Simplified:* in the rules some of these can be taken off while the curse stays, and a berserk character attacks
  whoever is nearest. Here all four stay on, and nobody turns on friends.

### What is left out

- **Left to the story:** flying, teleporting, summoning, wishes, changing shape, spells above level 3,
  the Bags of Tricks and the Deck of Many Things, and side effects such as a Giant Slayer knocking giants down.

Magic items make fights easier. In a simulation with one or two typical items each, four level 5
characters went from losing 6% of the largest fights to none, and at level 3 two characters from 34% to 22%.

## Companions

The **Companions** panel lists familiars, steeds, summoned creatures and allies, each
with its own Armor Class, hit points and attacks from the monster data.

| How to get one | What you get |
|---|---|
| Find Familiar | A tiny animal of your choice. A ritual: no spell slot, but 10 gp of materials. It cannot attack. |
| Find Steed | A warhorse, pony, camel, elk or mastiff (level 2 slot) |
| Animate Dead | A skeleton or zombie until the next long rest (level 3 slot, up to four) |
| Conjure Animals | 8, 4, 2 or 1 beasts depending on challenge (level 3 slot), until the fight ends or a rest |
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
order instead of rolling initiative, and positions, concentration, corpses for Animate
Dead and the steed's extra abilities are not tracked.

## Spells that last

These spells change the dice. The server keeps track of them; the sheet, the party list and the
enemies in the combat strip show who is under what, and the dice log says what each one added.

| Spell | What it does here |
|---|---|
| Bless | +1d4 to attack rolls and saving throws, for up to three (one more per higher slot) |
| Guidance, Resistance | +1d4 to the next ability check, or to the next saving throw |
| True Strike | Advantage on your next attack, until the end of your next turn |
| Magic Weapon *(bonus action)* | +1 to hit and damage with any weapon the character uses, which counts as magical |
| Divine Favor *(bonus action)* | +1d4 radiant damage on your weapon hits |
| Shield of Faith *(bonus action)* | +2 to Armor Class |
| Shield *(reaction)* | +5 to Armor Class until your next turn; see below. No concentration |
| Mirror Image | Three images: a d20 of 6 or more (8 with two left, 11 with one) draws an attack to one, and a hit destroys it. No concentration |
| Sanctuary *(bonus action)* | A creature must make a WIS save to attack the target, or turns to someone else. Ends when the target attacks or casts at an enemy. No concentration |
| Warding Bond | Another member of the party has +1 to Armor Class and saves and takes half damage; the caster takes the same damage. No concentration; ends when the caster falls |
| Armor of Agathys | 5 temporary HP per slot level; while they last, a creature that hits you in melee takes as much cold damage. No concentration |
| Mage Armor | Armor Class 13 + DEX while wearing no armor; no concentration |
| Barkskin | Armor Class of at least 16 |
| Blur | Attacks against you have disadvantage |
| Protection from Evil | The same, from aberrations, celestials, elementals, fey, fiends and undead |
| Haste | +2 to Armor Class, advantage on DEX saves, one more strike when you attack |
| Invisibility | Advantage on your attacks, disadvantage on those against you, until you attack or cast |
| Aid | +5 current and maximum HP for up to three (5 more per higher slot); no concentration |
| False Life | 1d4 + 4 temporary HP (5 more per higher slot); no concentration |
| Heroism | As each of the target's turns begins, temporary HP equal to the caster's modifier; it cannot be frightened |
| Beacon of Hope | The whole party has advantage on WIS and death saves, and healing dice count as their maximum |
| Lesser Restoration | Ends a [disease](#harm-that-lasts), or else being blinded, deafened, paralyzed or poisoned |
| Hunter's Mark, Hex *(bonus action)* | +1d6 damage on your hits against the target. When it falls, the mark moves to the next enemy you attack, for a bonus action |
| Hold Person | A humanoid that fails a WIS save loses its turns; attacks have advantage and melee hits are critical. It saves again after each of its turns |
| Blindness/Deafness | On a failed CON save it attacks with disadvantage and is attacked with advantage; it saves again after each turn. No concentration |
| Bane | -1d4 to attacks and saves of up to three that fail a CHA save |
| Entangle, Web | Every enemy that fails a STR save (Web: DEX) attacks with disadvantage and is attacked with advantage |
| Slow | Up to six that fail a WIS save: -2 to Armor Class and DEX saves, one attack a turn. They save again after each turn |
| Fear | Every enemy that fails a WIS save loses its turns running away. It saves again after each |
| Hideous Laughter | A creature that fails a WIS save falls prone and loses its turns. It saves again after each, and with advantage when harmed. Not for an Intelligence of 4 or less |
| Ray of Enfeeblement | A spell attack; the target's melee attacks deal half damage. It makes a CON save after each turn |
| Stinking Cloud | Every enemy makes a CON save as each of its turns starts, or loses the turn. Not for those immune to poison |
| Grease | Every enemy makes a DEX save or falls prone, at once and after each of its turns. No concentration |
| Faerie Fire | Attacks have advantage against every enemy that fails a DEX save |
| Hypnotic Pattern | Every enemy that fails a WIS save loses its turns until it is harmed |
| Sleep | 5d8 HP of enemies (2d8 more per higher slot), weakest first, sleep until harmed. No concentration; not for undead |
| Enhance Ability | *You choose:* advantage on checks of one ability. Bear's Endurance also lends 2d6 temporary HP. One more member of the party per higher slot |
| Enlarge/Reduce | *You choose:* enlarge a member of the party (+1d4 weapon damage, advantage on STR checks and saves), or reduce an enemy that fails a CON save (1d4 less damage with its attacks, but at least 1, and disadvantage on STR saves) |
| Protection from Energy | *You choose:* half damage of acid, cold, fire, lightning or thunder |
| Bestow Curse | *You choose,* for a creature that fails a WIS save: disadvantage on saves of one ability; disadvantage on its attacks against you; a WIS save as each of its turns starts, or it wastes the turn; or +1d8 necrotic damage from your hits and spells |
| Protection from Poison | Ends being poisoned, but not by a disease; advantage on saves against poison and half poison damage. No concentration |
| Gaseous Form | Half damage from weapons without magic, advantage on STR, DEX and CON saves; no attacking, casting or using items. Ends at 0 HP |
| Remove Curse | Frees someone from every [cursed item](#cursed-items) and from the [curses of creatures](#harm-that-lasts). No concentration |
| Color Spray | 6d10 HP of enemies (2d10 more per higher slot), weakest first, are blinded until your next turn. No concentration |

- **You choose:** pick the **Effect** next to the spell. The targets offered follow it, and it works
  the same for scrolls. Without a clear choice the server refuses, and nothing is spent.
- **Concentration:** all others need it, and you can hold only one such spell. A new one ends the
  old. After each hit you make a CON save against 10 or half the damage, whichever is higher. It
  also ends at 0 HP or when you are incapacitated or stunned, or with **Stop** on the sheet.
- **Bonus action:** in a fight these spells are cast at once and leave your action free. After one,
  only a cantrip can be cast that turn.
- **Shield** is cast by the server, because monsters' turns do not wait for an answer. Switch it on
  under **Spells** on your sheet (it is off at first). It is then cast, with your lowest slot, only
  when +5 turns a hit into a miss: never against a natural 20 or a blow that would land anyway.
  It also stops Magic Missile.
- **Counterspell** has a switch of its own (also off at first). It is cast when a creature casts a
  spell that is not a cantrip, with your lowest slot of level 3 or more. A spell cast at a higher
  level than your slot takes an ability check against 10 + its level. You have one reaction a
  round, for either spell or a [class feature](#features-that-always-work), and one Counterspell answers each spell.
- **How long:** spells of up to 10 minutes last ten rounds, or until the fight ends; outside a fight
  they cover the caster's next three actions. Spells of an hour end with any rest, those of eight
  hours (Mage Armor, Aid) with a long rest.
- The same spell does not add up with itself, nor Enlarge with a Potion of Growth. Different spells do.
- These rules follow the [2014 Basic Rules](https://www.dndbeyond.com/sources/dnd/basic-rules-2014/spellcasting).

Simplified compared with the rules: positions are not tracked, so an area spell reaches every enemy
and no ally. Bless and Aid go to the ally you choose, then to the others in party order. Entangled
and webbed creatures do not try to break free, a web lasts no longer than the fight, one save
against Sanctuary covers all of a creature's attacks that turn, True Strike works against any
target, Enlarge is only for the party and Reduce only for enemies, no creature wakes another, Haste leaves no weariness behind, and Hex does not hinder ability
checks. Spells that deal damage (Moonbeam, Spirit Guardians and so on) strike once and need no
concentration, and neither do summoned creatures. With no enemy present, a spell that hinders
enemies is a story effect, for example to put a guard to sleep. Armor of Agathys and Hex are not in
the reference data; they follow the published rules from memory.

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

Left to the story: falling unconscious from poison, a night hag's dreams, a ghost's possession, and the years its
visage costs.

### Ambush and surprise

Surprise is settled as a fight starts. Whoever is surprised rolls initiative with disadvantage and loses no
turn (the 2024 rule; the 2014 one takes the whole first turn).

**You sneak up on them.** Choose **Skill or ability check** and **Stealth** before a fight, alone or as the whole party.

- The sheet shows **Sneaking** while the roll counts: for as many story actions as there are characters, and one
  more. A fight or a rest ends it at once. An attack, a spell, Persuasion, Deception, Intimidation or Performance
  ends it for whoever does it, and so does failing a Stealth check the Dungeon Master asked for.
- The first roll counts while it lasts; a second check changes nothing.
- Creatures that join compare their passive Perception with every roll. They are surprised if at least half of
  the characters who can act go unnoticed (the rule for group checks). Companions do not count.
- Whoever none of them noticed is **hidden** until the end of their first turn: advantage on the first attack, which
  is also enough for a Sneak Attack.

**They lie in wait for you.** Creatures with the Stealth skill (goblins, wolves, bugbears, panthers, giant spiders,
spies) and doppelgangers roll Stealth against the passive Perception of each of you. Those who notice them are not
surprised. It happens only when a fight starts with creatures you could not know of: not if your party is sneaking,
if you went for a fight, or if your action or the last three turns of the story named them.

| Creature | In the first round |
|---|---|
| Bugbear | 2d6 more damage on each hit on someone surprised |
| Doppelganger | 3d6 more, and advantage on those attacks |
| Assassin (a human DM only) | Advantage on those who have not had a turn; hits on the surprised are critical |

A spy's **Sneak Attack** works in every round: 2d6 more once a turn, with advantage or with another creature beside
it, never at disadvantage (an assassin: 4d6).

**What looked like an object.** A gargoyle, animated armor, a flying sword, a mimic, a darkmantle, a gray ooze, a roper,
an ice or magma mephit, a violet fungus and the like cannot be told from a statue, a suit of armor or a puddle until
they move. If one starts a fight you could not expect (the same conditions as above), **everybody is surprised, without
a roll**. A gelatinous cube is merely transparent: a passive Perception of 15 or more notices it.

### Hiding and searching

Some creatures slip out of sight during a fight. Each tries it **once per fight**: it rolls Stealth against the
best passive Perception among the characters and companions who can keep watch (not the blinded or helpless).

| Who | When |
|---|---|
| Goblin, shadow, spy | Right after an attack, as a bonus action |
| Imp, quasit, sprite, will-o'-wisp, green hag, duergar | Below half its hit points it spends a turn on turning **invisible** |
| Invisible stalker | It comes invisible, and turns so again below half its hit points |

- **Out of sight** means out of reach: no attack, spell (area spells included), companion or class ability touches it. The
  Encounter panel, the combat strip and the Dungeon Master's panel mark it.
- **Searching:** choose **Search for hidden creatures** in the action list, a Perception check that takes your
  action. It finds every creature whose Stealth roll you beat, and then **everybody** can attack it. A Perception or
  Investigation check the Dungeon Master asks for does the same.
- **It comes back** with its next attack, spell or power. That first attack has advantage.
- **Invisible, but noticed or found:** you can attack it, with disadvantage, and its next attack has advantage. Both end
  once it attacks. Faerie Fire undoes it at once.
- **Limits:** never more than half of the creatures are out of sight at a time (one alone may be). A creature that holds
  somebody, or is held, stunned or outlined by Faerie Fire, cannot slip away.

Simpler or milder than the official rules: a creature may try only once, not every turn. One against one, a goblin,
shadow or spy stays and fights, and a stalker can be seen once it has attacked; both would cost small
parties too many fights. Light is not tracked, so a shadow can hide anywhere. Left out: stepping into the
Ethereal Plane (phase spider, ghost) and attacking a place where a hidden creature might be.

### Encounters on the road

Small models seldom let anything happen to you on the way. So while you travel, the server now and then lets creatures
cross your path. The host chooses how often in **Settings → Encounters on the road**: **Off**, **Sometimes** (the start
value, also for games begun earlier) or **Often**. Nothing of this applies while a person is Dungeon Master.

- **When:** an action in your own words that moves through the world, such as "I follow the trail", outside a fight. The
  server rolls a hidden d20; creatures come on 1-2 with Sometimes and on 1-4 with Often.
- **Pause:** there is no roll at the start of an adventure or after a fight, for as many travelling actions as there are
  characters, plus five. Alone that makes one meeting in about 16 travelling actions, or about 11 with Often. Talking,
  checks, spells, shopping and searching do not count.
- **Never** in a village, town, tavern, shop or temple, when somebody is down, or when the party has less than half of
  its hit points.
- **Who:** creatures that live in such a place: forest, underground, ruins and graves, mountains, swamp, water, desert,
  snow, otherwise the open road. A place named in your action counts first ("I walk into the forest"), then
  [where the party is](#where-the-party-is). While nobody knows that, the server reads the words of the last three
  replies, in English only. Good and harmless creatures never come this way.
- **How strong:** by the official 2014 difficulty per character: easy on 1-2 of a d6, medium on 3-5, hard on 6, and
  never above this game's own limit. At most three come for one character, five for two, seven for three.
- Then it is a fight like any other: they may lie in wait, you may have sneaked up on them, and you can flee,
  negotiate or surrender.

The free rules have no roll for such encounters and no lists of creatures by place, so the chances and the places are
this game's own. The offline scripted Dungeon Master brings its own goblins and gets no such meetings.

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

Simplified: there are no distances, cover or ammunition. A web cannot be cut or burned.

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

### Changing shape, and the dead that rise

- **Werewolves, wererats, wereboars, weretigers and werebears** in human form fight with weapons. Once they are hurt they spend a
  turn on changing into the hybrid. They keep their wounds; their armor and attacks change, and the bites of most of them
  carry the curse. In death they are human again. They do not take the shape of a whole animal during a fight.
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
| Lycanthropy | Wererats, werewolves and their kind | CON save, or cursed. That a cursed character changes shape is left to the story | Remove Curse, or a save after each long rest |

- **Petrified** also means half damage from everything and no poison. Creatures attack someone else. Once
  everyone standing is stone and nobody is dying, they wander off, and the party can rest.
- A human DM can **Cure lasting harm**, for a temple or a healer in the story.
- *Simplified:* in the rules stone, and what a golem takes, need Greater Restoration, and most diseases and
  curses never pass without magic; at these levels that would be the end of a character. A gaze strikes only the one the
  creature is about to attack, once a round, and the others look away without a penalty. A disease takes effect with
  each long rest rather than each day. Drained life makes nobody easier to kill outright: your full maximum counts.
- Companions suffer none of this.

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

- The spells do what [the table above](#spells-that-last) says, to characters as to creatures. The
  sheet shows who cast a spell on you and how it ends.
- **Hold Person** paralyzes: a WIS save after each of your turns ends it. **Entangle** restrains: tear
  free with **Break free**, a Strength check.
- **Sleep** leaves you unconscious until you are harmed, or until someone uses their action to
  **Shake an ally**. Elves and half-elves are immune.
- **Counterspell** (mage): it stops a spell of level 2 or higher that somebody in the party casts. The slot and the
  action are lost, and the dice log says so. It cannot counter magic items, scrolls and potions, or someone
  hidden. If your own Counterspell is switched on, you can counter its counter, unless you have just cast a bonus-action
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

## Searching for loot

The **Loot** panel has a **Search for loot** button, usable outside combat. The server
rolls, the DM narrates the result, and finds go into a pile shared by the party.

- **Fallen monsters** can always be searched, without a roll to find the body's things.
- **The area** needs a Wisdom (Perception) check against DC 12. After a search, it is
  ready again once the party has played five more actions.
- **Take** puts an item in your inventory. Coins can be taken or split among the living.
- Fleeing or surrendering leaves unclaimed loot and bodies behind.

### What can turn up

Everything is drawn from the reference data, and **each candidate must pass its own
chance**, set by its rarity.

| Ordinary item, by price | Chance | Magic item, by rarity | Chance |
|---|---|---|---|
| Cheap (up to 2 gp) | 50% | Common | 15% |
| Standard (up to 20 gp) | 30% | Uncommon | 8% |
| Costly (up to 100 gp) | 10% | Rare | 3% |
| Precious (over 100 gp) | 3% | Very rare | 1% |
| | | Legendary | 0.2% |
| | | Artifact | never |

| Source | Candidates |
|---|---|
| A body | Each weapon and piece of armor the creature's entry lists |
| A humanoid's body | Also a healing potion |
| A humanoid, giant, dragon or fiend | One random magic item per rarity its challenge allows: common and uncommon from 1, rare from 3, very rare from 5, legendary from 10 |
| The area, Perception 12+ | Three random pieces of gear worth up to 25 gp, and one common magic item |
| The area, Perception 17+ | The same gear, and one magic item of each rarity up to legendary |

Coins are certain: humanoids, giants, dragons, fiends and undead carry more the higher
their challenge (1d6 gp below 1, 4d6 below 3, 6d10 below 5, then 10d10; dragons carry
three times the dice), and a successful area search finds 2d6 gp. Beasts carry nothing.

### The story and the loot pile

- If the DM hands over something that is in the pile, it moves out of the pile instead of
  being copied, and coins are limited to what lies there.
- Something just collected is not handed out again for the next three actions.
- If you describe looting or searching in your own words, the story cannot invent finds:
  use **Search for loot**. Purchases, sales and rewards work as usual.

The game recognises these cases from item names and from words such as "loot", "search",
"buy" or "reward", so unusual wording can still slip through.

The check follows the rules' Search action. The data has no treasure tables, so the
chances, coins, DC and waiting time are this game's own.

## Monsters, spells and items

Reference data from the rules' System Reference Document is stored in
`backend/app/var/srd` (its [README](backend/app/var/srd/README.md) records the source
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
  actions, reactions other than Shield and most special traits are not played out by the engine.
- **What a hit does besides damage** is read from the creature's own text; see
  [Conditions and monster hits](#conditions-and-monster-hits).
- **Creatures that cast** use their own spells; see [Monsters that cast spells](#monsters-that-cast-spells).
- **Spells:** levels 0-3 are complete. Added spells that simply deal damage on an attack
  roll or saving throw are resolved by the engine, and so are the
  [spells that last](#spells-that-last); the rest are story effects.
- **Items:** equipment granted or found has its real statistics. Most potions, spell scrolls and many
  [magic items](#wearing-things-and-magic-items) work; the rest play out in the story.
- **Descriptions:** open "About" under an item, spell or condition; hover over a skill,
  ability score or your languages.
- **Race and class text:** the character sheet and creation form show the rulebook's
  race traits and class features. It is reading material: the engine plays out only the
  app's own traits and features. Custom races, subraces and subclasses have no entry.
- **Rulebook:** the button at the top opens a searchable copy of everything: rules,
  monsters, spells, items, classes, races and more. **Stat block** beside an enemy opens
  its entry.

## Money and items from the story

When a reply hands over or takes away money or an item without using a game tool (common
with small local models), the model is asked a second question: which exact sentences
moved something? The game then applies only entries that

- are marked as having happened, not offered, priced or merely seen;
- quote a sentence that is really in the reply, with a word such as "hands", "find" or
  "pay", and not repeated from a recent reply;
- for money, state the amount in gold (silver and copper are ignored).

The usual limits apply (100 gp per character per turn, three grants). Applied changes
appear in the turn's log as "from the story". This is a model's reading of the story, so
it can miss a change or misread one. It costs one extra request (about 600 tokens plus
the reply) on turns whose reply mentions something changing hands.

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

## Removing a player

The host has a **Remove** button beside each other player in the Party panel. The player
is disconnected at once, their character leaves the party, any pending rest or escape
decision is cancelled, and **the join code changes** so they cannot walk back in. Past
turns stay in the story. Removal cannot be undone. It takes effect even while the DM is
replying; a turn that player had in progress is discarded.

Without accounts, someone who is given the new code can join again as a new player.

## Combat turns

When enemies appear, everyone rolls initiative (a Dexterity check; identical monsters
share one roll; [surprised](#ambush-and-surprise) combatants roll with disadvantage; Alert adds proficiency).
Ties go to the party. These follow the
[D&D Beyond free rules](https://www.dndbeyond.com/sources/dnd/free-rules/playing-the-game),
except the tie rule, which they leave to the DM, and monsters joining mid-fight, which
they do not cover: here they roll and slot into the order. Monsters' initiative bonus is
this game's Dexterity value for them.

- Only the player whose turn it is can act or suggest leaving the fight. Others can
  still agree to a suggestion, look at their sheet and roll free dice.
- The server plays the monsters' turns, attacking a random conscious character. Some
  [shoot from afar](#creatures-that-shoot).
- A dying character makes a death saving throw on their turn. Stable and dead
  characters are skipped.
- **Hold back** ends your turn without acting. The host can **skip** an absent player.
- **Turn timer** (off by default): in **Settings** the host can limit a player's turn to 1, 2
  or 5 minutes. The time left is shown above the action box. When it is up, the turn is skipped
  just as the host's **Skip** does it: the Dungeon Master tells it (one reply of the model), and
  a dying character still rolls their death save. Good to know:
  - Acting without ending your turn, or suggesting a way out of the fight, gives you the full
    time again. So does a reply that failed.
  - It stands still while the Dungeon Master answers, during monsters' turns, with fewer than
    two living characters, and while nobody is connected.
  - After a whole round in which nobody acted it pauses until somebody does, so a break cannot
    cost the party its life.
  - Restarting the server gives the current turn its full time again.
- Players cannot choose advantage. Attacks gain it from vex or a prone target and lose
  it to blinded, frightened, poisoned, prone or restrained; frightened and poisoned also
  hinder checks. [Spells](#spells-that-last) can change both. The DM may grant either in a described action. A rogue's Sneak Attack
  needs advantage, or a conscious ally and no disadvantage.
- A fight the DM starts rolls initiative before anyone attacks.
- **Settings:** the header button opens one window for the Dungeon Master (who, model, reply length,
  encounters on the road, journal, token use; only the host can change these), this browser (theme, text, turn alerts) and
  the game (export, new join code, saving to an account).
- **Token meter (host):** **Settings** shows what the DM model has used in this game (input and
  output tokens, the share read from the prompt cache, and the last turn). It counts the narration,
  tool rounds, the story ledger and the helper call that adds missing creatures. Providers that
  do not report usage show nothing.
- **Replies appear as they are written:** everyone sees the AI Dungeon Master's text grow while
  it writes, and the host can stop it midway. Until the turn is finished this is a draft: it may be
  trimmed, or replaced if the model repeated itself, and the dice and the outcome are saved only
  with the finished turn. A model server that cannot stream shows the reply all at once.
- **Export story:** the button in **Settings** saves the whole game as a Markdown file: every action,
  the narration and its dice lines, in order. Party chat, whispers and notices are left out.
- **Earlier turns:** a game sends its last 50 turns. **Load earlier turns** at the top of the
  story fetches 50 more each time, without moving your place in the text.
- **Reading:** **Settings** also sets the theme (dark or light), story text size and
  text width. It is saved in this browser only. On touch screens and narrow windows, buttons and
  fields are at least 2.75 rem tall.
- **Nudge:** in a fight, the combat strip offers **Nudge <name>** while it is another player's
  turn. Only that player is told (a notice, and a browser notification if their turn alerts are
  on). Each player can nudge once every 30 seconds.
- **Turn alerts:** the switch in **Settings** asks the browser for permission once, then
  shows a notification when the turn passes to you while the tab is in the background.
- **Dice:** each free roll in the Dice panel has a **Share** button that posts it to the party
  chat. It is not part of the story, and the AI DM never sees it.
- A fight exists only once the engine has the creatures. If you go for a fight in your own
  words and the DM describes creatures ("two goblins leap out") without adding them, the server
  asks the model once more to register exactly those, and the turn says so in a notice. Creatures
  you only claimed yourself are never added this way.
- A character created or removed mid-fight never leaves the turn stuck.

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

## Notifications and suggestion limits

A banner (and a mark in the browser tab title) tells you when a rest or escape has been
suggested and needs your answer, and when it is your turn. A player can make one
suggestion every 30 seconds and at most five in ten minutes, and a game at most twelve
(`PROPOSAL_COOLDOWN_SECONDS` in `.env`; 0 turns the limits off). Only the proposer or
the host can call a suggestion off.

## Leaving a fight

A fight ends when the last enemy falls, or when the party gets out of it. One player
proposes, everyone conscious agrees (the host can go ahead without waiting), the dice
decide and the DM narrates.

| Choice | How it is resolved |
|---|---|
| Flee | Each member rolls Athletics or Acrobatics against DC 12. If half get clear, all escape; otherwise the fight continues and the proposer's turn is spent. |
| Surrender | Accepted by creatures that can speak and reason (goblins, orcs, bandits, ogres and so on), who take all the party's money. Beasts and mindless creatures will not accept it. |
| Negotiate | The proposer rolls Persuasion, Intimidation or Deception (Animal Handling for beasts) against DC 11 plus the number of enemies, at most 18. Agreeing allies give advantage. Failure spends the proposer's turn. Mindless creatures, such as skeletons, cannot be reasoned with. |

If nobody is conscious, the party can always surrender.

## Logs

Every request that changes something (`POST`, `PUT`, `PATCH`, `DELETE`) and the token
use of every model turn are written to a rotating log (the current file and 5 backups
of 5 MB each):

```bash
docker compose exec api tail -f /var/log/chronoscroll/server.log
docker compose logs -f api          # the same lines, until the container is recreated
```

Join codes in request bodies are redacted, and tokens (sent in headers) are never
logged. Request bodies include what players typed; set `LOG_REQUEST_BODIES=false` in
`.env` to leave bodies out.

## The journal

The AI is sent only the last few turns, so on its own it would forget the innkeeper from an hour
ago. The **Journal** in the Party column is its memory: a short summary and the people, places and
quests met so far (up to six of each). Everyone can read it.

- **When:** the AI model updates it in the background after every five turns; nobody waits for it.
  An older game catches up over its next few turns. If the model fails, nothing is lost and it is
  asked again later.
- **Corrections:** the host can **Remove** an entry that is wrong, and it does not come back under
  that name. Nobody can write in the journal, so it cannot be used to invent facts, and the check on
  things a player only claims to see does not trust it.
- **Cost:** up to about 400 more tokens in each DM prompt, and one more model call every five turns.
  Both are in the token meter. The host can switch it off in **Settings**; it is then kept but not sent or updated, and the game no longer
  keeps track of [where the party is](#where-the-party-is).
- **Not used** while a person is Dungeon Master or with the offline scripted DM. Party chat and
  whispers never reach it.
- A small model may remember badly: check the journal now and then.

## Where the party is

Above the story stands where the party is, for example "The old mine · underground". The AI is told the same with every
turn, and the place decides who [crosses your path](#encounters-on-the-road), who [comes at night](#resting) and which
creatures the AI is offered for its own scenes.

- **When:** after an action in your own words or a check outside a fight, the AI model is asked in the background where
  the party is now. Nobody waits for the answer. If you act before it is there, it is dropped and the next question covers
  both turns (at most the last three). On a slow local model the line can therefore lag behind.
- **What the server accepts:** one of ten kinds (village or town, road, forest, underground, ruins, mountains, swamp,
  water, desert, snow) and a short name. If the kind changes but the name does not, the name is dropped. An unusable
  answer changes nothing.
- **Corrections:** the host can **Change** the kind, but not type a name, so nobody can use it to invent facts. The check on
  things a player only claims to see does not trust it either. A human Dungeon Master sets name and kind freely.
- **Cost:** about 500 tokens for each question, counted in the token meter.
- **Not asked** during a fight, with the offline scripted DM, while a person is Dungeon Master, or when the host has switched
  the [journal](#the-journal) off. Without a person or the AI to keep it up to date, the line is hidden and nothing relies on it.

Small models are right about nine times in ten: in 32 test scenes gemma-4-e4b got 30 kinds right. Its usual slip
is a crypt that it calls "underground".

## Prompt size

To save tokens and fit small local models, the DM is sent: the last two sentences of each
of the last two replies and one line for each of up to six older turns; full detail only for
the acting character; the long list of monsters to choose from only when no fight is on (during
a fight, just the limits); and only the tools that could work this turn. A reply is still
compared with the last three for repetition. With Claude, the fixed rules and the full tool
list are sent identically every turn so the API can cache them; the server log's `cached_tokens`
shows how much of each prompt was read from that cache. `backend/tests/test_prompt_size.py` measures
a typical prompt (four players, three goblins, eight turns of history; about 3000 tokens, of
which the fixed rules and tool list are roughly 2350). Rests and escapes are
sent with a short narrator prompt and no tools. If a reply repeats an earlier one, or
leaves out attackers during an event, the model is asked once more; if that fails, the
engine's own account is shown.

**Reply length:** one model step may produce at most `MAX_REPLY_TOKENS` tokens (1200 by
default; the prompt asks for three short paragraphs, about 250). A reply stopped by that cap, or
longer than 6000 characters, is trimmed back to its last full sentence and flagged "The narration
was cut short". Models that think at length before answering may need a higher value (up to 16000).

The host can change this per game with **Replies** in **Settings** (AI DM only): **Short** halves
the cap and asks for one or two short paragraphs, **Normal** is the default, **Long** raises the
cap by 60 % and allows up to five. It applies from the next turn. The extra wording goes in the
request, never the system prompt, so prompt caching keeps working. Small local models may not
follow the wording; the cap is the hard limit. The token meter shows what each choice costs.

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

## Resting

Any player proposes a short or long rest. Everyone chooses to sleep (elves meditate) or
take a watch, then confirms; the host can start without waiting. Each watch may bring
attackers, who fit [the place](#where-the-party-is) and are no stronger than the wolves, goblins, bandits, skeletons and
(from level 3) orcs that come while the place is unknown. In a village, town, inn or temple nobody comes, except somebody killed by a
shadow or a wight who [rises](#changing-shape-and-the-dead-that-rise). A guard who hears them wakes the party; otherwise sleepers are ambushed. An
interrupted rest restores nothing. After a long rest whoever carries a [disease or a curse](#harm-that-lasts)
makes a saving throw against it, and mummy rot lets nobody regain hit points. Sleepers taken by [surprise](#ambush-and-surprise)
roll initiative with disadvantage.

## Choosing the Dungeon Master model

The host picks a model from the **DM model** menu in **Settings** at any time; it applies from the next turn.

| Provider | Setup |
|---|---|
| LM Studio | Start its local server. Models appear automatically. |
| Claude | Put `ANTHROPIC_API_KEY` in `.env`, then `docker compose up -d`. |
| Ollama, OpenRouter, OpenAI, ... | Set the `OPENAI_COMPAT_*` variables in `.env`. |
| Offline scripted DM | Always available; no AI. |

Small local models do not always use the game tools. They may describe a monster without
adding it to the encounter, or skip enemy attacks. Declare your action again, or switch
to a stronger model. A model needs tool-calling support to change the game state itself.

## Multiplayer on your network

Set `BIND_ADDRESS=0.0.0.0` in `.env`, run `docker compose up -d`, and give friends
`http://<your-ip>:8080` plus the join code. Create the game from `http://localhost:8080`.
You may need to allow the port in your firewall.

Anyone on that network who has a join code can join, and the traffic is unencrypted. Do not
expose this to the internet. Browsers also switch off turn alerts and the copy buttons on such
an address; both need HTTPS or `localhost`.

### HTTPS for friends on your network

This puts [Caddy](https://caddyserver.com) in front of the app, with a certificate it makes itself.

1. In `.env`, leave `BIND_ADDRESS` unset (or `127.0.0.1`), so that only the encrypted address is
   open to the network, and add:

   ```ini
   COMPOSE_PROFILES=https
   HTTPS_HOST=192.168.1.20
   ```

   Use this computer's own address on your network; a fixed one is best, since the certificate is
   made for it. `HTTPS_PORT` is 8443 unless you set it.
2. Run `docker compose up -d --build` and allow the port in your firewall.
3. Friends open `https://192.168.1.20:8443` and enter the join code. You keep using
   `http://localhost:8080`, the only address that can create games.

No public authority can vouch for a home address, so browsers warn about it at first. A friend can:

- **continue past the warning** ("Advanced"). This is enough for most browsers, and may be asked
  again now and then; or
- **install your certificate**, which ends the warnings. Save it with the command below and send
  them the file:

  ```bash
  docker compose cp https:/data/caddy/pki/authorities/local/root.crt chronoscroll-ca.crt
  ```

  | Device | Where |
  |---|---|
  | Windows | Open the file, **Install Certificate**, store **Trusted Root Certification Authorities** |
  | macOS | Open it in Keychain Access, then set it to **Always Trust** |
  | Android | Security settings, **Install a certificate**, **CA certificate** |
  | iPhone, iPad | Install the profile, then switch it on under General, About, **Certificate Trust Settings** |
  | Firefox | Settings, **Certificates**, **Import** (it may not use the system's list) |

**Only install it if you trust whoever runs the game.** A device that trusts this certificate
believes any site signed with its key, which is kept in the `caddydata` volume on the host's
computer. Remove it from your device when you stop playing. `docker compose down -v` deletes the
key along with the saved games, and the next start makes a new certificate.

## Development

```bash
docker compose --profile test run --rm --build tests   # backend tests (separate database)

cd frontend
npm ci
npm test
npm run typecheck
npm run dev      # hot reload; needs the API running
```

**Browser test:** `./e2e/run.sh` plays the whole app in the Chromium or Chrome on this computer:
a fight, loot and a rest, two players at one table, and a streaming stand-in for an AI model. It also
checks the main screens for cut, spilled or hard-to-read text, wide and narrow, dark and light. It needs Docker
and Node 20 or newer, takes about half a minute, and uses its own copy of the app with its own
database, which it removes afterwards. Your saved games are not touched and no AI service is
called. After a failure, screenshots and logs are in `e2e/results/`.

New database change: edit `backend/app/models.py`, then run from the project root

```bash
docker compose build api
docker compose run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/backend/alembic/versions:/app/alembic/versions" api \
  sh -c 'alembic upgrade head && alembic revision --autogenerate -m "describe change"'
```

## Troubleshooting

| Symptom | Cause |
|---|---|
| "Failed to load model" | LM Studio could not load it (check memory and context settings). Load it in LM Studio first, or pick another. |
| LM Studio shows as unavailable | Its local server is not running on port 1234. |
| A port is already in use | Change `WEB_PORT`, `API_PORT` or `DB_PORT` in `.env`. |
| "New games can only be started from the host computer" | Open the app as `http://localhost:8080`. |
| The Dungeon Master keeps "thinking" | The model is slow or stuck (a turn is abandoned after 10 minutes). The host can press **Stop this answer**; nothing changes, and the player sends the same action again (their text is kept). |
| The `https` address does not answer | See `docker compose logs https`. `HTTPS_HOST` must be this computer's address on the network, and the port must be free and allowed in the firewall. |
| You lost your seat | The lobby lists the games this browser holds a seat in (up to 8, newest first); **Resume** returns to one. **Forget** removes it from the list, and without an account that seat cannot be recovered. Clearing site data loses them all. |

## Limits

- Levels 1-5, spell levels up to 3. Class features follow the 2014 rules with these simplifications:
  - Left out, because there are no positions or they are pure story: Divine Sense, Primeval Awareness, Step of
    the Wind, Slow Fall, Second-Story Work, the other uses of Cunning Action (Dash, Disengage), the rest
    of the Open Hand Technique, Repelling Blast, and Careful, Distant, Extended and Subtle Spell.
  - A rage lasts for the whole fight, and Wild Shape gives only temporary HP.
  - A Fast Hands potion may be magical (the book allows only ordinary objects). Destroyed undead give XP.
- Combat has initiative and a bonus action (for class abilities and some spells), but no movement,
  opportunity attacks or reactions other than Shield, Counterspell and those of class features. The push and slow masteries are narrated only.
- Spells marked "story effect" spend a slot and are left to the DM's narration. Concentration is
  tracked for the [spells that last](#spells-that-last) only.
- Magic items that fly, teleport, summon or grant wishes are left to the story. Untrained armor is
  refused instead of worn at a penalty, and attuning takes no rest.
- Multiclassing and feats in place of ability score improvements are not offered.
- A player has one active character per game; rejoining as a new player would give fresh dice rolls.
- One API instance only.

Rules content mixes 2014-style races with 2024-style weapon mastery. It is loosely based
on SRD concepts (published by Wizards of the Coast under CC BY 4.0) with simplified
numbers, plus original subclasses, subraces and backgrounds. It is not an exact
reproduction of any edition.

## License

The code is released under the [MIT License](LICENSE), copyright 2026 Gevorg Arshakyan.

The game data in `backend/app/var/srd` is separate material: it comes from the System
Reference Document published by Wizards of the Coast under CC-BY-4.0 (SRD 5.1 and 5.2) and the
Open Gaming License 1.0a, and keeps its own notice in
[its README](backend/app/var/srd/README.md). Keep that notice with the data if you share the app.
This project is not affiliated with or endorsed by Wizards of the Coast.

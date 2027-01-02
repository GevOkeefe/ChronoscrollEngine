# Fights

Turns, surprise, hiding, meetings on the road and ways out of a fight. Back to the [README](../../README.md).

- [Combat turns](#combat-turns)
- [Your turn: action, bonus action, ready](#your-turn-action-bonus-action-ready)
- [Reactions](#reactions)
- [Ambush and surprise](#ambush-and-surprise)
- [Hiding and searching](#hiding-and-searching)
- [Light and darkness](#light-and-darkness)
- [Encounters on the road](#encounters-on-the-road)
- [Leaving a fight](#leaving-a-fight)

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
  [shoot from afar](monsters.md#creatures-that-shoot).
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
  hinder checks. [Spells](spells.md) can change both. The DM may grant either in a described action. A rogue's Sneak Attack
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

## Your turn: action, bonus action, ready

Above the action box three marks show what you have left: **action**, **bonus action** and **reaction**.

- **The bonus action** can come before or after the action. If you still have a useful one after a declared
  action, your turn stays open: the dice show at once, and the box offers what is left and **End turn**.
  Using the bonus action ends the turn as well. Without one, the turn ends with the action.
- **One story per turn:** the Dungeon Master tells your action, your bonus action and the creatures' answer
  together when the turn ends, so a longer turn costs no second reply. What you describe in your own words is
  answered at once and ends the turn. A human Dungeon Master can answer each part by itself.
- **Off-hand attack** (bonus action): after an attack with a light melee weapon, one strike with another light
  weapon you carry. Your modifier is not added to its damage, unless you chose Two-Weapon Fighting. It does not
  work with a shield. A Nick weapon you have mastered gives this strike within the action instead. Sneak Attack
  still counts once a turn.
- **Ready an action:** choose a strike or a spell, and what to wait for:

  | Wait for | It goes off |
  |---|---|
  | A creature attacks you, or an ally you name | Before the attack |
  | A creature casts a spell | Before the spell |
  | A creature comes out of hiding | At once |

  It happens once, takes your reaction and lapses at your next turn. A readied attack is one strike. A readied
  spell spends its slot at once and needs your concentration until then; only spells that do their harm at once
  can be readied.

## Reactions

A reaction is something you do outside your turn, once a round. **Reactions** under **Combat** on your sheet
lists those your character has. Each is set to:

| Setting | What happens |
|---|---|
| **Off** | It is never used |
| **Automatic** | The server uses it whenever it helps |
| **Ask me** | The fight stops and asks you |

At first you are asked about whatever costs a spell slot, ki or a die; the rest is automatic.

- **When asked** you see what is at stake, the cost and the time left: 20 seconds. Without an answer the game
  goes on without the reaction. In one turn the questions wait two minutes at most; after that only what costs
  nothing is still used.
- The others read whom they are waiting for, and the host can press **Don't wait**. The turn timer stands still.
  Turn alerts, if they are on, also announce a question.
- You are asked only if the reaction can change something.

| Reaction | Who | When |
|---|---|---|
| Opportunity attack | Everybody with a melee weapon | A creature you fight hand to hand slips away to hide, or runs from Fear |
| Shield, Counterspell, Hellish Rebuke, Absorb Elements, Feather Fall | Who knows the spell | See [spells](spells.md#reaction-spells) |
| Cutting Words, Uncanny Dodge, Deflect Missiles, Protection, Giant Killer | By class | See [class features](characters.md#features-that-always-work) |

**If the party flees**, each creature that fights hand to hand strikes once at somebody who did not get clear.
Creatures have [reactions of their own](monsters.md#reactions-of-creatures).

Simplified: there are no positions, so "was fighting you hand to hand and leaves" stands for leaving your reach.
One character gets the opportunity attack, the last one who fought that creature. As in the
[rules](https://www.dndbeyond.com/sources/dnd/br-2024/playing-the-game), teleporting never provokes one, and
neither does stepping into the Ethereal Plane.

## Ambush and surprise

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
surprised. If they surprise somebody, up to half of them (or one that comes alone to several of you) begin
[out of sight](#hiding-and-searching): their first attack has advantage. It happens only when a fight starts with creatures you could not know of: not if your party is sneaking,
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

## Hiding and searching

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
parties too many fights. Left out: attacking a place where a hidden creature might be.

**See Invisibility**, a Gem of Seeing or a Lantern of Revealing in the party show invisible creatures to everybody, and
whoever sees them is not attacked with advantage. They do not help against a goblin behind a bush.

### The Ethereal Plane

- A **phase spider** steps out after an attack; a **ghost**, succubus, incubus, night hag or nightmare does so below half its hit points.
  Once per fight, like the creatures above.
  A phase spider fights one or two heroes without this.
- Nothing reaches it there, and no search finds it. It comes back with its next attack, which has advantage.

## Light and darkness

The line with [the place](playing.md#where-the-party-is) also says how light it is: daylight, lamps or moonlight, or dark. Underground is
always dark unless somebody corrects it. While nobody knows, nothing changes.

| In the dark | Effect |
|---|---|
| Somebody has a light | No drawback, but the party surprises nobody and cannot sneak up: the light is seen from afar |
| No light, and you do not see in the dark | Disadvantage on your attacks and Perception checks, and creatures have advantage against you |
| No light, and you see in the dark | Your passive Perception is 5 lower, and so is everybody's |

- **A light** is a torch, lantern, lamp or candle, a pack that holds one, the cantrip Light, Dancing Lights or Produce Flame, or a
  weapon that shines (Flame Tongue, Sun Blade, Mace of Disruption). Torches are not used up. New characters without any of these
  get five torches; characters from older games keep what they have.
- **Put out the light**, beside the place, is for sneaking up on somebody. Anybody may do it, in a fight on their own turn, and it
  costs no action. **Light the way** lights it again. In the next lit place the question is over.
- **Who sees in the dark:** dwarves, elves, gnomes, half-elves, half-orcs and tieflings, warlocks with Devil's Sight, and whoever wears
  Goggles of Night.
- **Creatures without darkvision**, such as bandits, bring a light of their own, so nobody gropes as long as one of them stands.
- **In daylight** kobolds, drow, duergar, specters, shadows, wights and wraiths have disadvantage on attacks, and shadows cannot slip away.

Simplified: there are no distances, so a light reaches everybody, and dim light does not count by itself. Drow characters do not
suffer from the sun. For the spells Darkness, Fog Cloud and Daylight see [spells](spells.md#light-silence-and-undoing-magic).

## In the air

A hero flies with the spell Fly or Levitate, a potion or a [magic item](items.md#flying-and-teleporting). The party list shows **In the air**.

- **Harder to reach:** creatures that can neither fly nor shoot have disadvantage on their attacks against you.
- **Whoever strikes hand to hand** comes down for it, and can be reached as usual until their next turn. Shooting and casting keep you up.
- **Falling:** if the spell breaks or you drop to 0 HP in a fight, you fall for 2d6 damage. Levitate and a Ring of Feather Falling set
  you down gently, and so does ending the spell yourself. Nobody flies while held, knocked down or stunned.

*Simplified:* there is no height. Creatures that fly gain nothing from it, since that would make many fights harder. An enemy lifted by
Levitate can still be reached. In a simulation flying changed the odds of an archer by 0-7 points, and those of a swordsman not at all.

## Encounters on the road

Small models seldom let anything happen to you on the way. So while you travel, the server now and then lets creatures
cross your path. The host chooses how often in **Settings → Encounters on the road**: **Off**, **Sometimes** (the start
value, also for games begun earlier) or **Often**. Nothing of this applies while a person is Dungeon Master.

- **When:** an action in your own words that moves through the world, such as "I follow the trail", outside a fight. The
  server rolls a hidden d20; creatures come on 1-2 with Sometimes and on 1-4 with Often.
- **Pause:** there is no roll at the start of an adventure or after a fight, for as many travelling actions as there are
  characters, plus five. Alone that makes one meeting in about 16 travelling actions, or about 11 with Often. Talking,
  checks, spells, shopping and searching do not count.
- **Trips** to a [known place](playing.md#known-places-and-travel) count as three such actions, and long ones bring more rolls.
- **Never** in a village, town, tavern, shop or temple, when somebody is down, or when the party has less than half of
  its hit points.
- **Who:** creatures that live in such a place: forest, underground, ruins and graves, mountains, swamp, water, desert,
  snow, otherwise the open road. A place named in your action counts first ("I walk into the forest"), then
  [where the party is](playing.md#where-the-party-is). While nobody knows that, the server reads the words of the last three
  replies, in English only. Good and harmless creatures never come this way.
- **How strong:** by the official 2014 difficulty per character: easy on 1-2 of a d6, medium on 3-5, hard on 6, and
  never above this game's own limit. At most three come for one character, five for two, seven for three.
- Then it is a fight like any other: they may lie in wait, you may have sneaked up on them, and you can flee,
  negotiate or surrender.

The free rules have no roll for such encounters and no lists of creatures by place, so the chances and the places are
this game's own. The offline scripted Dungeon Master brings its own goblins and gets no such meetings.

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

# Improvement to-do list

Source: code review of all functionality and UI (2026-12-14). Work through it top to
bottom, one step per session. Tick a box (`- [x]`) when the step is done, tested and the
README, guide and BLUEPRINT are updated. Items marked *(verify)* are suspicions to confirm first.

Per step: add tests with the change, run `docker compose run --rm --build tests` and
`cd frontend && npm run typecheck && npm test`.

## Step 1: Quick wins

- [x] **Say why "Take action" is disabled.** Show a one-line reason (no potion, no spell
      slot, waiting for turn). `frontend/src/components/Adventure.tsx` (`missing`, button).
- [x] **"Use" button in the Bag.** Potion calls `use_item`; any other item pre-fills a
      free-text action. `CharacterSheet.tsx` (Bag tab), `Adventure.tsx`.
- [x] **Cast / Attack shortcuts** on the spell list and attack rows, pre-selecting the
      action bar.
- [x] **Header:** copy button on the join code; confirm on **Leave**. `App.tsx`.
- [x] **One in-app confirm dialog** replacing `window.confirm` (drop item, remove player,
      new code, retire character, dismiss companion).
- [x] **Story log scrolling:** auto-scroll only when already at the bottom; "Jump to
      latest" chip. `Adventure.tsx` (`NarrativeLog`).
- [x] **Accessibility (part 1):** arrow keys and `aria-controls` on sheet tabs; names on
      `<meter>` elements.
- [x] **Accessibility (part 2):** focus trap and focus return in the Rulebook modal.

## Step 1b: DM answer length and token economy (cheap, do early)

Findings from `game/dm.py` and `llm/*`: the "at most three short paragraphs" rule lives only
in the prompt. Output caps are very high (`MAX_TOKENS` 4096 for OpenAI-compatible providers,
16 000 for Anthropic) and the only hard limit is a blind `[:MAX_NARRATIVE]` slice (6000
characters; now replaced by a 1200-token cap and sentence trimming). Per turn the model also gets the full system prompt, up to 8 history lines (3
with 600-character reply excerpts), the whole game state, and the monster-spawn hint.

- [x] **Cap the reply length for real.** Lower the output cap (about 500 tokens for normal
      turns, a little more for events) in both providers, configurable in `.env`; trim an
      over-long reply back to the last full sentence instead of cutting mid-word.
- [x] **Host "reply length" setting (done: migration 0014, `reply_length.py`, header picker):** Short / Normal / Long, stored on the session, changing
      the prompt wording and the cap. Shown in the header next to the model picker. New
      migration plus `models.py`.
- [x] **Shorter history.** Replace the 600-character reply excerpts with a stored one-line
      summary per turn (built from the engine log plus the first sentence of the reply), and
      keep the full text only for the latest turn.
- [x] **Send the monster-spawn hint only when it can matter** (no fight running and the action
      suggests one), not on every turn.
- [x] **Fewer extra model calls:** evaluated, no change. The ledger call already runs only when
      the reply matches the handover words, and the ledger already refuses to repeat what the
      turn log or `change_gold` shows a tool did. Skipping it after any tool change would save
      little (few turns have tool changes) and lose a second, unrelated handover in the same
      reply (gold by tool, a key by story).
- [x] **Prompt caching.** The review's first guess was wrong: the system block already carries
      the breakpoint, and tools render before system, so one breakpoint caches both. The real
      problem was that `tools_for` trimmed the tool list per actor, so the cached prefix
      differed between players. Providers that set `caches_prompt` (Anthropic) now get the
      identical full tool list every action turn; others keep the trimmed list. Cache-read
      tokens are reported (`Step.cached_tokens`) and logged as `cached_tokens`. Not yet run
      against the live API (see CLAUDE.md): check `cached_tokens` in the log on a real game.
      Left out on purpose: a breakpoint on the user message (single-round turns would pay the
      write premium for nothing) and the 1-hour TTL (2x write cost; the 5-minute default
      suits a table that plays turn after turn).
- [x] **Trim the game state:** evaluated, no change. Measured in `test_prompt_size.py`: the state
      is 919 characters (about 230 tokens) exploring and 1188 fighting, under 8 % of the prompt.
      Dropping race, alignment and languages of non-acting characters would save about 75 tokens
      (under 3 %) and risk wrong narration about who can speak what. Not worth it.
- [x] **Token meter for the host (done: migration 0013, `usage` in the snapshot, header meter):** add the per-turn input/output tokens already logged to the
      snapshot and show a running total per game, so the cost of a setting is visible.
- [x] **Measure first:** write a small script or test that builds a typical prompt (fight with 3
      enemies, 4 players) and prints its size, so each change above can be checked against it.
      Done: `backend/tests/test_prompt_size.py`. Baseline 3223 tokens exploring / 3360 fighting;
      after shorter history and hint: 2970 / 3050 (about 8 % less). About 2350 tokens of each
      prompt are the fixed system prompt and tool schemas, so **prompt caching is now the
      biggest remaining saving.**

## Step 2: Combat and party UI

- [x] **Combat strip** above the action bar: round, initiative chips, enemy HP bars, whose
      turn. Rest and Loot fold away while enemies are up (Companions stays: it holds the
      attack orders), and Encounter moves up the side column.
- [x] **Party panel:** HP bars, condition chips, turn marker; unread badge on Party chat.
      `Sidebar.tsx`, `Chat.tsx`.
- [x] **Server-tagged dice lines** (passed/failed) instead of the regex in `outcome()`. Tagged
      from the party's side where the engine settles a roll (migration 0015, `log_outcomes`);
      the wording guess remains only for turns saved before it.
- [x] **Hide the per-turn model id** (or show on hover).
- [x] **Load earlier turns** (only the last 50 are sent: `SNAPSHOT_TURNS`). `GET
      /session/{id}/turns?before=&limit=`, button at the top of the story; turns that slide out
      of the snapshot are kept on the client.

## Step 3: Lobby and character creation

- [x] **Recent games list** (up to 8, newest first, in `seatStore` in `api.ts`; Forget asks first,
      and a seat the server rejects is dropped from the list), `?code=` prefill, and busy
      labels on Create and Join. The **Invite link** button shows only when the app was opened
      by a non-`localhost` address, because a link made from `localhost` is useless to friends.
- [x] **Creator as a stepper** (preview from the server on Review; `rules/presets.py`): Identity, Abilities, Choices, Equipment, Review; live sheet
      preview; "suggested for this class" preset; shop search and filter.
      `CharacterCreator.tsx`.

## Step 4: DM turn robustness

- [x] **Cancel turn** (host) and **Retry** (player) for a stuck or failed DM turn. Host: "Stop this
      answer" (`POST /session/{id}/turn/cancel`, cancels the model call only, nothing changes).
      Player: the text and action id stay in the box, so Send again is a safe retry.
- [x] **`submit_turn` returns 202 at once:** decided against. Progress, results and failures
      already reach every client over the socket, the POST is idempotent, and nginx allows it 900
      seconds; a 202 would only add a second way to learn that a turn failed.
- [x] **Stream narration** over the socket: `turn_draft` with the whole text so far (`draft.py`,
      `llm/*`, `session_actor.py`). With `gemma-4-e4b` in LM Studio the first words came after 6
      to 10 s and the finished turn after 12 to 14 s (longer when a dice check needs a second model
      call). The Claude route is tested with a stub only.

## Step 5: Human DM tools

- [x] Searchable monster picker with CR and HP (replace the free-text datalist).
- [x] Inline ±HP on each monster row (`heal_enemy` is human-DM only, outside the AI tools).
- [x] Read-only view of any character's sheet for the DM ("Character sheets" in the DM panel;
      the data was already in the snapshot).
- [x] Whisper / secret message to one player (DM to a player and back; never in the snapshot,
      migration 0016).

## Step 6: Campaign memory

- [x] **Rolling Journal** (summary, people, places, quests), updated in the background every five
      turns, sent with each DM prompt, shown to players; the host can remove entries or switch it
      off (migration 0017, `journal.py`, `journal_keeper.py`). Measured: prompts 3044 / 3123
      tokens without one, 3427 with a full one.
      Tried with `google/gemma-4-e4b` in LM Studio (8,192-token context): names, places and the
      quest were right, a chest of gold only the player claimed stayed out, 6-7 s per update, and
      the largest catch-up request used 3,856 tokens. Asked ten turns later who had first asked for
      help, the DM named her in 2 of 3 tries with the journal and in 0 of 3 without it, when it
      invented someone else. A small sample of one story.
- [x] **Story export** (Markdown or text). Header **Export story**: actions, narration and dice
      lines as Markdown, escaped; no chat or whispers.

## Step 7: Rules

- [x] **Ability Score Improvement** at level 4 in `LevelUp.tsx` and
      `rules/progression.py`. Checked on dndbeyond.com (2014 Basic Rules): +2 to one or +1 to two,
      max 20, retroactive Constitution hit points; no feats.

## Step 8: Pacing and polish

- [x] "Nudge" the player whose turn it is (combat strip; only that seat is told; once per 30 s).
- [x] Optional turn timer (host, off by default: 1, 2 or 5 minutes). Skips like the host's **Skip**;
      pauses after a round in which nobody acts, and stands still with nobody connected.
- [x] Browser notification for "your turn" (opt-in header switch, background tabs only; no sound).
- [x] Share a free dice roll to the party chat.
- [x] Larger touch targets on narrow screens and touch devices; reader settings (text size,
      width, light theme) in the header's "Reading" menu, kept per browser. Not checked by eye yet.

## Step 9: Architecture and tests

- [x] *(measured, not built)* **Snapshot deltas:** a turn averages 1.3 KB in a real 25-turn game, so
      the 50 turns of a full snapshot are about 66 KB, a few times per turn on a home network.
      Deltas would add a second way for clients to fall out of step, for no gain anyone would see.
- [x] ETag on `/rules` (rendered and tagged once; `If-None-Match` gets a 304).
- [x] *(verified)* `/dice/roll` and `/models` had no limit and `/models` asks every provider on
      each call. Now 30 rolls per 10 s and 10 model lists per 30 s, per player (429 beyond).
      Provider errors do not leak internal URLs: connection failures say only "Cannot reach
      <label>", and the other messages are the server's own text cut to 200-300 characters.
- [x] Optional TLS profile (Caddy) in `docker-compose.yml`: `COMPOSE_PROFILES=https` and
      `HTTPS_HOST` in `.env`. Visitors keep their real address, so they still cannot create games.
- [x] **Playwright smoke test:** `./e2e/run.sh` plays a throwaway copy of the app in the installed
      Chromium (about 25 s): creator, fight, loot, rest, reload; two players; a streaming stand-in
      model with the journal. Each main screen is checked wide and narrow, dark and light, for
      sideways scrolling, spilled or cut text and poor contrast. Its first runs found a banner,
      ability scores and dice lines that could hardly be read in the light theme.

## Step 10: Spells that change the dice

- [x] **Buff and control spells with concentration:** 23 spells that only spent a slot now change the
      rolls (`rules/spell_effects.py`, `game/magic.py`): Bless, Guidance, Magic Weapon, Divine Favor,
      Shield of Faith, Mage Armor, Barkskin, Blur, Protection from Evil, Haste, Invisibility, Aid,
      False Life, Lesser Restoration, Hunter's Mark, Hex, Hold Person, Blindness/Deafness, Bane,
      Entangle, Faerie Fire, Hypnotic Pattern, Sleep. Rules checked on dndbeyond.com.
- [x] **The other spells that change rolls**, 17 more (`game/wards.py`): Shield (a switch on the sheet;
      the server casts it when it stops a hit), Armor of Agathys, Mirror Image, Sanctuary, Warding Bond,
      Heroism, Resistance, True Strike, Beacon of Hope, Slow, Fear, Web, Ray of Enfeeblement, Hideous
      Laughter, Stinking Cloud, Color Spray, Grease.
- [x] **Seven more spells, four with a choice:** Enhance Ability, Enlarge/Reduce, Protection from Energy, Bestow
      Curse, Protection from Poison, Gaseous Form, Remove Curse. Charm Person, Command and Suggestion
      are left to the story on purpose.
- [x] **Creatures that cast the spells with a choice:** closed without code. Only the guardian naga and the efreeti know
      one, far above what the AI may bring.

- [x] **All other spells up to level 3 that touch the dice** (the user's choice): ten that strike again, five that stop a fight, and light, silence,
      flying, Dispel Magic, Blink, Goodberry and more (`game/sustained.py`, `calming.py`, `fields.py`, `instants.py`).
- [ ] *(watch)* From the simulation, parties of level 5: spells that strike again change the odds by 0-9 points against casting them anew each turn.
      Two stand out: Flaming Sphere did nothing before and is now worth 5-9 points more than a cantrip, and **Calm Emotions** turns a fight of
      four against six orcs from 75% to 94% won, and two against three from 57% to 78%. A new save each turn would soften it.

## Step 11: Monsters that do more than damage

- [x] **Hits with an effect and six traits** (`rules/riders.py`, `game/afflictions.py`): poison, prone,
      paralysis, grips with a **Break free** action; Pack Tactics, Martial Advantage, Undead Fortitude,
      Relentless, Regeneration, Magic Resistance. Conditions on characters now also help attackers.
- [x] **Fight size limit:** 100/200/300/400/550 XP per character, with the official multiplier for
      numbers and party size. Four characters now lose most of the largest fights 0-13% of the time in a
      simulation; packs of wolves and dire wolves stay the hardest (up to 49%).
- [x] **Monsters that cast spells** (`rules/casting.py`, `game/enemy_magic.py`): 17 creatures up to
      challenge 6, and **Counterspell** as a reaction with its own switch.
- [x] **A lone strong creature:** the AI may bring one worth up to 1.5 times the party's XP limit (the
      user's choice). An ogre no longer meets a lone level 1 character (97% lost).
- [ ] *(watch)* What stays hard alone, from the simulation after Step 14: a veteran against one character of level 5 (62% lost) or
      two of level 3 (34%), an ogre (64%) or a priest (50%) against one of level 3, a mage against two of level 5 (24%).
      Four of level 5 lose 4% against a mage. A mummy became harder with its glare: two of level 3 lose 31% (24% before), and
      in 13% of those fights somebody dies (7% before). (Earlier, higher numbers were from before the class features.)
- [x] Spells above level 3 for creatures, and creatures that counter the party's spells (Step 14).
- [x] **Harm that lasts** (`game/ailments.py`): lowered maximum HP and Strength, stone, bleeding wounds, diseases,
      mummy rot and other curses, with their cures and a **Stanch the wound** action. Stone ends on a long rest;
      diseases and rot by a cure, or a save after each long rest (both the user's choice).
- [ ] *(watch)* Stone in the simulation: a medusa petrifies someone in 85% of fights with four level 5 characters, a gorgon in
      76%, six cockatrices in 71% (four of level 3). The fights themselves are seldom lost (0-3%).
- [x] **Creatures that charm and hold** (`rules/lures.py`, `game/lures.py`): vampire spawn, succubus, harpy, dryad and a sea
      hag's Death Glare. Softened where a power would end a fight (the user's choice); every difference is in `docs/guide/monsters.md`.
- [x] **Changing shape and rising** (`game/rising.py`): lycanthropes, a wraith's specter, and those killed by shadows and wights.
- [ ] *(watch)* From the simulation, lost fights before and after: a vampire spawn against three of level 4 (21%, now about 35%) and
      four of level 4 (0%, now 4%); a succubus against two of level 4 (1%, now 6%). The others changed little.
- [x] **A night hag's dreams** (`game/nightmares.py`), **lycanthropes that come as animals** (`game/rising.py`) and **heroes with lycanthropy
      who change shape** (`game/beast.py`; the player keeps control, the user's choice).
- [ ] *(watch)* From the simulation: a cursed fighter of level 5 wins 2 points less to 11 points more often with the shape.
- [x] **"A werewolf leaps at you"** without a tool call is noticed (`Monster.called`, `game/told.py`): creatures are searched by
      the names a story uses, also succubus, incubus, deep gnome and will-o'-wisp.

## Step 12: Wearing things, and magic items that work

- [x] **Put on and take off** (`rules/gear.py`, `game/wearing.py`, `components/Bag.tsx`): one thing in each
      place, five rings, three attuned items; armor counts only while worn, and saved characters were
      dressed by migration 0022 without a change of Armor Class. In a fight only the shield.
- [x] **Constant effects** of about 100 magic items, checked against the item texts by a test.
- [x] **Charges:** wands, staffs and others cast their spells; charges return on a long rest.
- [x] **Limits for the AI:** magic it gives away must suit the character's level.
- [x] **Potions and spell scrolls** (`rules/potions.py`, `game/wearing.py`): 22 potions and oils change the dice, and
      scrolls cast their spell, with a check for the hard ones.
- [ ] *(later, after real sessions)* **Fight size and magic:** in a simulation four level 5 characters with typical items lost none of
      the largest fights (6% without). Left as it is; decide again after some real sessions.
- [x] **Copying a scroll into a spellbook** (wizards; gold and an Arcana check).
- [x] **Cursed items** (`game/curses.py`): Berserker Axe, Demon Armor, Armor of Vulnerability, Shield of Missile
      Attraction. Hidden until they strike; Remove Curse frees the wearer.
- [x] The damage of a Potion of Poison on later turns (in a fight).
- [x] **Side effects of a hit** (`game/deeds.py`): Giant Slayer, Staff of Withering, Mace of Disruption, Sword of Wounding, Sword of Life
      Stealing, Nine Lives Stealer, Dagger of Venom.
- [x] **Creatures from items** (`rules/calling.py`, `game/calling.py`): figurines, Bags of Tricks, elementals, Horns of Valhalla, Staff of the
      Python, by the rules (the user's choice).
- [ ] *(watch)* From the simulation: a silver horn wins 64% of the fights of four of level 5 against three trolls (0% without), an iron one 98%.
- [x] **Flying** (`game/aloft.py`; harder to reach, not out of reach: the user's choice), the Helm of Teleportation, genies, Arrows of
      Slaying, the Ebony Fly.
- [ ] *(watch)* From the simulation: flying helps an archer by 0-7 points, a swordsman not at all.

## Step 13: Class features that work, levels 1-5

- [x] **Features without a choice** (`rules/features.py`, `game/talents.py`, `game/strikes.py`): Reckless Attack, Danger
      Sense, Jack of All Trades, Song of Rest, Destroy Undead, monk weapons, Stunning Strike, Hide, Uncanny Dodge.
- [x] **Features to choose**, for new and existing characters (`components/FeatureChoices.tsx`): fighting styles,
      Expertise, favored enemy and terrain, metamagic, invocations, pact boons. A choice is final.
- [x] **Real features of the 12 official subclasses** in place of their old bonus (the user's choice).
- [x] **Fight size limit left as it is.** In a simulation of the largest fights, one character alone wins about 5 points more
      often on average (a rogue of level 5: 41% before, 72% now), parties of four 0-2 points.
- [x] Creatures that shoot, so that Deflect Missiles and the Shield of Missile Attraction have something to do (Step 14).
- [x] **Swapping** one spell and one invocation at each level (`rules/choosing.py`, `components/Swaps.tsx`), for every class that casts
      (the user's choice; the rules allow it for four of them).
- [x] **Giant Killer**, and the invocations that cast Bane, Slow and Bestow Curse once a day. In a simulation Giant Killer is the best
      choice for a hunter alone against one big creature, and no better than the others next to a cleric.

## Step 14: Smarter creatures

- [x] **Shooting and throwing** (`game/archery.py`): about 40 creatures shoot in their first turn, and up to half stay back with
      their bows (the user's choice) until somebody attacks them hand to hand. Giant spiders and ettercaps throw webs.
- [x] **Powers** (`rules/powers.py`, `game/powers.py`): mummy, ghost, sea hag, quasit, ghast, dust mephit, gibbering mouther,
      vrock; and the duergar's Enlarge.
- [x] **Casters:** a mage counters spells of level 2 or higher, vanishes with Greater Invisibility and casts Cone of Cold; Ice Storm,
      Blight and Flame Strike for stronger ones.
- [x] **Fight size limit left as it is.** In the simulation, results of the largest fights moved by 0-5 points either way.
- [x] **Charge and Pounce** (`rules/ferocity.py`, `game/ferocity.py`): 25 creatures, in the turn in which they close in. Also Reckless,
      Blood Frenzy, Rampage, Brave, burning bodies and Death Burst. In the simulation of the largest fights, parties are unchanged and
      single characters win about 1 point less often.
- [x] **Fights that did not begin** when the model wrote "a small creature" without naming it: the one the player attacks now joins.
- [x] **The server adds the creature itself** when player and reply both speak of it and the model leaves out the call twice. What is
      left: now and then the small local model ignores the creature altogether (1 of 12 openings), and then no fight begins.
- [ ] *(watch)* From that simulation: four magma mephits against four of level 2 (46% lost, 36% before; their breath does most of it), a
      minotaur against one of level 5 (63%, 49% before), two warhorses against two of level 2 (24%, 14% before).
- [x] **Ambush and surprise** (`game/ambush.py`): a Stealth check before a fight counts, creatures with the Stealth skill lie in wait
      (the user's choice), and the traits of bugbear, doppelganger, spy and assassin work. Whoever is surprised has disadvantage on
      initiative and does not lose a turn (the user's choice).
- [ ] *(watch)* From that simulation: a doppelganger that ambushes two of level 4 wins 16% of the fights (1% without surprise), a
      bugbear against one of level 3 wins 38% (28%), four wolves against four of level 1 9% (4%).
- [x] **Encounters on the road** (`game/wandering.py`, `rules/habitats.py`): the server lets creatures that fit the place cross the
      party's path. The host sets Off, Sometimes or Often. About one in 16 travelling actions with Sometimes and one in 11 with
      Often for one character (the user's choice, between a first draft of 10 and a second of 26).
- [x] **Creatures described but forgotten** (`game/told.py`): added after any action if the reply has them threaten the party.
- [ ] *(watch)* Meetings in the simulation (fights to the death, without potions): parties of two or four lose 0-4%, one character
      5-17%. Hardest for one of level 3: a giant toad (64%) and a brown bear (47%), which only come on a "hard" roll.
- [x] **Where the party is** (`game/place.py`, `game/place_keeper.py`, `components/PlaceLine.tsx`): the model is asked in the
      background, the server checks the answer, and encounters, rests and the prompt use it. Nobody comes at night among people
      (the user's choice).
- [ ] *(watch)* Kinds of place right in 32 scenes: 30 with gemma-4-e4b. Reading words got 12.
- [x] **Known places and travel** (`game/travel.py`, `components/Places.tsx`, migration 0026): a list of named places, and a trip as a
      party decision that counts as three travelling actions (both the user's choice). Nobody comes between two settlements.
- [ ] *(watch)* Trips in the simulation that meet creatures: 1 in 5.8 (Sometimes) and 1 in 4.1 (Often) for one character, 1 in 7.0
      and 1 in 5.2 for four.
- [x] **A clock, hours between places and a drawn map** (`game/clock.py`, `game/atlas.py`, `components/Map.tsx`, migration 0028).
- [ ] *(watch)* Hours and time of day in 22 scenes with gemma-4-e4b: all right, since the server does the arithmetic (7 wrong before).
- [x] **Creatures that hide** (`rules/hiding.py`, `game/hiding.py`, `components/Sight.tsx`): goblins, shadows and spies slip away
      after an attack, imps and others turn invisible when badly hurt, and gargoyles and the like pass for objects. Decided by the
      user: out of reach until found, once per fight, and whoever finds one points it out to everybody.
- [ ] *(watch)* From the simulation, lost fights before and after: three goblins against one of level 3 (22%, now 29%), two shadows
      against two of level 2 (28%, now 32%), an invisible stalker against two of level 5 (16%, now 19%). The others moved by 0-4
      points. One against one, goblins, shadows and spies do not hide: that cost a hero alone 14-20 points.
- [x] **The Ethereal Plane, See Invisibility, and ambushers out of sight** (`game/hiding.py`, `game/ambush.py`).
- [x] **Light and darkness** (`rules/light.py`, `game/light.py`): part of the place; a light is assumed if somebody carries one (the user's choice).
- [ ] *(watch)* From the simulation: ambushers out of sight move the odds by 5 points at most. Humans without any light lose most fights in the
      dark (four of level 1 against four goblins win 6%, 66% with a light); everybody starts with a light, so it takes putting it out.
- [x] **Phase spiders softened** (the user's choice): they do not fade against one or two heroes, who win as often as before.
- [x] The spells Darkness, Fog Cloud and Daylight (`game/fields.py`).
- [x] **Three ghouls told, one joined** (`fill_ranks` in `game/told.py`): the server adds the missing ones up to the fight size limit (the
      user's choice); otherwise the story says that the others hang back.
- [x] **Statues and the like that come alive** in the reply join as creatures (`awakened` in `game/told.py`). If only the player says so,
      nothing happens: players create no facts.
- [x] **Fights that never began** (`game/threat.py`): in seven live games with living statues and armor no fight began, because the model found ever new
      words. It is now asked a short question when a reply is suspicious (the user's choice). With gemma-4-e4b both scenes start a fight
      in live games, and 15 of 16 written scenes are judged rightly, all nine harmless ones among them.
- [x] The sixteenth: wrappings and linen that rise are a mummy, or a zombie if the party is too weak for one.
- [x] **No damage or hit points in the story:** the server's recap says "is hurt" or "is badly hurt" (`game/prose.py`), checked with every dice
      line the test suite produces. What the model copies ("from 22 hit points to 17") is cut out (`without_figures` in `game/story.py`).
- [x] **A ghost's possession** (`game/possession.py`), by the rules (the user's choice), **throwing a caught missile back** (`auto_throw_back`,
      migration 0027) and **cutting or burning a web** (`game/archery.py`).
- [x] **Ghosts softened** (the user's choice): each tries to possess once per fight. Two ghosts against four of level 5: 78% won (86% without
      possession, 71% before the change). One ghost: 0-6 points less than without.

## Step 16: Inspiration, reactions and fuller turns

- [x] **The fight waits for an answer** (`game/asking.py`, `game/playing.py`, `components/Ask.tsx`), 20 seconds at most.
- [x] **Reactions: off, automatic or ask me** (the user's choice; `rules/reactions.py`, `components/Reactions.tsx`, migration 0029).
- [x] **Heroic Inspiration** (`game/inspiration.py`, `game/merit.py`), given by the Dungeon Master (the user's choice). With gemma-4-e4b: as a tool 0 of 3
      deserving actions, as a question of its own 7 of 7, and no false award in 13 ordinary groups.
- [x] **Bonus action after the action, off-hand attack, readied actions** (`game/open_turn.py`, `game/readied.py`, `components/BonusActions.tsx`). Dodge and Help were not wanted.
- [x] **New reactions** (`game/openings.py`, `game/retorts.py`): opportunity attacks, Hellish Rebuke, Absorb Elements, Feather Fall; creatures parry, catch stones and split.
- [x] Sneak Attack and Savage Attacker count once a turn, the off hand included (`Encounter.once`).
- [ ] *(watch)* From the simulation (150 fights each, won before and after all of this): one and two characters move by 4 points at most. Four characters win more:
      four bugbears at level 3 25% to 48%, eight goblins at level 3 66% to 90%, three knights at level 5 66% to 82%, four ogres at level 5 73% to 91%.
      Most of it is the off-hand attack, then inspiration. To decide: leave it, or allow four and more a stronger meeting.

## Code health (do alongside any step that touches the file)

- [x] Split `Sidebar.tsx` (six components) into one file per component.
- [x] Remove the duplicated `lookUpMonster` lambda in `App.tsx`.
- [x] Extract the shared `select` helper (`components/Select.tsx`) used by `Adventure`, `DmPanel` and `Companions`.
- [x] Fix the stray doc comment above `DmPicker` in `Sidebar.tsx`.

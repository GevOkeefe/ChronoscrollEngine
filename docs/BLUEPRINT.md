# Chronoscroll Engine: Architectural Blueprint

Audience: a technical manager assessing feasibility. The system described here is
implemented in this repository; code excerpts name their source file.

**Assessment:** feasible and built on mainstream components. The main risk is not the
web stack but model behaviour (see [Risks](#risks-and-scaling)). The design contains it
by letting the server, not the model, own all dice, arithmetic and state.

---

## Phase I: Architecture and data model

### System

```
Browser (React) ── REST (commands) ──┐
        ▲                            ▼
        └──── WebSocket (state) ── nginx ── FastAPI ── PostgreSQL
                                               └── LLM: Claude | OpenAI-compatible | scripted
```

Optionally (compose profile `https`) Caddy stands in front of nginx for players on the network.
Who a request comes from decides who may create games, so nginx takes the visitor's address from
Caddy's `X-Forwarded-For`, believes that header only from `127.0.0.1`, and Caddy replaces any
value a visitor sends.

### Stack justification

| Choice | Why it fits this application |
|---|---|
| **FastAPI** | Async I/O suits turns that wait seconds or minutes on a model while other sessions continue. LLM vendors publish first-party Python SDKs. Pydantic validates both browser input and model tool arguments. WebSockets are built in. |
| **React + TypeScript** | A character sheet is many small derived views of one state object; components re-render from server snapshots. Types mirror the API payloads. |
| **PostgreSQL** | Character, inventory and turn data are relational and must change together. Transactions, row locks and CHECK constraints guard against partial or impossible states. JSONB holds the few free-form structures. |

### Schema

Source of truth: `backend/app/models.py`; migration: `backend/alembic/versions/`.
`Session`, `Character` and `InventoryItem` from the brief map to the first, third and
fourth tables.

```sql
CREATE TABLE sessions (                         -- "Session"
  id           uuid PRIMARY KEY,
  title        varchar(80)  NOT NULL,
  join_code    varchar(12)  NOT NULL UNIQUE,
  provider_id  varchar(40)  NOT NULL,           -- current DM model, switchable
  model_id     varchar(200) NOT NULL,
  reply_length varchar(10)  NOT NULL DEFAULT 'normal', -- short | normal | long (host)
  journal      jsonb        NOT NULL DEFAULT '{}',     -- summary, people, places, quests
  journal_through integer   NOT NULL DEFAULT 0,        -- last turn the journal covers
  journal_on   boolean      NOT NULL DEFAULT true,     -- the host's switch
  place        jsonb        NOT NULL DEFAULT '{}',     -- kind, name, last turn it covers
  visited      jsonb        NOT NULL DEFAULT '[]',     -- named places the party knows, latest first, with map spots
  roads        jsonb        NOT NULL DEFAULT '[]',     -- pairs of them, with hours on foot
  clock        integer      NOT NULL DEFAULT 480,      -- minutes since midnight of day 1
  turn_seconds integer      NOT NULL DEFAULT 0,        -- turn timer: 0 (off), 60, 120, 300
  encounter    jsonb        NOT NULL,
  version      integer      NOT NULL,           -- bumps on every change
  created_at   timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE players (
  id           uuid PRIMARY KEY,
  session_id   uuid NOT NULL REFERENCES sessions ON DELETE CASCADE,
  display_name varchar(40) NOT NULL,
  token_hash   varchar(64) NOT NULL UNIQUE,     -- only the SHA-256 is stored
  is_host      boolean     NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE characters (                       -- "Character"
  id                 uuid PRIMARY KEY,
  session_id         uuid NOT NULL REFERENCES sessions ON DELETE CASCADE,
  player_id          uuid NOT NULL UNIQUE REFERENCES players ON DELETE CASCADE,
  name               varchar(40) NOT NULL,
  class_name         varchar(20) NOT NULL,
  level              integer NOT NULL CHECK (level BETWEEN 1 AND 5),
  abilities          jsonb   NOT NULL,
  max_hp             integer NOT NULL CHECK (max_hp >= 1),
  hp                 integer NOT NULL CHECK (hp BETWEEN 0 AND max_hp),
  temp_hp            integer NOT NULL CHECK (temp_hp >= 0),
  armor_class        integer NOT NULL,
  hit_dice_remaining integer NOT NULL CHECK (hit_dice_remaining BETWEEN 0 AND level),
  spell_slots        jsonb   NOT NULL,          -- {"1": {"max": 2, "used": 0}}
  conditions         jsonb   NOT NULL,
  death_successes    integer NOT NULL CHECK (death_successes BETWEEN 0 AND 3),
  death_failures     integer NOT NULL CHECK (death_failures BETWEEN 0 AND 3),
  race               varchar(30) NOT NULL,
  subrace            varchar(30) NOT NULL,
  subclass           varchar(30) NOT NULL,
  background         varchar(30) NOT NULL,
  alignment          varchar(30) NOT NULL,
  skills             jsonb   NOT NULL,
  languages          jsonb   NOT NULL,
  masteries          jsonb   NOT NULL,
  spells             jsonb   NOT NULL,
  gold_cp            integer NOT NULL CHECK (gold_cp >= 0),
  -- migration 0002 also adds sessions.rest and players.ability_rolls (both jsonb)
  created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE inventory_items (                  -- "InventoryItem"
  id           uuid PRIMARY KEY,
  character_id uuid NOT NULL REFERENCES characters ON DELETE CASCADE,
  name         varchar(80) NOT NULL,
  quantity     integer NOT NULL CHECK (quantity >= 1),
  item_type    varchar(20) NOT NULL,
  properties   jsonb   NOT NULL,
  worn         boolean NOT NULL,
  charges_used integer NOT NULL,
  position     integer NOT NULL
);

CREATE TABLE turns (
  id               uuid PRIMARY KEY,
  session_id       uuid NOT NULL REFERENCES sessions ON DELETE CASCADE,
  character_id     uuid NOT NULL REFERENCES characters ON DELETE CASCADE,
  sequence         integer NOT NULL,
  client_action_id varchar(64) NOT NULL,        -- idempotency key
  action_text      text  NOT NULL,
  intent           jsonb NOT NULL,
  log              jsonb NOT NULL,              -- dice and state changes
  log_outcomes     jsonb NOT NULL DEFAULT '[]', -- per line: passed | failed | "" (party's side)
  narrative        text  NOT NULL,
  notices          jsonb NOT NULL,
  provider_id      varchar(40)  NOT NULL,
  model_id         varchar(200) NOT NULL,
  input_tokens     integer NOT NULL DEFAULT 0,  -- model usage, for the host's token meter
  output_tokens    integer NOT NULL DEFAULT 0,
  cached_tokens    integer NOT NULL DEFAULT 0,
  created_at       timestamptz  NOT NULL DEFAULT now(),
  UNIQUE (session_id, client_action_id),
  UNIQUE (session_id, sequence)
);
```

### API contract

All routes except health, rules, new and join require `Authorization: Bearer <token>`.
Interactive reference: `/api/docs`.

| Method and path | Purpose |
|---|---|
| **`POST /api/session/new`** | Create a game (host computer only by default) |
| `POST /api/session/join` | Join by code |
| `GET /api/session/{id}` | Full snapshot |
| `PATCH /api/session/{id}/model` | Host switches the DM model |
| `DELETE /api/session/{id}/players/{player}` | Host removes a player: token revoked, socket closed with 4403, join code replaced (`players.removed_at`) |
| `GET /api/models` | Providers and their live model lists |
| `GET /api/rules` | Classes, skills, spells, monsters |
| `POST /api/dice/roll` | Free roll |
| `POST /api/character` | Create your character |
| **`GET /api/character/{id}`** | Current character state |
| `GET`, `POST /api/character/rolls` | See or roll ability score sets (at most three) |
| `POST /api/session/{id}/rest`, `DELETE` | Propose or call off a party decision: a rest, a trip, a way out of a fight |
| `PUT /api/session/{id}/rest/plan` | Agree (for a rest: sleep or a watch); it plays when all are ready |
| `POST /api/session/{id}/rest/start` | Host starts without waiting |
| `POST /api/session/{id}/answer` | Answer the open question: a reaction, or another roll (the host may only decline for others) |
| `PATCH /api/character/reactions` | Set one reaction to off, automatic or ask |
| `PUT /api/session/{id}/roads` | Host or human DM corrects the hours between two known places |

There is deliberately no endpoint that edits a character. Abilities come from server
rolls at creation, and everything afterwards changes through turns and rests.
`POST /api/character` accepts only choices (race, subrace, class, subclass, level,
background, alignment, skills, languages, masteries, spells, purchases) plus
`roll_set` and `assignment`, which maps each ability to one rolled number.
| **`POST /api/action/submit_turn`** | Submit an action to the DM |
| `WS /api/ws/session/{id}` | Server push |

**`POST /api/session/new`** returns `201` (the player list is abbreviated):

```json
// request
{ "title": "The Sunken Crypt", "player_name": "Mira" }
// response
{ "token": "…", "player_id": "uuid",
  "state": { "version": 1,
             "session": { "id": "uuid", "title": "The Sunken Crypt", "join_code": "A4RR8LNY",
                          "provider_id": "lmstudio", "model_id": "google/gemma-4-e4b" },
             "players": ["…"], "characters": [],
             "encounter": { "enemies": [], "spawned": 0 }, "turns": [] } }
```

**`GET /api/character/{id}`** (abbreviated):

```json
{ "id": "uuid", "name": "Elowen", "class_name": "wizard", "level": 1,
  "abilities": { "str": 8, "dex": 14, "con": 13, "int": 16, "wis": 12, "cha": 10 },
  "modifiers": { "str": -1, "dex": 2, "con": 1, "int": 3, "wis": 1, "cha": 0 },
  "hp": 7, "max_hp": 7, "temp_hp": 0, "armor_class": 12, "status": "ok",
  "spell_slots": { "1": { "max": 2, "used": 0 } },
  "items": [ { "id": "uuid", "name": "Quarterstaff", "quantity": 1, "item_type": "weapon",
               "properties": { "damage": "1d6", "ability": "str" } } ] }
```

**`POST /api/action/submit_turn`** (abbreviated):

```json
// request
{ "session_id": "uuid", "character_id": "uuid", "client_action_id": "9f2c4e1ab07d",
  "action_text": "I loose a bolt of fire at the goblin.",
  "intent": { "type": "cast", "spell": "fire_bolt", "slot_level": 0, "target_id": "goblin-1" } }
// response
{ "narrative": "Flame leaps from your fingers…",
  "turn": { "sequence": 4,
            "log": ["Elowen casts Fire Bolt", "d20 [14] +5 = 19 vs AC 15, hits. …"],
            "provider_id": "mock", "model_id": "scripted", "notices": [] },
  "character": { "…": "full sheet" },
  "encounter": { "enemies": ["…"] },
  "version": 9, "duplicate": false }
```

Intent types: `free`, `check`, `attack`, `cast`, `use_item`, `death_save`.

| Status | Meaning |
|---|---|
| 401 / 403 / 404 | Bad token, not yours, not found |
| 409 | Conflict (full game, resting in combat, reused action id) |
| 422 | Invalid input or against the rules; the model is not called |
| 429 | Too many queued actions in this game |
| 502 | Model failure; nothing changed; body has `retryable` |

---

## Phase II: Single-player core

### Rules utilities

```python
# backend/app/rules/character.py
def calculate_modifier(stat_name: str, score: int) -> int:
    """Ability modifier for a score: floor((score - 10) / 2)."""
    if stat_name not in ABILITIES:
        raise RuleError(f"Unknown ability: {stat_name}")
    if not MIN_SCORE <= score <= MAX_SCORE:
        raise RuleError(f"{stat_name} must be between {MIN_SCORE} and {MAX_SCORE}")
    return (score - 10) // 2
```

The brief's signature `calculateModifier(statValue, score)` is ambiguous. It is read as
*which statistic* plus *its score*.

`roll_dice(notation)` (`backend/app/rules/dice.py`) accepts expressions such as `2d6+3`
or `1d20-1+1d4`, and returns the integer `total`, every die per term, the flat modifier
and a readable `breakdown` (`2d6 [4, 5] + 3 = 12`). Dice count, sides and length are
bounded, and the random source is injectable for tests.

### Character Sheet view

`frontend/src/components/CharacterSheet.tsx` is a functional component that renders the
server's sheet. It departs from the brief's "input fields for manual stat adjustments":
the product owner ruled that players must not edit stats, so it has no controls.

```javascript
export function CharacterSheet({ character: c, rules }) {
  return ABILITIES.map((ability) => (
    <div key={ability}>
      <strong>{signed(c.modifiers[ability])}</strong>
      <span>{c.abilities[ability]}</span>
    </div>
  ));  // condensed
}
```

### Character creation

`rules/creation.py` validates every choice. Content: 12 classes with two subclasses each,
10 races each with at least two subraces, 10 backgrounds, weapon mastery, spells to
level 3, and a 50 gp starting shop. Each background grants an origin feat
(`rules/origins.py`); choices the feat needs are validated with the rest. Migration 0003
adds `characters.feat_spells`, `feat_ability` and `feat_cast_used`.

---

## Phase III: State management and AI integration

### GameTurnManager

`backend/app/game/turn_manager.py` is the only writer of game state.

```text
submit_turn(player, character_id, client_action_id, action_text, intent):
  WAIT for this session's queue slot
  load session, characters, encounter, recent history
  require character belongs to player
  IF client_action_id already committed: return the stored result
  scratch := deep copy of state
  scratch.resolve_intent(intent)          # server rolls dice, spends slots/items
  broadcast turn_started
  outcome := send_prompt_to_dm(context, action_text)
                                          # model may call validated tools on scratch
  ON FAILURE: broadcast turn_failed; discard scratch   # nothing was saved
  BEGIN
     lock session row FOR UPDATE; require version unchanged
     write characters, inventory, encounter; append turn; version += 1
  COMMIT
  broadcast new snapshot, then turn_finished
  RETURN narrative + character sheet + encounter
```

The database holds no lock while the model is thinking. Exclusivity comes from the
session queue; the version check is the backstop.

### LLM integration

```python
# backend/app/game/dm.py (condensed)
async def send_prompt_to_dm(context: DMContext, action: str) -> DMOutcome:
    conversation = context.provider.start(
        context.model, SYSTEM_PROMPT, build_prompt(context, action), TOOL_SPECS)
    for round_number in range(MAX_ROUNDS):
        allow_tools = round_number < MAX_ROUNDS - 1
        step = await conversation.step(allow_tools)
        ...  # collect narration and notices
        if not step.tool_calls or not allow_tools:
            break
        conversation.add_tool_results(
            [execute_tool(context.turn, call) for call in step.tool_calls])
```

**System prompts state the rules**, for example:

> If the player uses magic, the spell must be one their class knows and must spend a
> slot of a sufficient level; cast_spell calculates damage from class, level and slot.

A prompt is guidance, not enforcement. Enforcement is in code (`game/engine.py`):

| Rule | Enforced by |
|---|---|
| Spell known to the class, slot available | `cast` |
| One player action per turn | `_use_action` |
| Each enemy attacks at most once per turn | `enemy_attack` |
| Bounded hazard and healing rolls; one DM heal per character | `_bounded_roll`, `dm_heal` |
| Limited item grants | `grant_item` |
| A rejected call changes nothing | `atomically` |

Player text is fenced in its own prompt section with angle brackets neutralised. A player
can still try to persuade the model; the damage is limited to what the tools allow.

**Tools:** `ability_check`, `player_attack`, `cast_spell`, `use_item`, `spawn_enemy`,
`enemy_attack`, `damage_character`, `heal_character`, `damage_enemy`, `grant_item`,
`remove_item`, `set_condition`.

### Dynamic model switching

`llm/base.py` defines `Provider` and `Conversation`. Three adapters implement them:

| Adapter | Notes |
|---|---|
| `anthropic_provider.py` | Official SDK, strict tool schemas, stop-reason checks, typed errors, server-side refusal fallback on supporting models |
| `openai_compat.py` | LM Studio, Ollama, OpenRouter, OpenAI; strips inline reasoning; degrades to narration if tools are unsupported |
| `mock.py` | Deterministic, offline |

A local model answers one request at a time. Background questions (journal, place) therefore wait in line per provider
(`llm/line.py`), and waiting does not count toward their time limit. A reply that used up a shortened token limit before its first
word is asked for once more with the provider's full limit.

Model lists are fetched live. The choice is stored on the session and read at the start of
each turn. History is kept as provider-neutral text, so a switch needs no migration.
Keys stay on the server.

### State change logic

```python
# backend/app/rules/character.py
def heal_character(self, hp_amount: int) -> int:
    if hp_amount < 0:
        raise RuleError("Healing amount cannot be negative")
    if self.status == "dead":
        raise RuleError(f"{self.name} is dead; ordinary healing has no effect")
    before = self.hp
    self.hp = min(self.max_hp, self.hp + hp_amount)     # never above maximum
    if before == 0 and self.hp > 0:                      # waking up
        self.death_successes = self.death_failures = 0
        self.set_condition("unconscious", False)
    return self.hp - before
```

| Operation | Effect |
|---|---|
| `spend_hit_die` | Rolls the class die + Constitution modifier, consumes one die, heals through `heal_character` |
| `short_rest(n)` | Spends up to `n` hit dice, stopping at full HP |
| `long_rest` | Full HP, all spell slots, regains `max(1, level // 2)` hit dice, clears death saves |

### Rests as story events

`game/rest.py` plays a rest as a turn. The party plans it (sleep or a watch for each
member); then, on a scratch copy:

```text
require no living enemies and nobody dying
FOR each watch shift (3 for a long rest, 1 for a short one):
   IF d20 <= threshold: monsters arrive
       watchers roll Perception (trancing elves roll with disadvantage)
       IF nobody hears them: attackers strike sleepers with advantage
       the rest is interrupted; no benefits; STOP
apply short_rest / long_rest to everyone; stable characters wake with 1 HP
```

The DM then narrates the result. If the model fails, nothing is saved. Any ordinary turn
cancels a decision still being made.

### Leaving a fight, prompt economy and logging

Flee, surrender and negotiate (`game/encounter.py`) are party proposals made through the
same `/rest` routes and resolved by the engine before the DM speaks.

Such events are sent with `NARRATOR_PROMPT`, no tools and no earlier replies. A reply
that repeats history or omits attackers is retried once, then replaced by the engine's
account. Measured on an eight-turn-history sample with a local Llama 3 8B: an event
turn fell from 8,682 to 672 prompt tokens and an ordinary turn from 8,767 to 4,374.

`request_log.py` records changing requests as JSON lines with secrets redacted.

### Initiative

`game/combat.py` keeps `{order, current, round}` inside the encounter. A turn is refused
(409) unless it belongs to the acting character. Declared actions end the turn before the
DM speaks, so one narration covers the monsters' replies; described actions are played
out by the DM first and the monsters' results are appended. A failed model call leaves
the turn where it was. `POST /api/session/{id}/combat/skip` lets the host move on.

The optional turn timer (`game/turn_clock.py`, `PATCH /api/session/{id}/turn-timer`) takes the
same path. Every published snapshot is reduced to a `Watched` value (whose turn, which round, the
last story entry); when it differs from the running clock's, the clock starts again. When time is
up, the task waits its turn in the session queue and checks that value once more, so an action that
came first always counts. Skips carry `"by": "timer"` in their intent: as many of them at the end
of the story as there are characters able to act means a whole round without anyone, and the clock
pauses. It also pauses when the DM fails to tell a skip, instead of asking a broken model for ever.
Clients get `turn_clock` events with the seconds left and count down by themselves.

Suggestions are rate limited per player and per game in memory (`ProposalLimiter`).

Joining, rolling, creating a character, switching model and removing a player change no
state a running turn owns, so they bypass the session queue and are applied at once.
Loading a session drops departed characters and moves the turn to someone able to take
it; a commit does the same for players removed while the model was thinking. Each player
may have at most three requests waiting. Migration 0005 lets a dead character be retired
(`characters.retired_at`) and replaced.

`game/ledger.py` reconciles narration with state: after a played action, the provider's
`read_json` asks which sentences moved money or items, and verified entries go through
the same limited engine operations as the DM's tools.

`game/loot.py` resolves searches (a narrated event) and moves loot from the shared pile
(`sessions.loot`, migration 0007) into inventories: `POST /api/session/{id}/loot/search`
and `/loot/take`. Candidates come from the reference data (a creature's listed armor and
weapons, gear, magic items) and each passes a per-rarity chance. The engine's
`grant_item` and `change_gold` move story hand-outs out of the pile, so narration cannot
duplicate loot.

Reference data (`app/var/srd`, read through `rules/srd.py`) supplies monsters
(`rules/monsters.py`), extra spells, equipment and item descriptions (`rules/items.py`).
It is loaded into memory, not the database, so no migration is involved. The DM prompt
names only a few creatures suited to the party's level (plus a few words about those
present), and descriptions go to the browser but never to the model.
`rules/reference.py` renders every data file for the in-game rulebook
(`GET /api/reference`, `GET /api/reference/{section}/{key}`), and a test fails if a
file goes unread.

Lasting spells are one list on the session (`sessions.active_spells`, migration 0019): spell,
caster, targets and time left, for party and enemies alike. `rules/spell_effects.py` is the table
of what each does; `game/magic.py` (a mixin of `TurnContext`) casts and ends them and answers the
engine's questions about armor class, advantage and extra dice. Nothing is copied onto those
affected, except the hit points of Aid, Heroism and Armor of Agathys, so removing the entry undoes a spell; `magic.tidy` drops
entries whose caster or targets are gone whenever a game is loaded. Bonus-action spells use
`POST /api/character/spells/quick` (no model call), and
`DELETE /api/session/{id}/concentration` lets a spell go. `game/wards.py` settles a creature's attack
in a fixed order: Sanctuary, images, the roll, Shield, damage, halving, a shared wound, what strikes
back. Shield is a reaction, see [Reactions and questions](#reactions-and-questions).
What a hit does besides damage is parsed once from the SRD wording (`rules/riders.py`; wording it
does not understand gives nothing) and applied by `game/afflictions.py`. `characters.conditions`
stays the list everyone sees; `Encounter.afflictions` (in the session's JSON, no migration) says what
caused some of them and what ends them: a repeated save, an escape DC, the fight or a rest.

What a creature does from afar is read once too (`Monster.shots`: a whole volley, from the Multiattack entry). There
are no positions; `game/archery.py` decides from two flags on the `Enemy` (`opened`: it has attacked, `engaged`: it
fights hand to hand) who shoots this turn, and `stays_back` answers the same question for the page and the prompt. Shots are
ordinary attacks marked `ranged`, so reactions and curses about missiles need no code of their own. `rules/powers.py` reads the
powers that frighten or disable, and `game/powers.py` plays them as afflictions. One that lasts "until the end of its next
turn" counts `beats`: how often its creature's turn may still begin or end. `Enemy.spent` lists what is used up or recharging.
The same `engaged` flag gives a charge its meaning: it happens in the turn that sets it. `rules/ferocity.py` reads charges and
bursts, `game/ferocity.py` plays them together with rampages and burning bodies, which answer a blow struck hand to hand.

Charms are afflictions too, with `rouses` set: `source_id` is the creature its victim will not harm. `rules/lures.py` reads
charm, song, kiss and glare from the SRD wording, `game/lures.py` plays them. Every place where a character picks an enemy
asks `foe` or `foes`, which leave out the charmer, and `aftermath` (what follows any harm) asks for the new save. `whom`
decides whom a creature goes for by itself: a succubus returns to its victim, a dryad leaves hers alone. A vampire's grip is
an ordinary grapple (`Rider.grabs`) and its bite is kept apart (`Monster.bite`), because only the fight shows who can be bitten.
`game/rising.py` swaps a wounded lycanthrope's record for that of its hybrid (the id stays), calls a wraith's specter, and keeps
in `Encounter.restless` who will rise in which kind of rest; `rest.resolve_night` asks for them before its own roll.

Surprise lives in `game/ambush.py`. A Stealth check before a fight is kept in `Encounter.stealth` for a few story actions.
The `spawn_enemy` tool goes through `bring_in`, which compares it with the creatures' passive Perception or lets them lie
in wait, and answers in the tool result, so that the model can tell it. `Encounter.surprised` lists characters and
creatures alike; `combat.sync` gives them disadvantage on initiative, and the traits of bugbears and their like read it in round 1.
What the party already knew of is judged by plain words in the action and the last three turns. A human DM decides with a box instead.

Hiding during a fight lives in `game/hiding.py`; who can do it is read from the SRD text by `rules/hiding.py`.
`Enemy.hidden` holds the Stealth total while nobody knows where a creature is, `Enemy.invisible` lasts until it attacks.
The party's attacks, spells and abilities choose their targets through `foe()` and `foes()` (`game/lures.py`), which refuse
or leave out whoever is hidden. Every check passes through `heed()`, so a Perception check by a player or asked for by the
model is a search. The model learns that a creature is out of sight, and is asked not to tell where it is.
`Enemy.ethereal` marks one that stepped onto the Ethereal Plane: hidden as well, but no search finds it.

Spells that go on are `ActiveSpell` entries too. `SUSTAINED` in `rules/spell_effects.py` says what each further strike does and takes;
`game/sustained.py` plays it, for the intent `again`, for bonus actions (`game/quick.py`), and for Spirit Guardians as a creature's turn
begins. `game/calming.py` holds the creatures that stopped fighting (`at_peace`): area spells and companions spare them, harm wakes them, and
when all have stopped the fight ends. `game/fields.py` holds darkness, fog, silence and storms, `game/instants.py` spells that
are over at once, such as Dispel Magic and Misty Step.

Whether somebody flies is worked out when asked for (`aloft` in `game/aloft.py`), from spells, worn items and mounts. Only coming down after a
blow is stored, as an effect that ends with the next turn.

The shape of a hero with lycanthropy (`game/beast.py`) is an active spell with the numbers of `BEASTS` in `rules/lures.py`, so armor,
strength and its end need no code of their own. If the beast takes over, `_advance` in `combat.py` plays that turn and goes on for another round.
A night hag's visits (`game/nightmares.py`) count down in `Encounter.haunted`; lycanthropes that pose as animals
(`Monster.poses_as`) are masked in the snapshot and in the prompt.

A possessed hero (`game/possession.py`) stays a character: `Enemy.possesses` names them, and the creature is the handle by which friends attack.
`host()` answers whose Armor Class, saves and hit points count, `_hurt_enemy` passes the harm on, and `crowd()` is `foes()` without
ghosts in a friend's body, for area spells. `combat` skips the hero's own turns.

Light (`rules/light.py`, `game/light.py`) is a field of the place. `load_state` copies it to `Encounter.light`; `Encounter.doused` remembers that the
party has put out its light (`PUT /api/session/{id}/light`). Everything else is worked out when asked for: who carries a light, who sees in
the dark, and `light_on`, the one place that turns it into advantage and disadvantage.

Chance meetings live in `game/wandering.py`. Before the model is asked about a free action, `send_prompt_to_dm` lets
`chance_meeting` decide whether the action travels, where the party is (words in the action, then the stored place, then words in
the last three replies)
and whether a hidden d20 brings somebody; `Encounter.quiet` counts the travelling actions since creatures last appeared.
`rules/habitats.py` holds the places, their creatures and the official difficulty per character. Whoever comes joins through
`bring_in`, so surprise works as usual; the prompt names them, and the model can neither add others nor attack before
initiative. The host's setting is `sessions.encounters` (migration 0024).

After every reply `game/told.py` looks for creatures the model described without calling `spawn_enemy`: any kind if the
player went for a fight, otherwise only creatures that threaten the party in the same or the next sentence. Then the model
is asked once more for the missing calls, and if it fails the server adds them under the usual limits.
`awakened` does the same for statues, armor, swords, chests and trees that come alive. At the very end `fill_ranks` compares each kind that
joined in this turn with the number in the reply, and adds the missing ones within the encounter budget. `without_figures` (`game/story.py`)
cuts damage, hit points and dice that the model copied into its reply.
All of this is called from `game/threat.py`, which also asks the model a narrow question with a fixed JSON answer when the words found nothing but
the reply names something suspicious (`names_something`). A quote that is not in the reply, or an unknown creature, is thrown away.

Class features are data in `rules/features.py`: which class, subclass and level has each, and what can be
chosen. `Character.features` (migration 0023) keeps the choices. `rules/choosing.py` says what is still
open, makes a choice (`POST /api/character/features`, once, never in a fight) and, in `settle`, grants what
subclass and choices teach; `settle` also runs whenever a game is loaded, so older characters catch up.
`swap` in the same file (`POST /api/character/swap`) replaces one spell and one invocation at each level; the levels used are
kept in `Character.features` too, so a new level opens the next swap by itself.
`rules/blows.py` works out one weapon strike for both the sheet and `game/strikes.py`, so the two
cannot disagree. `game/talents.py` holds the rest: Hide, Frenzy, stuns, metamagic, and the reactions
of classes (Protection, Cutting Words, Uncanny Dodge, Giant Killer), which share one a round with Shield.

Harm that lasts (drained life or Strength, stone, wounds, diseases, curses) is an affliction with its `harm` set, read by
`riders.read_harm` and applied by `game/ailments.py`. The afflictions are the only record of what was taken: `weigh` adds
them up after every change and writes three keys into `Character.effects` (`drained`, `weakened`, `unhealing`), and
`max_hp` always has `drained` taken off. So ending one harm gives back exactly its share, whatever Aid, an item or a new level
did meanwhile, and a character taken to another game is whole again. `Character.heal_character` is the one place that
blocks healing. `rest.resolve_night` asks for the saves after a long rest.

Creatures cast their own spells. `rules/casting.py` reads the SRD spellcasting block once and keeps
the spells the engine can resolve. `game/enemy_magic.py` chooses one, spends the slot (kept on the
`Enemy` in the session's JSON), lets the party answer with Counterspell
and applies it. A lasting spell is an ordinary
active spell with the creature as caster; the conditions it gives are an affliction that names the
spell, and the two always end together. `Encounter.reacted` keeps everyone to one reaction a round, and
`Enemy.reacted` does the same for a creature. A creature counters a player's spell at the one place where it is paid
for (`pay` in `engine.cast`), which then raises `Countered`; `_work` ends the spell there, paid for and without effect.

Magic items are data too. `rules/gear.py` looks an item up by name: where it is worn, whether it needs
attunement, its constant effect (`Power`) and its charges. Nothing of that is stored or taken from a
model. `Character.worn` adds up everything worn, and scores, saves, checks and Armor Class read it.
`game/wearing.py` puts things on and off (`POST /api/character/items/wear`) and spends charges: an item
casts through the same code as a spell slot, which differ only in their `Source` (level, DC, attack
bonus, payment). Maximum hit points lent by an item (`Character.lent_hp`) are always worked out from the
natural scores, so they cannot drift.

A potion's effect (`rules/potions.py`) is an active spell with its `potion` name set and the drinker as its
caster; it needs no concentration, and one that borrows a spell's effect replaces that spell. A scroll is an item
whose name holds a spell; its `Source` carries the fixed DC, and its payment is the scroll and, for a hard one, the
check to read it.

A spell may offer several effects (`CHOICES` in `rules/spell_effects.py`). The choice travels in the action
(`Intent.choice`) or the model's tool call, and `ActiveSpell.choice` keeps it. Without a valid one the server refuses
and lists the options. The effect also decides who can be the target, on the page and on the server.

Curses are data on the item's `Gear`, and `game/curses.py` applies them. Whether the table knows of a curse is
`properties["curse_known"]` on the item itself, so it moves with the item. Until then neither the snapshot nor the
prompt mentions it. `clings` is the one check behind taking off, swapping, dropping and selling. Copying a scroll is
`POST /api/character/items/copy`.

`game/companions.py` handles familiars, summons and allies (`sessions.companions`); they
act when their owner's turn ends. What magic items call is data in `rules/calling.py`; `game/calling.py` lets everybody join and leave.
An elemental lasts as long as the entry `elemental_command` among the active spells, so concentration needs no code of its own. What magic weapons
do besides damage is `Power.deed` in `rules/gear.py`, played by `game/deeds.py`. Party chat is a separate table (`chat_messages`,
migration 0008), pushed over the WebSocket as its own `chat` event, outside the session
queue and never part of a DM prompt. A row with `to_player_id` set (migration 0016) is a
whisper between a human DM and one player: it is left out of the shared snapshot, sent with
`Hub.publish_to` as a `whisper` event to those two seats only, and read back with
`GET /session/{id}/whispers`.

Narration is streamed as drafts. While the model writes, `turn_draft` events carry the whole
text so far, cleaned like the final text and at most four a second (`game/draft.py`), so a lost
or late one does no harm. The hub keeps the latest for players who join mid-turn and skips
drafts for a client that is behind. The turn itself is still judged and committed from the
complete reply.

The campaign journal (migration 0017) is the model's long-term memory. After every five
turns `journal_keeper` starts a background task, outside the session queue, that asks the
model for updates; the server merges them by name into the row as it then stands, without
bumping `version`, so neither a turn in progress nor the host's removals are lost. The
prompt carries at most 1,600 characters of it, for player actions only.

Where the party is (`game/place.py`, `sessions.place`, migration 0025) is kept the same way by `place_keeper`, but after every
free action or check outside a fight. The model answers with a kind and a name; `settle` accepts only kinds that
`rules/habitats.py` knows and drops a name that did not change along with the kind. There is one question per game at a time: the next turn
cancels the one before and reads its turns as well, and an answer is stored only if nothing newer is. `place_of` returns an
unknown place when nobody keeps it up to date, so callers need no checks of their own. It reaches the prompt, chance meetings and
the night's attackers (`residents`). `PATCH /api/session/{id}/place` corrects it: the kind for the host, the name for a human DM only.

Every named place also goes onto `sessions.visited` (`remember`, migration 0026, at most twelve). A trip (`game/travel.py`) is a
`RestProposal` of the kind `travel` that carries only a name; `_destination` looks it up in that list, so nobody travels to a place they
made up. `plan` takes the shortest way over `sessions.roads` (`shortest` in `game/atlas.py`) and guesses by the country without one.
`resolve_travel` runs `met_on_the_way` (shared with `chance_meeting`) for each stage and returns where the party ends up.
`_commit` stores that with the turn and marks it as newer than any answer of the model still on its way.
`DELETE /api/session/{id}/places?name=` takes one off the list and joins the roads that met there; `PUT /api/session/{id}/roads` corrects
the hours of one.

The same background question asks for the time of day and how long the way was, as an amount and a unit. The server does the
arithmetic (`hours_told`): asked for hours directly, the small model got 7 of 22 wrong. The clock (`game/clock.py`, `sessions.clock`,
migration 0028) moves forward with every commit by `TurnContext.minutes` or ten minutes, and `follow` moves it on to a time of day the story
tells, never back. `arrive` in `game/atlas.py` gives each new place a spot once, near the last one and clear of the others; `Map.tsx` only draws
what the snapshot says.

A human can replace the model (`sessions.dm_player_id`, migration 0009). Turns then
commit with an empty narrative until answered, the DM's tools reuse `execute_tool`
without the AI limits, and with `encounter.manual` set, initiative stops on monsters for
the DM to play.

`rules/progression.py` holds XP thresholds and level advancement; the engine awards XP the
moment a monster falls. `POST /api/character/level-up` takes the new spell choices
(migration 0006 adds `characters.xp`).

---

### Reactions and questions

A player can be asked in the middle of a turn: whether to cast Shield, or to roll a d20 again. The rules code stays
plain and synchronous. `GameTurnManager._play` (`game/playing.py`) runs it in a worker thread; where a player may
decide, the engine calls `reacts` or `put_to` (`game/asking.py`), and that thread waits on a future while the event loop
goes on serving everybody. The session keeps its place in the queue, as it does while the model writes.

- **The question** goes to everyone as a `question` event, and again to whoever connects late. The answer comes by
  `POST /api/session/{id}/answer`, outside the queue, and must carry the id of the question that is open.
- **Limits:** 20 seconds a question, two minutes a turn. Without an answer, with nobody connected, or without an event
  loop (tests, simulations), the default counts.
- **Nothing is saved meanwhile.** The engine works on a copy of the state, no database transaction is open, and
  `_commit` checks the version afterwards. A restart loses only the unfinished turn.
- **Settings:** `rules/reactions.py` lists every reaction as data. `characters.reactions` (migration 0029, in place of four
  `auto_` columns) keeps what differs from the defaults.

Who reacts to what: `game/wards.py` (Shield), `game/enemy_magic.py` (Counterspell), `game/talents.py` (class features),
`game/retorts.py` (Hellish Rebuke, Absorb Elements, Feather Fall, and creatures that parry, catch or split), `game/openings.py`
(opportunity attacks; `Enemy.facing` is the last hand-to-hand opponent) and `game/readied.py` (readied actions, kept as an active spell
with a `trigger`).

### A turn in two halves

After a declared action `OpenTurnMixin.stays_open` (`game/open_turn.py`) looks for a bonus action of use. If there is one, the
turn is saved with its dice, an empty narrative and `untold` in its intent; the model is not called, and
`Encounter.untold` keeps what has to be told. The bonus action, the intent `end` or a skip closes the turn: the creatures
play, and the model gets everything in one request. Rows marked `untold` are left out of the history sent to the model and of the
journal, so they do not use up its window.

### Heroic Inspiration

`game/inspiration.py` offers the second roll at the places where a character's d20 is settled, and keeps the limits (one held, ten
actions between two awards). `game/merit.py` finds out who earned it: a background question about the players' last five free-text
actions, with a fixed JSON answer. An AI tool for it was measured first and dropped, because the model never used it.

## Phase IV: Multiplayer

### Why REST alone is insufficient

With request/response only, a player learns of another's damage or of the DM's reply only
by polling: slow, wasteful, and prone to showing different players different states. A
**WebSocket** per player lets the server push each change as it commits, show that a turn
is in progress, and track presence.

Commands remain REST (`submit_turn` and friends) so there is one validated, authenticated,
idempotent write path with ordinary status codes. WebSockets carry state outward.

### Synchronisation

```python
# backend/app/game/session_actor.py (condensed)
class SessionCoordinator:
    @asynccontextmanager
    async def slot(self, session_id):
        lane = self._lanes.setdefault(session_id, _Lane())
        if lane.pending >= MAX_PENDING_PER_SESSION:
            raise QueueFull
        lane.pending += 1
        try:
            async with lane.lock:      # FIFO: this is the per-session queue
                yield
        finally:
            ...                        # release the lane when idle
```

| Concern | Mechanism |
|---|---|
| Ordering | Turns **and** manual edits share the session's FIFO queue; sessions run independently |
| Atomicity | One transaction per change; a failed turn writes nothing |
| Lost updates | Row lock, plus a `version` check when a turn commits |
| Retries | `client_action_id` is unique per session |
| Missed or late messages | State messages carry a **full snapshot** with its `version`; clients ignore older ones, and a reconnect receives a fresh one |
| Slow consumers | Bounded per-socket buffer; overflow closes the socket and the client resynchronises |
| Authorization | Token sent as the first socket message (never in the URL); players change only their own character |

Event types: `snapshot`, `presence`, `turn_started`, `turn_draft`, `turn_finished`, `turn_failed`, `turn_clock`, `question`,
`chat`, `whisper`, `nudge`, `pong`.

### Client event handling

```javascript
// frontend/src/useGameSocket.ts (condensed)
useEffect(() => {
  const connect = () => {
    socket = new WebSocket(url);
    socket.onopen = () => socket.send(JSON.stringify({ type: "auth", token }));
    socket.onmessage = (e) => dispatch(JSON.parse(e.data));   // server data only
    socket.onclose = (e) => {
      if (e.code !== 4401) retry = setTimeout(connect, backoff);  // exponential backoff
    };
  };
  connect();
  return () => { disposed = true; socket.close(); };
}, [sessionId, token]);

// reducer: apply a snapshot only if it is not older than the current one
if (state.snapshot && action.state.version < state.snapshot.version) return state;
```

There are no optimistic updates: the screen shows only what the server has committed.

---

## Risks and scaling

| Risk or limit | Current handling | Next step |
|---|---|---|
| Small local models skip tools (observed: describing an enemy without spawning it) | Declared actions resolve without the model; the prompt orders tools first; invalid calls are rejected | Use a stronger model; add a host control to spawn enemies |
| Model latency (about 8-15 s per turn observed on a small local model) | Turn-in-progress indicator; other sessions unaffected | Stream narration |
| One API process | Locks and socket rooms are in memory | Redis, or Postgres advisory locks and `LISTEN/NOTIFY` |
| Trusted-network security model | Hashed bearer tokens, accounts, local-only game creation, input validation, optional HTTPS with a self-made certificate | A public certificate and a security review before any public exposure |
| Snapshot size grows with party and history | Capped at 50 turns and 6 players: about 66 KB of turns (1.3 KB each, measured) plus the sheets | Not worth deltas on a home network; compress first if it ever matters |
| Rules coverage | 12 classes, levels 1-5, their features with choices, 47 lasting spells with concentration, the other utility spells narrated, reactions the player decides | Movement, higher levels |
| Dice rerolls | Sets are stored per player | Accounts, so a player cannot rejoin for fresh rolls |

## Verification

Backend tests cover rules, provider adapters, the DM loop, and API and WebSocket behaviour
against real PostgreSQL (rollback on model failure, ownership, idempotency, concurrent
turns, migration/model parity). Frontend tests cover the socket hook, the character sheet
and action retries. The Claude adapter is tested with a stubbed client, and its request
shape was checked against the SDK through a mocked transport; it has **not** been
exercised against the live API.

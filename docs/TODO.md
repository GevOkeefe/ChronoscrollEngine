# Improvement to-do list

Source: code review of all functionality and UI (2026-12-14). Work through it top to
bottom, one step per session. Tick a box (`- [x]`) when the step is done, tested and the
README/BLUEPRINT are updated. Items marked *(verify)* are suspicions to confirm first.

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
- [ ] **Host "reply length" setting:** Short / Normal / Long, stored on the session, changing
      the prompt wording and the cap. Shown in the header next to the model picker. New
      migration plus `models.py`.
- [x] **Shorter history.** Replace the 600-character reply excerpts with a stored one-line
      summary per turn (built from the engine log plus the first sentence of the reply), and
      keep the full text only for the latest turn.
- [x] **Send the monster-spawn hint only when it can matter** (no fight running and the action
      suggests one), not on every turn.
- [ ] **Fewer extra model calls:** run the "story ledger" second question only when the reply
      matches the handover words *and* no game tool already changed items or gold; when the
      repeat check fires, retry with a shorter token cap and no history (already no history).
- [ ] **Prompt caching:** keep the system prompt and tool list byte-identical turn to turn and
      mark both as cacheable for Anthropic (`anthropic_provider.py` caches the system prompt
      only); move the volatile parts (state, action) after them.
- [ ] **Trim the game state:** omit languages, alignment and race of the non-acting characters
      (already partly done) and send enemies' ids and HP only; measure before and after.
- [ ] **Token meter for the host:** add the per-turn input/output tokens already logged to the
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
- [ ] **Server-tagged dice lines** (passed/failed) instead of the regex in `outcome()`.
- [x] **Hide the per-turn model id** (or show on hover).
- [ ] **Load earlier turns** (only the last 50 are sent: `SNAPSHOT_TURNS`).

## Step 3: Lobby and character creation

- [ ] **Recent games list** (only one `SEAT_KEY` is kept today), `?code=` invite links,
      busy state on Create and Join. `App.tsx`, `Lobby.tsx`.
- [ ] **Creator as a stepper:** Identity, Abilities, Choices, Equipment, Review; live sheet
      preview; "suggested for this class" preset; shop search and filter.
      `CharacterCreator.tsx`.

## Step 4: DM turn robustness

- [ ] **Cancel turn** (host) and **Retry** (player) for a stuck or failed DM turn.
- [ ] **`submit_turn` returns 202 at once;** the UI relies on the existing
      `turn_started` / `turn_finished` socket events. `routes.py`, `turn_manager.py`,
      `Adventure.tsx`.
- [ ] **Stream narration** over the socket (`turn_delta`). `ws.py`, `useGameSocket.ts`,
      `llm/*`.

## Step 5: Human DM tools

- [ ] Searchable monster picker with CR and HP (replace the free-text datalist).
- [ ] Inline ±HP on each monster row.
- [ ] Read-only view of any character's sheet for the DM.
- [ ] Whisper / secret message to one player.

## Step 6: Campaign memory

- [ ] **Rolling Journal** written by the server (summary, NPCs, quests, places), refreshed
      every N turns, sent with each DM prompt, shown to players. `game/dm.py`,
      `repository.py`, new migration and model.
- [ ] **Story export** (Markdown or text).

## Step 7: Rules

- [ ] **Ability Score Improvement** at level 4 in `LevelUp.tsx` and
      `rules/progression.py`. Check dndbeyond.com first (CLAUDE.md principle 5).

## Step 8: Pacing and polish

- [ ] Optional turn timer that auto-holds back; "nudge" the player whose turn it is.
- [ ] Browser notification or sound for "your turn".
- [ ] Share a free dice roll to the party chat.
- [ ] Larger touch targets on narrow screens; reader settings (text size, width, light
      theme).

## Step 9: Architecture and tests

- [ ] **Snapshot deltas** using the existing `version`; ETag on `/rules`.
- [ ] *(verify)* rate limits on `/dice/roll` and `/models`; do provider errors leak
      internal URLs?
- [ ] Optional TLS profile (Caddy) in `docker-compose.yml`.
- [ ] **Playwright smoke test** using the offline mock provider: create game, create
      character, take an action, fight, rest, loot.

## Code health (do alongside any step that touches the file)

- [ ] Split `Sidebar.tsx` (six components) into one file per component.
- [ ] Remove the duplicated `lookUpMonster` lambda in `App.tsx`.
- [ ] Extract the shared `select` helper used by `Adventure`, `DmPanel` and `Companions`.
- [ ] Fix the stray doc comment above `DmPicker` in `Sidebar.tsx`.

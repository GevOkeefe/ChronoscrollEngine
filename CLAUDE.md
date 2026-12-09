# CLAUDE.md

Guidance for working in this repository.

## Project

**Chronoscroll Engine**: a D&D companion with an AI Dungeon Master, playable alone or by up to six
players. Stack: React 19 + TypeScript (Vite) / FastAPI + SQLAlchemy async / PostgreSQL 16.
Docs: `README.md` (player-facing behaviour, accounts, class abilities, companions, loot) and
`docs/BLUEPRINT.md` (architecture write-up for a technical manager; the original brief was
phases I-IV: data model and API, single-player core, state/AI engine, multiplayer). When code and
BLUEPRINT disagree, the code is right; update the doc if you change what it describes.

## Core principles

1. **The server owns all dice, arithmetic and state.** The model only narrates and calls tools.
   Dice are rolled only in `rules/dice.py`. Declared actions (checks, attacks, spells, items) are
   resolved by the engine before the model is asked, so behaviour is the same with every model.
2. **`GameTurnManager` (`game/turn_manager.py`) is the single point of truth** for every change to
   game state. Routes validate and authorize, then delegate to it; they do not mutate state.
3. **No endpoint edits a character.** Abilities come from server rolls at creation; afterwards HP,
   items and gold change only through turns, rests, the ledger and the human DM's toolbox.
4. **Validate model output.** Tool arguments are checked and rejected when invalid; `referee.py`
   and `ledger.py` guard against invented items, creatures and money. Never trust model text.
5. **Game rules are 2014 SRD data in `backend/app/var/srd`** (plus a little 2024 equipment), levels
   1-5. For any mechanics question, check https://www.dndbeyond.com (the user's instruction) and keep
   simplifications documented in the README.

## Layout

```
backend/app/
  main.py               app factory; api/ routes.py (REST), ws.py (push-only socket), accounts.py
  models.py, schemas.py SQLAlchemy tables, Pydantic payloads;  alembic/versions/ 0001-0011 migrations
  game/                 turn_manager (orchestration), engine (deterministic resolution), dm (AI prompt,
                        tools, model loop), combat, abilities, companions, encounter, rest, loot,
                        ledger, referee, prose, repository (rows <-> state), session_actor (per-session
                        ordering + event fan-out)
  rules/                pure rules: dice, character, creation, data, origins, spells, equipment, items,
                        monsters, progression, resources, sheet, reference, catalog, srd
  llm/                  base (provider interface + registry), anthropic_provider, openai_compat
                        (LM Studio/Ollama/OpenRouter/OpenAI), mock (scripted offline DM)
  accounts.py, accounts_cli.py, request_log.py
backend/tests/          pytest; need real PostgreSQL (TEST_DATABASE_URL)
frontend/src/           App.tsx, api.ts, useGameSocket.ts, components/ (Lobby, CharacterCreator,
                        CharacterSheet, Adventure, Chat, Companions, LootPanel, DmPanel, LevelUp,
                        Reference, Account, Sidebar, Notifications); vitest + Testing Library
```

## Commands

```bash
cp .env.example .env                        # optional; every value is optional
docker compose up -d --build                # app at http://localhost:8080 (Linux only: host networking)
docker compose logs -f api
docker compose down                         # keep saved games;  down -v  DELETES them

docker compose run --rm --build tests       # backend tests (profile "test", uses db service)
cd frontend && npm test                     # vitest
cd frontend && npm run typecheck            # tsc --noEmit
cd frontend && npm run build                # typecheck + vite build
cd frontend && npm run dev                  # proxies /api (and ws) to 127.0.0.1:8000

docker compose exec api python -m app.accounts_cli USERNAME   # reset a password
```

The API container runs `alembic upgrade head` on start. Schema change = new migration in
`backend/alembic/versions/` **and** matching `models.py`; a test checks migration/model parity.

## Architecture constraints

- **One API worker only.** Turn ordering locks and WebSocket rooms live in process memory
  (`session_actor.py`). Scaling out needs Redis or Postgres advisory locks + `LISTEN/NOTIFY` first.
- **REST carries commands, the WebSocket carries state.** The socket is push-only (clients just
  authenticate and ping). The client updates its UI only from server snapshots, which carry a
  per-session `version`. Turns are idempotent via `client_action_id`.
- **Auth:** per-seat bearer token (`Authorization: Bearer`, only its SHA-256 is stored); optional
  account token in `X-Account-Token` (scrypt hashes, 90-day logins). Game creation is limited to the
  host computer unless `ALLOW_REMOTE_HOSTING`. Traffic is plain HTTP: trusted networks only.
- **The DM can be switched live** between AI (any provider/model) and a human (host or a player);
  while a human is DM the AI is never called and the server still rolls declared actions.
- **Party chat never reaches the DM** and its text stays out of the logs.
- **Prompt economy:** narration carries no dice or hit points; numbers live in the dice log.

## Conventions

- Python: type hints, async SQLAlchemy, Pydantic for all inbound data; rules code stays pure and
  testable with an injected RNG (`ScriptedRng` in `tests/conftest.py`).
- Frontend: TypeScript types mirror API payloads; the character sheet is read-only.
- Add or adjust tests with every behaviour change (`tests/test_*.py`, `*.test.ts(x)`).
- Anthropic adapter is tested with a stubbed client only; it has not been run against the live API.
- Markdown docs: clear headers and lists; code in fenced blocks with a language tag.
- Commits: one short line naming the features or fixes included (see `git log`).
- Never commit `.env` (ignored); `.env.example` documents every setting.

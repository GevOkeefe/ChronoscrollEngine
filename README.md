<p align="center"><img src="frontend/public/logo.svg" alt="Chronoscroll Engine logo" width="160"></p>

# Chronoscroll Engine

A Dungeons & Dragons companion with an AI Dungeon Master, playable alone or with up to six people.
You say what your character tries; the AI tells the story, and the server rolls every die, keeps every
hit point and applies the rules (mostly those of 2014) for levels 1 to 5. The AI can be a model on your own computer
(LM Studio, Ollama) or a service such as Claude, and a person can take its place at any time.

- **Fair dice:** the model never rolls or does the sums, and the server checks whatever it asks for.
- **Whole characters:** 12 classes with their features, lasting spells, magic items, companions and rests.
- **Real opponents:** 329 creatures that shoot, hide, cast, charm and ambush by themselves.
- **A memory:** a journal of people, places and quests, and a list of places to travel back to.
- **A shared table:** join codes, party chat, whispers, group decisions, and accounts to keep your characters.

React + TypeScript, FastAPI, PostgreSQL.

## Guide

What the game does and how to use it:

| Page | What it covers |
|---|---|
| [Playing together](docs/guide/playing.md) | Taking part in a game: actions, accounts, chat, the journal and the places you know. |
| [Characters](docs/guide/characters.md) | Creating a hero, what each class can do, companions, rests, levels and death. |
| [Fights](docs/guide/combat.md) | Turns, surprise, hiding, meetings on the road and ways out of a fight. |
| [Spells that last](docs/guide/spells.md) | The spells that change the dice, and what the server does with them. |
| [Items and loot](docs/guide/items.md) | Gear, magic items, potions, scrolls, curses, searching, and money from the story. |
| [Monsters](docs/guide/monsters.md) | How creatures fight, what their hits leave behind, and the powers and spells they use. |
| [The Dungeon Master](docs/guide/dungeon-master.md) | The AI as referee, a person in its place, and what the AI is sent. |
| [What is simplified](docs/guide/simplifications.md) | Where the game differs from the rulebook as a whole. Smaller differences stand with each feature. |

For developers: [architecture](docs/BLUEPRINT.md) and [open and finished work](docs/TODO.md).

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

## License

The code is released under the [MIT License](LICENSE), copyright 2026 Gevorg Arshakyan.

The game data in `backend/app/var/srd` is separate material: it comes from the System
Reference Document published by Wizards of the Coast under CC-BY-4.0 (SRD 5.1 and 5.2) and the
Open Gaming License 1.0a, and keeps its own notice in
[its README](backend/app/var/srd/README.md). Keep that notice with the data if you share the app.
This project is not affiliated with or endorsed by Wizards of the Coast.

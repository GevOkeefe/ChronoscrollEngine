# Playing together

Taking part in a game: actions, accounts, chat, the journal and the places you know. Back to the [README](../../README.md).

- [Playing](#playing)
- [Accounts: keeping your characters](#accounts-keeping-your-characters)
- [Party chat, join code and belongings](#party-chat-join-code-and-belongings)
- [The journal](#the-journal)
- [Where the party is](#where-the-party-is)
- [Notifications and suggestion limits](#notifications-and-suggestion-limits)
- [Removing a player](#removing-a-player)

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
switch on [HTTPS](../../README.md#https-for-friends-on-your-network). The app is not made for the open internet.

**Network trust:** the API believes the `X-Real-IP` header, which the bundled nginx
always overwrites, and listens only on `127.0.0.1`. That header decides who may start games
and who is rate-limited. If you run the API without nginx or behind another proxy, make that
proxy set it and never let clients reach port 8000 directly. The database also ships with a
well-known default password (`chronoscroll-local`) and listens on loopback only; set
`POSTGRES_PASSWORD` before the first start if other people use the computer.

**An account does not protect against losing the database** (for example
`docker compose down -v`). To copy it:
`docker compose exec -T db pg_dump -U chronoscroll -d chronoscroll > backup.sql`

## Party chat, join code and belongings

- **Party chat** is between players. The AI Dungeon Master never sees it (a human DM, who
  holds a seat, does). It works while the DM is thinking, and message text is left out of the server log. Messages are saved
  with the game; the latest 100 are shown. Each player can send 15 in 20 seconds.
- **New code** (host, under **Settings**) replaces the join code. The old one stops admitting people, and
  players already in the game stay.
- **Drop** beside an item throws it away for good, after you confirm. Your character
  must be conscious. In a fight worn things cannot be dropped.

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
turn, and the place decides who [crosses your path](combat.md#encounters-on-the-road), who [comes at night](characters.md#resting) and which
creatures the AI is offered for its own scenes.

- **When:** after an action in your own words or a check outside a fight, the AI model is asked in the background where
  the party is now. Nobody waits for the answer. If you act before it is there, it is dropped and the next question covers
  both turns (at most the last three). On a slow local model the line can therefore lag behind.
- **What the server accepts:** one of ten kinds (village or town, road, forest, underground, ruins, mountains, swamp,
  water, desert, snow), a short name, and how [light](combat.md#light-and-darkness) it is. If the kind changes but the name does not, the name is dropped. An unusable
  answer changes nothing.
- **Corrections:** the host can **Change** the kind and the light, but not type a name, so nobody can use it to invent facts. The check on
  things a player only claims to see does not trust it either. A human Dungeon Master sets name and kind freely.
- **Cost:** about 500 tokens for each question, counted in the token meter.
- **Not asked** during a fight, with the offline scripted DM, while a person is Dungeon Master, or when the host has switched
  the [journal](#the-journal) off. Without a person or the AI to keep it up to date, the line is hidden and nothing relies on it.

### The time of day

Beside the place stands the day and the time of day, for example "Day 2, dusk". The game counts it, and the AI is told it with every turn.

- **What takes time:** an action in the story 10 minutes, a short rest 1 hour, a long rest 8 hours, a trip its hours. A fight takes none.
- **The story can move it on:** if the AI tells that night falls, the question about the place reports it, and the clock moves forward to that
  time of day. It never goes back. The host, or a human Dungeon Master, can set it with **Change**.
- **Light:** after a rest or a trip, places outdoors are light or dark by the clock.
- Every game starts at eight in the morning of day 1, also those begun before there was a clock.

### Known places and travel

The panel **Known places** lists the places with a name where the party has been, the latest first, up to twelve. "A forest
trail" is no name and stays out. The host can remove an entry; nobody can type one in, so the list invents nothing.

- **Travel** is a decision of the whole party, like a rest: one player suggests it, everybody agrees, or the host starts
  without waiting. Whoever suggested it, or the host, can call it off.
- **Not** during a fight, while somebody is dying, or when nobody is on their feet.
- **The server plays the trip** and sets the new place; the AI only tells it. Spells that last minutes end, and so does
  sneaking. Nobody regains hit points.
- **How long:** when the party first reaches a place with a name, the same question asks how long the way was. The server turns the answer
  into 1 to 72 hours on foot (a day on the road counts ten) and guesses by the country if there is none. A trip takes the shortest way over the
  known roads, and the hours stand beside each place. The host can correct them on the map.
- **Above eight hours** the party camps on the way. That takes time but is not a rest, and nobody regains anything.
- **On the way** the trip counts as three travelling actions for [encounters on the road](combat.md#encounters-on-the-road): one in the
  country around the old place, one on the open road, one around the new place. Up to one hour there is a single roll; above six hours there
  is one more for every four, six at most. In a simulation creatures came on one trip of about three hours in 6
  to 7 with Sometimes, and in 4 to 6 with Often. A fight stops the trip there; suggest it again afterwards.
- **Between two places among people**, such as an inn and a temple, nobody comes: they are often in the same town, and the
  game cannot tell. Without an answer about the way they count as one hour apart.
- **Teleport** appears beside a place if you wear a charged [Helm of Teleportation](items.md#flying-and-teleporting). All have to agree here too.
- **With a human Dungeon Master** players do not travel by button. The Dungeon Master presses **Go here** instead and keeps the list.

### The map

With two known places a small map stands above the list; press it for the large one. Each place has a symbol for its kind, the numbers are hours
on foot, and a ring marks where you are. Choose a place to travel there, or use the list: both do the same. A place keeps its spot for good. The server
places it by the hours from the place before, in no particular direction, because the story seldom names one.

Small models are right about nine times in ten: in 32 test scenes gemma-4-e4b got 30 kinds right. Its usual slip
is a crypt that it calls "underground". In 22 scenes it got every distance and time of day right.

## Notifications and suggestion limits

A banner (and a mark in the browser tab title) tells you when a rest or escape has been
suggested and needs your answer, and when it is your turn. A player can make one
suggestion every 30 seconds and at most five in ten minutes, and a game at most twelve
(`PROPOSAL_COOLDOWN_SECONDS` in `.env`; 0 turns the limits off). Only the proposer or
the host can call a suggestion off.

## Removing a player

The host has a **Remove** button beside each other player in the Party panel. The player
is disconnected at once, their character leaves the party, any pending rest or escape
decision is cancelled, and **the join code changes** so they cannot walk back in. Past
turns stay in the story. Removal cannot be undone. It takes effect even while the DM is
replying; a turn that player had in progress is discarded.

Without accounts, someone who is given the new code can join again as a new player.

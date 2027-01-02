# The Dungeon Master

The AI as referee, a person in its place, and what the AI is sent. Back to the [README](../../README.md).

- [How the Dungeon Master judges](#how-the-dungeon-master-judges)
- [A human Dungeon Master](#a-human-dungeon-master)
- [Prompt size](#prompt-size)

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

- **When the words are not enough:** if the reply names a creature, nameless figures or a thing that could come alive, and the check
  above found nothing, the model is asked one short question: does something here threaten the party, and what? The server believes it only
  if the words it quotes stand in the reply and the creature exists. It costs half a second to two seconds on a small local model, and up to
  five if something attacks. Ordinary replies are not asked about.
- **Too few:** if the reply tells of three ghouls and only one joined, the missing ones are added, as far as the
  limit above allows. If it does not allow them all, the story says that the others hang back.
- **Things that come alive:** a statue, a suit of armor, a sword, a chest or a tree that comes alive or attacks in the reply
  joins as a gargoyle, animated armor, flying sword, mimic or awakened tree. Saying so yourself does not wake it. Gargoyles,
  mimics and animated armor are too strong for a single hero of level 1, so none joins there.
- The checks of words read English replies only.

**Inspiration:** a model that is telling a story does not think of rewarding players (none of three clear cases in a test). So it is
asked separately, after every five actions in the players' own words: which one stands out, and what kind is it? The server decides what that is worth.
With gemma-4-e4b, 7 of 7 deserving actions were found and none of 13 ordinary groups was rewarded, in about 1.5 seconds each.
The question runs in the background, so nobody waits for it.

**Story text:** the narration carries no dice, damage or hit points; the numbers stay in the dice
log above each reply. What the server adds to the story says it in words: somebody "is hurt", or "is badly hurt" with half
of their hit points or less. If the model copies such numbers into its reply, that part of the sentence is cut.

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
  take items and gold, set conditions, add companions and give [inspiration](characters.md#heroic-inspiration).
  Tick **Lying in wait** to let new monsters [ambush](combat.md#ambush-and-surprise) the party; otherwise they never do.
  During a fight, creatures [hide](combat.md#hiding-and-searching) by themselves; you can still harm one nobody sees.
- **The place:** **Change** above the story sets [where the party is](playing.md#where-the-party-is): name, kind and light.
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
- **Reactions:** if a monster's turn makes a player decide, your button waits with everyone until they answer, 20 seconds at most.
- **Rests, loot searches, summoning and escapes** work as before; the game writes a short
  plain account, and the DM can add to it.

Removing the DM from the game, or choosing **AI**, gives the game back to the AI. Actions
still unanswered then stay unanswered.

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

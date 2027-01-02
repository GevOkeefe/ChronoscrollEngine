import asyncio
import os
from pathlib import Path

import pytest

from app.llm.base import JsonReply, ModelInfo, Step
from app.rules.creation import spell_options
from app.rules.data import ABILITIES, CLASSES, SKILLS, SUBCLASSES, max_spell_level
from app.rules.origins import BACKGROUNDS, FEATS, LANGUAGES, RACES, SECRET_LANGUAGES
from app.rules.spells import SPELLS
from app.rules.equipment import SHOP

ROOT = Path(__file__).resolve().parent.parent


class ScriptedRng:
    """Returns queued values, then a fixed fallback (clamped to the die)."""

    def __init__(self, *values: int, fallback: int = 10):
        self.values = list(values)
        self.fallback = fallback

    def randint(self, a: int, b: int) -> int:
        value = self.values.pop(0) if self.values else self.fallback
        return max(a, min(b, value))


class Answers:
    """Stands in for the players: gives these answers in turn, then "no"."""

    waited = 0.0

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.questions: list = []

    def put(self, question) -> str:
        self.questions.append(question)
        return self.answers.pop(0) if self.answers else "no"


# Subclasses without numeric combat bonuses, so test arithmetic stays simple.
PLAIN_SUBCLASS = {"fighter": "bulwark", "wizard": "warding", "cleric": "tides"}


def auto_choices(
    class_name="fighter", level=1, race="human", subrace="heartlander",
    background="soldier", subclass=None, **overrides,
) -> dict:
    """A complete, valid set of creation choices."""
    rules = CLASSES[class_name]
    subclass = subclass or PLAIN_SUBCLASS.get(class_name) or next(
        s.key for s in SUBCLASSES.values() if s.class_name == class_name)
    origin, line, past = RACES[race], RACES[race].subraces[subrace], BACKGROUNDS[background]
    granted = {*origin.skills, *line.skills, *past.skills, *SUBCLASSES[subclass].skills}
    automatic = {*origin.languages, *line.languages, *rules.languages}
    extra = origin.extra_languages + line.extra_languages + past.extra_languages
    cantrips, levelled = spell_options(rules, level, SUBCLASSES[subclass])
    cantrip_count = rules.cantrips[level - 1] if rules.caster else 0
    spell_count = rules.prepared[level - 1] if rules.caster else 0
    weapons = [i.key for i in SHOP.values()
               if i.item_type == "weapon" and rules.is_proficient(i.properties)]
    chosen_skills = [s for s in rules.skill_options if s not in granted][:rules.skill_count]
    chosen_spells = [*cantrips[:cantrip_count], *levelled[:spell_count]]
    feat = FEATS[past.feat]
    taken = {*chosen_spells, *SUBCLASSES[subclass].known_spells(
        level, max_spell_level(rules.caster, level))}
    feat_list = [s for s in SPELLS.values()
                 if feat.spell_list in s.classes and s.key not in taken]
    return {
        "feat_skills": [s for s in SKILLS
                        if s not in granted and s not in chosen_skills][:feat.skill_picks],
        "feat_spells": [
            *[s.key for s in feat_list if s.level == 0][:feat.cantrips],
            *[s.key for s in feat_list if s.level == 1][:feat.level_one_spells],
        ],
        "feat_ability": "wis" if feat.spell_list else "",
        "class_name": class_name, "subclass": subclass, "level": level, "race": race,
        "subrace": subrace, "background": background, "alignment": "neutral_good",
        "roll_set": 0, "assignment": {a: i for i, a in enumerate(ABILITIES)},
        "skills": [s for s in rules.skill_options if s not in granted][:rules.skill_count],
        "languages": [k for k in LANGUAGES
                      if k not in automatic and k not in SECRET_LANGUAGES][:extra],
        "masteries": weapons[:rules.mastery_count],
        "spells": [*cantrips[:cantrip_count], *levelled[:spell_count]],
        "purchases": [], **overrides,
    }


class FakeProvider:
    """A provider whose replies each test scripts."""

    id = "fake"
    label = "Fake"

    def __init__(self):
        self.script: list = [Step(text="Nothing happens.")]
        self.delay = 0.0
        self.pieces = 0.0  # seconds between the words of a streamed reply; 0 sends it whole
        self.running = 0
        self.max_running = 0
        self.prompts: list[str] = []
        self.caps: list[int | None] = []  # the max_tokens each conversation asked for
        self.results: list = []
        self.ledger: list | Exception = []  # entries the bookkeeping question returns
        self.ledger_questions: list[str] = []
        # The journal's answer: a dict, an exception, or a list of them used in turn.
        self.journal: dict | Exception | list = {
            "summary": "", "people": [], "places": [], "quests": []}
        self.journal_questions: list[str] = []
        self.journal_delay = 0.0
        # Where the party is: a dict, an exception, or a list of them used in turn. This one
        # is no answer, so nothing comes of it.
        self.place: dict | Exception | list = {}
        self.place_questions: list[str] = []
        self.place_delay = 0.0
        self.merit: dict | Exception = {"moment": "", "merit": "ordinary", "who": ""}
        self.merit_questions: list[str] = []
        self.foes: list | Exception = []  # what threatens the party, when it is asked
        self.foes_questions: list[str] = []

    async def list_models(self):
        return [ModelInfo("one", "One"), ModelInfo("two", "Two")]

    async def read_json(self, model, system, turns, schema):
        if "summary" in schema["properties"]:
            self.journal_questions.append(turns[-1][1])
            await asyncio.sleep(self.journal_delay)
            answer = self.journal.pop(0) if isinstance(self.journal, list) else self.journal
            if isinstance(answer, Exception):
                raise answer
            return JsonReply(answer, 700, 90)
        if "merit" in schema["properties"]:
            self.merit_questions.append(turns[-1][1])
            if isinstance(self.merit, Exception):
                raise self.merit
            return JsonReply(self.merit)
        if "kind" in schema["properties"]:
            self.place_questions.append(turns[-1][1])
            await asyncio.sleep(self.place_delay)
            answer = self.place.pop(0) if isinstance(self.place, list) else self.place
            if isinstance(answer, Exception):
                raise answer
            return JsonReply(answer)
        if "foes" in schema["properties"]:
            self.foes_questions.append(turns[-1][1])
            if isinstance(self.foes, Exception):
                raise self.foes
            return JsonReply({"foes": self.foes})
        self.ledger_questions.append(turns[-1][1])
        if isinstance(self.ledger, Exception):
            raise self.ledger
        return JsonReply({"entries": self.ledger})

    def start(self, model, system, user, tools, *, max_tokens=None):
        self.prompts.append(user)
        self.caps.append(max_tokens)
        return _FakeConversation(self, list(self.script))

    async def aclose(self):
        return None


class _FakeConversation:
    def __init__(self, provider: FakeProvider, script: list):
        self.provider = provider
        self.script = script

    async def step(self, allow_tools: bool = True, on_text=None):
        provider = self.provider
        provider.running += 1
        provider.max_running = max(provider.max_running, provider.running)
        try:
            await asyncio.sleep(provider.delay)
            item = self.script.pop(0) if self.script else Step(text="The end.")
            if on_text and isinstance(item, Step) and provider.pieces:
                words = item.text.split(" ")
                for end in range(1, len(words) + 1):
                    on_text(" ".join(words[:end]))
                    await asyncio.sleep(provider.pieces)
            if isinstance(item, Exception):
                raise item
            return item
        finally:
            provider.running -= 1

    def add_tool_results(self, results):
        self.provider.results.extend(results)


@pytest.fixture(scope="session")
def database_url() -> str:
    """A freshly migrated test database. Skips if no server is configured."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    name = url.rsplit("/", 1)[1]
    if not name.endswith("_test"):
        pytest.fail("Refusing to wipe a database whose name does not end in _test")

    import asyncpg
    from alembic import command
    from alembic.config import Config

    async def recreate() -> None:
        admin = url.replace("+asyncpg", "").rsplit("/", 1)[0] + "/postgres"
        connection = await asyncpg.connect(admin)
        try:
            await connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            await connection.execute(f'CREATE DATABASE "{name}"')
        finally:
            await connection.close()

    asyncio.run(recreate())
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    return url

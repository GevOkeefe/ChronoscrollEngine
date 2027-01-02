"""Turns the engine's dice log into sentences that belong in the story.

The log keeps every number; the story gets only what happened.
"""

import re

# Only lines that are nothing but bookkeeping; a killing blow also mentions XP.
_SKIPPED = re.compile(
    r"initiative| is still out of sight$|^Each party member gains \d+ XP$|^Savage Attacker:"
    r"|^Colossus Slayer:|^\w+ Spell \(\d+ sorcery"
    r"|^The last charge of |^The spell can affect \d+ hit points|^Mirror Image: d20|^(?:int|wis|cha) check vs DC", re.IGNORECASE
)
_REWRITES = tuple((re.compile(pattern), replacement) for pattern, replacement in (
    (r" \(id [\w-]+\)", ""),
    (r" \((?:helpless|[a-z ]+ [+-]\d+)\)", ""),
    (r"^(.+) has \d+ temporary HP$", r"\1 is bolstered"),
    (r"joins the encounter", "joins the fight"),
    (r"\. Each party member gains \d+ XP", ""),
    # Attacks: "A attacks B (Bite): <dice> vs AC 13, hit. B takes ..."
    (r"( attacks [^:]+?)(?: \([^()]*\))?: [^.]*? vs AC \d+, miss$", r"\1 and misses"),
    (r"( attacks [^:]+?)(?: \([^()]*\))?: [^.]*? vs AC \d+, (critical hit|hit)\b",
     r"\1 and lands a \2"),
    (r"^The swing cleaves (?:toward|into) ([^:]+): [^.]*? vs AC \d+, miss$",
     r"The swing misses \1"),
    (r"^(The swing cleaves into [^:]+): [^.]*? vs AC \d+", r"\1"),
    (r"^(?:\d*d\d+ )?[^.]*? vs AC \d+, (hits|misses)", r"The spell \1"),
    # Harm that lasts, without its numbers.
    (r"'s maximum HP falls by \d+$", " feels life itself drain away"),
    (r"'s Strength falls by \d+$", " feels strength drain away"),
    (r"^The (.+) lowers (.+)'s maximum HP by \d+$", r"The \1 eats deeper into \2"),
    (r" medicine check to stanch the wound vs DC \d+: .*?, success", " binds the wound"),
    (r" medicine check to stanch the wound vs DC \d+: .*?, failure", " cannot stop the blood"),
    (r"^Infernal wound: ", "The wound bleeds: "),
    # Class features.
    # Sneaking and ambushes.
    (r" is sneaking already: .*$", " keeps sneaking"),
    (r" taken by surprise \(.*$", " taken by surprise"),
    (r" noticed the party coming \(.*$", " noticed the party coming"),
    (r"^(An ambush by .+?): stealth .* vs passive perception, ", r"\1, "),
    (r": \d+ more damage$", ""),
    (r" (slips away|turns invisible): stealth .*, out of sight$", r" \1, out of sight"),
    (r" (tries to slip away|turns invisible): stealth .*, noticed and still there$",
     r" \1, but is noticed"),
    (r" \(passive perception \d+ to notice\)", ""),
    (r" tries to hide: .*, success$", " slips out of sight"),
    (r" tries to hide: .*, failure$", " looks for a place to hide and is seen"),
    (r"^Stunning Strike: (.+?) con save .*, success$", r"\1 shakes off the stunning blow"),
    (r"^Stunning Strike: (.+?) con save .*, failure: it is stunned$", r"\1 is stunned"),
    (r" (keeps its footing|is knocked down) \(dex save .*$", r" \1"),
    (r"( mocks [^:]+): \d+ off its attack$", r"\1"),
    (r" deflects the missile: \d+ less damage$", " deflects the missile"),
    (r" rolls with the blow: half damage$", " rolls with the blow"),
    (r" is exhausted \(level \d\)$", " is exhausted"),
    (r" shines with holy light \(\+\d+ to hit\)$", " shines with holy light"),
    (r" is caught in the web$", " is caught in a web"),
    # Saving throws and checks.
    (r"^(.+?) \w+ save \d+ vs DC \d+: success", r"\1 partly escapes it"),
    (r"^(.+?) \w+ save \d+ vs DC \d+: failure", r"\1 is caught by it"),
    (r"^(.+?) (?:str|dex|con|int|wis|cha) save vs DC \d+: .*, success$", r"\1 resists"),
    (r"^(.+?) (?:str|dex|con|int|wis|cha) save vs DC \d+: .*, failure$",
     r"\1 fails to resist"),
    (r"^(.+?) \w+ check to read the scroll vs DC \d+: .*, success$", r"\1 makes out the script"),
    (r"^(.+?) \w+ check to read the scroll vs DC \d+: .*, failure$",
     r"\1 cannot make out the script"),
    (r"^(.+?) \w+ check to copy the spell vs DC \d+: .*, success$", r"\1 follows every sign"),
    (r"^(.+?) \w+ check to copy the spell vs DC \d+: .*, failure$", r"\1 loses the thread"),
    (r" spends \d+ gp on fine ink", " mixes fine ink"),
    (r" is reduced: \d+ less damage", " strikes with a smaller weapon"),
    (r" \((Spell Scroll \([^()]+\))\)", " from a scroll"),
    (r"^(.+?) \w+ check to break free vs DC \d+: .*, success$", r"\1 struggles hard"),
    (r"^(.+?) \w+ check to break free vs DC \d+: .*, failure$", r"\1 struggles in vain"),
    (r"^(.+?) (\w+)((?: check| saving throw)?) vs DC \d+: .*, success$",
     r"\1's \2\3 succeeds"),
    (r"^(.+?) (\w+)((?: check| saving throw)?) vs DC \d+: .*, failure$",
     r"\1's \2\3 fails"),
    (r"^(.+?) \w+ to get away vs DC \d+: .*, clear$", r"\1 gets clear"),
    (r"^(.+?) \w+ to get away vs DC \d+: .*, caught$", r"\1 is caught"),
    (r"^(.+?) perception vs DC \d+: .*, (hears them coming|notices nothing)$", r"\1 \2"),
    (r"^(.+?) (\w+) (check|saving throw): .*$", r"\1 makes a \2 \3"),
    (r"^(?:Death save|Hit die) \d+(?: [+-]\d+)?: ", ""),
    (r": \d+ successes, \d+ failures \((\w+)\)", r" is \1"),
    (r" \(\d+/\d+ HP\)", ""),
    # Magic items: "casts Fireball (Wand of Fireballs, 2 charges)".
    (r" \(([^()]+(?:\([^()]*\))?), \d+ charges?\)", r" with \1"),
    (r" regains \d+ charges? \(\d+/\d+\)", " glows with new power"),
    (r" \(\d+ of \d+ charges left\)", ""),
    (r"(casts Shield \([^)]*\)): AC \d+$", r"\1"),
    (r"([Ii]mage\b.*? bursts), \d+ left", r"\1"),
    (r" and has \d+/\d+ HP", " and is still standing"),
    (r" \(\d+ vs DC \d+\)", ""),
))


def tell(lines: list[str]) -> str:
    """The lines as one paragraph of plain sentences."""
    sentences = []
    for line in lines:
        if _SKIPPED.search(line):
            continue
        for pattern, replacement in _REWRITES:
            line = pattern.sub(replacement, line)
        sentences.append(f"{line.rstrip('.')}.")
    return " ".join(sentences)

"""Match English vocabulary answers only against earlier visible reading material."""
from __future__ import annotations

import re
from dataclasses import dataclass

_STOP = set("""
a an the and or but so if because when as than that what which who whose whom where why how
this these those there here then very too also just not no yes all some any each every other
i me my mine myself we our ours us you your yours he him his she her hers it its they them their theirs
is am are was were be been being do does did done doing have has had having can could may might must
shall should will would to of for by in on at from into with without out about up down over under
before after during between through until while more most much many such only
""".split())
_FAMILIES = """
go goes went gone going
see saw seen
write wrote written writing writer
give gave given giving
take took taken taking
come came coming
get got gotten getting
buy bought
bring brought
think thought
teach taught teacher
learn learnt
make made making
run ran running runner
read reader
eat ate eaten
drink drank drunk
speak spoke spoken speaker
swim swam swum swimming swimmer
sing sang sung singer
begin began begun beginning
find found
leave left leaving
feel felt
meet met
keep kept
tell told
say said
send sent
build built building
know knew known knowledge
ride rode ridden riding
drive drove driven driving driver
choose chose chosen choice
wear wore worn
draw drew drawn
fly flew flown
grow grew grown
break broke broken
fall fell fallen
lose lost losing
sit sat sitting
stand stood
sleep slept
hear heard
sell sold
spend spent
pay paid
put putting
good better best
bad worse worst
far farther farthest further furthest
care careful carefully careless carelessly caring
help helpful helpless
friend friendly friendship
happy happily happiness unhappy
beauty beautiful beautifully
success succeed successful successfully
decide decision
invite invitation
collect collection
act action active activity
use useful useless using
danger dangerous
interest interesting interested
""".strip().splitlines()
_ROOT = {word: row.split()[0] for row in _FAMILIES for word in row.split()}


def roots(word: str) -> set[str]:
    """Candidate lemmas, retaining silent-e and doubled-consonant alternatives."""
    word = word.lower()
    if word in _STOP or len(word) < 2:
        return set()
    if word in _ROOT:
        return {_ROOT[word]}
    bases = {word}
    if word.endswith("s") and not word.endswith(("ss", "us", "is")):
        bases.add(word[:-1])
    if word.endswith(("ches", "shes", "xes", "zes", "sses", "oes")):
        bases.add(word[:-2])
    if word.endswith(("ies", "ied", "ier", "iest", "ily", "iness")):
        bases.add(re.sub(r"i(?:es|ed|er|est|ly|ness)$", "y", word))
    for suffix in ("ed", "ing", "er", "est", "ly", "ness", "ful", "less"):
        if word.endswith(suffix) and len(word) >= len(suffix) + 3:
            base = word[:-len(suffix)]
            bases.add(base)
            if suffix in ("ed", "ing", "er", "est"):
                bases.add(base + "e")
                if base[-1] == base[-2] and base[-1] not in "lsz":
                    bases.add(base[:-1])
            break
    return {_ROOT.get(b, b) for b in bases if b not in _STOP and len(b) >= 2}


@dataclass(frozen=True)
class Leak:
    number: int
    question: str
    group: str
    target: str
    source: str
    title: str


def vocabulary_leaks(doc: dict, prior: str = "") -> list[Leak]:
    if (doc.get("meta") or {}).get("subject_id") != "english":
        return []
    index = {}

    def remember(text, title):
        for word in re.findall(r"[a-zA-Z]+", text or ""):
            for key in roots(word):
                index.setdefault(key, (word.lower(), title))

    remember(prior, "前文")
    hits = []
    number = 0
    for section in doc.get("sections", []):
        kind = section.get("section_type")
        title = section.get("title") or kind or ""
        reading = kind in {"reading", "task_reading", "cloze"} or re.search("阅读|完形", title)
        vocabulary = kind in {"word_bank", "fill", "spelling", "vocabulary"} or re.search("拼写|选词|词汇", title)
        for group in section.get("groups", []):
            if reading:
                remember(group.get("passage_body"), title)
            for q in group.get("questions", []):
                number += 1
                if reading or not vocabulary:
                    continue
                for answer in q.get("answers", []):
                    for target in re.findall(r"[a-zA-Z]+", str(answer).lower()):
                        match = next((index[k] for k in sorted(roots(target)) if k in index), None)
                        if match:
                            hits.append(Leak(number, q.get("id", ""), group.get("id", ""), target, *match))
    return hits

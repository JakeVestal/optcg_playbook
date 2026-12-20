#!/usr/bin/env python3
"""Effect parser for Deck Lab: data/cards.csv -> data/card_effects.json (nightly, after update_cards.py).

For each base card (variants _pN / _rN collapsed onto the base id, like index.html) it writes an
"ability IR": the card text split into abilities by its bracketed timing markers, and each ability's
gates, conditions, costs and effects, with the resource tokens the ability produces and consumes.
Those tokens are what scripts/build_edges.py joins into interaction edges.

Rules (see PROJECT_GUIDE.md §18):
  * Never invent text. Every parsed clause keeps its exact source span (`q` = the text, `at` =
    [start, end] in the card's effect or trigger field, `f` = "e" or "t"), so the page can quote it.
  * Don't guess. A phrase no pattern classifies goes to the card's `unparsed` list with its text,
    and lowers the card's `conf` (the share of its text that was classified).
  * The grammar is data: PATTERNS below is an ordered list of regexes over normalized text. A new
    phrasing means a new pattern, not a new code path.

How it works:
  1. normalize(): a same-length copy of the text (unicode minus -> "-", "K.O." -> "K_O_", dots and
     colons inside [names] / {types} masked, parentheses (reminder text) blanked). Same length means
     every match's offsets are offsets in the original text.
  2. split_abilities(): bracketed markers at an ability start ([On Play], [DON!! x1], [Blocker] ...)
     open a new ability; text before the first marker is a constant ("static") ability.
  3. Each ability body is split at its top-level ":" into costs and effects. Every pattern is run
     over each section; matches are kept by pattern priority (list order), then length, without
     overlaps. What no pattern covers, minus glue words, is `unparsed`.

Run: python3 scripts/parse_effects.py   (prints coverage and the 20 most common unparsed phrases)
"""
import collections, csv, datetime, json, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CARDS_CSV = ROOT / "data" / "cards.csv"
OUT = ROOT / "data" / "card_effects.json"
MIN_KEEP_RATIO = 0.95       # refuse to write if we'd emit fewer than 95% of the CSV's base cards (or of the last file)
IR_VERSION = 1

VARIANT = re.compile(r"_[pr]\d+$")

# ---------------------------------------------------------------- vocabulary

TIMINGS = {
    "On Play": "on_play", "When Attacking": "when_attacking", "Activate: Main": "activate_main",
    "Main": "main", "Counter": "counter", "Trigger": "trigger", "On K.O.": "on_ko", "On Block": "on_block",
    "End of Your Turn": "end_of_your_turn", "End of Your Opponent's Turn": "end_of_opp_turn",
    "Your Turn": "your_turn", "Opponent's Turn": "opp_turn", "On Your Opponent's Attack": "on_opp_attack",
}
KEYWORDS = {"Blocker": "Blocker", "Rush": "Rush", "Rush: Character": "Rush: Character",
            "Double Attack": "Double Attack", "Banish": "Banish", "Unblockable": "Unblockable"}
_MARKERS = sorted(list(TIMINGS) + list(KEYWORDS) + ["Once Per Turn"], key=len, reverse=True)
# markers as they look after normalize() (":" and "." inside brackets are masked to "_")
_MASKED = {re.sub(r"[.:]", "_", k): k for k in _MARKERS}
MARKER_RE = re.compile(r"\[(" + "|".join(re.escape(k) for k in _MASKED) + r"|DON!! x\d+)\]")

# Resource tokens: what an ability produces / consumes. scripts/build_edges.py joins a producer's
# token to a consumer's token of the same name (respecting the filters carried on each).
TOKENS = {
    "opp_char_rested": "an opponent's Character is rested (by your effect)",
    "opp_char_removed": "an opponent's Character leaves the field (K.O., returned to hand, bottom of deck)",
    "opp_power_down": "an opponent's card loses power",
    "opp_cost_down": "an opponent's Character's cost goes down",
    "opp_hand_down": "your opponent trashes cards from their hand",
    "opp_life_down": "your opponent loses a Life card by your effect",
    "own_char_active": "your Character is set active (restand)",
    "own_rest_cost": "a cost that rests one of your Characters (or this card)",
    "own_don_active": "your DON!! cards are set active",
    "don_given": "a DON!! card is given to your Leader or Character",
    "don_added": "a DON!! card is added from your DON!! deck",
    "don_returned": "DON!! cards on your field go back to your DON!! deck (DON!! -N)",
    "don_count": "a condition on how many DON!! cards you have",
    "cards_in_hand": "cards are added to your hand (draw, search, return)",
    "hand_fodder": "a cost or effect that trashes cards from your hand",
    "hand_size": "a condition on your hand size",
    "cards_in_trash": "cards go to your trash (trash costs, milling)",
    "trash_count": "a condition on, or use of, the cards in your trash",
    "life_plus": "you add a card to your Life",
    "life_minus": "your Life goes down by your own effect or cost",
    "life_low": "a condition that needs few Life cards",
    "life_high": "a condition that needs many Life cards",
    "own_char_count": "a condition on how many Characters (of a type) you have",
    "own_char_on_field": "your Character on the field (a body)",
    "free_play": "plays a card for free (from hand, trash, deck or Life)",
    "keyword_granted": "a keyword (Rush, Blocker, Double Attack, Banish, Unblockable) is granted",
    "cost_reduction": "the cost of cards you play goes down",
    "searched": "a card is looked for and added to hand",
    "own_char_returned": "your Character is returned to your hand (re-use On Play)",
    "own_char_ko": "your own Character is K.O.'d (by your cost or effect)",
    "event_played": "an Event is activated",
    "trigger_card": "a card with [Trigger]",
}

COLORS = ("red", "green", "blue", "purple", "black", "yellow")

# ---------------------------------------------------------------- normalization

def normalize(s):
    """A same-length working copy. Offsets in it are offsets in s."""
    w = list(s.replace("\u2212", "-").replace("\u2013", "-").replace("\uff0d", "-")
             .replace("\uff1c", "<").replace("\uff1e", ">").replace("\u2019", "'")
             .replace("\u3010", "[").replace("\u3011", "]"))
    txt = "".join(w)
    for m in re.finditer(r"K\.O\.", txt):
        w[m.start() + 1] = "_"; w[m.start() + 3] = "_"
    for m in re.finditer(r"\b(?:Dr|Mr|Ms|Mrs|St|No|vs)\.(?= )", txt):
        w[m.end() - 1] = "_"
    for m in re.finditer(r"\[[^\]]*\]|\{[^}]*\}", txt):          # dots / colons inside names and types
        for i in range(m.start(), m.end()):
            if w[i] in ".:;,":
                w[i] = "_"
    return "".join(w)


def paren_spans(w):
    """Top-level (...) spans: reminder text."""
    out, depth, start = [], 0, None
    for i, ch in enumerate(w):
        if ch == "(":
            if depth == 0:
                start = i
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0:
                out.append((start, i + 1))
    return out

# ---------------------------------------------------------------- target filters

TYPE_RE = re.compile(r"\{([^}]+)\}")
NAME_RE = re.compile(r"\[([^\]]+)\]")
ATTR_RE = re.compile(r"[<＜](Slash|Strike|Ranged|Special|Wisdom)[>＞]")   # the CSV has both bracket forms


def parse_filter(orig, w):
    """A target phrase -> filter dict. `orig` and `w` are the same slice of original / working text."""
    f = {}
    lw = w.lower()
    # "Stage cards or {Water Seven} type cards": two alternatives, either one qualifies
    # also "<Slash> attribute card or green Event" (the right side names its own card kind),
    # "X or up to 1 of your Y" (each side has its own quantifier), and "[Name] or up to 1 card with …" /
    # "… type including "X" or [Name]" (a name OR'd with a described card)
    alt = re.match(r"(.*?\bcards?) or (.*\b(?:cards?|Characters?|Events?|Stages?)\b.*)$", w)
    if alt and re.search(r"\bup to\b", w[alt.end(1):]) and not re.match(r"up to\b", w[alt.start(2):], re.I):
        alt = None
    if not alt:
        alt = (re.match(r"(.*?) or (up to \d+\b.*)$", w, re.I) or re.match(r'(.*?") or (\[[^\]]+\])$', w)
               or re.match(r"(.*?\]) or ((?:up to \d+ |an? )?cards?\b.*)$", w))
    if alt:
        f["any"] = [parse_filter(orig[:alt.end(1)], w[:alt.end(1)]), parse_filter(orig[alt.start(2):], w[alt.start(2):])]
        # "{Cross Guild} type Character card or Character card with … with a cost of 5 or less": with no
        # quantifier of its own on the right, a trailing cost/power limit covers both sides
        if not re.match(r"up to\b|\[", w[alt.start(2):], re.I):
            for k in ("cost_max", "cost_min", "power_max", "power_min"):
                if k in f["any"][1] and not any(x in f["any"][0] for x in ("cost_max", "cost_min", "power_max", "power_min")):
                    f["any"][0][k] = f["any"][1][k]
        for k in ("upto", "owner", "all"):
            if k in f["any"][0]:
                f[k] = f["any"][0][k]
        return f
    m = re.search(r"\bup to (\d+)", lw)
    if m:
        f["upto"] = int(m.group(1))
    elif re.search(r"\ball (?:of )?", lw):
        f["all"] = True
    if re.search(r"opponent's|their\b", lw):
        f["owner"] = "opp"
    elif re.search(r"\byour\b|\bthis (?:character|card|leader|stage)\b", lw):
        f["owner"] = "own"
    if re.search(r"\bthis (?:character|card|leader|stage)\b", lw) and not re.search(r"\bup to\b|\bof your\b", lw):
        f["self"] = True
    cats = []
    for word, cat in (("leader", "LEADER"), ("character", "CHARACTER"), ("stage", "STAGE"), ("event", "EVENT")):
        if re.search(r"\b" + word + r"s?\b", lw):
            cats.append(cat)
    if "don!!" in lw:
        cats.append("DON")
    if cats:
        f["cat"] = cats
    if re.search(r"\brested\b", lw):
        f["state"] = "rested"
    elif re.search(r"\bactive\b", lw) and "as active" not in lw:
        f["state"] = "active"
    types = [t for t in TYPE_RE.findall(orig)]
    if types:
        f["types"] = types
        if re.search(r"\} and \{|both the \{", orig):
            f["types_all"] = True
    inc = re.findall(r'type (?:includes?|including) "([^"]+)"', orig)
    if inc:
        f["type_includes"] = list(dict.fromkeys(inc))
    names = [n for n in NAME_RE.findall(orig) if n not in KEYWORDS and n != "Trigger"]
    other = re.findall(r"other than \[([^\]]+)\]", orig)
    names = [n for n in names if n not in other]
    if names:
        f["names"] = names
    if other:
        f["not_names"] = other
    m = re.search(r"(?:base )?cost (?:of )?(\d+) or less", lw)
    if m:
        f["cost_max"] = int(m.group(1))
    m = re.search(r"(?:base )?cost (?:of )?(\d+) or more", lw)
    if m:
        f["cost_min"] = int(m.group(1))
    m = re.search(r"(?:base )?cost of (\d+)(?! or)\b", lw)
    if m and "cost_max" not in f and "cost_min" not in f:
        f["cost_max"] = f["cost_min"] = int(m.group(1))
    m = (re.search(r"(\d+) (?:base )?power or less", lw) or re.search(r"(\d+) or less (?:base )?power", lw)
         or re.search(r"power of (\d+) or less", lw))
    if m:
        f["power_max"] = int(m.group(1))
    m = (re.search(r"(\d+) (?:base )?power or more", lw) or re.search(r"(\d+) or more (?:base )?power", lw)
         or re.search(r"power of (\d+) or more", lw))
    if m:
        f["power_min"] = int(m.group(1))
    m = re.search(r"\bwith (\d+) (?:base )?power\b(?! or)", lw) or re.search(r"\bpower of (\d+)\b(?! or)", lw)
    if m and "power_max" not in f:
        f["power_max"] = f["power_min"] = int(m.group(1))
    # colors only outside quoted type text, {types} and [names] ("Red-Haired Pirates" isn't red)
    plain = re.sub(r'"[^"]*"|\{[^}]*\}|\[[^\]]*\]', " ", orig).lower()
    cols = [c for c in COLORS if re.search(r"\b" + c + r"\b", plain)]
    if cols:
        f["colors"] = [c.capitalize() for c in cols]
    if "[trigger]" in lw:
        f["has_trigger"] = True
    if "without a counter" in lw:
        f["no_counter"] = True
    attrs = ATTR_RE.findall(orig)
    if attrs:
        f["attr"] = attrs
    if "multicolored" in lw:
        f["multicolor"] = True
    return f

# ---------------------------------------------------------------- the grammar

# Target phrase: up to the end of the clause. A clause ends at . ; : , or at "and" + a new verb.
_END = r"(?=\s*(?:[.;:,]|$|\band (?!(?:a|an|the|with|without|up to \d+ of your opponent's|<)\b)))"
TGT = r"(?P<tgt>[^.;:,]*?)"
NUM = r"(?P<n>\d+)"
OWNTGT = r"(?P<tgt>(?:[Uu]p to \d+ of |[Aa]ll of |\d+ of )?(?:[Yy]our|[Tt]his|[Tt]hat|[Tt]he|[Tt]heir|[Ii]ts|[Tt]hese|[Tt]hose|[Aa]ll|[Ee]ach|[Ii]t|[Uu]p to \d+)\b[^.;:,]*?)"
DUR = r"(?:\s+(?:during this (?:turn|battle)|until the (?:end|start) of [^.;:,]*?(?:turn|End Phase|battle)))?"

# Each entry: (kind, regex). kind -> tokens via TOKEN_RULES. Order = priority.
PATTERNS = [
    # --- deck-building rules and whole-game statics
    ("deck_rule", r"Under the rules of this game, [^.]*?(?= and when| and at the start|\.|$)"),
    ("rule_text", r"according to the rules"),
    # --- searches and look effects
    ("search", r"[Ll]ook at (?:up to )?(?P<n>\d+|all) cards? from the top of your deck(?: and (?:your opponent's deck|Life cards))?[;,]? (?:then )?reveal up to (?:a total of )?(?P<m>\d+) " + TGT + r" and add (?:it|them) to your hand"),
    ("search", r"[Ll]ook at (?:up to )?(?P<n>\d+) cards? from the top of your deck[;,]? (?:then )?(?P<verb>add|play) up to (?P<m>\d+) " + TGT + _END),
    ("look", r"[Ll]ook at (?:up to )?(?:\d+|all)(?: of)? (?:cards? )?(?:from the top of |of )?(?:your|your or your opponent's|your opponent's) (?:deck|Life cards|hand)[^.;]*?" + _END),
    ("deck_order", r"place the rest (?:at|on) the (?:top or bottom|bottom|top)(?: of (?:your|the) deck)?(?: in any order)?"),
    ("deck_order", r"trash the rest"),
    ("reveal_top", r"[Rr]eveal (?P<n>\d+) cards? from the top of your deck"),
    ("reveal", r"[Rr]eveal (?:up to )?\d+ " + TGT + r" from your hand"),
    ("deck_order", r"place (?:them|it) (?:back )?(?:at|on) the (?:top or bottom|bottom|top) of (?:your|the) deck(?: in any order)?"),
    # --- life
    ("life_add", r"[Aa]dd (?:up to )?(?P<n>\d+) cards? from the top of your deck to the top of your Life cards(?: face-(?:up|down))?"),
    ("life_add", r"[Aa]dd (?:up to )?\d+ (?P<tgt>of your Characters?[^.;:]*?|[^.;:]*?Character cards?) to the (?:top|top or bottom|bottom) of (?:your|the owner's) Life cards(?: face-(?:up|down))?"),
    ("life_add", r"add (?:it|that card) to the top of your Life cards(?: face-(?:up|down))?"),
    ("life_to_hand", r"[Aa]dd (?:up to )?(?P<n>\d+) cards? from (?:the top (?:or bottom )?of )?your Life cards? to your hand"),
    ("life_to_hand", r"[Aa]dd (?:up to )?(?P<n>\d+) of your Life cards? to your hand"),
    ("life_trash", r"[Tt]rash (?:up to )?(?P<n>\d+) cards? from the top of your Life cards"),
    ("life_trash", r"[Tt]rash cards from the top of your Life cards until you have (?P<n>\d+) Life cards?"),
    ("opp_life_trash", r"[Tt]rash (?:up to )?(?P<n>\d+) cards? from the top of your opponent's Life cards"),
    ("opp_life_add", r"[Aa]dd (?:up to )?(?P<n>\d+) cards? from the top of your opponent's Life cards to (?:the owner's|their) hand"),
    ("life_face", r"[Tt]urn (?:\d+|all) (?:cards? )?(?:of your )?(?:cards? )?from the top of your Life cards face-(?:up|down)|[Tt]urn all of your Life cards face-(?:up|down)"),
    ("life_order", r"[^.;:,]*?Life cards? and place (?:it|them) (?:back )?(?:in|at)[^.;:]*?(?:in any order|Life cards|Life area)"),
    # --- DON!!
    ("give_don", r"[Gg]ive (?:up to )?(?P<n>\d+|all of your) (?:rested |active )?DON!! cards? (?:from your cost area )?to (?P<tgt>[^.;:,]*?)" + _END),
    ("add_don", r"[Aa]dd up to (?P<n>\d+) DON!! cards? from your DON!! deck(?: and (?:rest (?:it|them)|set (?:it|them) as active))?"),
    ("don_active", r"[Ss]et (?:up to )?(?P<n>\d+|all) of your DON!! cards? as active"),
    ("don_return", r"[Rr]eturn (?:up to )?(?P<n>\d+) (?:of your )?DON!! cards? (?:from your field )?to your DON!! deck"),
    ("opp_don_return", r"(?:[Yy]our opponent returns|[Tt]hey return) (?P<n>\d+) DON!! cards? from their field to their DON!! deck"),
    ("don_minus", r"DON!! -(?P<n>\d+)"),
    ("rest_don", r"(?P<circ>[\u2780-\u2789\u2460-\u2469])"),
    ("rest_don", r"[Rr]est (?P<n>\d+) of your DON!! cards"),
    ("rest_don", r"[Rr]est (?:any number of )?your DON!! cards"),
    ("rest_opp_don", r"[Rr]est up to (?P<n>\d+) of your opponent's DON!! cards"),
    # --- playing cards
    ("play_self", r"[Pp]lay this (?:card|Character card|Character)(?: from your (?P<zone>trash|hand|Life))?(?: rested)?"),
    ("play", r"[Pp]lay (?:up to )?(?:\d+|any number of)\b" + TGT + r"(?: from your (?P<zone>hand or trash|trash or hand|hand|trash|deck|Life cards?))(?: rested)?"),
    ("play", r"[Pp]lay (?:up to )?(?:\d+|any number of)\b(?P<tgt>[^.;:,]*?)" + _END),
    ("play", r"[Pp]lay (?:it|that card|that Character|them)(?: rested)?"),
    ("freeze", r"(?P<tgt>(?:[Uu]p to \d+ of |[Aa]ll of )?(?:your opponent's|their)[^.;:,]*?) (?:will not|cannot) become active in your opponent's next Refresh Phase"),
    ("opp_to_life", r"[Aa]dd (?:up to )?\d+ (?P<tgt>of your opponent's [^.;:,]*?) to the (?:top|bottom|top or bottom) of (?:your opponent's|the owner's) Life cards(?: face-(?:up|down))?"),
    ("life_add", r"[Aa]dd (?:up to )?(?P<n>\d+) cards? from your hand to the top of your Life cards(?: face-(?:up|down))?"),
    ("life_order", r"place (?:it|them) (?:back )?at the top or bottom of the Life cards"),
    ("cost_mod", r"and (?P<sign>[+-])(?P<n>\d+) cost" + DUR),
    ("give_don", r"[Gg]ive (?:up to )?(?P<n>\d+) of your currently given DON!! cards? to (?P<tgt>[^.;:,]*?)" + _END),
    ("give_don", r"[Gg]ive (?P<tgt>up to \d+ of your [^.;:,]*?) up to (?P<n>\d+) rested DON!! cards? each"),
    ("don_return", r"[Rr]eturn (?P<n>\d+) or more DON!! cards? from your field to your DON!! deck"),
    # --- removal
    ("place_hand_top", r"[Pp]lace (?P<n>\d+) cards? from your hand at the (?:top|bottom) of your deck"),
    ("ko", r"K_O_ " + TGT + _END),
    ("bounce", r"[Rr]eturn " + TGT + r" to (?:the owner's|your|their|its owner's) hand"),
    ("bottom", r"[Pp]lace " + TGT + r" at the bottom of (?:the owner's|your|their) deck(?: in any order)?"),
    ("top", r"[Pp]lace " + TGT + r" at the top of (?:the owner's|your|their) deck"),
    ("to_life", r"[Pp]lace " + TGT + r" at the (?:top|bottom) of (?:the owner's|your|their) Life cards(?: face-(?:up|down))?"),
    ("place_trash_bottom", r"[Pp]lace (?P<n>\d+) cards? from your trash at the bottom of your deck(?: in any order)?"),
    ("place_trash_bottom", r"[Pp]lace " + TGT + r" from your trash at the bottom of (?:your|the owner's) deck(?: in any order)?"),
    # --- rest / restand
    ("rest_self", r"[Rr]est this (?:Character|Leader|Stage|card)"),
    # "You may rest 1 of your DON!! cards and this Character:" (the second half of a two-part rest cost)
    ("rest_self", r"and this (?:Character|Leader|Stage)(?=\s*(?::|$))"),
    ("rest", r"[Rr]est " + TGT + _END),
    ("set_active", r"[Ss]et " + TGT + r" as active"),
    ("set_active", r"[Ss]et (?:it|that card|them) as active"),
    # --- hand / trash
    ("draw", r"[Dd]raw (?P<n>\d+|a) cards?(?: for every[^.;:,]*)?"),
    ("draw", r"[Dd]raw cards? equal to[^.;:,]*"),
    ("trash_hand", r"[Tt]rash (?P<n>\d+|any number of) (?P<tgt>[^.;:,]*?) from your hand(?: or (?:field|trash))?(?: or (?P<alt>\d+ [^.;:,]*?) from your hand(?: or field)?)?"),
    ("trash_hand", r"[Tt]rash (?P<n>\d+) cards? from your hand"),
    ("opp_trash_hand", r"(?:[Yy]our opponent|[Tt]hey) trash(?:es)? (?P<n>\d+) cards? from their hand"),
    ("opp_reveal_hand", r"[Yy]our opponent reveals[^.;:,]*hand"),
    ("mill", r"[Tt]rash (?:up to )?(?P<n>\d+) cards? from the top of your deck"),
    ("opp_mill", r"[Tt]rash (?:up to )?(?P<n>\d+) cards? from the top of your opponent's deck"),
    ("trash_self", r"[Tt]rash this (?:Character|card|Stage)"),
    ("trash_own", r"[Tt]rash (?P<n>\d+) of your " + TGT + _END),
    ("trash_opp", r"[Tt]rash up to (?P<n>\d+) of your opponent's " + TGT + _END),
    ("add_from_trash", r"[Aa]dd (?:up to )?\d+ " + TGT + r" from your trash to your hand"),
    ("add_to_hand", r"[Aa]dd (?:it|that card|them|this card|up to \d+ of them)(?: to your hand)?"),
    ("add_to_hand", r"add (?:it|them) to your hand"),
    ("own_ko", r"(?:[Yy]ou may )?K_O_ (?P<n>\d+) of your " + TGT + _END),
    # --- power / cost / keywords
    ("power", r"[Gg]ive " + TGT + r" (?P<sign>[+-])(?P<n>\d+) power" + DUR),
    ("power", OWNTGT + r" (?:gains?|get) (?:an additional )?(?P<sign>[+-])(?P<n>\d+) power" + DUR),
    ("power", r"(?:[Gg]ains?|get) (?:an additional )?(?P<sign>[+-])(?P<n>\d+) power" + DUR),
    ("base_power", OWNTGT + r"(?:'s)? base power becomes (?P<n>\d+|the same as[^.;:,]*)" + DUR),
    ("cost_mod", r"[Gg]ive " + TGT + r" (?P<sign>[+-])(?P<n>\d+) cost" + DUR),
    ("cost_mod", OWNTGT + r" (?:gains?|get) (?P<sign>[+-])(?P<n>\d+) cost" + DUR),
    ("cost_reduce", r"(?:the )?cost of [^.;:]*?(?:is|are) reduced by (?P<n>\d+)|[Rr]educe the cost of " + TGT + r" by (?P<m>\d+)"),
    ("grant_kw", OWNTGT + r" (?:gains?|get|has|have) \[(?P<kw>Rush: Character|Rush|Blocker|Double Attack|Banish|Unblockable)\](?: and (?P<sign>[+-])(?P<n>\d+) power)?" + DUR),
    ("grant_kw", r"(?:[Gg]ains?|has) \[(?P<kw>Rush: Character|Rush|Blocker|Double Attack|Banish|Unblockable)\]" + DUR),
    ("counter_static", r"(?P<tgt>[^.;:,]*?) (?:have|has) a \+(?P<n>\d+) Counter"),
    ("can_attack", OWNTGT + r" can (?:also )?attack[^.;:,]*"),
    ("attack_active", r"[^.;:,]*can (?:also )?attack (?:your opponent's )?active Characters[^.;:,]*"),
    # --- protection and restrictions
    ("protect", OWNTGT + r" cannot be (?:K_O_'d|removed from the field|rested)[^.;:]*"),
    ("replace", r"(?:you may|[Yy]ou can) [^.;:]*? instead"),
    ("replace", r"\binstead\b"),
    ("cannot", r"(?P<who>[^.;:,]*?) cannot (?P<what>[^.;:,]*)"),
    ("negate", r"[Nn]egate the effects? of [^.;:,]*"),
    ("negated", OWNTGT + r" (?:effects? )?(?:are|is) negated[^.;:,]*"),
    ("activate", r"[Aa]ctivate (?:up to \d+ )?(?:this card's|that card's|the|this Leader's|this Character's|1 of your|that) [^.;:,]*?(?:\[Main\] effect|effect|\[Main\])s?"),
    ("choose", r"[Cc]hoose one|•"),
    ("select", r"[Ss]elect (?:up to )?\d+ " + TGT + _END),
    ("name_alias", r"[Aa]lso treat this card's name as \[[^\]]+\](?: and \[[^\]]+\])?"),
    ("win", r"you win the game[^.;:,]*|you do not lose[^.;:,]*|[Yy]ou lose[^.;:,]*"),
    ("swap", r"[Cc]hange the attack target to " + TGT + _END),
    ("battle", r"[^.;:,]*(?:cannot attack|attacks? (?:your opponent's )?(?:Leader|Character))[^.;:,]*"),
]

# Conditions: the body of an "If ..., " clause, and "When ..." triggers in constant text.
CONDITIONS = [
    ("leader_type", r"your Leader (?:has|is) (?:the )?(?P<types>\{[^}]+\}(?:(?:,| or| and)+ (?:the )?\{[^}]+\})*) type"),
    ("leader_type_inc", r"your Leader's type includes \"(?P<inc>[^\"]+)\""),
    ("leader_name", r"your Leader is (?P<names>\[[^\]]+\](?: or \[[^\]]+\])*)"),
    ("leader_multicolor", r"your Leader is multicolored"),
    ("leader_color", r"your Leader is (?P<color>red|green|blue|purple|black|yellow)"),
    ("life_le", r"you have (?P<n>\d+) or (?:less|fewer) Life cards"),
    ("life_ge", r"you have (?P<n>\d+) or more Life cards"),
    ("life_less_opp", r"you have less Life cards than your opponent|the number of your Life cards is (?:equal to or )?less than"),
    ("life_none", r"you have (?:no|0) Life cards"),
    ("opp_life_le", r"your opponent has (?P<n>\d+) or (?:less|fewer) Life cards"),
    ("opp_life_ge", r"your opponent has (?P<n>\d+) or more Life cards"),
    ("don_ge", r"(?:you have (?P<n>\d+) or more DON!! cards on your field|the number of DON!! cards on your field is (?P<n2>\d+) or more|you have (?P<n3>\d+) DON!! cards on your field)"),
    ("don_le", r"(?:you have (?P<n>\d+) or (?:less|fewer) DON!! cards on your field|the number of DON!! cards on your field is (?P<n2>\d+) or less)"),
    ("don_vs_opp", r"the number of DON!! cards on your field is[^,]*?your opponent's field"),
    ("don_any", r"you have any DON!! cards on your field|you have (?P<n>\d+) or more (?:active|rested) DON!! cards|you have (?P<n2>\d+) or (?:less|fewer) active DON!! cards"),
    ("don_given_self", r"this (?:Character|Leader) has (?:(?P<n>\d+) or more )?DON!! cards? given"),
    ("hand_le", r"you have (?P<n>\d+) or (?:less|fewer) cards in your hand"),
    ("hand_ge", r"you have (?P<n>\d+) or more cards in your hand"),
    ("opp_hand_ge", r"your opponent has (?P<n>\d+) or more cards in their hand"),
    ("opp_hand_le", r"your opponent has (?P<n>\d+) or (?:less|fewer) cards in their hand"),
    ("trash_ge", r"you have (?P<n>\d+) or more (?P<tgt>[^,]*?)in your trash"),
    ("deck_le", r"you have (?P<n>\d+) or (?:less|fewer) cards in your deck"),
    ("opp_chars_ge", r"your opponent has (?P<n>\d+) or more Characters"),
    ("opp_chars_le", r"your opponent has (?P<n>\d+) or (?:less|fewer) Characters"),
    ("opp_has", r"your opponent has (?:a|an|any) (?P<tgt>[^,]*?(?:Character|Leader|Stage|DON!! card)s?)"),
    ("opp_leader", r"your opponent's Leader (?:has|is) [^,]*"),
    ("count_chars", r"you have (?P<n>\d+) or more (?P<tgt>[^,]*?)(?:Characters|Character cards|cards on your field)"),
    ("count_chars_le", r"you have (?P<n>\d+) or (?:less|fewer) (?P<tgt>[^,]*?)Characters"),
    ("has_char", r"(?:you have|there is) (?:a|an|another|any) (?P<tgt>[^,]*?(?:Character|Stage|Leader)s?(?: [^,]*?)?)(?= on your field|$|,)"),
    ("no_char", r"you (?:have|don't have) no (?P<tgt>[^,]*)|you don't have (?P<tgt2>[^,]*)|there are no (?P<tgt3>[^,]*)"),
    ("only_chars", r"the only Characters on your field are[^,]*"),
    ("self_rested", r"this (?:Character|Leader|card) is rested"),
    ("self_active", r"this (?:Character|Leader|card) is active"),
    ("played_this_turn", r"this Character was played on this turn"),
    ("second_turn", r"it is your second turn or later"),
    ("revealed", r"(?:that|the revealed) card(?:'s type includes|is| has)[^,]*"),
    ("battling", r"this (?:Character|Leader) is battling[^,]*|you activated? [^,]*?(?:this turn|during this turn)|this Character attacked[^,]*"),
    ("life_face_up", r"you have (?:a|\d+ or more) face-up Life cards?"),
    ("event_trash", r"you have (?P<n>\d+) or more Events in your trash"),
    ("self_power", r"this (?:Character|Leader) has (?P<n>\d+) (?:power or more|or more power|power or less|base power or more)"),
    ("opp_rested_ge", r"your opponent has (?P<n>\d+) or more rested Characters"),
    ("opp_don_ge", r"your opponent has (?P<n>\d+) or more DON!! cards"),
    ("life_total_le", r"you and your opponent have a total of (?P<n>\d+) or less Life cards"),
    ("total_le", r"you have a total of (?P<n>\d+) or (?:less|more) [^,]*"),
    ("would_leave", r"(?:this|your|a) [^,]*?would (?:be (?:K_O_'d|removed from the field|rested|trashed|returned)|leave the field)[^,]*"),
    ("you_do", r"^you do$|^you don't$|^that card is [^,]*"),
]
WHEN_EVENTS = [
    ("when_don_returned", r"[Ww]hen (?:a|\d+ or more) DON!! cards? (?:on|from) your field (?:is|are) returned to your DON!! deck"),
    ("when_ko", r"[Ww]hen (?:this|your|a|one of your) [^,]*?(?:is|are) K_O_'d"),
    ("when_removed", r"[Ww]hen [^,]*?(?:is|are) removed from the field[^,]*"),
    ("when_event", r"(?:[Ww]hen|that) (?:you|your opponent) activates? an Event|when you activate an Event"),
    ("when_played", r"[Ww]hen (?:you play|a [^,]*?is played|your [^,]*?is played)[^,]*"),
    ("when_attack", r"[Ww]hen (?:this|your) [^,]*?(?:attacks|is attacked|battles)[^,]*"),
    ("when_rested", r"[Ww]hen this (?:Character|Leader|Stage) becomes rested"),
    ("when_life", r"[Ww]hen [^,]*?Life (?:card|area)[^,]*"),
    ("when_trashed", r"[Ww]hen [^,]*?trashed[^,]*"),
    ("when_drawn", r"[Ww]hen [^,]*?(?:draws?|draw)[^,]*"),
    ("when_damage", r"[Ww]hen [^,]*?deals? damage[^,]*"),
    ("when_don_given", r"[Ww]hen [^,]*?DON!! cards? (?:is|are) given[^,]*"),
    ("start_of_turn", r"(?:[Tt]his effect can be activated )?at the start of (?:your|the) (?:turn|game)|[Aa]t the start of your turn"),
    ("end_of_turn", r"at the end of (?:this|your|the) turn|at the end of the battle"),
    ("activation_when", r"[Tt]his effect can be activated (?:when|if) [^.]*"),
    ("activation_when", r"[Tt]his effect can be activated[^.]*"),
    ("when_other", r"[Ww]hen [^,]*"),
]

# Words and phrases that carry no game meaning on their own (they connect clauses).
GLUE = re.compile(r"(?:\bThen\b|\bthen\b|\band\b|\bor\b|\bYou may\b|\byou may\b|\bif\b|\bIf\b|\bin any order\b|"
                  r"\bduring this (?:turn|battle)\b|\bthat\b|\bthis\b|\bit\b|\bthe\b|\bto\b|\bof\b|\bof your\b|"
                  r"\bfor every\b|\bfor each\b|\bthis way\b|\bwith\b|\ba\b|\bup to\b|\bInstead\b|\bAlso\b|\balso\b|\bdo so\b|\bdoes\b|\bdo\b)",
                  )

PAT_C = [(k, re.compile(p)) for k, p in PATTERNS]
COND_C = [(k, re.compile(p, re.I)) for k, p in CONDITIONS]
WHEN_C = [(k, re.compile(p)) for k, p in WHEN_EVENTS]
COND_SPLIT = re.compile(r"(?<!\byou),? and (?=(?:you|your|there|the number|this|it|that)\b)")
IF_RE = re.compile(r"(?:^|(?<=[\s,]))[Ii]f (?P<c>[^,.;:]+)(?:,|(?=[.;:])|$)")

# ---------------------------------------------------------------- tokens per kind

def _sel(f, *keys):
    return {k: f[k] for k in keys if k in f}


def tokens(rec, section):
    """(produces, consumes) for one parsed clause. section: 'cost' | 'effect' | 'cond' | 'when'."""
    k, f = rec["k"], rec.get("f", {})
    prod, cons = [], []
    opp = f.get("owner") == "opp"
    # "K.O. up to 1 Character with a cost of 3 or less" (no owner) can hit the opponent's
    anyone = opp or (f.get("owner") is None and not f.get("self"))
    chars = "CHARACTER" in f.get("cat", ["CHARACTER"])
    filt = _sel(f, "types", "names", "cost_max", "cost_min", "power_max", "power_min", "colors", "cat", "has_trigger", "attr", "any")
    if k == "rest" and opp and "DON" not in f.get("cat", []):
        prod.append({"t": "opp_char_rested", **_sel(f, "cost_max", "cost_min", "power_max", "power_min", "types")})
    if k == "freeze" and f.get("state") == "rested":
        cons.append({"t": "opp_char_rested", **_sel(f, "cost_max", "power_max")})
    if k in ("ko", "bounce", "bottom", "trash_opp", "to_life", "opp_to_life") and anyone and section != "cost":
        prod.append({"t": "opp_char_removed", **_sel(f, "cost_max", "power_max")})
        if f.get("state") == "rested":
            cons.append({"t": "opp_char_rested", **_sel(f, "cost_max", "cost_min", "power_max", "power_min", "types")})
        if "power_max" in f and k == "ko":
            cons.append({"t": "opp_power_down", "power_max": f["power_max"]})
        if "cost_max" in f:
            cons.append({"t": "opp_cost_down", "cost_max": f["cost_max"]})
    if k == "rest" and opp and "cost_max" in f:
        cons.append({"t": "opp_cost_down", "cost_max": f["cost_max"]})
    if k == "power" and opp and rec.get("sign") == "-":
        prod.append({"t": "opp_power_down", "n": rec.get("n")})
    if k == "cost_mod" and opp and rec.get("sign") == "-":
        prod.append({"t": "opp_cost_down", "n": rec.get("n")})
    if k == "opp_trash_hand":
        prod.append({"t": "opp_hand_down"})
    if k in ("opp_life_trash", "opp_life_add"):
        prod.append({"t": "opp_life_down"})
    if k == "set_active" and not opp and chars and "DON" not in f.get("cat", []):
        prod.append({"t": "own_char_active", **filt})
    if k in ("don_active",) or (k == "set_active" and "DON" in f.get("cat", [])):
        prod.append({"t": "own_don_active"})
    if k == "rest_self" and section == "cost":
        cons.append({"t": "own_rest_cost"})
    if k == "rest" and not opp and section == "cost" and "DON" not in f.get("cat", []):
        cons.append({"t": "own_rest_cost", **filt})
    if k == "rest_don":
        cons.append({"t": "own_don_active", "n": rec.get("n")})
    if k == "give_don":
        prod.append({"t": "don_given", **filt})
    if k == "add_don":
        prod.append({"t": "don_added", "n": rec.get("n"), "active": "as active" in rec["q"]})
    if k in ("don_minus", "don_return"):
        cons.append({"t": "don_added", "n": rec.get("n")})
        prod.append({"t": "don_returned", "n": rec.get("n")})
    if k in ("draw", "life_to_hand", "add_from_trash", "add_to_hand"):
        prod.append({"t": "cards_in_hand"})
    if k == "search":
        prod.append({"t": "searched", **filt})
        if rec.get("verb") == "play":
            prod.append({"t": "free_play", "zone": "deck", **filt})
        else:
            prod.append({"t": "cards_in_hand"})
    if k == "bounce" and not opp:
        prod.append({"t": "own_char_returned", **filt})
    if k == "trash_hand":
        cons.append({"t": "hand_fodder", **filt, "n": rec.get("n")})
        prod.append({"t": "cards_in_trash", **filt})
    if k in ("mill", "trash_self", "trash_own"):
        prod.append({"t": "cards_in_trash", **filt})
    if k in ("own_ko",) or (k == "ko" and f.get("owner") == "own"):
        prod.append({"t": "own_char_ko", **filt})
        prod.append({"t": "cards_in_trash", **filt})
    if k in ("place_trash_bottom",):
        cons.append({"t": "trash_count", **filt})
    if k == "add_from_trash":
        cons.append({"t": "trash_count", **filt})
    if k == "play":
        zone = rec.get("zone") or "hand"
        prod.append({"t": "free_play", "zone": zone, **filt})
        if zone.startswith("trash"):
            cons.append({"t": "trash_count", **filt})
    if k == "play_self" and (rec.get("zone") or "") == "trash":
        cons.append({"t": "trash_count"})
    if k == "life_add":
        prod.append({"t": "life_plus"})
    if k in ("life_to_hand", "life_trash"):
        prod.append({"t": "life_minus"})
    if k == "grant_kw":
        prod.append({"t": "keyword_granted", "kw": rec.get("kw"), **filt})
    if k == "cost_reduce":
        prod.append({"t": "cost_reduction", **filt})
    # conditions
    if k == "life_le":
        cons.append({"t": "life_low", "n": rec.get("n")})
    if k in ("life_less_opp", "life_none", "life_total_le"):
        cons.append({"t": "life_low"})
    if k == "life_ge":
        cons.append({"t": "life_high", "n": rec.get("n")})
    if k in ("don_ge", "don_any"):
        cons.append({"t": "don_count", "n": rec.get("n")})
    if k in ("hand_le",):
        cons.append({"t": "hand_size", "le": rec.get("n")})
    if k in ("hand_ge",):
        cons.append({"t": "hand_size", "ge": rec.get("n")})
    if k in ("trash_ge", "event_trash"):
        cons.append({"t": "trash_count", "n": rec.get("n"), **filt})
    if k in ("count_chars",):
        cons.append({"t": "own_char_count", "n": rec.get("n"), **filt})
    if k == "has_char":
        cons.append({"t": "own_char_count", "n": 1, **filt})
    if k in ("opp_chars_le",):
        cons.append({"t": "opp_char_removed"})
    if k == "opp_rested_ge":
        cons.append({"t": "opp_char_rested"})
    if k == "opp_has" and f.get("state") == "rested":
        cons.append({"t": "opp_char_rested", **_sel(f, "cost_max", "power_max")})
    if k == "when_don_returned":
        cons.append({"t": "don_returned"})
    if k == "when_event":
        cons.append({"t": "event_played"})
    if k == "when_rested":
        cons.append({"t": "own_rest_cost"})
    return prod, cons

# ---------------------------------------------------------------- matching

def _overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def match_section(orig, w, lo, hi, section, abil, card):
    """Run every pattern over w[lo:hi]; record matches into abil; return covered spans."""
    covered = []
    cands = []
    seg = w[lo:hi]
    # conditions first: "If X," clauses. "If A and B," is split into A and B, each classified alone.
    for m in IF_RE.finditer(seg):
        cs, ce = lo + m.start("c"), lo + m.end("c")
        parts, p0 = [], cs
        for sm in COND_SPLIT.finditer(w[cs:ce]):
            parts.append((p0, cs + sm.start()))
            p0 = cs + sm.end()
        parts.append((p0, ce))
        covered.append((lo + m.start(), cs))                       # the "If " itself
        for ps, pe in parts:
            ctext_w, ctext_o = w[ps:pe], orig[ps:pe]
            hit = None
            for kind, rx in COND_C:
                cm = rx.search(ctext_w)
                if cm:
                    hit = (kind, cm)
                    break
            qs = lo + m.start() if ps == cs else ps
            rec = {"k": hit[0] if hit else "if_other", "q": orig[qs:pe].rstrip(", "), "at": [qs, pe]}
            abil.setdefault("conditions", []).append(rec)
            if not hit:
                continue                                           # stays uncovered: reported as unparsed
            gd = {k: v for k, v in hit[1].groupdict().items() if v}
            n = gd.get("n") or gd.get("n2") or gd.get("n3")
            if n:
                rec["n"] = int(n)
            if "types" in gd:
                rec["types"] = TYPE_RE.findall(ctext_o[hit[1].start("types"): hit[1].end("types")])
            if "inc" in gd:
                rec["type_includes"] = gd["inc"]
            if "names" in gd:
                rec["names"] = NAME_RE.findall(ctext_o[hit[1].start("names"): hit[1].end("names")])
            if "color" in gd:
                rec["color"] = gd["color"].capitalize()
            tg = next((g for g in ("tgt", "tgt2", "tgt3") if gd.get(g)), None)
            if tg:
                ts, te = hit[1].start(tg), hit[1].end(tg)
                rec["f"] = parse_filter(ctext_o[ts:te], ctext_w[ts:te])
            pr, co = tokens(rec, "cond")
            if co:
                abil.setdefault("consumes", []).extend(co)
            if pr:
                abil.setdefault("produces", []).extend(pr)
            covered.append((ps, pe))
    for kind, rx in WHEN_C:
        for m in rx.finditer(seg):
            s, e = lo + m.start(), lo + m.end()
            if any(_overlaps((s, e), c) for c in covered):
                continue
            rec = {"k": kind, "q": orig[s:e], "at": [s, e]}
            p, c = tokens(rec, "when")
            if c:
                abil.setdefault("consumes", []).extend(c)
            abil.setdefault("conditions", []).append(rec)
            covered.append((s, e))
    for prio, (kind, rx) in enumerate(PAT_C):
        for m in rx.finditer(seg):
            if m.end() <= m.start():
                continue
            cands.append((prio, -(m.end() - m.start()), lo + m.start(), lo + m.end(), kind, m))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    taken = []
    for prio, _, s, e, kind, m in cands:
        if any(_overlaps((s, e), c) for c in covered) or any(_overlaps((s, e), (t[0], t[1])) for t in taken):
            continue
        taken.append((s, e, kind, m))
    taken.sort()
    for s, e, kind, m in taken:
        while s < e and orig[s].isspace():
            s += 1
        rec = {"k": kind, "q": orig[s:e], "at": [s, e]}
        gd = {k: v for k, v in m.groupdict().items() if v is not None}
        if "tgt" in gd:
            ts, te = lo + m.start("tgt"), lo + m.end("tgt")
            rec["f"] = parse_filter(orig[ts:te], w[ts:te])
        if "alt" in gd:             # "trash 1 {Fish-Man} type card ... or 1 [The Ark Noah] from your hand or field"
            ts, te = lo + m.start("alt"), lo + m.end("alt")
            rec.setdefault("f", {})["alt"] = parse_filter(orig[ts:te], w[ts:te])
        if "what" in gd:            # "<who> cannot <what>"
            ws_, we_ = lo + m.start("what"), lo + m.end("what")
            rec["f"] = parse_filter(orig[s:e], w[s:e])
            who = gd.get("who", "").lower()
            rec["who"] = "opp" if "opponent" in who or "their" in who else "own"
            rec["what"] = " ".join(orig[ws_:we_].split())
            kwm = re.search(r"\[(Blocker|Rush|Double Attack|Banish|Unblockable)\]", orig[ws_:we_])
            if kwm:
                rec["kw"] = kwm.group(1)
        elif kind in ("play_self", "trash_self", "rest_self"):
            rec["f"] = {"self": True, "owner": "own"}
        for g in ("n", "m"):
            if g in gd and gd[g].isdigit():
                rec[g] = int(gd[g])
        if gd.get("circ"):
            ch = gd["circ"]
            rec["n"] = (ord(ch) - 0x2780 + 1) if ch >= "\u2780" else (ord(ch) - 0x2460 + 1)
        for g in ("sign", "kw", "zone", "verb"):
            if g in gd:
                rec[g] = gd[g]
        if kind == "power" and "tgt" not in gd:
            rec["f"] = {"owner": "own", "self": True}
        if kind == "grant_kw" and "tgt" not in gd:
            rec["f"] = {"owner": "own", "self": True}
        p, c = tokens(rec, section)
        if p:
            abil.setdefault("produces", []).extend(p)
        if c:
            abil.setdefault("consumes", []).extend(c)
        abil.setdefault("costs" if section == "cost" else "effects", []).append(rec)
        covered.append((s, e))
    return covered


def gaps(w, lo, hi, covered):
    """Uncovered stretches of w[lo:hi] that still hold words after removing glue."""
    marks = [False] * (hi - lo)
    for s, e in covered:
        for i in range(max(s, lo), min(e, hi)):
            marks[i - lo] = True
    out, i = [], 0
    while i < hi - lo:
        if marks[i]:
            i += 1
            continue
        j = i
        while j < hi - lo and not marks[j]:
            j += 1
        out.append((lo + i, lo + j))
        i = j
    res = []
    for s, e in out:
        txt = w[s:e]
        rest = GLUE.sub(" ", txt)
        if re.search(r"[A-Za-z]{3,}", rest):
            # trim leading / trailing punctuation and spaces for a clean quote
            while s < e and not w[s].isalnum() and w[s] not in "[{<+-":
                s += 1
            while e > s and not w[e - 1].isalnum() and w[e - 1] not in "]}>)":
                e -= 1
            if e > s:
                res.append((s, e))
    return res

# ---------------------------------------------------------------- abilities

def split_abilities(w):
    """[(header_spans, body_start, body_end)] for the text. A marker starts an ability only at the
    start of the text or right after ".", ")", "/" or another header marker."""
    heads = []
    last_end = 0
    for m in MARKER_RE.finditer(w):
        before = w[:m.start()].rstrip()
        adjacent = bool(heads) and heads[-1][-1][1] <= m.start() and not w[heads[-1][-1][1]:m.start()].strip(" /")
        # a keyword ([Rush] + its reminder) is an ability of its own: the next marker starts a new one
        chain = adjacent and _MASKED.get(heads[-1][-1][2], heads[-1][-1][2]) not in KEYWORDS
        if before == "" or before[-1] in ".)" or adjacent:
            if chain:
                heads[-1].append((m.start(), m.end(), m.group(1)))
            else:
                heads.append([(m.start(), m.end(), m.group(1))])
    abilities = []
    first = heads[0][0][0] if heads else len(w)
    if w[:first].strip():
        abilities.append(([], 0, first))
    for i, h in enumerate(heads):
        end = heads[i + 1][0][0] if i + 1 < len(heads) else len(w)
        abilities.append((h, h[-1][1], end))
    return abilities


def parse_text(orig, field, card):
    """Parse one text field ("e" effect or "t" trigger) into abilities + unparsed + coverage."""
    w = normalize(orig)
    parens = paren_spans(w)
    wm = list(w)
    for s, e in parens:                        # reminder text is covered, and kept out of the patterns
        for i in range(s, e):
            wm[i] = " "
    wm = "".join(wm)
    abilities, unparsed, covered_all = [], [], list(parens)
    for head, lo, hi in split_abilities(wm):
        abil = {"f": field, "timing": [], "q": orig[(head[0][0] if head else lo):hi].strip(), "at": [head[0][0] if head else lo, hi]}
        for s, e, name in head:
            covered_all.append((s, e))
            name = _MASKED.get(name, name)
            if name in TIMINGS:
                abil["timing"].append(TIMINGS[name])
            elif name in KEYWORDS:
                abil.setdefault("keywords", []).append(name)
            elif name == "Once Per Turn":
                abil.setdefault("gates", {})["once_per_turn"] = True
            elif name.startswith("DON!! x"):
                abil.setdefault("gates", {})["don"] = int(name[7:])
        if not abil["timing"]:
            abil["timing"] = ["keyword"] if abil.get("keywords") else ["static"]
        # costs: before the first top-level ":" (not "Choose one:")
        body = wm[lo:hi]
        colon = None
        for m in re.finditer(r":", body):
            if not re.search(r"[Cc]hoose one\s*$", body[:m.start()]):
                colon = lo + m.start()
                break
        sections = [("cost", lo, colon), ("effect", colon + 1, hi)] if colon is not None else [("effect", lo, hi)]
        if colon is not None:
            covered_all.append((colon, colon + 1))
        for section, s, e in sections:
            cov = match_section(orig, wm, s, e, section, abil, card)
            covered_all.extend(cov)
            for gs, ge in gaps(wm, s, e, cov):
                unparsed.append({"f": field, "q": orig[gs:ge], "at": [gs, ge]})
        if abil.get("conditions"):
            abil["conditions"].sort(key=lambda r: r["at"][0])
        abilities.append(abil)
    # coverage = classified share of the non-space characters
    total = sum(1 for ch in orig if not ch.isspace())
    miss = sum(sum(1 for ch in orig[u["at"][0]:u["at"][1]] if not ch.isspace()) for u in unparsed)
    return abilities, unparsed, total, miss

# ---------------------------------------------------------------- cards

def load_cards(path=CARDS_CSV):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    by_base, blocks = {}, collections.defaultdict(set)
    for r in rows:
        base = VARIANT.sub("", r["id"])
        if r.get("blockIcon"):
            blocks[base].add(r["blockIcon"])
        cur = by_base.get(base)
        # prefer the plain base id; otherwise the lowest-numbered variant (as index.html does)
        if cur is None or not VARIANT.search(r["id"]) or (VARIANT.search(cur["id"]) and r["id"] < cur["id"]):
            by_base[base] = r
    return by_base, blocks


def num(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_card(base, r, blocks):
    card = {
        "id": base, "name": r["name"], "cat": r["category"],
        "colors": [c for c in r["colors"].split("|") if c],
        "types": [t for t in r["types"].split("|") if t],
        "cost": num(r["cost"]), "power": num(r["power"]), "counter": num(r["counterValue"]),
        "life": num(r["life"]), "blocks": sorted(blocks.get(base, {r["blockIcon"]}) - {""}),
        "attr": r.get("attribute") or "",
    }
    abilities, unparsed, total, miss = [], [], 0, 0
    for field, text in (("e", r["effect"]), ("t", r["trigger"])):
        if text.strip():
            a, u, t, m = parse_text(text, field, card)
            if field == "t":
                for ab in a:
                    if ab["timing"] == ["static"]:
                        ab["timing"] = ["trigger"]
            abilities += a
            unparsed += u
            total += t
            miss += m
    kws = sorted({k for a in abilities if a["timing"] == ["keyword"] for k in a.get("keywords", [])})
    card["keywords"] = kws
    # "Also treat this card's name as [X]": the card counts as [X] for every [Name] reference
    card["aliases"] = [n for a in abilities for e in a.get("effects", []) if e["k"] in ("name_alias", "deck_rule")
                       and "treat this card's name as" in e["q"] for n in NAME_RE.findall(e["q"])]
    # "Under the rules of this game, you may have any number of this card in your deck"
    card["any_copies"] = any(e["k"] == "deck_rule" and "any number of this card" in e["q"] for a in abilities for e in a.get("effects", []))
    card["abilities"] = abilities
    card["unparsed"] = unparsed
    card["roles"] = roles(card)
    card["conf"] = round(1 - miss / total, 3) if total else 1.0
    card["_chars"] = (total, miss)
    card["has_trigger"] = bool(r["trigger"].strip())
    return card


REMOVAL_KINDS = {"ko", "bounce", "bottom", "opp_to_life", "trash_opp", "freeze"}
FINISH_KW = {"Rush", "Rush: Character", "Double Attack", "Banish", "Unblockable"}


def roles(card):
    """What a card does in a deck, most important first (the graph's node ring uses the first):
    removal, searcher, engine, finisher, blocker, counter, body. Defined in PROJECT_GUIDE.md §18."""
    effects = [r for a in card["abilities"] if a["timing"] != ["keyword"] for r in a.get("effects", [])]
    out = []
    def hits_opp(r):
        f = r.get("f") or {}
        return f.get("owner") == "opp" or (f.get("owner") is None and not f.get("self"))
    if any((r["k"] in REMOVAL_KINDS and hits_opp(r)) or (r["k"] == "rest" and (r.get("f") or {}).get("owner") == "opp"
           and "DON" not in (r.get("f") or {}).get("cat", [])) for r in effects):
        out.append("removal")
    if any(r["k"] in ("search", "add_from_trash") for r in effects):
        out.append("searcher")
    if any(r["k"] in ("draw", "play", "add_don", "give_don", "cost_reduce", "don_active") or
           (r["k"] == "set_active" and (r.get("f") or {}).get("owner") == "own") for r in effects):
        out.append("engine")
    if (set(card["keywords"]) & FINISH_KW or any(r["k"] == "grant_kw" and r.get("kw") in FINISH_KW and (r.get("f") or {}).get("self") for r in effects)
            or any(r["k"] == "opp_life_trash" for r in effects) or (card["cat"] == "CHARACTER" and (card["power"] or 0) >= 9000)):
        out.append("finisher")
    if "Blocker" in card["keywords"]:
        out.append("blocker")
    if (card["cat"] == "CHARACTER" and (card["counter"] or 0) >= 2000) or (card["cat"] == "EVENT" and card["counter"]):
        out.append("counter")
    if card["cat"] == "CHARACTER" and not out:
        out.append("body")
    return out


def build(path=CARDS_CSV):
    by_base, blocks = load_cards(path)
    cards, total, miss, phrases = {}, 0, 0, collections.Counter()
    for base in sorted(by_base):
        c = parse_card(base, by_base[base], blocks)
        t, m = c.pop("_chars")
        total += t
        miss += m
        for u in c["unparsed"]:
            phrases[re.sub(r"\d+", "N", " ".join(u["q"].split()[:6]))] += 1
        cards[base] = c
    return cards, total, miss, phrases


def write_atomic(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def main():
    cards, total, miss, phrases = build()
    by_base, _ = load_cards()
    n = len(cards)
    old_n = 0
    if OUT.exists():
        try:
            old_n = len(json.loads(OUT.read_text(encoding="utf-8")).get("cards", {}))
        except Exception:
            old_n = 0
    if n == 0 or n < len(by_base) * MIN_KEEP_RATIO or (old_n and n < old_n * MIN_KEEP_RATIO):
        print(f"parse_effects: only {n} cards (CSV {len(by_base)}, last file {old_n}); refusing to write {OUT.name}")
        sys.exit(1)
    coverage = 1 - miss / total if total else 1.0
    full = sum(1 for c in cards.values() if c["conf"] >= 0.999)
    data = {
        "version": IR_VERSION,
        "coverage": {"chars": round(coverage, 4), "cards": n, "fully_parsed": full,
                     "unparsed_top": [[p, k] for p, k in phrases.most_common(20)]},
        "tokens": TOKENS,
        "cards": cards,
    }
    new = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    if OUT.exists() and OUT.read_text(encoding="utf-8") == new:
        print("parse_effects: no change")
    else:
        write_atomic(OUT, data)
    print(f"parse_effects: {n} cards, coverage {coverage:.1%} of effect text classified, "
          f"{full} cards fully parsed ({full / n:.0%})")
    print("Top 20 unparsed phrases (extend PATTERNS for these):")
    for p, k in phrases.most_common(20):
        print(f"  {k:4d}  {p}")


if __name__ == "__main__":
    main()

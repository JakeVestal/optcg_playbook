# Deck optimization: notes for later (tabled, not built)

Written 2026-12-20 alongside Deck Lab (PROJECT_GUIDE.md §18). Nothing here is built. These notes record
the plan so a later session starts from it instead of from scratch.

## The problem

Deck building is optimization over a **set function**: choose 50 cards, at most 4 copies each, from the
legal pool for a Leader. The landscape is high-dimensional and jagged:
- **Card value isn't additive.** Synergy and anti-synergy mean a card's worth depends on the rest of the
  deck (Camie rests a Character, Megalo K.O.s rested ones; neither is much alone).
- **Hard constraints**: the Leader's colors, 4 copies (unless "any number of this card"), Standard
  legality, the Leader's own deck rules (DON!! deck size, "only {X} type cards", cost caps), bans,
  restricted cards and **banned pairs**.
- **The game is noisy**: hidden information, draws, Life triggers, the opponent's choices.

## Two entry strategies (the owner's)

- **(a) Seed-first**: start from a card or combo, grow a cluster along interaction edges, then find the
  best Leader for it. Deck Lab's Seed mode is the exploration version of this.
- **(b) Leader-first**: pick a Leader, then build around its conditions.

**Recommendation: Leader-first as the outer loop.** The Leader fixes colors, Life and conditions (and
Bandai balances by Leader). Use seed clusters and packages as building blocks *inside* it. Also run
seed-first now and then to find cores no current Leader exploits well (a new Leader may be printed for them).

## Methods to try later

1. **Graph-based core expansion**: greedy, with interaction terms. Start from a package core
   (`data/packages.json`) or a seed, add the card with the best marginal gain = Σ deck-weighted edges
   into the current deck (anti subtracts) + a small bonus for the weakest radar axis, until 50. This is
   what Deck Lab's "Possible additions" does one card at a time.
2. **Genetic or simulated-annealing search over copy counts**, with the constraints as hard rules and the
   objective from (1) or from simulation (3). Moves: swap one card, change a copy count, swap a package.
3. **A rules engine that executes the ability IR** (`data/card_effects.json`) with self-play, measured
   against a field of the tracked decks in `saved_states/`. This is the only way to fill the edges'
   `measured` field with real numbers instead of heuristics.
4. **Report the "ultimate" deck's exploitability**: the win rate of the best counter-deck against it. A
   deck that wins on average but loses badly to one answer isn't dominant.

## What a prototype found (direction only)

A prototype simulator built from abstract cards, not real ones. Win-rate changes in points, against a
mirror match, for 4 copies unless stated:
- A 10-cost Rush payoff alone: **+1.4** at 4 copies, **−7.4** at 8 (it clogs the curve). Next to a "play
  a Character from hand for free" enabler, the same payoff added **+4.4 points of pure interaction**. The
  same card flips sign with context.
- A searcher alone: **−2.5**; with the enabler **+3.8**; with the payoff **+3.0**.
- **Anti-synergy is real and large**: the Rush payoff with "K.O. if you control 3 or more of a type"
  measured **−9.2**. Both compete for the same scarce resource, cheap bodies on the board. (Deck Lab
  models this one: a cost 8+ Character vs a "3+ Characters" condition is an anti edge.)

**Caveat:** simulation results depend heavily on how good the AI play policy is and how faithful the
effect engine is. A weak policy undervalues cards that need careful sequencing; an unfaithful engine
rewards whatever it gets wrong.

## What to expect

An "ultimate deck" that beats every Leader most likely doesn't exist in a healthy environment:
metagames tend to be **cyclical** (rock-paper-scissors between archetypes). The useful output is a
**ranked set of strong cores plus the matchups each one loses**. And when a tool *does* find a dominant
deck, that is exactly the signal Bandai acts on with bans and banned pairs.

## Building blocks Deck Lab already has

- The ability IR with exact source spans (`data/card_effects.json`, `scripts/parse_effects.py`).
- Typed, weighted, explained edges, Python reference + JS port kept identical by a parity test.
- Deck metrics: curve vs DON!!, attack thresholds, counters, hypergeometric consistency and combo
  odds, removal coverage, the radar, legality.
- Packages and families of Standard cards with cohesion, stability and Leader support
  (`data/packages.json`), validated against `ai_guidance/known_packages.json`.

Missing before any of this: a ban-list / restricted / banned-pair data file (the page says "Ban list not
checked"), and a rules engine.

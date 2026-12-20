#!/usr/bin/env python3
"""Tests for scripts/parse_effects.py on real cards from data/cards.csv.

Run: python3 scripts/test_parse_effects.py
Each test first checks that the card's CSV text still says what the expectation is based on, so a
change to the card list fails loudly here instead of silently testing something else.
"""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parse_effects as pe  # noqa: E402

BY_BASE, BLOCKS = pe.load_cards()


def card(cid):
    return pe.parse_card(cid, BY_BASE[cid], BLOCKS)


def recs(c, section):
    return [r for a in c["abilities"] for r in a.get(section, [])]


def toks(c, side):
    return [t for a in c["abilities"] for t in a.get(side, [])]


def text(cid):
    r = BY_BASE[cid]
    return r["effect"] + " " + r["trigger"]


class Examples(unittest.TestCase):
    def test_camie_eb03_015_rests_cost_2(self):
        self.assertIn("rest up to 1 of your opponent's Characters with a cost of 2 or less", text("EB03-015"))
        c = card("EB03-015")
        rested = [t for t in toks(c, "produces") if t["t"] == "opp_char_rested"]
        self.assertEqual(len(rested), 1)
        self.assertEqual(rested[0].get("cost_max"), 2)
        self.assertIn("rest_self", [r["k"] for r in recs(c, "costs")])
        self.assertIn("give_don", [r["k"] for r in recs(c, "effects")])

    def test_camie_eb05_012_rests_cost_6(self):
        self.assertIn("with a cost of 6 or less", text("EB05-012"))
        c = card("EB05-012")
        rested = [t for t in toks(c, "produces") if t["t"] == "opp_char_rested"]
        self.assertEqual(rested[0].get("cost_max"), 6)
        self.assertEqual(c["abilities"][0]["timing"], ["on_play"])

    def test_megalo_consumes_rested_power_8000(self):
        self.assertIn("rested Characters with 8000 power or less", text("EB04-018"))
        c = card("EB04-018")
        need = [t for t in toks(c, "consumes") if t["t"] == "opp_char_rested"]
        self.assertEqual(len(need), 1)
        self.assertEqual(need[0].get("power_max"), 8000)
        ko = [r for r in recs(c, "effects") if r["k"] == "ko"][0]
        self.assertEqual(ko["f"]["state"], "rested")
        self.assertEqual(ko["f"]["owner"], "opp")

    def test_vander_decken_fishman_cost_then_ko_rested(self):
        self.assertIn("trash 1 {Fish-Man} type card from your hand", text("OP06-033"))
        c = card("OP06-033")
        cost = [r for r in recs(c, "costs") if r["k"] == "trash_hand"][0]
        self.assertEqual(cost["f"]["types"], ["Fish-Man"])
        self.assertEqual(cost["f"]["alt"]["names"], ["The Ark Noah"])
        ko = [r for r in recs(c, "effects") if r["k"] == "ko"][0]
        self.assertEqual(ko["f"]["state"], "rested")
        self.assertEqual(c["unparsed"], [])

    def test_shanks_rush_and_blocker_restriction_not_blocker(self):
        t = text("OP01-120")
        self.assertTrue(t.startswith("[Rush]"))
        self.assertIn("cannot activate a [Blocker] Character that has 2000 or less power", t)
        c = card("OP01-120")
        self.assertEqual(c["keywords"], ["Rush"])          # the CSV tags say BLOCKER; the card is not a Blocker
        cannot = [r for r in recs(c, "effects") if r["k"] == "cannot"][0]
        self.assertEqual(cannot["who"], "opp")
        self.assertEqual(cannot["kw"], "Blocker")
        self.assertEqual(cannot["f"].get("power_max"), 2000)
        self.assertIn("when_attacking", [t for a in c["abilities"] for t in a["timing"]])

    def test_linlin_op03_114_leader_type_and_life(self):
        self.assertIn("If your Leader has the {Big Mom Pirates} type", text("OP03-114"))
        c = card("OP03-114")
        cond = recs(c, "conditions")[0]
        self.assertEqual(cond["k"], "leader_type")
        self.assertEqual(cond["types"], ["Big Mom Pirates"])
        kinds = [r["k"] for r in recs(c, "effects")]
        self.assertIn("life_add", kinds)
        self.assertIn("opp_life_trash", kinds)
        self.assertIn("life_plus", [t["t"] for t in toks(c, "produces")])

    def test_linlin_eb03_034_draw_topdeck_don_and_on_ko_life(self):
        t = text("EB03-034")
        self.assertIn("[On K.O.] DON!! −1: Add up to 1 card from the top of your deck to the top of your Life cards", t)
        c = card("EB03-034")
        on_play = [a for a in c["abilities"] if "on_play" in a["timing"]][0]
        kinds = [r["k"] for r in on_play["effects"]]
        self.assertIn("draw", kinds)
        self.assertIn("place_hand_top", kinds)
        self.assertIn("add_don", kinds)
        on_ko = [a for a in c["abilities"] if "on_ko" in a["timing"]][0]
        self.assertEqual([r["k"] for r in on_ko["costs"]], ["don_minus"])
        self.assertEqual(on_ko["costs"][0]["n"], 1)
        self.assertEqual([r["k"] for r in on_ko["effects"]], ["life_add"])

    def test_leader_oden_static_type_counter(self):
        self.assertIn("All of your {Land of Wano} type Character cards without a Counter have a +1000 Counter", text("EB01-001"))
        c = card("EB01-001")
        self.assertEqual(c["cat"], "LEADER")
        static = c["abilities"][0]
        self.assertEqual(static["timing"], ["static"])
        cs = [r for r in static["effects"] if r["k"] == "counter_static"][0]
        self.assertEqual(cs["f"]["types"], ["Land of Wano"])
        self.assertTrue(cs["f"]["no_counter"])
        self.assertEqual(cs["n"], 1000)
        atk = [a for a in c["abilities"] if "when_attacking" in a["timing"]][0]
        self.assertEqual(atk["gates"]["don"], 1)


    def test_type_including_is_a_type_not_a_color(self):
        # Limejuice: "a type including "Red-Haired Pirates"": the "Red" in a quoted type isn't a color
        self.assertIn('type including "Red-Haired Pirates"', text("OP17-032"))
        f = [r for r in recs(card("OP17-032"), "effects") if r["k"] == "search"][0]["f"]
        self.assertEqual(f.get("type_includes"), ["Red-Haired Pirates"])
        self.assertNotIn("colors", f)

    def test_or_alternatives(self):
        # Hiyori: "<Slash> attribute card or green Event" is either one, not both
        self.assertIn("<Slash> attribute card or green Event", text("OP12-028"))
        f = [r for r in recs(card("OP12-028"), "effects") if r["k"] == "search"][0]["f"]
        self.assertEqual(f["any"], [{"attr": ["Slash"]}, {"cat": ["EVENT"], "colors": ["Green"]}])
        # Ace: "[Monkey.D.Luffy] or up to 1 card with a type including ..."
        f = [r for r in recs(card("OP16-118"), "effects") if r["k"] == "search"][0]["f"]
        self.assertEqual([sorted(x) for x in f["any"]], [["names"], ["type_includes", "upto"]])
        # Crocodile: a trailing "with a cost of 5 or less" covers both alternatives
        self.assertIn("with a cost of 5 or less", text("OP09-046"))
        f = [r for r in recs(card("OP09-046"), "effects") if r["k"] == "play"][0]["f"]
        self.assertEqual([x.get("cost_max") for x in f["any"]], [5, 5])

    def test_deck_rules(self):
        # "Under the rules of this game" stops at the sentence's own end ("... and when ..." is another clause)
        q = [r["q"] for r in recs(card("P-117"), "effects") if r["k"] == "deck_rule"]
        self.assertEqual(q, ["Under the rules of this game, you can only include {East Blue} type cards in your deck"])
        self.assertTrue(card("OP18-093")["any_copies"])
        self.assertIn("Trafalgar Law", card("EB04-038")["aliases"])

    def test_power_and_cost_phrasings(self):
        # "a base power of 0" (exact), "a base power of 6000 or less", "a cost 5 or less" (no "of")
        ko = lambda cid: next(r["f"] for r in recs(card(cid), "effects") if r["k"] == "ko")
        self.assertEqual((ko("OP14-064").get("power_min"), ko("OP14-064").get("power_max")), (0, 0))
        self.assertEqual(ko("OP14-062").get("power_max"), 6000)
        self.assertEqual(ko("OP10-079").get("cost_max"), 5)


class WholePool(unittest.TestCase):
    """Every quote is the exact source text: the parser never invents text."""

    def test_spans_are_exact(self):
        for cid, r in BY_BASE.items():
            c = pe.parse_card(cid, r, BLOCKS)
            src = {"e": r["effect"], "t": r["trigger"]}
            for a in c["abilities"]:
                for sec in ("conditions", "costs", "effects"):
                    for rec in a.get(sec, []):
                        s, e = rec["at"]
                        self.assertEqual(src[a["f"]][s:e], rec["q"], f"{cid} {rec['k']}")
            for u in c["unparsed"]:
                s, e = u["at"]
                self.assertEqual(src[u["f"]][s:e], u["q"], cid)

    def test_keyword_only_from_headers(self):
        # Blocker as a printed keyword: the ability starts with [Blocker], not "cannot activate a [Blocker]"
        for cid in ("OP01-120", "ST01-002"):
            self.assertNotIn("Blocker", card(cid)["keywords"])


if __name__ == "__main__":
    unittest.main(verbosity=1)

"""6 Dec: topics that claim a current event no live line backs are dropped, and a video's title, description, caption and
on-screen hook may state only facts its fact-checked narration states.

Clutch Tales 30 Nov 'Scoot Henderson's 50-point triple-double in his rookie season (Nov 27 2026)' (now_hook 'went
viral ... 12 M TikTok views ... r/nba'; the only trend that day was 'ja morant'): the fact check took the false line out
of the narration and the Short still went out titled 'Scoot Henderson 50 PTS' with the fake game in its description.
Ending Decoded 6 Dec 'The Last of Us Season 2 Finale' (now_hook 'season 2 premiere week (Dec 2026)', no trend): the
description put the Season 1 hospital ending in Season 2."""
import inspect

import pytest

from engine import story, weekly

SCOOT = {"topic": "Scoot Henderson’s 50‑point triple‑double in his rookie season (Nov 27 2026)",
         "angle": "The rookie who shattered every NBA record in one night – Scoot Henderson’s 50‑point, 15‑assist, "
                  "12‑rebound masterpiece",
         "now_hook": "Trending on social media after the game went viral on Nov 28, 2026 – the clip has 12 M TikTok views "
                     "and is the top discussion thread on r/nba right now"}
LIVE_SCOOT = ['Trending search in the US: "ja morant" (20,000+ searches). Angle idea: The grueling comeback story of Ja '
              'Morant returning after a month-long hamstring battle',
              "PLANNED EARLIER (keep it only if nothing above beats it on scroll-stop): Jamie Vardy: From Non-League "
              "Factory Worker to Premier League Record Breaker"]
TLOU = {"topic": "The Last of Us Season 2 Finale: The Hidden Meaning Behind Joel's Lie", "angle": "",
        "now_hook": "season 2 premiere week (Dec 2026) – viewers are re‑watching the finale and flooding forums"}


def test_invented_current_events_have_no_live_line():
    assert weekly.unbacked_now(SCOOT, LIVE_SCOOT, 2026)                    # nobody named Scoot Henderson today
    assert weekly.unbacked_now(TLOU, [], 2026) == "premiere week"           # no trend at all for the channel
    usmx = {"topic": "USA vs. Mexico 2026 World Cup Qualifier – The 5‑Goal Comeback", "now_hook": "World Cup hype"}
    assert weekly.unbacked_now(usmx, ["India vs Sri Lanka ODI series (13, 16, 19 Dec) (13 Dec)"], 2026)


def test_backed_or_merely_vague_topics_stay():
    kept = [
        ({"topic": "Avengers Doomsday Trailer Breakdown", "now_hook": "The trailer just dropped and is exploding"},
         ['Trending on YouTube in the US today: "Avengers: Doomsday | Teaser" (21,000,000 views)']),
        ({"topic": "Ja Morant's comeback from a hamstring injury", "now_hook": "he returned last night"}, LIVE_SCOOT),
        ({"topic": "Why Nvidia's Stock Crashed Despite Record Earnings", "now_hook": "Black Friday (Nov 27 2026)"},
         ["Black Friday deals and the psychology of shopping (27 Nov)"]),               # a calendar line backs it
        ({"topic": "Cristiano Ronaldo Bicycle Kick vs Juventus in 2018 Champions League",
          "now_hook": "UEFA Champions League matchday trends and global football viral clips."}, []),
        ({"topic": "The Dancing Plague of 1518", "now_hook": "Ties into modern viral dancing trends on TikTok"}, []),
        ({"topic": "Why Steam's Winter Sale Crashes Every Year", "now_hook": "launch this month (December 2026)"}, []),
        ({"topic": "Miracle on Ice 1980", "now_hook": "evergreen"}, []),
    ]
    for t, live in kept:
        assert weekly.unbacked_now(t, live, 2026) == "", t["topic"]


class _Brain:
    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def ask_json(self, role, prompt, temperature=0.9):
        self.prompts.append((role, prompt))
        return self.answers.pop(0), type("R", (), {"provider": "test"})()


def _quiet_picker(monkeypatch, demand=()):
    monkeypatch.setattr(weekly, "past_topics", lambda cid: [])
    monkeypatch.setattr("engine.topic_bank.hints", lambda cid, avoid=None: list(demand))
    monkeypatch.setattr("engine.topic_proof.proof", lambda topic, ch, log=print: {"tier": "unknown"})


def test_the_picker_drops_an_unbacked_event_and_asks_again(monkeypatch):
    _quiet_picker(monkeypatch, demand=["Scoot Henderson: 2.1M Wikipedia views this year"])   # demand is not news
    good = {"topic": "Ja Morant's month-long hamstring comeback", "angle": "a", "now_hook": "Ja Morant is trending",
            "scroll_stop": 9}
    other = {"topic": "Jamie Vardy: factory worker to Premier League champion", "angle": "b", "now_hook": "evergreen",
             "scroll_stop": 9}
    brain = _Brain([{"topics": [dict(SCOOT, scroll_stop=9), good]}, {"topics": [other]}])
    logs = []
    ch = {"id": "x", "name": "X", "niche": "sports", "market": "US", "type": "story"}
    got = weekly.pick_topics(brain, ch, 2, hints=LIVE_SCOOT, log=logs.append)
    assert [t["topic"] for t in got] == [good["topic"], other["topic"]]
    assert any("Topic dropped ('Nov 27 2026'" in m for m in logs)
    assert "an invented current event" in brain.prompts[-1][1]


@pytest.mark.parametrize("rule", ["sourced_numbers", "own_article"])
def test_a_sourced_channel_drops_topics_whose_figures_no_article_gives(monkeypatch, rule):
    _quiet_picker(monkeypatch)
    monkeypatch.setattr("engine.story._wiki_hits", lambda q, n=3, lang="en": ["Earth"])
    monkeypatch.setattr("engine.topic_proof.proof", lambda topic, ch, log=print: {"tier": "none", "top": []})
    text = "[Pet Rock] Dahl sold nearly 1.5 million Pet Rocks for just under $4 each; the price in 2,025 cents"
    monkeypatch.setattr("engine.story.reference_notes", lambda topic, chars=4000: {
        "text": text if topic.startswith("Pet Rock") else "", "titles": ["Pet Rock"] if topic.startswith("Pet Rock") else []})
    good = {"topic": "Pet Rock: plain rocks for $4", "angle": "a", "scroll_stop": 9}
    invented = {"topic": "Pet Rock: the $300 million rock", "angle": "b", "scroll_stop": 9}
    unknown = {"topic": "The $12 Billion Gift Card Trap", "angle": "c", "scroll_stop": 9}
    brain, logs = _Brain([{"topics": [invented, unknown, good]}, {"topics": []}]), []
    ch = {"id": "x", "name": "X", "niche": "money", "market": "US", "type": "story", "content_rules": {rule: True}}
    assert [t["topic"] for t in weekly.pick_topics(brain, ch, 2, log=logs.append)] == [good["topic"]]
    assert any("does not give $300" in m for m in logs) and any("no Wikipedia article" in m for m in logs)


def test_a_topic_needs_the_article_it_names(monkeypatch):
    monkeypatch.setattr("engine.story.reference_notes", lambda topic, chars=4000: {"text": "in 1995", "titles": ["New York Knicks"]})
    assert "no Wikipedia article is called '1995 Eastern" in weekly.source_gap({"topic": "1995 Eastern Conference Semifinals: eight points"})
    assert weekly.source_gap({"topic": "New York Knicks: the longest night"}) == ""


def test_topics_are_kept_while_wikipedia_does_not_answer(monkeypatch):
    monkeypatch.setattr("engine.story.reference_notes", lambda topic, chars=4000: {"text": "", "titles": []})
    monkeypatch.setattr("engine.story._wiki_hits", lambda q, n=3, lang="en": [])
    assert weekly.source_gap({"topic": "Kick Six: the last second at Auburn", "angle": "a"}) == ""


NARRATION = ["In that last season ending, Joel didn't save Ellie out of love.", "He saved her because he was selfish.",
             "In the finale, Joel kills an entire hospital of Fireflies to stop a fatal brain surgery."]


def _script(**kw):
    s = {"title": "Scoot Henderson 50 PTS 🏀", "title_options": ["Scoot Henderson 50 PTS 🏀", "Why Joel's choice was selfish",
                                                                 "Season 2's darkest secret"],
         "summary": "The Last of Us Season 2 ending features Joel taking Ellie from the hospital.\nWas it love?",
         "instagram_caption": "Was Joel selfish? 🤔", "hook_text": "He lied to her",
         "beats": [{"narration": n} for n in NARRATION]}
    s.update(kw)
    return s


def test_title_and_description_follow_the_checked_narration():
    checker = {"wrong": [{"n": 1, "fact": "50 points"}, {"n": 2, "fact": "Season 2"},
                         {"n": 6, "fact": "Season 2"}]}            # 5 = 'Why Joel's...' fits, 6 = 'Season 2's...'
    fixed = {"fixes": [{"n": 1, "text": "In The Last of Us finale, Joel takes Ellie from the hospital.\nWas it love?"}]}
    brain, logs = _Brain([checker, fixed]), []
    out = story.check_meta(brain, _script(), log=logs.append)
    assert out["title"] == "Why Joel's choice was selfish"                  # the first fitting title option
    assert out["title_options"] == ["Why Joel's choice was selfish"]        # the wrong ones are gone
    assert out["summary"].startswith("In The Last of Us finale")
    assert out["instagram_caption"] == "Was Joel selfish? 🤔" and out["hook_text"] == "He lied to her"
    assert out["_meta_check"]["checked"] and len(out["_meta_check"]["wrong"]) == 3
    assert [r for r, _ in brain.prompts] == ["checker", "writer"]
    assert "In that last season ending" in brain.prompts[0][1] and "6. another title: Season 2's" in brain.prompts[0][1]


def test_a_wrong_title_with_no_spare_option_is_rewritten():
    brain = _Brain([{"wrong": [{"n": 1, "fact": "50 points"}]}, {"fixes": [{"n": 1, "text": "Joel's selfish choice"}]}])
    out = story.check_meta(brain, _script(title_options=[]), log=lambda *a: None)
    assert out["title"] == "Joel's selfish choice" and out["title_options"] == ["Joel's selfish choice"]


def test_a_clean_script_is_marked_and_left_alone():
    brain = _Brain([{"wrong": []}])
    s = _script(title="Why Joel's choice was selfish", title_options=["Why Joel's choice was selfish"])
    out = story.check_meta(brain, s, log=lambda *a: None)
    assert out["_meta_check"] == {"checked": True, "wrong": []}
    assert {k: v for k, v in out.items() if k != "_meta_check"} == s and len(brain.prompts) == 1


def test_no_brain_or_a_failing_checker_never_stops_the_video():
    s = _script()
    assert story.check_meta(None, s) is s

    class Down:
        def ask_json(self, *a, **k):
            raise RuntimeError("503 busy")
    logs = []
    assert story.check_meta(Down(), s, log=logs.append) is s and "check skipped" in logs[0]


def test_make_checks_titles_once_after_the_facts():
    src = inspect.getsource(story.make)
    at = src.index("check_facts(channel, script)")
    assert src.index("check_meta(brain, script, log") > at
    assert 'not script.get("_meta_check")' in src[at:src.index("check_meta(brain, script, log")]
    after = src[src.index("check_meta(brain, script, log"):]                  # 7 Dec: a rewritten Short title is
    assert after.index("shorten_title(brain, script, log)") < after.index("cap_long_beats")   # fitted to 20-40 again

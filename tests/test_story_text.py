"""Story text rules: Reel hook is a whole phrase, Instagram gets no YouTube-only tags, honest AI line."""
from engine import story


def test_reel_hook_is_a_complete_phrase():
    s = {"hook_text": "1¢ coin. 3.69¢ to make.", "title": "Why a Penny Costs Almost 4 Cents to Make",
         "title_options": ["Why a Penny Costs Almost 4 Cents to Make", "This 1-Cent Coin Cost 3.69 Cents"]}
    assert story._alt_hook(s) == "This 1-Cent Coin Cost 3.69 Cents"            # the whole title that fits
    long_only = {"hook_text": "x", "title_options": ["The Day a Whole Lake Vanished Into a Salt Mine Under Louisiana"]}
    hook = story._alt_hook(long_only)
    assert len(hook.split()) <= 8 and hook.split()[-1].lower() not in story.HANGING


def test_description_ai_line_and_single_disclaimer():
    ch = {"name": "Money Cheat Codes", "hashtags": ["#money"],
          "content_rules": {"disclaimer": "Education only, not financial advice."}}
    photos_only = story.build_description(ch, {"hook_text": "h", "summary": "S. Education only, not financial advice."},
                                          ["Pile of pennies (CC0), Wikimedia Commons"])
    assert photos_only.count("not financial advice") == 1
    assert "AI-generated" not in photos_only and "AI voice" in photos_only
    with_ai = story.build_description(ch, {"hook_text": "h", "summary": "S."}, ["AI-generated image"])
    assert "some visuals are AI-generated" in with_ai and with_ai.count("not financial advice") == 1


def test_instagram_tags_drop_youtube_only_ones():
    assert "#shorts" in story.YT_ONLY_TAGS
    tags = [t for t in dict.fromkeys(["#penny", "#shorts", "#money", "#YouTubeShorts"]) if t.lower() not in story.YT_ONLY_TAGS]
    assert tags == ["#penny", "#money"]


def test_officials_photos_need_the_person_in_the_scene():
    meta = "Secretary of Labor Elaine L. Chao speaks at a Mine Safety and Health Administration event, Washington"
    assert story.OFFICIAL.search(meta)
    assert not story._shares_name(meta, "The drill hit the wrong mine and the lake drained")   # generic words only
    assert story._shares_name(meta, "Elaine Chao announced new mine safety rules")
    assert not story.OFFICIAL.search("Salt mine tunnel, Avery Island, Louisiana")


def test_stock_pictures_need_a_real_keyword_match():
    assert not story._lexical_ok("memory", "Old woman portrait wrinkles close up")
    assert not story._lexical_ok("idea TV show", "chalkboard with handwriting")
    assert story._lexical_ok("Genoa harbor 1872", "Aerial view of Genoa city and port")
    assert story._lexical_ok("salt mine Louisiana", "Salt mine tunnel, Avery Island, Louisiana")
    assert story._lexical_ok("", "anything")                      # no query words: nothing to check


def test_ancient_channels_never_get_modern_people_or_scenes():
    assert story.MODERN.search("Karna Kumar, Indian entrepreneur, at a startup event in 2016")
    assert story.MODERN.search("Destroyed house after shelling, soldiers inspect the ruins")
    assert not story.MODERN.search("Konark Sun Temple chariot wheel, 13th century, Odisha")
    assert not story.MODERN.search("Bronze sculpture of Surya, Chola period")


def test_fact_fix_never_makes_a_script_worse(monkeypatch):
    verdicts = iter([{"checked": True, "ok": False, "problems": ["wrong year"], "warnings": []},
                     {"checked": True, "ok": False, "problems": ["new mistake 1", "new mistake 2"], "warnings": []},
                     {"checked": True, "ok": False, "problems": ["new mistake 3", "new mistake 4"], "warnings": []}])
    monkeypatch.setattr(story, "fact_check", lambda brain, script, deep=False, news="", **kw: next(verdicts))

    def fake_fix(brain, script, wrong, prompt="", **kw):
        if prompt:                                                # 23 Nov: the deletion step finds nothing to cut
            return script, 0
        script["beats"][0]["narration"] = "edited"
        return script, 1
    monkeypatch.setattr(story, "fix_script", fake_fix)
    script = {"beats": [{"narration": "original"}], "claims": []}
    out = story.check_and_fix(None, {"content_rules": {}}, script, "topic", "short", log=lambda m: None)
    assert out["beats"][0]["narration"] == "original"            # the first (best) version was kept
    assert out["_fact_check"]["problems"] == ["wrong year"]


def test_unsupported_details_alone_do_not_trigger_a_rewrite(monkeypatch):
    monkeypatch.setattr(story, "fact_check",
                        lambda brain, script, deep=False, news="", **kw: {"checked": True, "ok": True, "problems": [],
                                                                     "warnings": ["x"]})
    monkeypatch.setattr(story, "fix_script", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not fix")))
    out = story.check_and_fix(None, {}, {"beats": [{"narration": "a"}]}, "t", "short", log=lambda m: None)
    assert out["_fact_check"]["warnings"] == ["x"]


def test_heads_of_state_photos_need_their_own_scene():
    meta = "Vladimir Putin and Vladislav Tretiak, President of Russia meeting, Kremlin 2016"
    scene = "Vladislav Tretiak was pulled after the first period"
    assert any(w in meta.lower() and w not in scene.lower() for w in story.SENSITIVE)


def test_without_ai_images_scenes_get_concrete_searches(monkeypatch):
    monkeypatch.setattr(story.visuals, "ai_image_available", lambda: False)
    s = story.normalize_script({"beats": [{"visual": "ai", "narration": "One theory:",
                                           "ai_prompt": "Cinematic wide shot of a 1980 Texaco oil drilling rig, dramatic"}]})
    assert s["beats"][0]["visual"] == "photo" and s["beats"][0]["query"] == "Texaco oil drilling rig"
    assert story.SPACE.search("Whirlpool Galaxy M51, Hubble") and not story.SPACE.search("the lake became a whirlpool")


def test_heroes_never_charts_or_nudity():
    assert story.NUDITY.search("A nude sea nymph painting") and story.NUDITY.search("The Bathers by Cezanne")
    assert not story.NUDITY.search("Venus planet radar image") and not story.NUDITY.search("Elephants bathing in a river")
    assert story.CHART_WORDS.search("Pressure-density curve of seawater, figure 3")


def test_srt_captions_and_seo_tags(tmp_path):
    from engine.clips import Word
    ws = [Word(w, i * 0.4, i * 0.4 + 0.3) for i, w in enumerate("the miracle on ice happened in nineteen eighty at lake placid".split())]
    srt = story.write_srt(ws, tmp_path / "c.srt").read_text(encoding="utf-8")
    assert srt.startswith("1\n00:00:00,000 --> ") and "\n2\n" in srt          # 11 words -> 2 cues of <= 7
    tags = story.seo_tags({"name": "Clutch Tales"}, {"search_phrase": "Miracle on Ice 1980", "hashtags": ["#hockey", "#Olympics"]})
    assert tags[0] == "Miracle on Ice 1980" and "hockey" in tags and tags[-1] == "Clutch Tales"


def test_fit_length_only_removes_and_keeps_the_hook():
    beats = [{"narration": " ".join(["word"] * 12), "visual": "photo", "query": f"q{i}"} for i in range(16)]   # 192 words
    ch = {"spec": {"short_words": "110-135 words"}}

    class B:
        def ask_json(self, role, prompt, temperature=0.3):
            return {"keep": [{"i": i, "narration": " ".join(["word"] * 10)} for i in range(0, 16) if i % 4 != 2]}, None

    out = story.fit_length(B(), ch, {"beats": beats, "_fact_check": {"ok": True}}, log=lambda *a: None)
    n = sum(len(b["narration"].split()) for b in out["beats"])
    assert n == 120 and out["beats"][0]["query"] == "q0" and out["_fact_check"] == {}
    same = story.fit_length(B(), ch, {"beats": beats[:10]}, log=lambda *a: None)     # 120 words: already in range
    assert len(same["beats"]) == 10


def test_on_screen_numbers_follow_the_narration():
    b = {"narration": "Salt water roars in as a 164-foot waterfall.", "big_text": "150-FOOT WATERFALL", "label": "REAL PHOTO · 1980"}
    story._sync_numbers(b)
    assert b["big_text"] == "164-FOOT WATERFALL" and b["label"] == "REAL PHOTO · 1980"
    b2 = {"narration": "They lost 10 to 3, then won 4 to 3.", "big_text": "11-3", "label": ""}
    story._sync_numbers(b2)
    assert b2["big_text"] == ""
    b3 = {"narration": "Ten seconds left.", "big_text": "10 SECONDS", "label": ""}
    story._sync_numbers(b3)
    assert b3["big_text"] == "10 SECONDS"
    for said, card in (("Forty-two points, 15 rebounds, and a place in history.", "42 POINTS"),
                       ("With 46 seconds left, he hit the century mark.", "100 POINTS"),
                       ("Finally, in 1833, he sent a ship to Calcutta.", "16,000 MILES"),
                       ("They paid him $40 million for it.", "$35")):
        other = {"narration": said, "big_text": card}
        story._sync_numbers(other)
        assert other["big_text"] == "", card
    paid = {"narration": "They paid him $40 million, all in cash.", "big_text": "$35 MILLION"}
    story._sync_numbers(paid)
    assert paid["big_text"] == "$40 MILLION"


def test_spoken_figures_without_a_source_are_reworded_or_deleted(monkeypatch):
    told, extra = "Oreo went from 19 ounces to 14.", "Thirty million dollars lands every December."

    def check(brain, script, deep=False, news="", known=None):
        loose = [c for c in script["claims"] if c in (told, extra)]
        known.update({story._claim_key(c): ("no source" if c in loose else "") for c in script["claims"]})
        return {"checked": True, "ok": True, "problems": [], "warnings": loose}

    class Brain:
        def ask_json(self, role, prompt, **kw):
            assert extra in prompt
            if "Two attempts" in prompt:
                return {"edits": [{"i": 2, "old": extra, "new": ""}]}, None
            return {"edits": [{"i": 0, "old": "Oreo went from 19 ounces to 14", "new": "The cookie pack got much lighter"},
                              {"i": 3, "old": "Look at your own shelf", "new": "Some amount vanished"}],
                    "claims": ["Cookie packs got lighter"]}, None
    monkeypatch.setattr(story, "fact_check", check)
    script = {"beats": [{"narration": told}, {"narration": "The cookie pack got much lighter!"}, {"narration": extra},
                        {"narration": "Look at your own shelf."}], "claims": ["Shelves fill up"]}
    rules = {"content_rules": {"sourced_numbers": True}}
    out = story.check_and_fix(Brain(), rules, dict(script), "t", "short", log=lambda m: None)
    assert [b["narration"] for b in out["beats"]] == ["The cookie pack got much lighter.", "Look at your own shelf."]
    assert not out["_fact_check"]["warnings"] and out["claims"] == ["Shelves fill up", "Cookie packs got lighter"]
    assert "_spoken" not in out
    kept = story.check_and_fix(Brain(), {}, dict(script), "t", "short", log=lambda m: None)
    assert kept["beats"][0]["narration"] == told


def test_every_spoken_line_is_checked_and_a_refuted_one_reaches_the_next_draft(monkeypatch):
    asked, told = [], []

    def check(brain, script, deep=False, news="", known=None):
        asked.append(list(script["claims"]))
        bad = [c for c in script["claims"] if "without a ring" in c]
        return {"checked": True, "ok": not bad, "problems": [f"{c} - The reference says he won one in 1981." for c in bad],
                "warnings": [], "bad_claims": bad}

    class Brain:
        def ask_json(self, role, prompt, **kw):
            return {"edits": [{"i": 1, "old": "without a ring", "new": "for his first title as a manager"}], "claims": []}, None
    monkeypatch.setattr(story, "fact_check", check)
    draft = {"beats": [{"narration": "Dusty Baker lit a cigar."}, {"narration": "He managed for decades without a ring."}],
             "claims": ["He debuted in 1968."]}
    monkeypatch.setattr(story, "write_script", lambda b, c, topic, fmt, memory, extra_rules="": told.append(extra_rules) or
                        {**draft, "beats": [dict(b) for b in draft["beats"]], "claims": list(draft["claims"])})
    for name in ("fit_length", "_trim_after_fixes"):
        monkeypatch.setattr(story, name, lambda b, c, s, log=None: s)
    for name in ("phrase_early", "humanize_script"):
        monkeypatch.setattr(story, name, lambda b, s, log=None: s)
    monkeypatch.setattr("engine.legends.from_sources", lambda b, s, c, log=None: s)
    plan = {"ser": None, "pat": None, "ref": {"titles": ["Dusty Baker"]}, "extra": "RULES"}
    channel = {"id": "clutch_tales", "name": "Clutch Tales", "content_rules": {"fact_check": True}}
    out = story._write_fresh(Brain(), channel, "t", "short", None, lambda m: None, plan)
    assert asked[0] == ["He debuted in 1968.", "Dusty Baker lit a cigar.", "He managed for decades without a ring."]
    assert out["beats"][1]["narration"] == "He managed for decades for his first title as a manager."
    assert out["claims"] == ["He debuted in 1968."] and not {"_said", "_refuted"} & set(out)
    story._write_fresh(Brain(), channel, "t", "short", None, lambda m: None, plan, notes="FIXES")
    assert story.REFUTED_RULE not in told[0] and "won one in 1981" in told[1] and told[1].endswith("FIXES")


def test_the_checker_reads_the_whole_article_of_the_story(monkeypatch):
    read = []
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", chars=9000, **k: read.append((titles, chars)) or "x")
    assert story._check_refs({"sources": ["Press Your Luck scandal", "CBS"], "grounded": ["Press Your Luck scandal"]}, "f") == "x\n\nx"
    assert read == [(["Press Your Luck scandal"], 20000), (["CBS"], 9000)]


def test_an_opening_the_article_does_not_say_gives_way_to_a_proven_one(monkeypatch):
    notes = "[Frederic Tudor] His debts far outweighed his income, and he spent parts of 1812 and 1813 in debtor's prison."
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", chars=9000, **k: notes)

    def check(brain, script, known=None, **k):
        known.update({story._claim_key(c): "" if "prison" in c else "not mentioned" for c in script["claims"] if "rich" not in c})
        return {"problems": [], "warnings": ["the article says debtor's prison"]}
    monkeypatch.setattr(story, "fact_check", check)
    offers = [("He spent forty years in prison for ice.", "forty years in a prison for ice"),
              ("Did Frederic Tudor go to prison for ice?", "he spent parts of 1812 and 1813 in debtor's prison"),
              ("Ice made Frederic Tudor a very rich man.", "he spent parts of 1812 and 1813 in debtor's prison"),
              ("Ice sent Frederic Tudor to debtor's prison.", "He spent parts of 1812 and 1813 in debtor’s prison")]

    class Brain:
        routes = {"script": [], "writer": []}

        def ask_json(self, role, prompt, **kw):
            if "made_up" in prompt:
                assert role == "checker" and "2. In 1806 he bought a ship." in prompt and notes in prompt
                return {"made_up": [] if "What if" in prompt else [{"line": 1, "fact": "bankrupt twice"}]}, None
            assert role == "script" and "went bankrupt" not in prompt and "2. In 1806 he bought a ship." in prompt and notes in prompt
            assert "refused by the fact checker: the article says debtor's prison" in prompt
            return {"openings": [{"line": a, "proof": b} for a, b in offers]}, None
    script = {"beats": [{"narration": "He went bankrupt shipping ice, twice."}, {"narration": "In 1806 he bought a ship."}],
              "grounded": ["Frederic Tudor"], "claims": ["He bought a ship."], "search_phrase": "frederic tudor"}
    out = story.true_opening(Brain(), script, log=lambda m: None)
    assert out["beats"][0]["narration"] == "Ice sent Frederic Tudor to debtor's prison." == out["claims"][-1]
    assert script["beats"][0]["narration"].startswith("He went bankrupt")
    assert story.true_opening(Brain(), out, log=lambda m: None) is out
    offers[3] = ("Twelve months behind bars could not stop him.", offers[3][1])
    assert story.true_opening(Brain(), script, log=lambda m: None)["beats"][0]["narration"].startswith("Twelve months")
    del offers[3]
    assert story.true_opening(Brain(), script, log=lambda m: None) is script
    offers.append(("Ice sent Frederic Tudor to debtor's prison.", "He spent parts of 1812 and 1813 in debtor's prison"))
    asks = dict(script, beats=[{"narration": "What if ice was your gold?"}, script["beats"][1]])
    assert story.true_opening(Brain(), asks, log=lambda m: None) is asks


def test_an_invented_detail_gives_way_to_what_the_article_tells(monkeypatch):
    notes = "With no sleep and suffering from a hangover, he boarded the train at 8 am. Over 200 spectators stormed the floor."
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", chars=9000, **k: notes)

    def check(brain, script, known=None, **k):
        known.update({story._claim_key(c): "" if "train" in c else "not mentioned" for c in script["claims"]})
        return {"problems": [], "warnings": []}
    monkeypatch.setattr(story, "fact_check", check)
    lines = ["Nobody filmed his 100 points.", "He came in party clothes, eyes red and heavy.", "It was like a dream.",
             "The scoreboard flickered and the arena shook.", "He ran eighty feet in three seconds."]
    offers = [(lines[1], "He took the 8 am train with a hangover.", "suffering from a hangover, he boarded the train at 8 am"),
              (lines[3], "Over 500 fans ran for the door.", "Over 200 spectators left the floor"),
              (lines[2], "He took the train.", "he boarded the train at 8 am")]
    facts = [{"line": 1, "fact": "no film"}, {"line": 2, "fact": "party clothes"}, {"line": 4, "fact": "it flickered"}, {"line": 9, "fact": "x"}]

    class Brain:
        def ask_json(self, role, prompt, **kw):
            if "made_up" in prompt:
                return {"made_up": facts}, None
            assert f"- {lines[1]} (made up: party clothes)" in prompt and notes in prompt and f"- {lines[2]}" not in prompt
            return {"lines": [{"old": a, "new": b, "proof": c} for a, b, c in offers]}, None
    script = {"beats": [{"narration": x, "query": "red eyes", "emphasis": ["red"]} for x in lines], "grounded": ["The game"],
              "_fact_check": {"ok": True, "warnings": [f"{x} - not mentioned" for x in (lines[0], lines[1], lines[3])]}}
    out = story.true_details(Brain(), script, log=lambda m: None)
    assert [b["narration"] for b in out["beats"]] == [lines[0], offers[0][1], lines[2], lines[4]]
    assert out["beats"][1]["query"] == "" and out["beats"][2]["query"] == "red eyes"
    assert out["_fact_check"]["warnings"] == [f"{lines[0]} - not mentioned"]
    assert script["beats"][1]["narration"] == lines[1]

    class Last:
        def ask_json(self, role, prompt, **kw):
            return ({"made_up": [{"line": 5, "fact": "eighty feet"}]} if "made_up" in prompt else {"lines": []}), None
    assert [b["narration"] for b in story.true_details(Last(), script, log=lambda m: None)["beats"]] == lines[:4]
    facts.clear()
    assert story.true_details(None, script) is script and story.true_details(Brain(), script) is script


def test_a_strong_word_says_no_more_than_the_article(monkeypatch):
    notes = "The reef can be seen from outer space and is the world's biggest single structure made by living organisms. Fish eat the eggs."
    monkeypatch.setattr(story, "wikipedia_summaries", lambda titles, focus="", chars=9000, **k: notes)

    def check(brain, script, known=None, **k):
        known.update({story._claim_key(c): "" for c in script["claims"] if "Mars" not in c})
        return {"problems": [], "warnings": []}
    monkeypatch.setattr(story, "fact_check", check)
    lines = ["Corals wait for the moon.", "This is the largest structure on Earth.", "There is so much snow the fish cannot eat it all.",
             "It is the only structure seen from space.", "Nobody sees a bigger structure from Mars.", "Every coral waits."]
    space, big = "The reef can be seen from outer space", "the world's biggest single structure made by living organisms"
    offers = [(lines[1], "This is the largest structure made by living organisms.", "the whole Earth", big),
              (lines[2], "The runoff makes massive algae grow.", "all", "Fish eat the eggs. The reef can"),
              (lines[3], "It is a structure seen from space.", "the only one", space),
              (lines[4], "Nobody sees a bigger living structure from Mars.", "Mars", big), (lines[5], "Some coral waits.", "every", "most corals wait")]

    class Brain:
        def ask_json(self, role, prompt, **kw):
            assert notes in prompt and f"- {lines[1]}" in prompt and f"- {lines[0]}" not in prompt
            return {"lines": [{"old": a, "new": b, "more": c, "proof": d} for a, b, c, d in offers]}, None
    script = {"beats": [{"narration": x, "emphasis": ["snow"]} for x in lines], "grounded": ["The reef"]}
    out = story.no_further(Brain(), script, log=lambda m: None)
    assert [b["narration"] for b in out["beats"]] == [lines[0], offers[0][1], lines[2], offers[2][1], lines[4], lines[5]]
    assert out["beats"][1]["emphasis"] == [] and out["beats"][2]["emphasis"] == ["snow"] and script["beats"][1]["narration"] == lines[1]
    assert story.no_further(None, script) is script and not story.TOPS.search("The rest of the forest was honest")


def test_a_new_line_never_says_what_another_line_says():
    story_lines = ["He read a brochure for 'Winfall' and spotted a flaw.", "He spent $3,600 on his first test and won $6,300."]
    again = ["Jerry spotted a lottery game brochure for Winfall.", "They tested his new theory, buying $3,600 in tickets."]
    assert all(any(story._says_again(x, y) for y in story_lines) for x in again)
    fresh = ["The state opened an investigation into the game's huge wins.", "He sued them in 2003.", "Friends bought shares for $500."]
    assert not any(story._says_again(x, y) for x in fresh for y in story_lines)


def test_neighbours_that_tell_the_same_become_one_line():
    lines = ["Jerry Selbee found a flaw in the lottery rules.", "Jerry realized that the lottery had a flaw.",
             "Pepsi sold points for ten cents each.", "Seven million points cost him 700,000 dollars.",
             "He filled out the order.", "In 1983 Knight decided to reward her.", "In 1983 Knight gave her 500 shares.",
             "He kept the ticket.", "All other passes are still valid today.", "The old passes are valid, bought for just..."]
    named = [(2, 1), (4, 3), (5, 4), (6, 1), (7, 6), (10, 9), (40, 41)]

    class Brain:
        def ask_json(self, role, prompt, **kw):
            assert "4. Seven million points cost him 700,000 dollars." in prompt
            return {"again": [{"line": a, "same_as": b} for a, b in named]}, None
    script = {"beats": [{"narration": x} for x in lines]}
    out = story.told_once(Brain(), script, log=lambda m: None)
    assert [b["narration"] for b in out["beats"]] == [x for n, x in enumerate(lines, 1) if n not in (2, 6, 9)]
    assert len(script["beats"]) == 10 and story.told_once(None, script) is script
    named[:] = [("x", 1)]
    assert story.told_once(Brain(), script, log=lambda m: None) is script


def test_a_and_an_are_right_in_every_line():
    said = ["How did an man beat CBS in an hour?", "200 people ran in a absolute frenzy.", "Serie A is a one-time deal with a unique user."]
    out = story.normalize_script({"beats": [{"narration": x} for x in said]})
    assert [b["narration"] for b in out["beats"]] == ["How did a man beat CBS in an hour?", "200 people ran in an absolute frenzy.", said[2]]


def test_the_last_line_may_echo_the_opening_but_not_repeat_it():
    from engine import story
    first = "How do you lose a fortune on something that is free?"
    say = lambda *lines: {"beats": [{"narration": x} for x in lines]}
    same, echo = say(first, "He sold ice.", first), say(first, "He sold ice.", "That is how you lose a fortune on something that is free.")
    story._drop_repeats(same, log=lambda *_: None)
    story._drop_repeats(echo, log=lambda *_: None)
    assert [b["narration"] for b in same["beats"]] == [first, "He sold ice."] and len(echo["beats"]) == 3


def test_the_names_and_the_price_of_the_topic_must_be_heard():
    from engine.story import unsaid_names
    topic = "Carolyn Davidson: the student who drew the Nike Swoosh for $35 (angle: In 1971 Phil Knight needed a logo)"
    def script(title, *lines):
        return {"title": title, "beats": [{"narration": x} for x in lines]}
    got = unsaid_names(topic, script("The $35 Logo Mystery", "Would you sell a famous logo for such a small price?",
                                     "Knight looked at the Swoosh and shrugged.", "Davidson was paid $35."))
    assert len(got) == 2 and "Nike" in got[0] and "Swoosh" not in got[0] and got[1].startswith("title:")
    assert unsaid_names(topic, script("The Nike Logo Cost $35", "A student drew the Nike Swoosh for 35 dollars.",
                                      "Her name was Carolyn Davidson.")) == []
    assert unsaid_names("The Day The Ice King Went To Prison For His Debts", script("x", "Nothing is named here.")) == []
    assert unsaid_names("", script("x", "y")) == []

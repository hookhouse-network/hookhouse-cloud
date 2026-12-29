"""7 Dec: the title/description check misread paraphrases, hook words and the series name as new facts on its first
night ('Starbucks Bank: The $1.8B Secret' was rewritten although the narration opens 'Is Starbucks secretly an
unregulated bank?'). A flag whose words are the item's own and already in the narration (or the channel/series name)
is ignored; a flag on a real fact still stands; rewritten text loses odd spaces and a new title is logged."""
from engine import story

STARBUCKS = ("Is Starbucks secretly an unregulated bank? Today, customers keep over one point eight billion dollars "
             "stored on their apps. Most people leave fifty cents or a dollar sitting forgotten on an old card.")
USMX = "Cups rained down from the stands in Denver. The 2021 Nations League final: USA against Mexico."


class _Brain:
    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def ask_json(self, role, prompt, temperature=0.9):
        self.prompts.append((role, prompt))
        return self.answers.pop(0), type("R", (), {"provider": "test"})()


def _script(narration, **kw):
    s = {"beats": [{"narration": narration}]}
    s.update(kw)
    return s


def test_a_hook_word_the_narration_says_is_not_a_new_fact():
    s = _script(STARBUCKS, title="Starbucks Bank: The $1.8B Secret", title_options=["Starbucks Bank: The $1.8B Secret"],
                instagram_caption="Why does Starbucks hold your money? Most people leave 75 cents on a holiday card.")
    checker = {"wrong": [{"n": 1, "words": "Secret", "fact": "calls the money a secret"},
                         {"n": 2, "words": "75 cents", "fact": "75 cents (the narration: fifty cents or a dollar)"}]}
    fixed = {"fixes": [{"n": 1, "text": "Why does Starbucks hold your money? Most people leave fifty cents on a card."}]}
    brain, logs = _Brain([checker, fixed]), []
    out = story.check_meta(brain, s, log=logs.append)
    assert out["title"] == "Starbucks Bank: The $1.8B Secret"           # 'secretly' is in the narration
    assert "fifty cents" in out["instagram_caption"]                     # the wrong number is still fixed
    assert out["_meta_check"]["ignored"] == ["title 'Secret'"]
    assert out["_meta_check"]["wrong"] == ["caption: 75 cents (the narration: fifty cents or a dollar)"]
    assert any("1 flag(s) ignored" in m for m in logs)


def test_the_channel_or_series_name_is_not_a_fact():
    s = _script("बुमराह ने आख़िरी ओवर में मैच पलट दिया।", title="Bumrah की जादुई वापसी",
                title_options=["Bumrah की जादुई वापसी", "Bumrah की वापसी | Cricket Kisse"])
    brain = _Brain([{"wrong": [{"n": 2, "words": "Cricket Kisse", "fact": "Cricket Kisse"}]}])
    out = story.check_meta(brain, s, log=lambda *a: None, names=("Cricket Ke Kisse", "Match Ke Hero"))
    assert out["title_options"] == ["Bumrah की जादुई वापसी", "Bumrah की वापसी | Cricket Kisse"]
    assert "(Cricket Ke Kisse, Match Ke Hero)" in brain.prompts[0][1] and len(brain.prompts) == 1


def test_a_short_answer_names_the_words_itself():
    heidi = "With 65 seconds left, the network cut away to the movie Heidi, and the Raiders scored twice in the game."
    s = _script(heidi, title="The Heidi Game: NFL's Worst Mistake", title_options=["Why NBC Cut The Raiders Comeback"])
    brain = _Brain([{"wrong": [{"n": 1, "fact": "The Heidi Game"}, {"n": 2, "fact": "NBC"}]}])
    out = story.check_meta(brain, s, log=lambda *a: None)
    assert out["title"] == "The Heidi Game: NFL's Worst Mistake"           # 'Heidi' and 'game' are both said
    assert out["title_options"] == ["The Heidi Game: NFL's Worst Mistake"]  # NBC is never named: that option goes


def test_real_wrong_facts_still_stand():
    s = _script(USMX, title="USA vs Mexico 2026 Qualifier Hype", title_options=["USA vs Mexico: 3-2 chaos in Denver"])
    for answer in ({"n": 1, "words": "2026 Qualifier", "fact": "a 2026 qualifier"},
                   {"n": 1, "words": "Nations League final", "fact": "the title names a 2026 qualifier"}):  # not its words
        out = story.check_meta(_Brain([{"wrong": [answer]}]), dict(s), log=lambda *a: None)
        assert out["title"] == "USA vs Mexico: 3-2 chaos in Denver", answer
    assert not story._meta_misread("Season 2", "The Last of Us Season 2 ending", "that last season ending")
    assert story._meta_misread("teaches cubs", "a bear teaches cubs", "mother bears teach their cubs")
    assert not story._meta_misread("World Cup qualifier", "a World Cup qualifier", "the quality of the World Cup")


def test_the_source_name_counts_but_never_its_numbers():
    ruth = "Game 3 of the 1932 World Series. Babe Ruth raised a hand toward the Cubs bench, then hit the next pitch out."
    s = _script(ruth, title="Babe Ruth's Called Shot: True Story", title_options=[])
    brain = _Brain([{"wrong": [{"n": 1, "words": "Called Shot", "fact": "the name Called Shot"}]}])
    out = story.check_meta(brain, s, log=lambda *a: None, sources=["Babe Ruth's called shot"])
    assert out["title"] == "Babe Ruth's Called Shot: True Story" and len(brain.prompts) == 1
    assert "Babe Ruth's called shot" not in brain.prompts[0][1]      # a source name never reaches the checker

    tlou = _script("In that last season ending, Joel lies to Ellie about the hospital.", title="Joel's lie",
                   summary="The Last of Us Season 2 ending: Joel lies to Ellie.")
    brain = _Brain([{"wrong": [{"n": 2, "words": "Season 2", "fact": "Season 2"}]},
                    {"fixes": [{"n": 1, "text": "The Last of Us ending: Joel lies to Ellie."}]}])
    out = story.check_meta(brain, tlou, log=lambda *a: None, sources=["The Last of Us season 2"])
    assert out["summary"] == "The Last of Us ending: Joel lies to Ellie."   # a source's number is not the narration's


def test_every_wrong_fact_of_a_part_reaches_the_writer():
    s = _script("In that last season ending, Joel lies to Ellie about the hospital.", title="Joel's lie",
                summary="The Last of Us Season 2 ending features Joel Miller and Ellie Williams.")
    brain = _Brain([{"wrong": [{"n": 2, "words": "Williams", "fact": "Williams"},
                               {"n": 2, "words": "Season 2", "fact": "Season 2"}]},
                    {"fixes": [{"n": 1, "text": "The Last of Us ending: Joel lies to Ellie."}]}])
    out = story.check_meta(brain, s, log=lambda *a: None)
    assert "not in the narration: Williams; Season 2" in brain.prompts[1][1]
    assert out["_meta_check"]["wrong"] == ["description: Williams", "description: Season 2"]


def test_the_grounding_articles_are_kept_apart_from_the_writers_sources():
    s = story.ground_sources({"sources": ["espn.com recap"]}, ["Heidi Game", "1968 Oakland Raiders season"])
    assert s["grounded"] == ["Heidi Game", "1968 Oakland Raiders season"]
    assert s["sources"][:2] == ["Heidi Game", "1968 Oakland Raiders season"] and "espn.com recap" in s["sources"]
    assert "grounded" not in story.ground_sources({"sources": ["x"]}, [])


def test_a_rewritten_title_is_logged_and_loses_odd_spaces():
    s = _script(STARBUCKS, title="Starbucks Bank: The $1.8B Loan", title_options=[])
    brain = _Brain([{"wrong": [{"n": 1, "words": "Loan", "fact": "a loan"}]},
                    {"fixes": [{"n": 1, "text": "Starbucks Bank: $1.8\u202fB on\u00a0the apps"}]}])
    logs = []
    out = story.check_meta(brain, s, log=logs.append)
    assert out["title"] == "Starbucks Bank: $1.8 B on the apps"
    assert "Title: 'Starbucks Bank: $1.8 B on the apps' (rewritten from the narration)" in logs


def test_a_label_the_writer_puts_before_its_text_is_dropped():
    s = _script(STARBUCKS, summary="Starbucks holds $1.8 billion across North America.", title="Starbucks Bank")
    brain = _Brain([{"wrong": [{"n": 2, "words": "across North America", "fact": "North America"}]},
                    {"fixes": [{"n": 1, "text": "description: Starbucks holds $1.8 billion on its apps."}]}])
    out = story.check_meta(brain, s, log=lambda *a: None)
    assert out["summary"] == "Starbucks holds $1.8 billion on its apps."
    assert story.META_LABEL.sub("", "1. on-screen hook: Is it a bank?") == "Is it a bank?"
    assert story.META_LABEL.sub("", "Titles that sell: why") == "Titles that sell: why"


def test_a_never_topic_word_in_the_description_is_rewritten_before_the_gate_sees_it():
    """29 Dec: a finished video about a couple who found a flaw in a state lottery was refused and made again, only because
    its description said "betting on state lottery rules"."""
    s = _script("Jerry Selbee found a flaw in the rules of a state lottery.", title="Jerry Selbee: Lottery Loophole",
                title_options=[], summary="They won millions by betting on state lottery rules.")
    brain = _Brain([{"wrong": []}, {"fixes": [{"n": 1, "text": "They won millions with a flaw in state lottery rules."}]}])
    out = story.check_meta(brain, s, log=lambda *a: None)
    assert out["summary"] == "They won millions with a flaw in state lottery rules." and "the word 'betting'" in brain.prompts[1][1]
    assert story.topic_flags(s["summary"], mode="topic") == ["gambling"] and not story.topic_flags(out["summary"], mode="topic")

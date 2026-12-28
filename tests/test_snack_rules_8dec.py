"""8 Dec Brain Snack viewer feedback: a quiz question must not hold its own answer ("You literally gave us all the
answers"), and the spiral shows its failure rule ("Rules unclear. Failure condition not specified.")."""
import re

from engine.snack import ladder, maker, spiral


def test_question_holding_its_whole_answer_is_dropped():
    assert ladder.gives_away("What color is the Red Sea?", "Red")
    assert ladder.gives_away("Which animal is the tallest, the giraffe?", "Giraffe")
    assert ladder.gives_away("Which giraffes are tallest?", "Giraffe")


def test_category_word_or_numbers_do_not_count_as_a_giveaway():
    assert not ladder.gives_away("What is the largest ocean on Earth?", "Pacific Ocean")
    assert not ladder.gives_away("How many legs does a spider have?", "8")
    assert not ladder.gives_away("Which planet is called the Red Planet?", "Mars")
    assert not ladder.gives_away("What is frozen water called?", "Ice")


def test_write_quiz_drops_giveaways_before_the_checker():
    seen = {}

    class Res:
        provider = "test"

    class Brain:
        def ask_json(self, task, prompt, **k):
            if task == "writer":
                assert "never contains its own answer" in prompt
                qs = [{"q": "What color is the Red Sea?", "a": "Red"}] + [
                    {"q": f"Question number {i}?", "a": f"Ans{i}"} for i in range(8)]
                return {"hook": "Only 1% get all 7. Ready?", "questions": qs}, Res()
            seen["items"] = prompt
            return {"bad": []}, Res()
    quiz = ladder.write_quiz(Brain(), "geography")
    assert "Red Sea" not in seen["items"] and len(quiz["questions"]) == ladder.N_QUESTIONS
    assert all(q["a"] != "Red" for q in quiz["questions"])


def test_spiral_clock_counts_down_and_freezes_at_the_end_of_a_try():
    cap = spiral.CAP_S

    class A:
        duration = cap
    assert spiral.time_left(0.0, False, A()) == cap
    assert spiral.time_left(0.5, False, A()) == cap         # rounded up while running
    assert spiral.time_left(cap - 0.8, False, A()) == 1
    assert spiral.time_left(cap + 1, True, A()) == 0        # time ran out: the clock shows 0 with TIME'S UP

    class Stuck:
        duration = 4.4
    assert spiral.time_left(5.0, True, Stuck()) == cap - 4  # stopped early: frozen where it stopped


def test_spiral_description_states_the_clock_the_screen_shows():
    assert maker.CAP_S_TEXT == f"{spiral.CAP_S:.0f}-second"
    text = maker.describe({"format": "spiral", "rule": "speed", "melody": "fur_elise"},
                          {"total": 40, "attempts": 4, "win_at": 35})
    assert f"{spiral.CAP_S:.0f}-second clock" in text and re.search(r"fails when the clock hits 0", text)


def test_spirals_fit_the_best_length_and_always_end_on_a_real_win():
    """15 Dec: 4-6 tries of 12 s made 50-75 s spirals (held: 'Short is 52 s (best 8-45 s)'); one plan in 36 had no win."""
    segs = spiral.build_spiral()
    for seed, rule, n in ((12, "size", 3), (5, "speed", 4), (7, "boost", 4)):
        at = spiral.plan_attempts(segs, rule, n, seed)
        total = sum(a.duration for a in at) + (n - 1) * 1.0 + 1.85
        assert at[-1].outcome == 1 and all(a.outcome != 1 for a in at[:-1]) and 12 <= total <= 29

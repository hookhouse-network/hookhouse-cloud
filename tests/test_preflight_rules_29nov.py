"""29 Nov heal: the preflight raised a HIGH item for Stream Clips' broken Instagram login although its campaign brief
never lets it post to Instagram. A channel/platform whose recent tries were all refused by the rules is not tested."""
from engine import preflight

BLOCK = {"channel": "stream_clips", "platform": "instagram", "done": False, "what": "BLOCKED by the content gate",
         "details": {"problems": ["not allowed on instagram (channel, kids or campaign rules)"]}}


def test_all_rule_blocked_means_no_login_test():
    assert preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, BLOCK, BLOCK])


def test_one_success_or_another_reason_keeps_the_test():
    ok = dict(BLOCK, done=True, what="publish Reel", details={})
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, ok, BLOCK])
    quality = dict(BLOCK, details={"problems": ["quality: score 80/100"]})
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK, quality])
    assert not preflight.rule_blocked("stream_clips", "instagram", rows=[BLOCK])        # too little history
    assert not preflight.rule_blocked("brain_snack", "instagram", rows=[BLOCK, BLOCK])  # another channel

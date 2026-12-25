"""Run: python -m pytest test_engagement_brain.py  OR  python test_engagement_brain.py"""
import engagement_brain as brain

STRONG = [(0, 2, "Stop! Nobody told you this secret about money?"),
          (2, 8, "I lost 3 lakh rupees because of one crazy mistake and I was shocked."),
          (8, 16, "But then everything changed and finally I won it all back, yes!")]
WEAK = [(0, 3, "Hello guys welcome to my channel today we will talk"),
        (3, 9, "um uh basically you know it is like a thing that happens"),
        (9, 16, "and then also some other stuff and so on and so forth")]


def test_strong_hook_beats_weak():
    a = brain.score_clip(STRONG, 0, 16)
    b = brain.score_clip(WEAK, 0, 16)
    assert a["score"] > b["score"] + 15, (a, b)
    assert a["subscores"]["hook"] > b["subscores"]["hook"]


def test_dead_air_penalty():
    tight = [(0, 5, "Wait why did this happen to everyone here today?"),
             (5, 10, "Finally the secret answer was revealed to us yes!")]
    gappy = [(0, 2, "Wait why did this happen?"), (6, 8, "Finally revealed yes!")]
    assert brain.score_clip(tight, 0, 10)["score"] > brain.score_clip(gappy, 0, 10)["score"]
    assert brain.analyze_transcript(gappy, 0, 10)["dead_air"] > 2


def test_payoff_and_loop():
    t = brain.analyze_transcript(STRONG, 0, 16)
    assert t["payoff"] >= 60
    loop_seg = [(0, 3, "Why did the money disappear overnight?"),
                (3, 9, "I checked every account and every single record twice."),
                (9, 14, "That is why the money disappeared, finally solved!")]
    assert brain.analyze_transcript(loop_seg, 0, 14)["loop"] >= 60


def test_rank_and_quality_filter():
    clips = [{"start": 0, "end": 16, "virality_score": 90},
             {"start": 20, "end": 36, "virality_score": 90}]
    segs = STRONG + [(s + 20, e + 20, t) for s, e, t in WEAK]
    ranked = brain.rank_clips([dict(c) for c in clips], segs, mode="quantity")
    assert ranked[0]["start"] == 0
    quality = brain.rank_clips([dict(c) for c in clips], segs, mode="quality")
    assert quality and quality[0]["start"] == 0


def test_trim_dead_air():
    segs = [(2.0, 5.0, "hello world this is speech"), (5.0, 9.0, "more speech here now")]
    s, e = brain.trim_dead_air(segs, 0, 14)
    assert s < 2.1 and e < 9.5


def test_suggestions_and_report(tmp_path=None):
    sug = brain.suggest_title_tags(STRONG, 0, 16, "podcast")
    assert sug["title"] and sug["hashtags"]
    rows = brain.report_rows([{"start": 0, "end": 16, "title": "x",
                               "brain": brain.score_clip(STRONG, 0, 16)}])
    assert rows[0]["engagement_score"] > 0 and rows[0]["grade"]


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn(); print("PASS", name)
    print("All brain tests passed")

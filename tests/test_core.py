"""Regression tests for the core statistics: python3 tests/test_core.py (prints "All tests passed" only if all pass).
They check that topped-up low-score reviews stay out of ratios, language codes are unified, a few easily misjudged sentences, and an empty sample."""
import io
import json
import sys
sys.dont_write_bytecode = True
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import analyze as A  # noqa: E402


def make_folder(rows, low=None, lang="zh-CN"):
    d = Path(tempfile.mkdtemp())
    (d / "reviews_test_zh.json").write_text(json.dumps({"platform": "Test platform", "language": {"code": lang}, "rows": rows},
                                                       ensure_ascii=False), encoding="utf-8")
    if low:
        (d / "lowscore_test.json").write_text(json.dumps({"platform": "Test platform", "rows": low}, ensure_ascii=False),
                                              encoding="utf-8")
    (d / "summary.json").write_text(json.dumps({"hotel": "Test hotel", "platforms": {
        "Test platform": {"rating": 9.0, "scale": 10, "total_reviews": 10, "all_reviews_scraped": True}}},
        ensure_ascii=False), encoding="utf-8")
    return d


def row(i, score, text):
    return {"score": score, "score_scale": 10, "date": f"2026-0{1 + i % 9}-1{i % 9}", "text": text, "title": "",
            "traveler_type": "", "room_type": "", "reviewer_country": ""}


def run(folder):
    with redirect_stdout(io.StringIO()):
        return A.main(folder, today="2026-11-01")


def test_lowscore_not_in_rates():
    rows = [row(i, 9.0, f"很好，第{i}次住") for i in range(9)] + [row(9, 4.0, "前台态度很差")]
    low = [row(i, 3.0, f"补抓的差评{i}，服务太差") for i in range(5)]
    res = run(make_folder(rows, low))
    ov = res["tables"]["Summary"].set_index("Item")["Combined result"]
    assert len(res["reviews"]) == 10, "the normal sample should be 10 reviews"
    assert abs(float(ov["Low-score share of analysed reviews"]) - 0.1) < 1e-9, f"low-score share should be 10%, got {ov['Low-score share of analysed reviews']}"


def test_language_codes():
    res = run(make_folder([row(i, 9.0, "很好") for i in range(10)], lang="zh-HK"))
    assert set(res["reviews"]["review_language"]) == {"zh"}, set(res["reviews"]["review_language"])


def test_keyword_cases():
    def hits(t):
        return [h for c in A.clauses_of(A.normalize(t)) for h in A.theme_hits(c, complaints_only=True)]
    assert hits("服务不差，房间很不错") == [], hits("服务不差，房间很不错")
    assert hits("楼下便利店东西很贵，酒店设施不错") == [], hits("楼下便利店东西很贵，酒店设施不错")
    assert "Staff/service" in hits("前台态度很差")
    assert "Booking info vs reality" in hits("到店才说只含一个人的早餐")
    assert "Booking info vs reality" in hits("停车要另外收费，订的时候没写")


def test_flag_language_codes():
    # a file code without region is covered by any flag of the same language
    import pandas as pd
    r = pd.DataFrame({"platform": ["Agoda", "Agoda"], "review_language": ["zh", "en"]})
    t, used = A.complete_sample(r, {"platforms": {"Agoda": {"all_reviews_scraped": ["zh-HK"]}}})
    assert list(t["review_language"]) == ["zh"], t
    assert used == ["Agoda"], used



def data_folder(files, flags=None, totals=None):
    """Create data files for multiple platforms, languages and periods."""
    d = Path(tempfile.mkdtemp())
    platforms = {}
    for name, platform, lang, rows in files:
        (d / (name + ".json")).write_text(json.dumps({"platform": platform, "language": {"code": lang}, "rows": rows}, ensure_ascii=False), encoding="utf-8")
        platforms[platform] = {"rating": 8, "scale": 10, "total_reviews": (totals or {}).get(platform, len(rows)),
                               "all_reviews_scraped": (flags or {}).get(platform, True)}
    (d / "summary.json").write_text(json.dumps({"hotel": "Test hotel", "platforms": platforms}), encoding="utf-8")
    return d


def review(text, score=9, date="2026-10-01", scale=10, **extra):
    return {"text": text, "score": score, "score_scale": scale, "date": date, **extra}


def summary_values(res):
    return res["tables"]["Summary"].set_index("Item")["Combined result"]


def test_duplicate_occurrences():
    same = review("Same review", None, reviewer_country=None, room_type=None)
    d = data_folder([("reviews_a", "Agoda", "en", [same] * 10)])
    res = run(d)
    assert len(res["reviews"]) == 10
    same_low = review("dirty room", 3, reviewer_country=None, room_type=None)
    d = data_folder([("reviews_a", "Agoda", "en", [same_low] * 10),
                     ("lowscore_a", "Agoda", "en", [same_low] * 10)])
    res = run(d)
    assert len(res["tables"]["Low-score detail"]) == 10
    assert "_dup_n" not in res["tables"]["All reviews"].columns
    assert "_dup_n" not in res["tables"]["Low-score detail"].columns
    d = data_folder([("reviews_a", "Agoda", "en", [same_low]),
                     ("reviews_b", "Agoda", "en", [same_low]),
                     ("lowscore_a", "Agoda", "en", [review("dirty room", 3, reviewer_country=None), review("dirty room", 3)])])
    res = run(d)
    assert len(res["reviews"]) == 1
    assert len(res["tables"]["Low-score detail"]) == 2
    d = data_folder([("reviews_a", "Agoda", "en", [review("dirty room", 3, reviewer_country="US", room_type="King")]),
                     ("lowscore_a", "Agoda", "en", [review("dirty room", 3, reviewer_country=None), review("dirty room", 3)])])
    assert len(run(d)["tables"]["Low-score detail"]) == 3


def test_raw_language_coverage():
    import pandas as pd
    today = pd.Timestamp("2026-11-01")
    old = [review(f"HK {i}", date=str((today - pd.Timedelta(days=5 * i)).date())) for i in range(80)]
    new = [review(f"TW {i}", date=str((today - pd.Timedelta(days=i)).date())) for i in range(12)]
    d = data_folder([("reviews_hk", "Agoda", " zh-HK ", old), ("reviews_tw", "Agoda", "zh-TW", new)], {"Agoda": ["zh-HK"]})
    r = A.load_reviews(d, "reviews_*.json")
    assert set(r["raw_language"]) == {"zh-hk", "zh-tw"}
    assert set(r["review_language"]) == {"zh"}
    complete, _ = A.complete_sample(r, A.load_summary(d))
    assert len(complete) == 80
    per = A.periods(r, today, {"Agoda": ["zh-HK"]})["Agoda"]
    for key in ("recent", "earlier"):
        assert len(per[key]) > 0 and set(per[key]["source file"]) == {"reviews_hk"}
    assert per["Language"] == ["zh"]
    d = data_folder([("reviews_cn", "Agoda", "zh-CN", old), ("reviews_tw", "Agoda", "zh-TW", new)], {"Agoda": ["zh"]})
    r = A.load_reviews(d, "reviews_*.json")
    assert len(A.complete_sample(r, A.load_summary(d))[0]) == 92
    d = data_folder([("reviews_zh", "Agoda", "zh", new)], {"Agoda": ["zh-HK"]})
    assert len(A.complete_sample(A.load_reviews(d, "reviews_*.json"), A.load_summary(d))[0]) == 12
    assert A.lang_covered(" zh-HK ", ["zh-hk"])
    assert not A.lang_covered("unknown", [""])
    assert A.lang_covered("zh-hk", ["", "zh"])
    assert not A.lang_covered("zh-tw", ["zh-hk"])
    assert A.lang_covered(" CN_hK ", ["zh-hk"])
    assert not A.lang_covered(None, [None, "zh"])
    d = data_folder([("reviews_old", "Agoda", "", old), ("reviews_new", "Agoda", " ", new)], {"Agoda": False})
    r = A.load_reviews(d, "reviews_*.json")
    assert set(r["raw_language"]) == {"unknown"}
    assert A.complete_sample(r, {"platforms": {"Agoda": {"all_reviews_scraped": [""]}}})[0].empty
    assert len(A.complete_sample(r, {"platforms": {"Agoda": {"all_reviews_scraped": True}}})[0]) == 92
    per = A.periods(r, today, {"Agoda": False})["Agoda"]
    assert set(per["recent"]["source file"]) == {"reviews_old"}
    assert set(per["earlier"]["source file"]) == {"reviews_old"}
    d = data_folder([("reviews_old", "Agoda", "zh", old), ("reviews_new", "Agoda", "zh", new)], {"Agoda": False})
    per = A.periods(A.load_reviews(d, "reviews_*.json"), today, {"Agoda": False})["Agoda"]
    assert set(per["recent"]["source file"]) == {"reviews_old", "reviews_new"}
    assert set(per["earlier"]["source file"]) == {"reviews_old"}


def test_english_negation():
    def hits(text):
        return A.theme_hits(text, complaints_only=True)

    empty = ["Clean room, no smell of smoke at all, great value.", "not too noisy", "wasn't very dirty", "not overly expensive", "not even dirty",
             "The room was not dirty.", "not noisy at all", "no noise at all", "no smell", "no bad smell", "wasn't dirty", "never noisy", "no problem", "no complaints"]
    for text in empty:
        assert hits(text) == [], (text, hits(text))
    cases = {
        "Hygiene/smell": ["Room was not clean", "Bathroom wasn't clean", "The room wasn’t clean", "not very clean", "The room didn't smell good",
                          "Never seen dirty rooms like this", "The sheets didn't smell clean", "Housekeeping didn't even dust the room",
                          "The room was not just dirty, it was disgusting", "The room was not only dirty", "not particularly clean"],
        "Staff/service": ["Didn't expect rude staff at a 5 star hotel", "Staff were not friendly", "not at all helpful", "wasn't that friendly"],
        "Noise": ["wasn't really quiet", "I can't stand loud music at 2am", "There was no noise insulation at all", "There was no noise-proofing at all",
                  "Don't like loud bars next door", "Not quiet at all, the walls are thin"],
    }
    for theme, texts in cases.items():
        for text in texts:
            assert theme in hits(text), (text, hits(text))
    assert set(hits("Staff were not very helpful and the room wasn't clean")) == {"Staff/service", "Hygiene/smell"}
    exclusions = {
        "Staff/service": ["Staff could not be more helpful", "Staff couldn't be more helpful", "Can't fault it, could not be more helpful",
                          "Never had such friendly staff", "never met such helpful staff", "Don't miss the friendly bar staff", "Never had a problem, staff friendly and helpful"],
        "Hygiene/smell": ["The room was not only clean but also big", "Can't believe how clean the room was"],
        "Noise": ["never been anywhere so quiet", "Couldn't believe how quiet it was for a city hotel"],
    }
    for theme, texts in exclusions.items():
        for text in texts:
            assert theme not in hits(text), (text, hits(text))
    baseline = {"no hot water": ["Repairs (A/C, hot water, bathroom)"], "no breakfast": ["Breakfast/F&B"],
                "no lift": ["Facilities (pool, gym, lift)"], "The breakfast was not included": ["Breakfast/F&B", "Booking info vs reality"]}
    for text, expected in baseline.items():
        assert hits(text) == expected, (text, hits(text))
    assert hits("The pool wasn’t open") == hits("The pool wasn't open")
    assert A.theme_hits("The room was not dirty.", complaints_only=False) == ["Hygiene/smell"]


def test_praise_unchanged():
    # Exact baseline captured from the original code, before either negation change.
    expected = {
        "服务很好": ["Staff/service"], "前台热情": ["Staff/service"], "The staff were friendly": ["Staff/service"],
        "房间没有异味很干净": ["Cleanliness"], "房间没有闻到任何异味很干净": ["Cleanliness"],
        "房间没有任何的异味很干净": ["Cleanliness"], "房间没有一点点灰尘很干净": ["Cleanliness"],
    }
    for text, aspects in expected.items():
        assert A.praise_hits(text) == aspects, (text, A.praise_hits(text))


def test_chinese_absence():
    def hits(text):
        return A.theme_hits(text, complaints_only=True)

    for text in ["没有人打扫房间灰尘很多", "房间无法住人有霉味", "床单没换有头发，卫生很差", "三天都没人打扫房间头发到处都是",
                 "房间灰尘很多", "没有人清洁，到处是灰尘"]:
        assert "Hygiene/smell" in hits(text), (text, hits(text))
    assert "Noise" in hits("没有住过这么吵的酒店")
    empty = ["房间没法挑剔没有灰尘", "没打扫过也没有灰尘", "没有住过没有噪音的酒店", "隔壁没有住客吵闹，睡得很香", "没有其他住客的噪音",
             "隔壁没有人吵闹，睡得很好", "晚上没人吵，睡得很好", "无人打扰没有噪音，很满意", "没有异味", "没有什么异味", "没有任何灰尘和毛发",
             "没有任何的异味", "没有闻到任何异味", "没发现任何异味", "没有明显的霉味", "没有一点点灰尘", "没有什么特别的异味",
             "晚上没有听到噪音", "没有太大噪音", "没有很吵", "没有看到虫子", "没有感觉到吵", "没有一根头发", "房间没啥异味",
             "没有丝毫异味", "没有半点异味", "房间没有蚊虫", "没有小虫子", "没有一丁点灰尘", "没有其他异味", "没有一点儿噪音",
             "没有很大的噪音", "没有太多噪音", "没有特别大的噪音"]
    for text in empty:
        assert hits(text) == [], (text, hits(text))


def test_missing_score():
    import pandas as pd
    default_scale = review("Missing scale", 0)
    del default_scale["score_scale"]
    rows = [review("dirty room", 0, scale=5), review("", 0, scale=5), review("clean room", 9),
            review("No valid rating", 0, scale=10), default_scale, review("Valid zero on another scale", 0, scale=100)]
    d = data_folder([("reviews_a", "Meituan", "en", rows), ("lowscore_a", "Meituan", "en", [review("", 0, scale=5)])])
    res = run(d)
    r = res["reviews"].set_index("text")
    assert len(r) == 5
    for text in ("dirty room", "No valid rating", "Missing scale"):
        assert pd.isna(r.loc[text, "score10"])
        assert pd.isna(r.loc[text, "Low score"])
    assert "Hygiene/smell" in r.loc["dirty room", "Complaint themes"]
    assert len(res["tables"]["Low-score detail"]) == 1
    assert res["tables"]["Low-score detail"].iloc[0]["text"] == "Valid zero on another scale"


def test_actual_count_theme_merge():
    def platform_rows(n_low, n_hit):
        return [review(f"{'dirty room' if i < n_hit else 'ordinary room'} {i}", 3 if i < n_low else 9) for i in range(100)]

    d = data_folder([("reviews_a", "A platform", "en", platform_rows(10, 2)),
                     ("reviews_b", "B platform", "en", platform_rows(50, 25))], totals={"A platform": 1000, "B platform": 100})
    res = run(d)
    merged = res["tables"]["Complaint themes by platform"].set_index("Scope").loc["All platforms"]
    assert merged["Low-score reviews"] == 60
    assert abs(merged["Hygiene/smell"] - 0.45) < 1e-12
    assert summary_values(res)["Top complaint theme 1"] == "Hygiene/smell (45%, mentioned in 27 of 60 low-score reviews)"


def test_actual_count_trend():
    def trend_rows(n_low):
        return [review(f"Recent {i}", 3 if i < n_low else 9, date="2026-10-01") for i in range(20)] + [review(f"Earlier {i}", 9, date="2026-05-01") for i in range(20)]

    d = data_folder([("reviews_c", "C platform", "en", trend_rows(2)), ("reviews_e", "E platform", "en", trend_rows(10))],
                    totals={"C platform": 1000, "E platform": 50})
    ov = summary_values(run(d))
    assert ov["Low-score reviews, last 90 days"] == "30% (12 of 40 reviews)"
    assert ov["Low-score reviews, 91 days to 1 year ago"] == "0% (0 of 40 reviews)"
    weighted_avg = (8.4 * 1000 + 6.0 * 50) / 1050
    assert ov["Average score, last 90 days (collected reviews, 10-point)"] == f"{weighted_avg:.2f} (40 reviews)"


def test_low_score_timing():
    phrase = "few in the past year, so these problems may no longer exist"
    def timing(recent, earlier, undated):
        rows = [review(f"Recent {i}", 3, date="2026-10-01") for i in range(recent)]
        rows += [review(f"Old {i}", 3, date="2025-01-01") for i in range(earlier)]
        rows += [review(f"Undated {i}", 3, date=None) for i in range(undated)]
        rows += [review("Ordinary review", 9)]
        res = run(data_folder([("reviews_a", "Agoda", "en", rows)]))
        return res["tables"]["Summary"].set_index("Item").loc["Low-score timing"]

    for recent, earlier, undated, expect in [(10, 0, 0, False), (5, 5, 0, False), (2, 8, 0, True), (0, 7, 3, False), (0, 0, 0, False), (2, 7, 1, True), (5, 13, 2, True)]:
        result = timing(recent, earlier, undated)
        value = f"{recent + earlier + undated} low-score reviews: {recent} in the past year, {earlier} earlier"
        if undated:
            value += f", {undated} with no date"
        assert result["Combined result"] == value
        assert (phrase in " ".join(map(str, result))) == expect, result

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("Passed:", name)
    print("All tests passed")

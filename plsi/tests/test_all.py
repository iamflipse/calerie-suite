"""Run: python3 -m unittest discover -s tests -v   (uses a throwaway vault; never touches real data)."""
import os, sys, tempfile, unittest, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TMP = tempfile.mkdtemp(prefix="plsi-test-"); os.environ["PLSI_HOME"] = TMP
from plsi import db, demo, clocks, stats, markers
from plsi.ingest import inbox, labs

TRUTH = demo.make(os.path.join(TMP, "src"))
C = db.connect(); PROF = db.profile(C, "Demo", dob=demo.DOB, sex="M")
RESULTS = {n: inbox.import_file(C, PROF["id"], os.path.join(TMP, "src", n)) for n in sorted(os.listdir(os.path.join(TMP, "src")))}


class Ingest(unittest.TestCase):
    def test_every_file_imported(self):
        for n, r in RESULTS.items():
            self.assertTrue(r.get("rows", 0) > 0, f"{n}: {r}")

    def test_every_lab_value_matches_what_was_written(self):
        """All 9 draws x 18 markers arrive, through CSV long, CSV wide (with a unit conversion) and both PDF layouts."""
        keymap = {k: markers.match(k) for k in TRUTH["panels"][0]}
        self.assertTrue(all(keymap.values()), keymap)
        for day, p in zip(TRUTH["draws"], TRUTH["panels"]):
            for name, (v, _u) in p.items():
                got = dict(db.lab_series(C, PROF["id"], keymap[name])).get(day)
                self.assertIsNotNone(got, f"{name} missing on {day}")
                self.assertAlmostEqual(got, v, delta=max(0.02, abs(v) * 0.006), msg=f"{name} {day}")

    def test_nothing_flagged_for_review(self):
        self.assertEqual(C.execute("SELECT COUNT(*) FROM labs WHERE status!='ok'").fetchone()[0], 0)

    def test_same_file_twice_is_skipped(self):
        r = inbox.import_file(C, PROF["id"], os.path.join(TMP, "src", "labs-2022-2023.csv"))
        self.assertEqual(r.get("skipped"), "already imported")

    def test_same_file_for_a_second_person_is_imported(self):
        other = db.profile(C, "Second person", dob="1980-01-01")
        r = inbox.import_file(C, other["id"], os.path.join(TMP, "src", "labs-2022-2023.csv"))
        self.assertEqual(r.get("rows"), 72, r)
        self.assertEqual(len(db.lab_series(C, PROF["id"], "glucose")), 9, "the first person's data must be untouched")

    def test_steps_not_double_counted(self):
        """The phone's overlapping step records must not be added to the watch's."""
        s = dict(db.series(C, PROF["id"], "steps")); day = "2025-03-03"
        self.assertTrue(800 <= s[day] <= 16000, s[day])
        import zipfile, re
        xml = zipfile.ZipFile(os.path.join(TMP, "src", "export.zip")).read("apple_health_export/export.xml").decode()
        watch = sum(int(v) for v in re.findall(rf'StepCount" sourceName="Demo Watch"[^>]*startDate="{day}[^>]*value="(\d+)"', xml))
        self.assertEqual(int(s[day]), watch)

    def test_units(self):
        w = dict(db.series(C, PROF["id"], "weight_kg"))
        self.assertTrue(all(70 < v < 100 for v in w.values()), "pounds were not converted to kg")
        sl = dict(db.series(C, PROF["id"], "sleep_h"))
        self.assertTrue(all(3 < v < 12 for v in sl.values()), "sleep hours out of range")
        self.assertIn("2023-03-01", sl, "Oura CSV days missing")          # seconds -> hours
        self.assertIn("2025-03-01", sl, "Apple sleep days missing")

    def test_bad_value_goes_to_review(self):
        r = labs.from_csv(C, PROF["id"], "Date,Test,Result,Units\n2020-01-01,Glucose,9200,mg/dL\n2020-01-01,Unicorn Factor,3,x\n", "bad.csv")
        self.assertEqual(r["review"], 1); self.assertEqual(r["unmatched"], ["Unicorn Factor"])
        C.execute("DELETE FROM labs WHERE source='bad.csv'"); C.commit()


class Clock(unittest.TestCase):
    def test_reference_values(self):
        """Hand-computed from the published equation (BioAge R package constants)."""
        import math
        a = dict(albumin=4.3, creatinine=0.9, glucose=100, crp=2.0, lymph_pct=30, mcv=90, rdw=13.2, alp=70, wbc=7.0)
        xb = (-19.90667 - 0.03359355 * 43 + 0.009506491 * 79.56 + 0.1953192 * (100 / 18.016) + 0.09536762 * math.log(0.2)
              - 0.01199984 * 30 + 0.02676401 * 90 + 0.3306156 * 13.2 + 0.001868778 * 70 + 0.05542406 * 7 + 0.08035356 * 50)
        m = 1 - math.exp(-1.51714 * math.exp(xb) / 0.007692696)
        want = math.log(-0.0055305 * math.log(1 - m)) / 0.090165 + 141.50225
        self.assertAlmostEqual(clocks.phenoage(age=50, **a)[0], want, places=6)

    def test_older_and_sicker_is_older(self):
        a = dict(albumin=4.3, creatinine=0.9, glucose=100, crp=2.0, lymph_pct=30, mcv=90, rdw=13.2, alp=70, wbc=7.0)
        self.assertLess(clocks.phenoage(age=40, **a)[0], clocks.phenoage(age=60, **a)[0])
        self.assertLess(clocks.phenoage(age=50, **a)[0], clocks.phenoage(age=50, **{**a, "glucose": 140, "rdw": 15})[0])

    def test_every_draw_gets_a_clock_and_it_turns(self):
        r = clocks.for_profile(C, PROF); pts = r["points"]
        self.assertEqual([p["day"] for p in pts], TRUTH["draws"])
        deltas = [p["delta"] for p in pts]
        self.assertGreater(deltas[4], deltas[0], "the demo person should age faster over the first five draws")
        self.assertLess(deltas[-1], deltas[4], "and slower after the change")


class Stats(unittest.TestCase):
    def test_trend_recovers_a_known_slope(self):
        pts = [(f"20{20 + i}-01-01", 100 + 3 * i) for i in range(6)]
        t = stats.trend(pts); self.assertAlmostEqual(t["slope"], 3.0, delta=0.01); self.assertLess(t["p"], 0.001)

    def test_trend_needs_three_points(self):
        self.assertFalse(stats.trend([("2020-01-01", 1), ("2021-01-01", 2)])["enough"])

    def test_before_after_finds_the_walking_effect(self):
        s = db.series(C, PROF["id"], "rhr")
        r = stats.before_after(s, "2024-11-01", "2025-02-01", baseline_days=120 + 123, direction="down")
        r2 = stats.before_after(db.series(C, PROF["id"], "rhr"), "2024-11-01", "2025-02-01", baseline_days=60, direction="down")
        self.assertIn(r["verdict"], ("supported",)); self.assertLess(r["difference"], -1.5)
        self.assertIn("verdict", r2)

    def _sim(self, rho, shift, n=300, base=42, test=77):
        import random
        from datetime import date, timedelta
        hits = 0
        for s in range(n):
            rng = random.Random(5000 + s); x = 0; pts = []
            for i in range(base + test):
                x = rho * x + rng.gauss(0, 1); pts.append(((date(2025, 1, 1) + timedelta(days=i)).isoformat(), 50 + 5 * x + (shift if i >= base else 0)))
            r = stats.before_after(pts, (date(2025, 1, 1) + timedelta(days=base)).isoformat(), baseline_days=base, direction="up")
            hits += (r["verdict"] != "inconclusive") if shift == 0 else (r["verdict"] == "supported")
        return hits / n

    def test_before_after_false_alarm_rate(self):
        """On pure noise the test must call a change 'real' rarely: about 5%, and under 10% even when days are correlated."""
        self.assertLess(self._sim(0.0, 0), 0.09)
        self.assertLess(self._sim(0.6, 0), 0.12)

    def test_before_after_finds_a_real_change(self):
        self.assertGreater(self._sim(0.0, 5), 0.95)

    def test_before_after_refuses_thin_data(self):
        r = stats.before_after([("2025-01-01", 1.0)], "2025-01-01")
        self.assertEqual(r["verdict"], "not enough data")

    def test_discovery_finds_the_planted_link_and_not_noise(self):
        import random
        from datetime import date, timedelta
        S = {m: db.series(C, PROF["id"], m, start="2025-01-01") for m in ("steps", "hrv", "rhr", "sleep_h", "daylight_min")}
        rng = random.Random(3)
        for k in range(6):   # six pure-noise drivers: none should be confirmed
            S[f"noise{k}"] = [((date(2025, 1, 1) + timedelta(days=i)).isoformat(), rng.gauss(0, 1)) for i in range(680)]
        r = stats.discover(S, ["steps", "daylight_min"] + [f"noise{k}" for k in range(6)], ["hrv", "rhr", "sleep_h"])
        found = {(t["driver"], t["outcome"]) for t in r["confirmed"]}
        self.assertIn(("steps", "hrv"), found, r["all"][:3])
        self.assertFalse([f for f in found if f[0].startswith("noise")], found)


class Evidence(unittest.TestCase):
    def test_pubmed_parser_labels_human_and_animal(self):
        from plsi import evidence
        sample = {"resultList": {"result": [
            {"pmid": "111", "pubYear": "2025", "journalTitle": "JAMA", "title": "Walking lowers CRP",
             "abstractText": "In this randomized double-blind clinical trial of 120 adults, daily walking reduced hs-CRP significantly over 12 weeks."},
            {"pmid": "222", "pubYear": "2024", "journalTitle": "Cell", "title": "Mouse CRP assay",
             "abstractText": "In mice treated with compound X, murine hepatic CRP expression fell by half in vitro and in vivo across 16 rodents."},
        ]}}
        out = evidence._parse_epmc(sample, limit=5)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["kind"], "human")
        self.assertIn("PMID:111", out[0]["source"])
        self.assertEqual(out[1]["kind"], "animal or lab")

    def test_offline_mode_disables_pubmed(self):
        import os
        from plsi import evidence
        old = os.environ.get("PLSI_OFFLINE")
        os.environ["PLSI_OFFLINE"] = "1"
        try:
            self.assertEqual(evidence.search_pubmed("hs-CRP", limit=3), [])
        finally:
            if old is None: os.environ.pop("PLSI_OFFLINE", None)
            else: os.environ["PLSI_OFFLINE"] = old


if __name__ == "__main__":
    try: unittest.main(verbosity=2)
    finally: shutil.rmtree(TMP, ignore_errors=True)

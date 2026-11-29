import unittest

from genplan_bot import rules


def status(report, title):
    return next(f.status for f in report.findings if f.title.startswith(title))


class RulesTest(unittest.TestCase):
    def test_parking_gap_boundaries(self):
        self.assertEqual([rules.parking_gap("house", n) for n in (10, 11, 50, 51, 100, 101, 300, 301)],
                         [10, 15, 15, 25, 25, 35, 35, None])

    def test_lifts(self):
        self.assertEqual([rules.min_lifts(n) for n in (5, 6, 9, 10, 17, 18, 25, 26)],
                         [0, 1, 1, 2, 2, 3, 3, None])

    def test_density(self):
        base = {"zone": "mid", "plot": 1000}
        for built, expected in ((400, "ok"), (440, "warn"), (450, "fail")):
            self.assertEqual(status(rules.check_flat(base | {"built": built}), "Коэффициент застройки"), expected)

    def test_flat(self):
        r = rules.check_flat({"residents": 500, "parking": 19, "class": "3", "ceiling": 2.7,
                              "kitchen": 8, "floors": 12, "lifts": 1, "parking_gap": 15})
        self.assertEqual(status(r, "Гостевые"), "fail")       # нужно 20
        self.assertEqual(status(r, "Высота жилых"), "ok")
        self.assertEqual(status(r, "Площадь кухни"), "fail")
        self.assertEqual(status(r, "Число лифтов"), "fail")
        self.assertEqual(status(r, "Расстояние от стоянки"), "ok")   # 19 мест: 15 м

    def test_public_parking_range(self):
        for places, expected in ((11, "fail"), (12, "warn"), (23, "ok")):
            r = rules.check_public({"kind": "office", "units": 200, "parking": places})
            self.assertEqual(status(r, "Машино-места"), expected)

    def test_fire_symmetric(self):
        for own, other in (("1", "5"), ("5", "1")):
            r = rules.check_public({"fire_gap": 9, "fire_own": own, "fire_other": other})
            self.assertEqual(status(r, "Противопожарный"), "fail")

    def test_empty_input_never_fails(self):
        for check in rules.CHECKS.values():
            self.assertNotIn("fail", {f.status for f in check({}).findings})


if __name__ == "__main__":
    unittest.main()

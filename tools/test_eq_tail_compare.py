import importlib.util
import unittest

if importlib.util.find_spec("numpy") is not None:
    import numpy as np
    from tools import eq_tail_compare as eq
    from tools import eq_crossover_check as crossover


@unittest.skipUnless(importlib.util.find_spec("numpy"), "NumPy required for sweep analysis")
class TailComparisonTests(unittest.TestCase):
    def test_crossover_bounds_cover_unknown_branch_phases(self):
        rng = np.random.default_rng(77)
        def branch():
            return rng.normal(size=1000) + 1j*rng.normal(size=1000)
        t, w, v, h = (branch() for _ in range(4))
        for tol in [0, .5, 1.0]:
            def error():
                return 10**(rng.uniform(-tol, tol, size=len(t))/20)
            g = 10**(-17.7/20)*error()
            readings = [abs(x)*error() for x in (t+h*v, t+g*w, t+w, t+v)]
            low, high = crossover.treble_bounds(*readings, h, tol)
            self.assertTrue(np.all(low <= abs(t)+1e-10))
            self.assertTrue(np.all(high >= abs(t)-1e-10))

    def test_contradictory_bounds_and_unity_transfer(self):
        lo, hi = crossover.treble_bounds(1, 3, 3, 1, np.array([-1, 1]), 0)
        conflicts = crossover.conflict_db(lo, hi)
        self.assertAlmostEqual(conflicts[0], 20*np.log10(3))
        self.assertEqual(conflicts[1], 0)

    def test_cutoff_and_phase(self):
        for hp, fc, order in [(True, 45, 3), (False, 4000, 2)]:
            ratio = eq.inverse_butter(np.array([fc]), fc, order, hp)[0]
            self.assertAlmostEqual(abs(ratio), 2**0.5)
            self.assertAlmostEqual(np.angle(ratio, deg=True), -135 if hp else 90)

    def test_clock_drift_does_not_remove_filter_phase(self):
        f = np.geomspace(45, 300, 256)
        drift = np.exp(2j*np.pi*f*(.002 + .0002*np.log(f/100)))
        self.assertLess(eq.phase_error(f, drift), 1e-8)
        ratio = eq.inverse_butter(f, 45, 3, True) / eq.inverse_butter(f, 45, 2, True)
        self.assertGreater(eq.phase_error(f, drift*ratio), 5)

    def test_independent_runs(self):
        f = np.geomspace(35, 11000, 800)
        # Construct the analog prototypes directly, independently of the pole code.
        s = 1j*np.tan(np.pi*f/44100)
        hp = np.tan(np.pi*45/44100)/s
        lp = s/np.tan(np.pi*4000/44100)
        response = (1+hp)*(1+hp+hp**2)*(1+2**.5*lp+lp**2)
        runs = [response, .91*response*np.exp(2j*np.pi*f*.001)]
        rows = list(eq.compare(f, runs))
        for train in (1, 2):
            for kind, order, fc in [('HP', 3, 45), ('LP', 2, 4000)]:
                subset = [r for r in rows if r[0] == train and r[2] == kind]
                best = min(subset, key=lambda r: r[5])
                self.assertEqual(best[3], order)
                self.assertAlmostEqual(best[4], fc, delta=fc*.005)
                self.assertLess(best[5], .005)
                if kind == 'HP':
                    self.assertLess(best[6], .1)
                else:
                    self.assertEqual(best[6], "")

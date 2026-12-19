import importlib.util
import unittest

from tools.capacity import estimate_tb

if importlib.util.find_spec("numpy"):
    import numpy as np
    from tools.acoustic import aggregate, RATE
    from tools.audio_similarity import audit, fit, labels, listening_test, unit


class CapacityTests(unittest.TestCase):
    def test_decimal_units(self):
        self.assertAlmostEqual(estimate_tb(100000, 250, 320), 1.0)


@unittest.skipUnless(importlib.util.find_spec("numpy"), "Optional audio dependencies missing")
class AcousticTests(unittest.TestCase):
    def test_aggregate_handles_silence_and_short_input(self):
        self.assertIsNone(aggregate(np.zeros(RATE, dtype="f")))
        self.assertIsNone(aggregate(np.zeros(3 * RATE, dtype="f")))
        noise = np.random.default_rng(42).standard_normal(RATE * 4).astype("f")
        x = aggregate(noise)
        self.assertEqual(x.shape, (138,))
        self.assertTrue(np.isfinite(x).all())
        np.testing.assert_allclose(x, aggregate(noise * 0.5), atol=1e-4)

    def test_query_cannot_change_training_transform(self):
        rng = np.random.default_rng(2)
        train = rng.normal(size=(90, 30))
        train[:, 2] = 1
        _, (x, _), variance = fit(train, train[:2])
        _, (y, q), other = fit(train, train[:2] * 1e4)
        self.assertEqual(q.shape, (2, 24))
        self.assertAlmostEqual(variance, other)
        np.testing.assert_allclose(x, y)
        np.testing.assert_allclose(np.linalg.norm(unit(x), axis=1), 1)

    def test_same_artist_cannot_win_and_labels_are_deduplicated(self):
        rows = [{"artists": [f"artist {i//2}"], "title": f"song {i}", "genres": [f"genre {i//2}"]}
                for i in range(40)]
        subset = list(labels(rows + [rows[0]]))
        self.assertEqual(len(subset), 40)
        matrix = np.repeat(np.eye(20), 2, axis=0)
        artists, n, scores = audit(matrix, subset)
        self.assertEqual((artists, n), (20, 40))
        np.testing.assert_array_equal(scores, [0, 0, 0])
        self.assertEqual(listening_test(subset, matrix), [])
        trials = listening_test([(i, a, t, "shared") for i, a, t, _ in subset], matrix)
        self.assertEqual(len(trials), 6)
        self.assertEqual(len({i // 2 for t in trials for i in t[:3]}), 18)

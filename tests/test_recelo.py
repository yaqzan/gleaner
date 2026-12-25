"""Unit tests for rundown/recelo.py. unittest rather than pytest: the documented
test command is `unittest discover tests` and pytest is not a dependency.

Pure-math tests - no DB, no fixtures, no server. Everything here is about the
estimator behaving sanely under conditions the live system will actually hit.

tier_bounds/boundary_margin (used by server.py's rank-set priority) are untested
here since the 2026-12-21 trim.
"""

import unittest


from rundown import recelo


def _ids(n):
    return [f'v{i}' for i in range(1, n + 1)]


class RecEloTestCase(unittest.TestCase):
    """Adds a relative-tolerance helper unittest's assertAlmostEqual lacks
    (it only does absolute delta / decimal places)."""

    def assertApproxRel(self, a, b, rel=1e-6, msg=None):
        self.assertLessEqual(abs(a - b), rel * max(abs(a), abs(b), 1.0), msg)


class TestWeakOrderings(RecEloTestCase):


    def test_ranking_orders_the_scores(self):
        ids = _ids(6)
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        fit = recelo.fit_scores(ids, [1000.0] * 6, pairs=pairs, sets=sets)
        scores = [fit.scores[i] for i in ids]
        self.assertEqual(scores, sorted(scores, reverse=True))


    def test_all_pairs_shortcut_would_overstate(self):
        """Pin the trap: emitting C(6,2) independent duels inflates precision ~2x.

        This is THE critical regression this port must never reintroduce -
        see recelo.py's module docstring.
        """
        ids = _ids(6)
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        proper = recelo.fit_scores(ids, [1000.0] * 6, pairs=pairs, sets=sets)
        naive_pairs = [(a, b, False) for i, a in enumerate(ids) for b in ids[i + 1:]]
        naive = recelo.fit_scores(ids, [1000.0] * 6, pairs=naive_pairs)

        def precision(fit):
            return sum(1.0 / fit.sigmas[i] ** 2 for i in ids)

        prior = 6 * (1.0 / (recelo.PRIOR_SD * recelo.ELO_PER_LOGIT) ** 2)
        ratio = (precision(naive) - prior) / (precision(proper) - prior)
        self.assertGreater(ratio, 1.8, f'expected the shortcut to inflate precision, got {ratio:.2f}x')


if __name__ == '__main__':
    unittest.main()

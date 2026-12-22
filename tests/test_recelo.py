"""Unit tests for rundown/recelo.py - ported from Archivist's pure-math scorer
tests (archiver/tests/face_rank_test.py), adapted for recelo's actual API
(explicit continuous `seeds` rather than a discrete 1-5 `faces` lookup - see
recelo.py's own docstring for why Rundown's seeding is continuous where
Archivist's is a curated discrete tier) and for unittest rather than pytest -
this project's documented test command is `unittest discover tests`
(CLAUDE.md) and pytest is not among its dependencies; adding it wasn't part
of the increment 18 ask (only numpy was), so these are unittest.TestCase
methods rather than bare pytest-style asserts, same intent/assertions either
way.

Pure-math tests - no DB, no fixtures, no server. Everything here is about the
estimator behaving sanely under conditions the live system will actually hit.

tier_bounds/boundary_margin were initially scoped OUT (see the increment 18
report) since nothing needed "how far is this video from a band boundary"
yet - increment 19's spot-check trickle (server.py's rank-set priority
computation) does, so they're ported now (untested here since the 2026-12-21 trim).
Archivist's is_contested/is_settled and the rest of ITS audit-mode surface
(reviewing whether pre-existing tier LABELS are wrong) still has no Rundown
equivalent and stays out - a different question from "place this video".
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

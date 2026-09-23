"""Unit tests for gleaner/recelo.py - ported from Archivist's pure-math scorer
tests (archiver/tests/face_rank_test.py), adapted for recelo's actual API
(explicit continuous `seeds` rather than a discrete 1-5 `faces` lookup - see
recelo.py's own docstring for why Gleaner's seeding is continuous where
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
computation) does, so they're ported+tested now (TestTierBounds below).
Archivist's is_contested/is_settled and the rest of ITS audit-mode surface
(reviewing whether pre-existing tier LABELS are wrong) still has no Gleaner
equivalent and stays out - a different question from "place this video".
"""

import math
import time
import unittest

import numpy as np

from gleaner import recelo


def _ids(n):
    return [f'v{i}' for i in range(1, n + 1)]


class RecEloTestCase(unittest.TestCase):
    """Adds a relative-tolerance helper unittest's assertAlmostEqual lacks
    (it only does absolute delta / decimal places)."""

    def assertApproxRel(self, a, b, rel=1e-6, msg=None):
        self.assertLessEqual(abs(a - b), rel * max(abs(a), abs(b), 1.0), msg)


class TestFitScoresBasics(RecEloTestCase):
    def test_no_observations_returns_the_seed(self):
        """A video nobody has compared must keep exactly its seed."""
        ids = _ids(5)
        seeds = [800.0, 900.0, 1000.0, 1100.0, 1200.0]
        fit = recelo.fit_scores(ids, seeds)
        for vid, seed in zip(ids, seeds):
            self.assertAlmostEqual(fit.scores[vid], seed, delta=1e-6)

    def test_no_observations_gives_prior_sigma(self):
        fit = recelo.fit_scores(_ids(3), [1000.0, 1000.0, 1000.0])
        expected = recelo.PRIOR_SD * recelo.ELO_PER_LOGIT
        for vid in _ids(3):
            self.assertApproxRel(fit.sigmas[vid], expected, rel=1e-6)

    def test_winner_rises_loser_falls(self):
        fit = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0], pairs=[('a', 'b', False)])
        self.assertGreater(fit.scores['a'], 1000.0)
        self.assertGreater(1000.0, fit.scores['b'])
        # symmetric prior + symmetric evidence => symmetric displacement
        self.assertApproxRel(fit.scores['a'] - 1000.0, 1000.0 - fit.scores['b'], rel=1e-6)

    def test_tie_leaves_equals_equal(self):
        fit = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0], pairs=[('a', 'b', True)])
        self.assertAlmostEqual(fit.scores['a'], fit.scores['b'], delta=1e-6)
        self.assertAlmostEqual(fit.scores['a'], 1000.0, delta=1e-6)

    def test_comparisons_shrink_sigma(self):
        """More evidence must mean a tighter posterior."""
        one = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0], pairs=[('a', 'b', False)])
        many = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0], pairs=[('a', 'b', False)] * 10)
        self.assertLess(many.sigmas['a'], one.sigmas['a'])
        self.assertLess(one.sigmas['a'], recelo.PRIOR_SD * recelo.ELO_PER_LOGIT)

    def test_transitive_propagation(self):
        """A>B and B>C must push C below B without C ever facing A.

        This is the property online ELO lacks and the whole reason for a
        batch fit.
        """
        fit = recelo.fit_scores(['a', 'b', 'c'], [1000.0, 1000.0, 1000.0],
                                 pairs=[('a', 'b', False), ('b', 'c', False)])
        self.assertGreater(fit.scores['a'], fit.scores['b'])
        self.assertGreater(fit.scores['b'], fit.scores['c'])

    def test_order_independence(self):
        """Shuffling the history must not change the answer (online ELO fails this)."""
        ids = _ids(4)
        seeds = [1000.0] * 4
        history = [('v1', 'v2', False), ('v2', 'v3', False), ('v3', 'v4', False),
                   ('v1', 'v4', False), ('v2', 'v4', True)]
        base = recelo.fit_scores(ids, seeds, pairs=history)
        rng = np.random.default_rng(0)
        for _ in range(5):
            shuffled = list(history)
            rng.shuffle(shuffled)
            other = recelo.fit_scores(ids, seeds, pairs=shuffled)
            for vid in ids:
                self.assertAlmostEqual(other.scores[vid], base.scores[vid], delta=1e-4)

    def test_prior_pulls_toward_seed(self):
        """With equal evidence, the higher-seeded video still scores higher."""
        fit = recelo.fit_scores(['a', 'b'], [1200.0, 900.0], pairs=[('a', 'b', False)])
        self.assertGreater(fit.scores['a'], fit.scores['b'])
        # and an upset result narrows the gap rather than preserving the seed gap
        seed_gap = 1200.0 - 900.0
        upset = recelo.fit_scores(['a', 'b'], [1200.0, 900.0], pairs=[('b', 'a', False)])
        self.assertLess(upset.scores['a'] - upset.scores['b'], seed_gap)

    def test_setwise_winner_beats_every_member(self):
        """A top-1 pick over 6 must lift the winner above all five others."""
        ids = _ids(6)
        fit = recelo.fit_scores(ids, [1000.0] * 6, sets=[('v1', ids)])
        for other in ids[1:]:
            self.assertGreater(fit.scores['v1'], fit.scores[other])
        # the five losers are symmetric, so they must stay level with each other
        losers = [fit.scores[i] for i in ids[1:]]
        self.assertLess(max(losers) - min(losers), 1e-6)

    def test_setwise_carries_more_total_information_than_one_pair(self):
        """One 6-up pick must beat one duel on TOTAL information, not per-video.

        The winner of a 6-set individually learns *less* than a duel winner
        (Fisher info 1/6*5/6 = 0.139 vs 0.25) - the gain is that 6 videos are
        touched instead of 2, so total precision added is ~1.7x.
        """
        ids = _ids(6)
        duel = recelo.fit_scores(ids, [1000.0] * 6, pairs=[('v1', 'v2', False)])
        setw = recelo.fit_scores(ids, [1000.0] * 6, sets=[('v1', ids)])

        def precision(fit):
            return sum(1.0 / fit.sigmas[i] ** 2 for i in ids)

        self.assertGreater(precision(setw), precision(duel))
        # and the per-video direction really does go the other way
        self.assertGreater(setw.sigmas['v1'], duel.sigmas['v1'])

    def test_mixed_pairs_and_sets_converge(self):
        ids = _ids(8)
        fit = recelo.fit_scores(
            ids, [1000.0] * 8,
            pairs=[('v1', 'v2', False), ('v3', 'v4', True)],
            sets=[('v1', ['v1', 'v2', 'v3', 'v4', 'v5', 'v6']), ('v7', ['v5', 'v6', 'v7', 'v8'])],
        )
        self.assertTrue(fit.converged)
        self.assertTrue(all(math.isfinite(v) for v in fit.scores.values()))

    def test_unknown_ids_are_ignored_not_fatal(self):
        """A match referencing a video no longer in the index must not blow up the fit."""
        fit = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0],
                                 pairs=[('a', 'zzz', False), ('a', 'b', False)])
        self.assertTrue(fit.converged)
        self.assertGreater(fit.scores['a'], fit.scores['b'])

    def test_self_match_ignored(self):
        fit = recelo.fit_scores(['a', 'b'], [1000.0, 1000.0], pairs=[('a', 'a', False)])
        self.assertAlmostEqual(fit.scores['a'], 1000.0, delta=1e-6)

    def test_converges_at_corpus_scale_and_is_fast(self):
        """~1000 videos / ~5k comparisons must converge quickly - this runs on
        every submission. Continuous seeds (unlike Archivist's discrete
        face-tier lookup) stand in for Gleaner's own continuous prior."""
        rng = np.random.default_rng(3)
        n = 1000
        ids = _ids(n)
        truth = rng.normal(0, 1, n)
        noisy = truth + rng.normal(0, 0.55, n)
        seeds = [recelo.logit_to_elo(v) for v in noisy]
        pairs = []
        for _ in range(5000):
            a, b = rng.integers(0, n, 2)
            if a == b:
                continue
            p = 1.0 / (1.0 + math.exp(-(truth[a] - truth[b])))
            pairs.append((ids[a], ids[b], False) if rng.random() < p
                         else (ids[b], ids[a], False))
        t0 = time.perf_counter()
        fit = recelo.fit_scores(ids, seeds, pairs=pairs)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertTrue(fit.converged)
        self.assertLess(fit.iterations, recelo._MAX_ITERS)
        est = np.array([fit.scores[i] for i in ids])
        self.assertGreater(np.corrcoef(est, truth)[0, 1], 0.8)
        self.assertLess(elapsed_ms, 50.0, f'fit took {elapsed_ms:.1f}ms, expected <50ms at this scale')

    def test_extreme_records_stay_finite(self):
        """An undefeated video must not run away to infinity - the prior bounds it."""
        ids = _ids(20)
        pairs = [('v1', other, False) for other in ids[1:]] * 5
        fit = recelo.fit_scores(ids, [1000.0] * 20, pairs=pairs)
        self.assertTrue(math.isfinite(fit.scores['v1']))
        self.assertLess(fit.scores['v1'], 3000.0)


class TestSeedMapping(unittest.TestCase):
    def test_seed_from_1to5_endpoints(self):
        self.assertAlmostEqual(recelo.seed_from_1to5(1.0), 800.0)
        self.assertAlmostEqual(recelo.seed_from_1to5(5.0), 1200.0)
        self.assertAlmostEqual(recelo.seed_from_1to5(3.0), 1000.0)

    def test_seed_from_0to100_endpoints(self):
        self.assertAlmostEqual(recelo.seed_from_0to100(0.0), 800.0)
        self.assertAlmostEqual(recelo.seed_from_0to100(100.0), 1200.0)
        self.assertAlmostEqual(recelo.seed_from_0to100(50.0), 1000.0)


class TestWeakOrderings(RecEloTestCase):
    def test_decompose_strict_ranking_is_plain_plackett_luce(self):
        """6 singleton tiers -> top-1 from pools of 6,5,4,3,2 and no ties."""
        ids = _ids(6)
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        self.assertEqual(pairs, [])
        self.assertEqual([len(pool) for _, pool in sets], [6, 5, 4, 3, 2])
        self.assertEqual([winner for winner, _ in sets], ids[:5])
        for winner, pool in sets:
            self.assertIn(winner, pool)
        self.assertEqual(sets[1][1], ids[1:])

    def test_decompose_all_tied_is_only_ties(self):
        sets, pairs = recelo.decompose_ranking([['v1', 'v2', 'v3']])
        self.assertEqual(sets, [])
        self.assertEqual(sorted((a, b) for a, b, _ in pairs),
                          [('v1', 'v2'), ('v1', 'v3'), ('v2', 'v3')])
        self.assertTrue(all(tie for _, _, tie in pairs))

    def test_decompose_mixed_tiers(self):
        sets, pairs = recelo.decompose_ranking([['v1'], ['v2', 'v3'], ['v4']])
        self.assertIn(('v2', ['v2', 'v3', 'v4']), sets)
        self.assertIn(('v3', ['v2', 'v3', 'v4']), sets)
        self.assertIn(('v1', ['v1', 'v2', 'v3', 'v4']), sets)
        # the last tier contributes no PL term
        self.assertTrue(all(winner != 'v4' for winner, _ in sets))
        self.assertEqual([(a, b) for a, b, _ in pairs], [('v2', 'v3')])

    def test_ranking_orders_the_scores(self):
        ids = _ids(6)
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        fit = recelo.fit_scores(ids, [1000.0] * 6, pairs=pairs, sets=sets)
        scores = [fit.scores[i] for i in ids]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_ranking_ties_stay_level(self):
        ids = _ids(4)
        sets, pairs = recelo.decompose_ranking([['v1'], ['v2', 'v3'], ['v4']])
        fit = recelo.fit_scores(ids, [1000.0] * 4, pairs=pairs, sets=sets)
        self.assertAlmostEqual(fit.scores['v2'], fit.scores['v3'], delta=1e-6)
        self.assertGreater(fit.scores['v1'], fit.scores['v2'])
        self.assertGreater(fit.scores['v2'], fit.scores['v4'])

    def test_ranking_beats_top1_on_information(self):
        """One full ranking of 6 must add far more precision than one top-1 of 6."""
        ids = _ids(6)
        top1 = recelo.fit_scores(ids, [1000.0] * 6, sets=[('v1', ids)])
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        rank = recelo.fit_scores(ids, [1000.0] * 6, pairs=pairs, sets=sets)

        def precision(fit):
            return sum(1.0 / fit.sigmas[i] ** 2 for i in ids)

        prior = 6 * (1.0 / (recelo.PRIOR_SD * recelo.ELO_PER_LOGIT) ** 2)
        gain_top1 = precision(top1) - prior
        gain_rank = precision(rank) - prior
        # theory says 3.55 / 0.833 = 4.3x
        self.assertTrue(3.5 < gain_rank / gain_top1 < 5.0)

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

    def test_ranking_scores_are_posterior_not_positional(self):
        """Scores follow the ranking ONLY when the priors are equal.

        With mixed seeds the posterior blends the round with the prior, so a
        high-seed video ranked below a low-seed video can still outscore it.
        That is correct and must not be "fixed": what matters is that each
        video moves in the direction its result implies RELATIVE TO ITS OWN
        PRIOR, not that the final score order matches the placement order.
        """
        seed_lo, seed_hi = 900.0, 1200.0
        sets, pairs = recelo.decompose_ranking([['v1'], ['v2']])  # low-seed video beats high-seed
        fit = recelo.fit_scores(['v1', 'v2'], [seed_lo, seed_hi], pairs=pairs, sets=sets)

        # the high-seed video still scores higher - one result does not overturn the prior
        self.assertGreater(fit.scores['v2'], fit.scores['v1'])
        # but both moved toward each other
        self.assertGreater(fit.scores['v1'], seed_lo)
        self.assertLess(fit.scores['v2'], seed_hi)

    def test_beating_your_prior_raises_you_even_when_ranked_low(self):
        """A low-seed video placed mid-pack, above higher-seed videos, must rise."""
        ids = _ids(4)
        seeds = [1000.0, 1000.0, 900.0, 1000.0]  # v3 is the underdog
        # ranking: v1 > v2 > v3 > v4 - v3 is 3rd of 4 but beat a seed-1000 video
        sets, pairs = recelo.decompose_ranking([[i] for i in ids])
        fit = recelo.fit_scores(ids, seeds, pairs=pairs, sets=sets)
        self.assertGreater(fit.scores['v3'], 900.0, 'underdog should rise off her seed')
        self.assertLess(fit.scores['v4'], 1000.0, 'last place should fall')

    def test_tiers_from_pairs_roundtrips(self):
        for tiers in ([['v1'], ['v2'], ['v3']],
                      [['v1', 'v2'], ['v3']],
                      [['v1'], ['v2', 'v3', 'v4']],
                      [['v1', 'v2', 'v3']],
                      [[f'v{i}'] for i in range(1, 7)]):
            rows = []
            flat = [(g, i) for i, t in enumerate(tiers) for g in t]
            for a in range(len(flat)):
                for b in range(a + 1, len(flat)):
                    (g1, t1), (g2, t2) = flat[a], flat[b]
                    if t1 == t2:
                        rows.append((g1, g2, True))
                    else:
                        rows.append((g1, g2, False) if t1 < t2 else (g2, g1, False))
            rebuilt = [sorted(t) for t in recelo.tiers_from_pairs(rows)]
            self.assertEqual(rebuilt, [sorted(t) for t in tiers])

    def test_tiers_from_pairs_survives_contradictory_edits(self):
        """A rock-paper-scissors set must still yield a defined ordering."""
        rows = [('v1', 'v2', False), ('v2', 'v3', False), ('v3', 'v1', False)]
        tiers = recelo.tiers_from_pairs(rows)
        self.assertEqual(sorted(g for t in tiers for g in t), ['v1', 'v2', 'v3'])


_BANDS = ['D', 'C', 'B', 'A', 'S']  # ordinal 1-5, matches recelo.BAND_ORDER


class _V:
    def __init__(self, vid, band, elo, sigma=None):
        self.id, self.band, self.elo_score, self.elo_sigma = vid, band, elo, sigma


def _band_seed_elo(band):
    return 700.0 + recelo.BAND_ORDER[band] * 100.0  # D=800 C=900 B=1000 A=1100 S=1200


def _corpus(n=200, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        band = _BANDS[int(rng.integers(0, 5))]
        out.append(_V(f'v{i + 1}', band, _band_seed_elo(band) + rng.normal(0, 30),
                      sigma=float(rng.uniform(40, 105))))
    return out


class TestSelectSet(RecEloTestCase):
    def test_returns_requested_size_and_no_duplicates(self):
        chosen = recelo.select_set(_corpus(), size=6, rng=np.random.default_rng(0))
        self.assertEqual(len(chosen), 6)
        self.assertEqual(len({g.id for g in chosen}), 6)

    def test_handles_tiny_pools(self):
        pool = _corpus(4)
        self.assertEqual(len(recelo.select_set(pool, size=6)), 4)

    def test_crosses_band_boundaries(self):
        """Sets must not be single-band - the whole point of boundary_bias."""
        rng = np.random.default_rng(7)
        pool = _corpus(400)
        multi_band = 0
        rounds = 200
        for _ in range(rounds):
            chosen = recelo.select_set(pool, size=6, rng=rng)
            if len({g.band for g in chosen}) > 1:
                multi_band += 1
        self.assertGreater(multi_band / rounds, 0.9)

    def test_duel_mixes_cross_band_and_same_band(self):
        """A 2-video set must be cross-band OFTEN, not ALWAYS (both extremes
        are wrong - see select_set's own docstring)."""
        rng = np.random.default_rng(3)
        pool = _corpus(400)
        cross = 0
        rounds = 400
        for _ in range(rounds):
            a, b = recelo.select_set(pool, size=2, rng=rng)
            if a.band != b.band:
                cross += 1
        rate = cross / rounds
        self.assertTrue(0.35 < rate < 0.9, f'cross-band rate {rate:.2f} is a degenerate extreme')

    def test_avoids_hopeless_mismatches(self):
        """A set should stay narrow - band D vs band S teaches nothing."""
        rng = np.random.default_rng(11)
        pool = _corpus(400)
        for _ in range(100):
            chosen = recelo.select_set(pool, size=6, rng=rng)
            bands = [recelo.BAND_ORDER[g.band] for g in chosen]
            self.assertLessEqual(max(bands) - min(bands), 2)

    def test_favours_uncertain_videos(self):
        """High-sigma videos should be over-represented versus a uniform draw."""
        rng = np.random.default_rng(5)
        pool = _corpus(300, seed=2)
        median = float(np.median([g.elo_sigma for g in pool]))
        seen_uncertain = seen_total = 0
        for _ in range(200):
            for g in recelo.select_set(pool, size=6, rng=rng):
                seen_total += 1
                if g.elo_sigma > median:
                    seen_uncertain += 1
        self.assertGreater(seen_uncertain / seen_total, 0.5)

    def test_priority_steers_selection_where_sigma_cannot(self):
        """Sigma is a useless discriminator on a thin corpus - priority must work."""
        rng = np.random.default_rng(4)
        pool = _corpus(300, seed=9)
        for g in pool:  # flatten sigma so only priority can steer
            g.elo_sigma = 51.0
        wanted = {g.id for g in pool[:60]}  # 20% of the pool
        prio = [1.0 if g.id in wanted else 0.0 for g in pool]

        served = wanted_served = 0
        for _ in range(200):
            for g in recelo.select_set(pool, size=6, rng=rng, priority=prio):
                served += 1
                if g.id in wanted:
                    wanted_served += 1
        share = wanted_served / served
        self.assertGreater(share, 0.75, f'priority videos only got {share:.0%} of slots')

    def test_priority_is_optional(self):
        chosen = recelo.select_set(_corpus(200), size=6, rng=np.random.default_rng(1))
        self.assertEqual(len(chosen), 6)

    def test_missing_sigma_treated_as_prior(self):
        g = _V('v1', 'B', 1000.0, sigma=None)
        self.assertApproxRel(recelo._sigma_of(g), recelo.PRIOR_SD * recelo.ELO_PER_LOGIT, rel=1e-6)

    def test_anchor_id_forces_that_video_as_anchor(self):
        """Increment 19 item 5's "Place it" shortcut: a specific video must
        anchor the set regardless of its own sigma/priority standing."""
        pool = _corpus(400, seed=6)
        # a low-sigma (i.e. LEAST likely to be picked as anchor naturally),
        # mid-band video - proves anchor_id overrides the usual selection.
        target = pool[0]
        target.elo_sigma = 40.0  # tightest possible, would never win on sigma alone
        rng = np.random.default_rng(2)
        for _ in range(20):
            chosen = recelo.select_set(pool, size=6, rng=rng, anchor_id=target.id)
            self.assertEqual(chosen[0].id, target.id)

    def test_anchor_id_falls_back_when_not_in_pool(self):
        """An anchor_id naming a video outside `candidates` (already placed,
        deleted, etc.) must not crash - just fall back to normal selection."""
        chosen = recelo.select_set(_corpus(200), size=6, rng=np.random.default_rng(1), anchor_id='not-in-pool')
        self.assertEqual(len(chosen), 6)

    def test_anchor_id_none_is_the_original_behaviour(self):
        """Default (no anchor_id) must be bit-for-bit what the pre-19 caller saw."""
        pool_a = _corpus(300, seed=8)
        pool_b = _corpus(300, seed=8)
        chosen_a = recelo.select_set(pool_a, size=6, rng=np.random.default_rng(5))
        chosen_b = recelo.select_set(pool_b, size=6, rng=np.random.default_rng(5), anchor_id=None)
        self.assertEqual([g.id for g in chosen_a], [g.id for g in chosen_b])


class TestTierBounds(unittest.TestCase):
    """Increment 19 item 3: the spot-check trickle needs "how far is this
    video from a band boundary" - ported from Archivist's face_rank.py now
    that something needs it (see this file's module docstring)."""

    def test_bounds_are_midway_between_band_seeds(self):
        self.assertEqual(recelo.tier_bounds('B'), (950.0, 1050.0))
        self.assertEqual(recelo.tier_bounds('D'), (None, 850.0))   # bottom band is open below
        self.assertEqual(recelo.tier_bounds('S'), (1150.0, None))  # top band is open above
        self.assertEqual(recelo.tier_bounds(None), (None, None))
        self.assertEqual(recelo.tier_bounds('Z'), (None, None))    # unknown band, not a crash

    def test_boundary_margin_sign(self):
        self.assertAlmostEqual(recelo.boundary_margin(1000.0, 'B'), 50.0)   # dead centre
        self.assertAlmostEqual(recelo.boundary_margin(1040.0, 'B'), 10.0)   # near the top edge
        self.assertAlmostEqual(recelo.boundary_margin(1080.0, 'B'), -30.0)  # drifted OUT of the band
        self.assertAlmostEqual(recelo.boundary_margin(1400.0, 'S'), 250.0)  # open-ended top

    def test_boundary_margin_needs_a_band_and_a_score(self):
        self.assertIsNone(recelo.boundary_margin(1000.0, None))
        self.assertIsNone(recelo.boundary_margin(None, 'B'))


if __name__ == '__main__':
    unittest.main()

"""Batch Bradley-Terry / Plackett-Luce scorer for the video rec-comparison engine.

Ported from Archivist's face-rank system (`archiver/local_tube/face_rank.py`,
see `C:\\Development\\Archivist\\.claude\\docs\\face-rank-elo.md` for the full
design rationale) - a batch MAP fit over the *entire* comparison history,
re-run after every submission, in place of an online ELO update rule. Three
reasons this is better than online ELO, none of which is raw accuracy:

  1. **Order independence.** Online ELO's answer depends on the sequence
     comparisons happened to arrive in. A batch fit doesn't.
  2. **Transitive propagation.** If A beats B and B beats C, C's score drops
     immediately even though C never faced A.
  3. **A real uncertainty estimate** (`sigma`, a Laplace-approximation
     posterior SD).

Model
-----
Each video has a latent quality `theta` in logit units:

    P(i beats j)       = sigmoid(theta_i - theta_j)                 (pairwise)
    P(i best of set S) = exp(theta_i) / sum_{j in S} exp(theta_j)   (Plackett-Luce)

A tie contributes half a win in each direction. The prior is Gaussian, centred
on a per-video SEED (see `seed_elo` below - this is the one substantive
adaptation from Archivist, which seeds from a stored 1-5 face rank; Gleaner has
no such fixed rank, so the seed is derived from whatever real signal already
exists for the video):

    theta_i ~ N(elo_to_logit(seed_elo_i), PRIOR_SD^2)

so a video with no comparisons keeps exactly its seed, and the fit can never
do worse than the pre-comparison estimate already on file.

PRIOR_SD is 0.6 logit here (looser than Archivist's 0.45) - Gleaner's seeds are
weaker guesses (a self-reported average, a predicted trio, or a coarse grade
band) than Archivist's curated face ranks, so the prior should let evidence
override them faster.

Optimiser
---------
Diagonal-Newton (Jacobi) ascent - see `fit_scores`. Unmodified from the
source: the Gaussian prior keeps the objective strongly concave, so the
diagonal Hessian is bounded away from zero and the step is always
well-defined. The same diagonal gives the posterior SD for free.

CRITICAL, pinned from the source doc - do not silently revert either of these:

  * The scorer must NEVER treat a stored ranking round's pairwise rows as
    independent duels. A round is stored as EVERY pair in the set (C(n,2)
    rows, one `set_id`) so Upsets/undo work over one flat table - but scoring
    them as C(n,2) independent duels is a different, WRONG likelihood that
    inflates precision (understates sigma) by 1.6x-2.9x depending on set size.
    Always reconstruct the weak ordering first via `tiers_from_pairs`, then
    decompose it into the proper Plackett-Luce terms via `decompose_ranking`,
    then feed THAT to `fit_scores`. `test_all_pairs_shortcut_would_overstate`
    (ported in tests/test_recelo.py) pins this.
  * Refit from the FULL history after every submission, not an incremental
    update. This is what makes the fit order-independent and lets a
    transitive result propagate immediately - see `test_order_independence`
    and `test_transitive_propagation`.
"""

from __future__ import annotations

import math
from collections import namedtuple

import numpy as np

# -- scale constants ----------------------------------------------------------
# Display scale: a 4-point-per-band ladder (matches Gleaner's existing S/A/B/C/D
# grade bands one-to-one, so an Elo score always sits in a familiar range).
ELO_PER_LOGIT = 400.0 / math.log(10.0)  # 173.72
ELO_BASE = 1000.0
DEFAULT_SEED_ELO = 1000.0

# Prior SD in logit units. Archivist's face-rank prior (0.45) is a curated,
# human-assigned tier - a comparatively strong signal. Gleaner's seed is
# whichever of three progressively weaker signals is available (see
# seed_elo_for_video in server.py): a real self-reported average, a
# calibrated prediction, or a coarse pre-grade band midpoint. A looser prior
# lets the comparison evidence override a weak guess faster.
PRIOR_SD = 0.6

_MAX_ITERS = 300
_TOL = 1e-7
_DAMPING = 0.9  # under-relax the Newton step; diagonal-Newton ignores
                # off-diagonal coupling, so a full step can overshoot.

Fit = namedtuple('Fit', 'scores sigmas iterations converged')

# Ordinal band map for select_set's tier-fence/boundary-bias logic (Gleaner's
# equivalent of Archivist's stored 1-5 face rank) - the discrete S/A/B/C/D
# grade bands already in use elsewhere in this codebase (gleaner/static/wl.html
# GRADE_ORDER), reused here rather than inventing a parallel concept.
BAND_ORDER = {'D': 1, 'C': 2, 'B': 3, 'A': 4, 'S': 5}

# Increment 19 item 3's spot-check trickle needs "how close is this video to
# a band boundary" - the same question Archivist's tier_bounds/boundary_margin
# answer for face tiers, ported here now that Gleaner has a real use for it
# (deliberately left out of the initial port - see the module history in
# tests/test_recelo.py - since nothing needed it yet). Same 100-Elo-apart
# spacing as the display ladder (seed_from_1to5/seed_from_0to100 span
# 800-1200 too), so a band's bounds sit exactly midway to its neighbours.
BAND_SEED_ELO = {'D': 800.0, 'C': 900.0, 'B': 1000.0, 'A': 1100.0, 'S': 1200.0}
TIER_HALF_WIDTH = 50.0


def elo_to_logit(elo):
    return (float(elo) - ELO_BASE) / ELO_PER_LOGIT


def logit_to_elo(theta):
    return ELO_BASE + float(theta) * ELO_PER_LOGIT


def seed_from_1to5(value: float) -> float:
    """Map a continuous 1-5 value (eval average, predicted-trio average) onto
    the 800-1200 Elo ladder, linearly - 1 -> 800, 5 -> 1200."""
    return 800.0 + (float(value) - 1.0) / 4.0 * 400.0


def seed_from_0to100(value: float) -> float:
    """Map a continuous 0-100 value (pre-gist grade band midpoint, e.g.
    gleaner/static/wl.html's GRADE_MIDPOINT) onto the SAME 800-1200 ladder."""
    return 800.0 + float(value) / 100.0 * 400.0


def fit_scores(video_ids, seeds, pairs=(), sets=(), prior_sd=PRIOR_SD,
               max_iters=_MAX_ITERS, tol=_TOL):
    """Fit latent quality for every video.

    Args:
        video_ids: sequence of video ids, defining the index order.
        seeds:     parallel sequence of prior seed ELO values (float; use
                   DEFAULT_SEED_ELO for "no signal at all").
        pairs:     iterable of (winner_id, loser_id, is_tie).
        sets:      iterable of (winner_id, [member_ids]) Plackett-Luce top-1
                   picks - see decompose_ranking to build these from a ranking
                   round.
        prior_sd:  Gaussian prior SD in logit units.

    Returns:
        Fit(scores, sigmas, iterations, converged) where `scores` maps
        video_id -> Elo-scale score and `sigmas` maps video_id -> posterior
        SD, also on the Elo scale.
    """
    video_ids = list(video_ids)
    n = len(video_ids)
    if n == 0:
        return Fit({}, {}, 0, True)

    index = {vid: i for i, vid in enumerate(video_ids)}
    prior = np.array([elo_to_logit(s) for s in seeds], dtype=np.float64)
    lam = 1.0 / (prior_sd ** 2)

    # -- vectorise the pairwise observations ----------------------------------
    w_idx, l_idx, weights = [], [], []
    for winner_id, loser_id, is_tie in pairs:
        wi, li = index.get(winner_id), index.get(loser_id)
        if wi is None or li is None or wi == li:
            continue
        if is_tie:
            # A tie is half a win each way - two half-weight observations.
            w_idx.extend((wi, li)); l_idx.extend((li, wi)); weights.extend((0.5, 0.5))
        else:
            w_idx.append(wi); l_idx.append(li); weights.append(1.0)

    W = np.asarray(w_idx, dtype=np.intp)
    L = np.asarray(l_idx, dtype=np.intp)
    PW = np.asarray(weights, dtype=np.float64)

    # -- bucket the setwise observations by size for vectorised evaluation ---
    by_size = {}
    for winner_id, member_ids in sets:
        members = [index[m] for m in member_ids if m in index]
        wi = index.get(winner_id)
        if wi is None or wi not in members or len(members) < 2:
            continue
        # winner first so its column is always 0
        ordered = [wi] + [m for m in members if m != wi]
        by_size.setdefault(len(ordered), []).append(ordered)
    set_blocks = [np.asarray(rows, dtype=np.intp) for rows in by_size.values()]

    theta = prior.copy()
    converged = False
    it = 0
    for it in range(1, max_iters + 1):
        grad = -lam * (theta - prior)
        hess = np.full(n, lam, dtype=np.float64)  # stored as -H (positive)

        if W.size:
            d = theta[W] - theta[L]
            p = 1.0 / (1.0 + np.exp(-np.clip(d, -60.0, 60.0)))
            resid = PW * (1.0 - p)
            np.add.at(grad, W, resid)
            np.add.at(grad, L, -resid)
            info = PW * p * (1.0 - p)
            np.add.at(hess, W, info)
            np.add.at(hess, L, info)

        for block in set_blocks:
            th = theta[block]  # (n_sets, size)
            th = th - th.max(axis=1, keepdims=True)
            e = np.exp(th)
            sm = e / e.sum(axis=1, keepdims=True)
            g = -sm
            g[:, 0] += 1.0  # winner is column 0
            np.add.at(grad, block.ravel(), g.ravel())
            np.add.at(hess, block.ravel(), (sm * (1.0 - sm)).ravel())

        step = _DAMPING * (grad / hess)
        theta += step
        if np.max(np.abs(step)) < tol:
            converged = True
            break

    scores = {vid: logit_to_elo(theta[i]) for i, vid in enumerate(video_ids)}
    sig = 1.0 / np.sqrt(hess)
    sigmas = {vid: float(sig[i]) * ELO_PER_LOGIT for i, vid in enumerate(video_ids)}
    return Fit(scores, sigmas, it, converged)


# -- weak orderings ("rank these N", ties allowed) -----------------------------
#
# A full ranking is worth far more than a top-1 pick from the same set,
# because it pins down every relation instead of just the winner's. Total
# Fisher information at equal scores, summed over participants:
#
#     duel (2)                 0.500     1.0x
#     top-1 of 6                0.833     1.7x
#     full ranking of 6         3.550     7.1x
#     full ranking of 9         6.171    12.3x
#
# Ties are load-bearing, not a convenience: forcing a pick between two videos
# the user considers equal injects a coin flip into the data as if it were
# signal.

def decompose_ranking(tiers):
    """Turn a weak ordering into observations fit_scores already understands.

    `tiers` is a list of lists, best first; videos sharing a list are tied.
    Returns (sets, pairs) for `fit_scores`:

      * **sets** - Plackett-Luce top-1 choices from a SHRINKING pool. Each
        video in tier m is recorded as chosen from the pool of everyone in
        tier m and below. The last tier contributes nothing: there is nothing
        below it to have been preferred over.
      * **pairs** - one tie per pair inside a tier.

    DO NOT replace this with the obvious shortcut of emitting all C(n,2)
    ordered pairs as independent duels - see the module docstring's CRITICAL
    note. `test_all_pairs_shortcut_would_overstate` pins the trap.
    """
    tiers = [list(t) for t in tiers if t]
    sets, pairs = [], []

    pool = [v for tier in tiers for v in tier]
    for idx, tier in enumerate(tiers):
        if idx < len(tiers) - 1:
            for video in tier:
                sets.append((video, list(pool)))
            remaining = set(tier)
            pool = [v for v in pool if v not in remaining]
        for a in range(len(tier)):
            for b in range(a + 1, len(tier)):
                pairs.append((tier[a], tier[b], True))
    return sets, pairs


def tiers_from_pairs(rows):
    """Rebuild the weak ordering a stored comparison set came from.

    `rows` is that set's (winner_id, loser_id, is_tie) rows. A round is
    written out as every pair in the set, so the ordering is fully
    recoverable: score each video 1 per win and 0.5 per tie, then group by
    score. For a genuine weak ordering this is exact - two videos score
    equally iff they shared a tier.

    Reconstructing rather than storing a tier column keeps the pairwise rows
    the single source of truth. If edits ever leave the pairs cyclic,
    grouping by score still yields a well-defined ordering - the best
    available summary of a contradictory set.
    """
    points = {}
    for winner, loser, tie in rows:
        points.setdefault(winner, 0.0)
        points.setdefault(loser, 0.0)
        if tie:
            points[winner] += 0.5
            points[loser] += 0.5
        else:
            points[winner] += 1.0

    tiers, current, last = [], [], None
    for video, score in sorted(points.items(), key=lambda kv: (-kv[1], kv[0])):
        if last is not None and score != last:
            tiers.append(current)
            current = []
        current.append(video)
        last = score
    if current:
        tiers.append(current)
    return tiers


def tier_bounds(band):
    """(low, high) Elo band a grade band owns. None = open-ended (D has no
    floor, S has no ceiling)."""
    if not band or band not in BAND_SEED_ELO:
        return (None, None)
    seed = BAND_SEED_ELO[band]
    order = BAND_ORDER[band]
    low = None if order <= 1 else seed - TIER_HALF_WIDTH
    high = None if order >= 5 else seed + TIER_HALF_WIDTH
    return (low, high)


def boundary_margin(score_elo, band):
    """Elo distance from `score_elo` to the nearest boundary of its own band.

    Negative means the score has drifted OUT of the band the video is filed
    under. None if there's no band or no score to measure.
    """
    if not band or score_elo is None:
        return None
    low, high = tier_bounds(band)
    gaps = []
    if low is not None:
        gaps.append(float(score_elo) - low)
    if high is not None:
        gaps.append(high - float(score_elo))
    return min(gaps) if gaps else None


# -- set selection --------------------------------------------------------------

# Elo-equivalent bonus applied to a video the caller marked as priority. Large
# enough to outrank score-proximity (which spans ~100 Elo within a band)
# without disabling the band fence.
PRIORITY_WEIGHT = 250.0


def select_set(candidates, size=6, rng=None, boundary_bias=0.65, priority=None, anchor_id=None):
    """Choose `size` videos to show together for a "rank the best" round.

    `candidates` is a sequence of objects with `.id`, `.band` (an S/A/B/C/D
    grade letter or None), `.elo_score` and `.elo_sigma` (sigma may be None).
    Returns a list of the chosen objects.

    Two competing goals, blended by `boundary_bias`:

      * **Reduce uncertainty** - favour videos whose posterior SD is still
        wide.
      * **Probe band boundaries** - a fraction of each set is drawn from the
        neighbouring grade band, so comparisons don't just re-confirm bands
        that were never scrutinised. The set is still kept narrow: a hard
        fence at +-1 band (an S vs a D is a foregone conclusion and teaches
        nothing).

    `anchor_id` (increment 19 item 5's "Place it" shortcut): if given and
    present in `candidates`, forces that specific video to be the anchor
    instead of the usual priority-weighted random pick from the top decile -
    everything else (band fence, boundary-biased fill) still runs normally
    AROUND it. None (the default) preserves the original behaviour exactly.
    """
    rng = rng or np.random.default_rng()
    pool = list(candidates)
    if len(pool) <= size:
        return pool

    sigmas = np.array([_sigma_of(g) for g in pool], dtype=np.float64)
    scores = np.array([float(g.elo_score or DEFAULT_SEED_ELO) for g in pool])
    bands = np.array([BAND_ORDER.get(getattr(g, 'band', None), 0) for g in pool])

    if priority is None:
        prio = np.zeros(len(pool), dtype=np.float64)
    else:
        prio = np.asarray(priority, dtype=np.float64)

    anchor = None
    if anchor_id is not None:
        matches = [i for i, g in enumerate(pool) if g.id == anchor_id]
        if matches:
            anchor = matches[0]
    if anchor is None:
        # Anchor on a wanted / high-uncertainty video (random among the top
        # decile, so consecutive rounds don't keep serving the same video).
        top = np.argsort(-(sigmas + PRIORITY_WEIGHT * prio))[:max(size, len(pool) // 10)]
        anchor = int(rng.choice(top))
    a_score, a_band = scores[anchor], bands[anchor]

    # Hard eligibility fence: never mix bands more than one step from the
    # anchor, enforced structurally rather than left to score proximity.
    if a_band:
        eligible = np.flatnonzero(np.abs(bands - a_band) <= 1)
    else:
        eligible = np.arange(len(pool))
    eligible = eligible[eligible != anchor]

    chosen = [anchor]
    # Fractional boundary quota (not rounded - see select_set's Archivist
    # source doc: rounding this makes a 2-item set ALWAYS cross-band, which
    # over-corrects as badly as never crossing at all).
    raw = (size - 1) * boundary_bias
    n_boundary = int(raw) + (1 if rng.random() < (raw - int(raw)) else 0)

    if a_band and n_boundary:
        adj = eligible[np.abs(bands[eligible] - a_band) == 1]
        if adj.size:
            near = adj[np.argsort(np.abs(scores[adj] - a_score)
                                  - PRIORITY_WEIGHT * prio[adj])]
            shortlist = near[:max(n_boundary * 4, 8)]
            take = min(n_boundary, shortlist.size)
            chosen.extend(int(i) for i in rng.choice(shortlist, size=take, replace=False))

    remaining = size - len(chosen)
    if remaining > 0:
        rest = np.setdiff1d(eligible, np.asarray(chosen, dtype=eligible.dtype))
        if rest.size:
            proximity = np.abs(scores[rest] - a_score)
            order = rest[np.argsort(proximity - 1.5 * sigmas[rest]
                                    - PRIORITY_WEIGHT * prio[rest])]
            shortlist = order[:max(remaining * 4, 10)]
            take = min(remaining, shortlist.size)
            chosen.extend(int(i) for i in rng.choice(shortlist, size=take, replace=False))

    if len(chosen) < size:
        rest = np.setdiff1d(np.arange(len(pool)), np.asarray(chosen))
        order = rest[np.argsort(np.abs(scores[rest] - a_score))]
        chosen.extend(int(i) for i in order[:size - len(chosen)])

    return [pool[i] for i in chosen]


def _sigma_of(video):
    s = getattr(video, 'elo_sigma', None)
    if s is None:
        return PRIOR_SD * ELO_PER_LOGIT
    return float(s)

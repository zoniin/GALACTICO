# E-14 — analysis (root step L4, 30 November 2026)

Written after the one run of each part, as the protocol's section 6 asks. The protocol
(`preregistration.md`) and its frozen config (`config.json`) were registered in commit
`5732636` and no later commit touches them; where this file and the protocol differ, the
protocol wins. The figures below are the committed results' (`results.part_a.json`,
`results.part_b.json`), which hold only rows derived from Wikipedia (CC BY-SA 4.0, credited)
and the public archive (Pappalardo et al., CC BY 4.0, credited). No football-data.org reply,
row or per-player value is in either file or here.

## The run

| | Part A (2026/27) | Part B (2017/18 archive) |
|---|---|---|
| Executed | 30 November 2026, once | 30 November 2026, once |
| Report digest | `c3c44ef2…a0df` | `07f38876…392d` |
| Determinism re-run (`--verify`) | the same report | the same report |
| Protocol commit | `5732636` | `5732636` |
| Runner and pipeline | as of `f17405f` (below) | as of `f17405f` |

Each results file records the protocol's and the five source files' digests at its run.
`builder/criteria.py` was edited after the run, for consequence (2) only (below); the other
four files were not.

## Section 5: integrity steps, before the run

1. **Acceptance.** The twelve synthetic cases pass on the run's checkout (12 of 12); `execute`
   re-ran them and would have refused otherwise.
2. **The facts agree with the product's.** For the latest decision (Real Madrid v Alavés,
   28 November 2026, La Liga, at home), the pipeline's facts equal the builder's
   (`builder/facts.py`, as the page and `/facts` read them) on every key in `fact_keys` (11
   keys) for every squad player (26): 286 of 286, every key known for every player in both.
3. **The formation rule agrees** with the builder's formation comparison on the same decision:
   for all six offered presets both choose 4-3-3, with the same eleven players.
4. **The harness check** of section 3.1 ran inside `execute --part b`: E-06's harness gave its
   published 6.00 and 6.83 again, so part B ran.

## Section 8: deviations

Three defects in `experiments/run_builder_agreement.py` were found while running step 2 above,
before any outcome was computed, and fixed in commit `f17405f`, which names this protocol. None
changes a rule, a preset, a baseline or the frozen config; each makes part A read its record
as the product reads it.

- **The proxy.** The runner's polite transports wrapped a bare `httpx` transport, which ignores
  the environment's HTTPS proxy, so football-data.org's key (injected by the proxy) never reached
  it and every named list was refused. They now go through the proxy where one is set.
- **The order of reads.** Part A read Real Madrid's season before football-data.org's La Liga
  clubs and the two seasons were held. No squad player then joined football-data.org (no named
  list, so no matchday squad), and the article's match boxes kept their own keys. The runner now
  reads the clubs and both seasons first, as the warm run and the builder do, and joins the
  revision grid to the re-keyed boxes through their legacy keys.
- **A deferred read.** football-data.org's client defers a read past its minute budget; the
  runner now waits and asks again.

Step 2 failed before the fix (52 differences: the named facts were missing in the pipeline and
known in the product) and passed after it.

## Part A: the 2026/27 diagnostic

13 decisions (the 7th to the 19th match); 1 match not counted, because Wikipedia's appearance
table does not attribute every appearance in it (the first decision, 15 September); 0 late.

Primary arm (4-3-3, no one unavailable), the rows the committed report holds:

| Row | Mean of the 11 picks who appeared | Paired random draw | Matches |
|---|---|---|---|
| Season use | 8.83 | 6.60 | 12 |
| Goals | 8.92 | 6.60 | 12 |
| This competition | 8.92 | 6.60 | 12 |
| Lineup's key (baseline, `studio.propose`) | 9.42 | — | 12 |
| The six-match appearers (baseline) | 9.83 | — | 12 |

Under "Most first choices" (arm 3) each of these presets picked 4-3-3 at every decision, so arm
3's rows equal arm 1's. Recent appearances, Rotation and Against this part of the table read
football-data.org's facts (matchday squads, or a table worked out from its results), as do arms
2 and 4 and every `N_k`; their figures are in the local results only.

Appearing includes coming on as a substitute, so each count is at least the number of picks
who started. These are counts of who appeared, never a measure of the picks or a prediction.

## Consequence (2): Rotation is withdrawn

The pipeline's consequence (2) withdrew one preset: **Rotation**, in both graded arms (1 and 3).
Its picks appeared, on average, no more often than its paired random draw. Its row read
football-data.org's matchday squads, so the two figures stay in the local results file.

- **The root's reading of ADR-0036.** The withdrawal itself is a product consequence fixed in
  advance, not a figure: the page states it in the pipeline's own sentence ("Rotation is
  withdrawn while a fault is looked for: its picks appeared no more often than an XI drawn at
  random from the same positions."), with no number. The root judges that this line exports no
  football-data.org reply, row or per-player value, so it is within ADR-0036's reading. No other
  football-data.org-influenced aggregate is judged committable here.
- **How it is applied.** `criteria.E14_WITHDRAWN` holds the line, and the product reads a
  preset's withdrawal through `criteria.preset_withdrawn`: the page and `/options` show Rotation
  unavailable, and `?preset=rotation` is refused with the line. `criteria.PRESETS` keeps Rotation
  as registered, because the frozen config holds every preset (its `withdrawn` field included);
  editing it would make the pipeline differ from what this protocol registered. Rotation's
  criteria stay in the catalogue, so a reader may still order a list by them.
- **The defect investigation.** The protocol reads a preset at or below its draw as "picking
  players who do not play, a bug in eligibility or facts". At the latest decision the facts
  Rotation reads (named in the last matchday squad, appearances in the 14 days before kick-off,
  appearances) equal the product's for every player, and the XI the pipeline picks equals the
  page's (section 5 above). No defect in eligibility or facts was found. The low count follows
  from Rotation's own definition: among the players named last time, those with fewer recent
  appearances come first. Rotation stays withdrawn: the protocol gives no way back but a new
  version (E-14 v2), which is a later root decision, not taken here.

## Part B: the 2017/18 archive, information-matched

La Liga only (the archive holds no Champions League); the archive's player id is the tie key.
Two windows: from the 7th match (32 decisions) and E-06's window from 1 March 2018 (12).

- **The About line** (the protocol's fixed consequence): in the replay, the picks that appeared
  exceeded the picks that started by 1.34 per match on average (Season use, from the 7th match).
- **Verdicts** on starters against Lineup's key (`p ≤ 1/20`, exact sign test, ties dropped), from
  the 7th match: Season use INCONCLUSIVE (3 untied), Recent appearances NO_DIFFERENCE, Goals
  AGREES_LESS, Rotation AGREES_LESS, This competition INCONCLUSIVE (3 untied), Against this part
  of the table NO_DIFFERENCE. From 1 March 2018 every preset is INCONCLUSIVE (fewer than ten
  untied matches). No verdict changes a preset (REC 6.5), and none is described as agreeing
  better or worse in the product.
- **Consequence (2) on part B's arm 1** withdrew nothing in either window.

## What the page says

"About these numbers" on the builder prints, after the line saying what the check is: the
definition, the bound, the denial, the three committed rows of the primary arm, the uncounted
match, the archive line and Rotation's withdrawal. `builder/sentences.AGREEMENT` holds them, and
`tests/test_builder_agreement.py` ties every line to the two results files and the pipeline's
sentence shapes. With the run done, `/api/season/lineup/builder/replay` is served and the page
offers Past matches (B12).

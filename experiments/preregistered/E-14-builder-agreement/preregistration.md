# E-14 — the lineup builder's picks against who played

> Registered with `config.json` beside it, in a commit of their own, before any outcome was
> computed (R5); ADR-0039 in [DECISIONS.md](../../../DECISIONS.md) records the registration.
> R-numbers such as R5 or R9 point to
> [ROOT-DECISIONS.md](../../../docs/research/north-star/ROOT-DECISIONS.md); REC is the lineup
> builder's design and PLAN its build plan, cited by section as ADR-0036 to ADR-0039 cite them.

This plan is committed before any agreement between a pick and a real match is computed. What
has been inspected is structure only:

- D4-B's probes (counts of resolved matches, named lists and joins, `probes/D4-report.md`);
- the builder design's revision probe (18 of 18 matches resolved, 14 to 16 players a match);
- the 2017/18 archive's schema, already used by E-06.

No pick has been compared with a lineup, a matchday squad or an appearance. Every threshold and
rule is in `config.json` (its `frozen` block) and in the pipeline,
`galactico/validation/builder_agreement.py`. The runner refuses to execute when the two differ.
Nothing changes after the results are seen. A deviation is reported, never adopted. Where this
file and a later `analysis.md` disagree, this file wins, and the disagreement is the finding.

## 1. Claim and non-claim

**What validation can mean here (the builder design, REC 6.1).** The builder picks by the
reader's criteria; it does not claim those criteria are right. Validation answers three
questions, none of them "are the picks good":

- (a) are the facts correct?
- (b) does the solver compute what it says?
- (c) does the machinery behave sensibly on real matches? For example, do the default picks
  mostly play, and how does that compare with simple baselines?

E-14 is question (c).

**Agreement with a manager's choices is a sanity check, never a quality claim.** E-06's
precedent reads: "This development diagnostic measures manager agreement, not counterfactual
quality". (a) is the data layer's integrity checks. (b) is the oracle (`tests/builder_oracle.py`,
3,000 of 3,000 at root step L1).

**Never claimed (REC 6.6).** The builder never claims:

- that a pick is the best XI;
- that it will be the manager's XI;
- that it will win;
- that a criterion predicts performance;
- that the formation comparison says which shape is tactically right.

No figure E-14 produces is described as predicting anything.

## 2. Part A: the 2026/27 diagnostic (REC 6.4, verbatim)

| Item | Definition |
|---|---|
| Decisions | Madrid's competitive matches from the 7th on (the first with 6 earlier matches), currently matches 7 to 18: 12 decisions, growing through the season |
| Inputs | Facts strictly before each match's date (R9): the revision paired with the previous match, and FD named lists dated earlier. Presets frozen at the protocol commit. Formation fixed at 4-3-3, plus a second arm with the default formation rule. No locks; unavailable = none (arm 1) and "not named in the previous matchday squad" (arm 2). |
| Outcome | `A_k` = picks who appeared in match k (0 to 11; appeared includes substitutes, so this bounds the starter agreement from above). `N_k` = picks named in the squad. |
| Baselines | (i) a random-draw expectation: each slot's eligible pool drawn uniformly, computed exactly; (ii) today's `/lineup` proposal (most appearances per squad group), the shipped key; (iii) the eleven most frequent appearers in the previous 6 matches, placed by `pos` |
| Report | Per preset and baseline: mean `A_k`, the per-match values, and the number of not-attributable matches. No ordering language; a table in a declared order (preset menu order). |
| Product consequences, fixed in advance | (1) The figures are printed in "About these numbers" with their definition and the bound caveat. (2) A preset whose mean `A_k` is at or below the random-draw expectation is withdrawn pending a defect investigation: it would be picking players who do not play, a bug in eligibility or facts, not a football finding. (3) **No preset is tuned to raise agreement** (no rescue tuning, R5); presets change only by a new protocol version. (4) Nothing is described as predicting. |

### 2.1 Part A, as the pipeline computes it

**The season record.**

- Real Madrid's 2026/27 season, read once through the season catalogue, built as the apps
  build it (`match_centre.routes.season_catalog`) but with the polite transports of §6.
- The squad: the season article's squad list at the run, each player with:
  - his shirt number (the tie key);
  - his squad group;
  - his listed positions, from his article's infobox.
- The games: every competitive match the revision grid checked (REC 1.3, `season/revisions.py`).
  Each game is on its Europe/Madrid day, one a day, in day order.
- Each game holds:
  - its competition and venue;
  - who Wikipedia's appearance table shows appearing in it;
  - the players whose change across it is not attributable;
  - the season-count units not attributable to a match (credited to the match whose snapshot
    holds them);
  - whether its match check passed;
  - its matchday squad, its goals by player and its band (§2.2).

### 2.2 Matchday squads, goals and bands

- **A matchday squad** is known for a game only where the product shows it: P-D7's checks, as
  `following.matchday_squad` applies them to the football-data.org lists as held
  (`following.read_named`). The runner reads every joined player's list first, so each is held.
  - Every list is read whole, three hours or more after kick-off.
  - The lists name 11 to 23 players.
  - Wikipedia names every Madrid goal and each scorer is named.
  - Each player is named for at least as many matches as he appeared in.
  - Everyone Wikipedia shows appearing is among the named.

  Otherwise the squad is not known. Check 4 reads the season table as it stands at the run.
  It is a check on the source, never an input to a pick.
- **A game's goals** are known only where two things hold:
  - Madrid's goals in its match box (own goals for Madrid included) equal Madrid's result;
  - every Madrid scorer is joined to the squad.

  Otherwise they are not known.
- **A league game's band** is the opponent's place in the La Liga table before the game's
  day: 1 to 6, or 7 and below. It is worked out by `season.derive.table` from the season's
  results (football-data.org's, else the free feed's). Before any result counts, no club has
  a place, and the game is in neither part (the builder's rule). A Champions League game's
  band is "Champions League opponents". Any other game has none.

### 2.3 Decisions, facts, picks and the report

**Decisions.** Every game from the 7th on. Decision k uses only the games on days before game
k's day (R9; a poisoning test rewrites every game from that day on and no fact or pick moves).

**A decision is counted** only where Wikipedia attributes every appearance in its match: its
match check passed, and no squad player's change across it is unattributable. Otherwise the
decision is left out of every row, and the report counts it ("not attributable"). The report
also counts the decisions whose previous match's snapshot was saved after the decision's kick-off
("late"). Those decisions are still computed: their facts are about matches before the day.

**The facts.** These are the catalogue's definitions (REC 2.2, `builder/criteria.py`), as of the
day before. They are computed for the keys the offered presets read, which `config.json` lists
under `fact_keys`.

- `apps`: his count in Wikipedia's appearance table after the previous match. That is his
  attributed appearances, plus the units not attributable to a match, plus his count before the
  season's first match.
- `apps_comp`: the same, in the fixture's competition.
- `last@6`: of the previous six matches, those he appeared in. A match not attributable for him
  counts no appearance (out of six, less those).
- `named@6`: of the previous six matches whose matchday squad is known, those that named him.
  It is missing where none of the six is known.
- `named_last`: whether the previous match's squad named him. It is missing where that squad is
  not known.
- `load`: his appearances in the matches of the 14 calendar days before the fixture's day. It is
  missing where one of those matches is not attributable for him, since that match could change
  it.
- `goals`, `goals_comp`, `goals_last@6`: his goals, own goals excluded, in the matches before
  the day (all, the fixture's competition, the previous six), counted from Wikipedia's match
  boxes. A match whose goals are not known counts none.
- `band_apps`, `band_goals`: his appearances and goals in the earlier matches of the fixture's
  band. They are missing where the fixture has no band.

Two further rules mirror the builder's own facts:

- A squad player with no row in Wikipedia's appearance table has no appearance or season-goal
  fact (`apps`, `apps_comp`, `last`, `load`, `band_apps`, `goals`, `goals_comp`).
- One with no football-data.org id has no named fact.

A player's state that the grid does not give for a match is not attributable, and so is
everyone's in a match whose check failed.

A missing fact is `None`, never 0 (R8). The builder's lists put it after every known value.

**The picks are the builder's.**

- Each preset's lists (`builder.criteria.PRESETS`, frozen in `config.json`) are read by
  `builder.assign.levels_for` over the facts.
- Classes A, B and C are eligible ("other lines" off).
- The XI is solved by `builder.assign.pick`, the functions the page calls. There are no locks.
- Experience ("Caps and league games") is withdrawn (B14). It is reported as withdrawn and not
  run.

**The arms**, in report order:

| Arm | Formation | Unavailable |
|---|---|---|
| 1 (primary) | 4-3-3 | none |
| 2 | 4-3-3 | every candidate the previous match's matchday squad did not name |
| 3 | the default rule | none |
| 4 | the default rule | as arm 2 |

- **The default rule** is "Most first choices". Each shape of the menu (4-3-3, 4-2-3-1, 4-4-2,
  3-5-2) is picked under the same lists. The shape whose XI has the most positions with the first
  player on their list wins, by the full level vector, compared with trailing zeros. A level
  count goes to the earlier shape in the menu. A shape with no XI is out of the comparison.
- **Arm 2** is not computable at a decision whose previous squad is not known.
- **A pick with no XI** (a conflict) is counted as `no_xi`. One not computable is counted as
  `not_known`.

**Outcomes.** Per row and decision:

- `A_k` is the number of the eleven picks in the match's appeared set.
- `N_k` is the number in its matchday squad, where that squad is known.

**Baselines.**

- **(i) The random draw.** It is paired with every preset row. For each decision it is the mean
  of `|X ∩ appeared|` over every XI `X` that gives each of the pick's slots one player of that
  slot's pool, no player twice. A pool is the slot's eligible available players, the builder's
  own. Each such XI counts once. It is computed exactly, as a fraction (two dynamic programmes
  over the 2^11 sets of filled slots; checked against listing every XI). It is averaged over the
  same decisions as the row it is paired with. In arms 1 and 2 every preset shares its pools; in
  arms 3 and 4 the shape can differ by preset, and the draw follows the shape picked.
- **(ii) `season_apps`.** Today's Lineup key: `studio.propose` at 4-3-3 over the candidates, each
  with his `apps` before the day (most appearances per squad group; a tie to the lower shirt
  number).
- **(iii) `frequent_6`.** The eleven candidates who appeared in most of the previous six matches,
  a tie at the cut to the lower shirt number. `A_k` depends only on which eleven, so "placed by
  `pos`" places nothing that is counted.

Baselines (ii) and (iii) are reported in arm 1, with `A_k` and `N_k`.

**Report.** One table per arm:

- the presets in menu order, then the baselines;
- for each row: the mean of `A_k` (two decimals, and exact), the matches it is over, the
  per-match values, the paired random draw (its mean and its per-match values), `N_k` likewise,
  and the `no_xi` and `not_known` counts;
- for arms 3 and 4, the shape picked at each decision;
- the decisions: number, day, competition, counted, late, and how many candidates appeared (the
  most any row could count).

No ordering language: rows stay in their declared order.

**Consequence (2), as computed.**

- A preset whose mean `A_k` is at or below its paired random draw's mean is withdrawn pending a
  defect investigation. The comparison is exact, on fractions.
- It is read in arms 1 and 3, the arms where no one is marked unavailable. A preset at or below
  in either is withdrawn.
- Arms 2 and 4 are reported and not graded. Marking players unavailable can leave a slot's pool
  as small as its share of the eleven, and there the pick and the draw are the same XI.

**Consequence (1), as computed.** "About these numbers" prints, from the committable report:

- the definition;
- the bound caveat;
- the denial;
- one line per preset of arm 1 that the committable report holds;
- the count of matches not counted;
- any withdrawal.

The sentence shapes are in the pipeline (`ABOUT_*`). They pass the copy guard.

## 3. Part B: the 2017/18 archive, an information-matched replay (REC 6.5, verbatim)

**Why.** Part A can only see who appeared. The archive (Pappalardo/Wyscout, PUBLIC) records
starters, substitutions and bench. So the same builder can be replayed on Madrid's 2017/18
La Liga and Champions League matches, and both the starter and the appeared agreement
measured. The gap between them calibrates part A's bound.

**Information matching** (declared and tested):

- The replay may use only fact types the free 2026/27 route gives: appearances per competition, goals, cards, appeared per match, named in the matchday squad (Wyscout's lineup plus bench), and coarse role (Wyscout's role code as the squad group).
- Listed position is reduced to group level, because 2018 infobox positions are not available and the 2026 ones would be anachronistic.
- **No minutes and no event measures,** even though the archive has them.

| Item | Definition |
|---|---|
| Decisions | Madrid's matches from the 7th of the season. Also the E-06 window (since 2018-03-01, 12 matches) for comparison with E-06's published 6.00 (requirement model) and 6.83 (prior-minutes baseline). |
| Cut-offs | ADR-0014's strict decision-day rule; reuse `experiments/run_xi_backtest.py`'s harness |
| Outcomes | `S_k` = picks who started; `A_k` = picks who appeared; the gap `A_k − S_k` |
| Baselines | previous match's starters (archive only); E-06's prior-minutes baseline re-run on the same window (it uses minutes, so it shows what lacking minutes costs); the random-draw expectation |
| Verdict vocabulary (fixed) | per preset against the season-appearances baseline: `AGREES_MORE`, `NO_DIFFERENCE` or `AGREES_LESS`, by an exact two-sided sign test on per-match differences at 0.05, ties dropped. `INCONCLUSIVE` if fewer than 10 non-tied matches. |
| Product consequences | The page's About states the archive gap: "In a replay of 2017/18, where starters are known, the picks that appeared exceeded the picks that started by <x> per match on average". That is the honest reading of part A's number. No verdict changes a preset; a preset is never described as agreeing "better". |

Pappalardo is PUBLIC, so part B's aggregate figures may be printed on the hosted About page
with the credit. No StatsBomb data is touched (R7).

### 3.1 Part B, as the pipeline computes it

**The season record** (`season_from_archive`). It is read through the project's provider
(`providers.pappalardo`) from the archive's own La Liga match records (`matches_Spain.json`) and
the players' Wyscout role codes. Only these reach it:

- **Appeared:** the starting eleven, and every player the substitution list brings on.
- **Started:** the starting eleven.
- **Named:** the starting eleven and the bench.
- **Goals:** each player's goals in the match record, own goals excluded. An unused
  substitute's entry is not read. A match where a player who appeared has goals that cannot be
  read counts none.
- **The squad group:** the role code (GK, DF, MD as MF, FW).
- **The squad at a decision:** the players named for Madrid in a match before that day.
- **The tie key:** the archive has no shirt numbers, so it is the provider's player id (a
  declared stand-in with no football meaning, as the shirt has none).
- **Listed position:** none. Every eligible player is class C, the slot's line, so `pos` is
  level for all.
- **The band:** each opponent's place in the league table before the match's day, worked out
  from the archive's results. It uses `season.derive.table`'s rule (3 points a win; level
  points, goal difference and goals scored share a place); a test holds the two equal.
- **The day:** the archive's UTC date, the harness's cut-off rule.

Substitution minutes, cards, own-goal counts and every event are never read. A test rewrites
them, and the record does not change.

**What REC 6.5's text needed and the archive does not hold, stated here rather than adapted
later:**

- *The Champions League.* The archive holds league matches only (the provider's competitions
  are five leagues, the 2016 European Championship and the 2018 World Cup). Part B is Madrid's
  2017/18 La Liga season alone. "All competitions" is La Liga, and so is "this competition". The
  14 days before kick-off see league matches only.
- *Cards.* No offered preset reads a card, so none is in the record.

**Decisions and windows.**

- Every Madrid league match from the 7th of the season (`from_7th`).
- The same decisions on or after 1 March 2018 (`since_2018_03_01`, E-06's window).

Each window is reported in full.

**The picks.** Arm 1 of part A only: 4-3-3, no one unavailable, no locks, each offered preset.

**Outcomes:** `S_k`, `A_k`, and the gap `A_k − S_k`, per row and decision.

**Baselines:**

- `season_apps` (the Lineup key, on league appearances before the day), the verdicts'
  reference;
- `frequent_6`;
- `previous_starters`: the previous league match's starters;
- `prior_minutes`: E-06's comparator, the prior-minutes XI under E-06's eligibility. It is
  computed by E-06's harness (`build_snapshot`, `decision_inputs` at 4-3-3, `solve_xi` on prior
  minutes, exactly as `run_xi_backtest.py` writes it). It is not computed where the harness
  needs eight earlier matches and the decision has fewer;
- the random draw paired with every preset row, for `S_k` and for `A_k`.

**The harness check.** Before any preset outcome is read, the runner re-runs E-06's harness on
E-06's window (`run_xi_backtest.run("2018-03-01")`). It must give the published 6.00
(requirement model) and 6.83 (prior minutes) to two decimals. Otherwise part B is recorded as
"not run: E-06's harness does not give its published figures", with the figures it gave.

**Verdicts.**

- For each offered preset and each window, the per-match differences are `S_k(preset) −
  S_k(season_apps)` over the decisions where both have a value. Ties are dropped.
- With n untied matches, of which `more` are positive and `less` negative:
  `p = min(1, 2 · Σ_{i ≤ min(more, less)} C(n, i) / 2^n)`, exactly.
- The verdict is:
  - `INCONCLUSIVE` if n < 10;
  - else `AGREES_MORE` or `AGREES_LESS` (the side with more matches) if `p ≤ 1/20`;
  - else `NO_DIFFERENCE`.
- Six presets are graded at 1/20 each, with no correction for there being six. No verdict
  changes a preset (REC 6.5), so none is a decision rule.

**Consequences.**

- The About line above, with `<x>` the mean gap of Season use (the default preset) over
  `from_7th`, to two decimals.
- No verdict changes a preset, and none is described as agreeing "better".
- Consequence (2) of part A applies to part B's arm 1 as well, on `A_k`. It is reported, and
  the root reads it with part A's.

## 4. Readings this protocol fixes

REC's text leaves a choice at each of these points. The pipeline makes the choice below, and a
test pins it.

1. **The arms are two by two.** "Formation fixed at 4-3-3, plus a second arm with the default
   formation rule" and "unavailable = none (arm 1) and … (arm 2)" are read as four arms. Arm 1
   (4-3-3, no one unavailable) is primary.
2. **The random draw is uniform over the XIs.** "Each slot's eligible pool drawn uniformly" is
   read as an XI drawn uniformly from the XIs that give each slot one player of its pool, no
   player twice. It is not each slot drawn on its own: that could put one player in two places.
3. **The random draw is paired.** It uses the pick's own slots and pools, at each decision, so
   in the default-rule arms it follows the shape each preset picked.
4. **The common sample.** A match Wikipedia does not attribute whole is left out of every row.
   No row is counted on a match another row skips.
5. **Consequence (2) is graded in arms 1 and 3 only**, for the reason in §2.3.
6. **The season-appearances baseline** of part B's verdicts is today's Lineup key
   (`season_apps`, part A's baseline ii) on league appearances.
7. **The verdict reads `S_k`**, the outcome only the archive has. `A_k`'s gap is reported beside
   it.
8. **Part B is La Liga only.** "Placed by `pos`" places nothing that is counted.
9. **A pick with no XI is no value, not 0**, and the report counts it.

## 5. Integrity steps before the run (the root, step L4)

1. **Acceptance.** `run_builder_agreement.py acceptance` passes on the run's checkout. That is
   the known-answer cases of the pipeline (§7).
2. **The facts agree with the product's.** For the latest decision, the pipeline's facts equal
   what the builder's own facts (L2-A's `builder/facts.py`, as `/facts?as_of=` serves them, L3-B)
   give for the same day, on every key in `fact_keys`.
   - A difference is a defect. It is fixed in the pipeline where the catalogue's definition
     (`criteria.CATALOGUE`) says the product is right, and in the product where it says the
     pipeline is.
   - The fix is recorded in `analysis.md`, before any outcome is read.
3. **The formation rule agrees with the product's** formation comparison (L2-A) on the same
   decision.
4. **The harness check** of §3.1, before part B.

## 6. Execution and what is committed

- **Once, plus one determinism re-run, by the root after this file's commit** (R5): `execute
  --part a`, then `execute --part a --verify` against the written results; the same for part B,
  where the corpus is installed. The two digests must match. A mismatch is reported, and the
  run is not repeated until they do.
- **The runner refuses** unless all of these hold:
  - the protocol commit is the first to add these two files;
  - no later commit touches them;
  - the working copies are the registered ones;
  - the config's `frozen` block equals the pipeline's (presets included);
  - the acceptance cases pass.
- **Part A's reads** go through the project's own clients:
  - Wikipedia through MediaWiki only, with `studio.AGENT` and `maxlag=5`, one request at a time,
    waiting and retrying up to four times on a 429 or a 503. Revision contents are kept on disk
    under the local output folder, by request.
  - football-data.org with the key the proxy injects, at most ten requests a minute.
  - If a source refuses for good, part A is recorded as "not run" with the reason, here and in
    About. No figure is estimated, filled or invented (R8).
- **Part B** runs only where the corpus is installed. It is read through the project's provider
  and harness, never by hand.
- **What is committed** to this folder (`results.part_a.json`, `results.part_b.json`, then
  `analysis.md`) holds only figures derived from Wikipedia (CC BY-SA, credited) and the public
  archive (credited).
  - Every row whose inputs read football-data.org stays local: the presets that read a matchday
    squad (Recent appearances, Rotation), the band preset (its table comes from
    football-data.org's results), arms 2 and 4 (their unavailable players are football-data.org's
    named lists), and every `N_k`.
  - Those rows stay in `results.local.part_a.json`, outside the repository, until the root judges
    an aggregate of them within ADR-0036's reading and says so in `analysis.md`.
  - No football-data.org reply, row or per-player value is written anywhere.
- **Each results file records:** the protocol commit, the digests of the protocol, the config
  and the five source files (the pipeline, the runner, `builder/criteria.py`,
  `builder/assign.py`, `studio.py`), the report's digest, and the About lines.
- **While a part is not run,** the page says so in one line: "This comparison has not been run
  yet: <reason>." ADR-0039 settles where that line goes.

## 7. Synthetic acceptance (known answers, checked before the run)

`builder_agreement.acceptance()`, on invented clubs and players only:

- **Two alike teams, A and B.** A plays the first six matches, B every later one. Season use
  picks A at decisions 7 to 12 (`A_k` = 0). The random draw is exactly 11/2 at each decision.
  Consequence (2) withdraws Season use in arms 1 and 3.
- **A settled season** (through the archive record). A starts and appears in every match, and
  three of B come on, none twice in 14 days.
  - Every preset but Rotation gives `S_k` = `A_k` = 11.
  - Rotation (fewer appearances in 14 days first, once everyone was named) picks B: `S_k` = 0
    and `A_k` = 3.
  - Rotation's verdict is `AGREES_LESS` at p = 1/2048.
  - Season use, with no untied match, is `INCONCLUSIVE`.
- **The sign test.** 9 of 10 one way gives p = 11/512. Ties are dropped.
- **The random draw** equals listing every XI on 300 small cases.
- **R9.** Rewriting every match on or after a decision's day changes no fact.
- **Information matching.** Rewriting every substitution minute changes nothing in the record.

## 8. Deviations

A deviation from this file found during the run is recorded in `analysis.md` with its effect,
and it is never repaired by editing this file or `config.json`. A defect found in the pipeline
after the protocol commit is fixed in a commit that names this protocol and says what the fix
changes. The run waits for the acceptance cases and §5 to pass again on the fixed pipeline. A
change to what is measured (a preset, a baseline, a rule of §4) is a new protocol version, E-14
v2, registered before it runs.

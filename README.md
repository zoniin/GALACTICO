# Galáctico

An open football decision laboratory.

## One app, five places

Every page is one site with one header, one navigation and one design system, light by
default with a dark theme (ADR-0033). The navigation lists the same five places in the same
order on every page (ADR-0037), and on a phone it is a tab bar at the bottom of the screen
("Madrid" there for Real Madrid). A search field sits in the header of every page: type a
club, a player or a competition, with accents, case and punctuation set aside.

| Place | Current season (2026/27) | 2017/18 archive (local, with the corpus) |
|---|---|---|
| **Matches** | `/` and `/match-centre`: every competition's matches by day, Real Madrid's first, with In play now and your Following; `/matches/{id}-{home}-v-{away}-{date}`: one match | `/match`: Match reports (Match Lab) |
| **Leagues** | `/competitions`: every competition, Real Madrid's first; `/competitions/{slug}`: its table, matches, goals and clubs; `/teams/{id}-{slug}`: a club; `/match-centre/leagues`: the tables worked out from results | — |
| **Real Madrid** | `/teams/86-real-madrid`: the club this season (overview, matches, squad, season, transfers); `/players/{id}-{slug}`: a player; `/match-centre/scouting`: goals by opponent | `/player`: Player profiles (Player Lab); `/squad` and `/transfer`: Squad depth and Signings (Squad Lab and Transfer Lab) |
| **Lineup** | `/lineup/builder`: the lineup builder, the XI your criteria pick against an opponent, and why; `/lineup`: the Lineup board, pick and share an XI | `/xi`: Check against targets (XI Lab) |
| **Following** | `/following`: the clubs, players and matches you follow, kept on this device (Real Madrid by default); no account and no cookie | — |

`/search` answers the header's search with clubs, players and competitions in a declared order
(exact matches, then names that start with the search, then the rest; Real Madrid first in
each, then A to Z), asking no source anything new. Each place opens its current-season page
first, on both apps; the archive pages sit in the place's second row, the sub-navigation,
tagged "2017/18 archive", and only on a local install.

These captures are of the invented season the browser tests run on (`e2e/season_stub_app.py`):
its clubs and players are made up, so no football-data.org reply is in the repository (B10).
They are taken in the Europe/Madrid time zone, on the invented world's Friday 27 November 2026.

![Matches: the day's matches, Real Madrid's competitions first](docs/screenshots/19-matches.png)

![A competition: La Liga's table with its zones and form, and the matchday beside it](docs/screenshots/26-competition.png)

![A match on a phone: the result card, then the goals](docs/screenshots/22-match-mobile.png)

![The Real Madrid page, in the dark theme](docs/screenshots/20-real-madrid.png)

![Who appeared in each of Real Madrid's matches, worked out from the revisions of Wikipedia's season article](docs/screenshots/27-real-madrid-appearances.png)

![A Real Madrid player's season by competition](docs/screenshots/21-player.png)

Every page opens the same way (ADR-0034): a chip saying which season its numbers come from,
a heading that names the page's object or question, **one answer sentence the server writes**,
then the main picture, then detail in tabs and disclosures that start closed, then "About
these numbers", closed. No football sentence and no order is put together in the browser: the
season pages are written on the server, a tab is a plain link (`?tab=`) that works with
script off, and with script the page swaps in the server's fragment and polls only a match in
play, once a minute while it is in view. A match in play shows the last result the source
reports and the time it was read ("In play · as of 18:04"), never a minute. There are no
crests, logos, photos or flags: a club is a plate with its three-letter code. No player has a
rating or a score. The hosted site serves the current-season pages and lists only those; the
local app serves both columns. The footer of every page credits the sources its numbers came
from and links **About the numbers** (`/about`): how this season's results, tables and goals
are gathered, which source covers each competition, football-data.org's terms and what it
leaves out (where the app reads it), the data sources and licences and, on the local app,
why only five measures survive, the evidence classes, the verdict registry and what is not
measured. Galáctico is an independent site, not affiliated with Real Madrid CF. Old links
keep working: `/?player=` opens Player profiles at `/player`, `/?day=` opens that day's
matches, and `/?match=` opens the match (or the old match board where the match can't be
joined). An address the app does not serve gets the site's own "That page isn’t here" page,
with the navigation as the ways on; on the hosted site an archive address says the archive
runs only on a local install. A shared link shows the page's own description, and a shared
lineup or match its server sentence, in the preview card.

## Lineup

### The lineup builder

[Open the lineup builder](https://galactico-sandy.vercel.app/lineup/builder) to ask "Which XI do
your criteria pick against Norte?" and get the server's answer: a formation, eleven players on
the pitch, and for each one why he is picked. It works in three steps:

1. **The opponent.** Real Madrid's next five fixtures, another club at home or away (on
   today's facts), or Past matches, which replays a played match from the facts recorded
   before it and ticks the picks who appeared in it.
2. **The criteria.** Five presets (Season use, Recent appearances, Goals, This competition,
   Against this part of the table; Rotation is withdrawn by E-14, below, and "Caps and league
   games" is not offered, each with its line). Season use and Recent appearances first put the
   players who have appeared (this season, or in at least one of the last 6 matches), then
   listed position; the other presets start from listed position. Listed position reads every
   position a player's Wikipedia article lists, in any order (ADR-0038, Phase W; E-14 checked the
   reading of the first one only). Or "Adjust criteria": for each position
   family, up to four named facts from a published catalogue (listed position, appearances in
   all competitions or this one, appearances in the last N matches, matchday squads, goals,
   days since his last appearance, goals against this club since 2023/24, age, and more), each
   with its definition, source and date. Move one up or down, flip its direction, give it a
   window or a floor.
3. **The XI.** Each position's eligible players are ordered by your criteria in your order,
   the first deciding and the next only where two are level; the XI is the exact assignment
   that gives the most positions the first player on their list, then the most their second,
   and so on. Ties stay ties: they are broken by lower shirt numbers, said so, and the tied
   XIs are one disclosure away. Tap a plate for "Why he is picked": the server's sentence,
   each fact with its source and date, the next players on that list, and Lock here, Mark
   unavailable and Swap. A lock or an unavailable player is said on the board, with what it
   moved, so a copied link opens with the reason above the pitch.

The four formations are compared under the same criteria, each as a mini board with how many
positions get their first player, and the line above them names each shape as level on first
choices and the level that parts it from the pick. No free source records the formation either club has used,
so the page maps no opponent to a shape (only a rule of your own does, below): the opponent
changes the picks through the fixture's own facts (this competition, home or away, the
opponent's part of the table, earlier meetings).
There is no rating, no score and no "best": the page picks by the criteria you can see, and
nothing combines them into one number per player (ADR-0038, R1a). Every change is a link, so a
copied link reopens the same criteria and the page works with script off; "Open on the lineup
board" takes the eleven to the Lineup board. On a phone the board comes straight after the
answer, and the opponent and the criteria fold under it, each behind one line that says what
is chosen ("Opponent: Norte, home · Change").

**Your own formation rule.** Under "Formations compared" you may write up to three rules from
one fact of the opponent's record to a formation, as a sentence: "If Norte's goals conceded is
at least 4, pick 4-2-3-1". The facts are the opponent's place and points in the table, goals
scored and conceded (overall, or home or away as in this match) and wins and defeats in its
last five, all from results before the match's day. The server tries the rules in the order
you wrote them and says, with the opponent's own figure, which applied, which didn't and which
can't be read; where none applies, the most first choices decide. It also shows what your rules
pick against each of Real Madrid's next fixtures, one link each. The rules live in the link,
are labelled heuristic, and are yours alone: the page ships no rule, because no free source
records how any formation has done against anyone.

E-14, a check registered before any figure was worked out (ADR-0039), compared each preset's
picks with who appeared in Real Madrid's matches and, in a replay of the 2017/18 archive, with
who started; its fixed lines are in the page's About, which says they are from the real
2026/27 season, not from the matches the page shows. It is a check of the machinery, never a
measure of the picks or a prediction. Since it ran, Season use and Recent appearances gained
their leading floor (ADR-0038, Phase V): on the real season Season use had put a forward with
no appearance in 19 matches at left wing because listed position led every list. The figures
in About are for the presets as registered, and About says so. A picked player with no
appearance this season (or, under Recent appearances, none in the last 6) is named under the
board with "Mark unavailable", and a link that named a fixture since played opens the same
criteria against Real Madrid's next one.

![The lineup builder: the opponent, the criteria, and the XI they pick with why each player is picked](docs/screenshots/23-lineup-builder.png)

![The lineup builder on a phone: the question and the answer, then straight away the board with the XI the criteria pick](docs/screenshots/24-lineup-builder-mobile.png)

![Your own formation rules: three rules tried in order against Norte, the one that applies, and what they pick against Real Madrid's next fixtures](docs/screenshots/25-lineup-builder-rules.png)

### The Lineup board

[Open the lineup](https://galactico-sandy.vercel.app/lineup) to pick Madrid’s current XI.
The board opens on the XI the server proposes by a declared key, stated on the board: the
players with the most 2026/27 appearances in each position. Within a position a player stands
where the first position of his Wikipedia infobox puts him (left, centre or right, and
attacking or defensive for a midfielder), else by shirt number. Change shape, tap a bench
player and then the position he takes, and copy a link that opens the same lineup; saving on
the device is a convenience. Every position is named in words as well as by its short label
("LCM", "Left central midfield"). Changing shape on the proposed XI shows the server's proposal
for that shape; an edited lineup is reshaped from the formation it was edited in. A link that
names only a formation opens its proposal. The roster and all-competition appearances and goals come from
the current season’s Wikipedia tables, credited with the article's edit date. Madrid's next
fixture comes from the Matches schedule, its kick-off shown in your time zone, with a link to
the opponent's goals where the free goal feed covers its competition. A player's 2017/18 archive sample sits in a closed "Archive:
where he played in 2017/18", labelled with its match, competition and date; the role area for
a position is drawn, not measured. On a local install, import player event CSVs with 0–100
`x,y` coordinates and an optional `type` column under "Analyst tools" for your own measured
heatmap; imported coordinates stay in the browser tab. The hosted page has no import.

Live match reports use a separate [API-Football account](https://dashboard.api-football.com/).
Set `API_FOOTBALL_KEY` in the local server’s `.env`. API-Football supplies aggregates.
The studio’s measured maps require event locations.

## Goals by opponent

Goals by opponent (under Real Madrid) answers with Real Madrid's scorers this season in every competition
(Wikipedia's counts, by goals then name), then reads OpenLigaDB’s current Champions League, Premier League and
Bundesliga match reports without an API key. It opens on Madrid's next opponent where the feed
carries its competition, else on Madrid in the Champions League, and says which. Choose a club,
split its matches by the opponent's place before kick-off (places 1–6, places 7 and below, not
yet classified; the unclassified count is shown), pick an opponent, and open a scoreline for the
recorded goal minutes. The explorer's sentence follows the opponent you pick. When no match is
classified yet, the split columns are left out and one line says why. A Real Madrid scorer is
named as the squad list names him wherever the feed's name matches one squad player by
surname and first initial (ADR-0035), so a player has one name on the page. The URL keeps the club, the split, the opponent and the scorer. The club’s reported
score and the number of named goals are shown separately; a scorer listed under two names is
joined only by a declared rule. La Liga is not offered: OpenLigaDB has no current La Liga
season, so there is no free source of its goals.
[Open goals by opponent](https://galactico-sandy.vercel.app/match-centre/scouting#goals) · [OpenLigaDB](https://www.openligadb.de/)

## Current match centre

Run `python -m pip install -e ".[api]"` and `python -m galactico.match_centre.local` from the checkout.
Open [the match centre](http://127.0.0.1:8091/match-centre). No historical data download is needed.

**Matches** (`/`, the same page as `/match-centre`) lists each day's matches in every
competition the site reads, Real Madrid's competitions first, with a date strip that marks
Real Madrid's days, filters by competition, In play now and your Following, and one sentence on
Real Madrid's match of the day, else their next or last. Every match row opens its match page:
the result card with the scorers the sources name and their minutes, the goals timeline, Real
Madrid's matchday squad where every check holds and who appeared for them (Wikipedia's
appearance table), the table before kick-off, after full time and now, both clubs' form and
the head-to-head. Kick-offs are shown in your time zone: the server turns each source's
published time into one instant, and a time whose zone is unknown is shown as published, and
the page says so. Each page says how current its sources are ("Results through <date>", "as of
18:00"), and a part a cold server has not read yet says so ("Part of this page is still
loading."). **Leagues** lists every competition with Real Madrid's place in each of theirs;
a competition's page holds its table (with zones from its organiser's published rules, home,
away and the table after a date), its matches by matchday, its scorers ("The source lists N
players with at least one goal.") and its clubs. Without a football-data.org key the pages read
OpenFootball's community-maintained files (a Bundesliga or Premier League result they lack is
filled from OpenLigaDB once both clubs and the matchday match; La Liga has no free fill, so its
table says where its results stop) and OpenLigaDB's Champions League. Nothing missing is
estimated. The tables worked out from results stay at `/match-centre/leagues`, with "Open La
Liga" in their actions.
[OpenFootball](https://github.com/openfootball/football.json) · [OpenLigaDB](https://www.openligadb.de/)

For in-play coverage, copy `.env.example` to `.env` in the checkout and set
`API_FOOTBALL_KEY` there before starting the same command. An exported environment
variable takes precedence over the file. An account with access to the relevant season and competitions is
required. Open `/match-centre?source=api_football` for the private match board, with match
clocks, events, lineups and team and player totals; a match in play, on the board or in an open
report, refreshes every minute while the page is visible. The private server binds to
loopback, and the hosted site never serves that board. The old public board stays for its old
links (`/?match=` where the match can't be joined to its page). The lineup studio is at
`/lineup`.
[API-Football documentation](https://www.api-football.com/documentation-v3)

**Scouting** shows Madrid’s scoring and conceding rates against the rest of La Liga
from publicly reported results as of the selected date, including sample sizes and missing games.
Open it in the private match centre with a provider key to select a season, league, club and
position. For example, choose Crystal Palace midfielders and key passes, then compare
their output against opponents in places 1–6 with Madrid midfielders facing La Liga
opposition in places 1–6. Candidates are listed from the selected club’s actual player reports.
The screen shows observed minutes, missing coverage, the Madrid rate and each gap.
It ranks players on one selected need and applies no assumed league-strength bonus.

The former scouting demo, which printed invented figures beside real players' names, is
removed (ADR-0033); its old address opens the match centre.

**This season's data layer** (ADR-0036) and **the football app** (ADR-0037). Both apps build
one season catalogue (`galactico/match_centre/season/`), which the season pages above read.
With a [football-data.org](https://www.football-data.org/) key in `FOOTBALL_DATA_KEY`, it reads
that API's free plan (twelve competitions, La Liga and the Champions League among them, ten
requests a minute) for fixtures, results, tables, squads and scorers, which closes La Liga's
gap: the free La Liga file stops weeks behind play, football-data.org does not. Its data is
shown under its terms with "Football data provided by the Football-Data.org API", held only in
memory, never stored, committed or offered for download. Real Madrid's own season (squad,
appearances by match from the article's revisions, cup ties, goals) comes from Wikipedia
through the MediaWiki API, and heights and places of birth from Wikidata. **Without the key the
pages read the free sources only:** no request leaves for football-data.org, and the
catalogue serves the six competitions OpenFootball and OpenLigaDB carry and Real Madrid's
cups. football-data.org's scores are delayed by an amount it does not publish, so nothing here
is called live.

## Historical decision labs

<!-- generated:counts -->
**11 proposed. 8 tested. 5 survive.**

2 rejected, 1 research-only, 3 proposed but not yet through the lifecycle.
<!-- /generated:counts -->

![Player profiles (Player Lab)](docs/screenshots/01-profile.png)

Five connected historical workstations run locally. Each page answers its question in one
sentence first and keeps the research tools under closed disclosures (ADR-0034); a research
answer's method sentences, certificates and ledgers sit under a closed "Technical record: how
this was worked out", so the default view is in plain words (ADR-0035):

- **Player profiles** (Player Lab) — five surviving season constructs, with shared-match uncertainty and evidence gates; the percentile among the player's position group is each measure's headline, and the view and player are in the URL. Each measure has one plain name everywhere a reader looks, from one served map (`/api/answers/measures`: "Progression" reads "Ball progression"); the raw values and intervals sit under each measure's "How sure is this?".
- **Match reports** (Match Lab) — the recorded result and its scorers first, then actual lineups, key/tactical timelines, shot locations, inferred passing networks, positive pass-xT flow and player-match contribution vectors.
- **Check against targets** (XI Lab) — "Can an XI meet your targets?" It opens on a field player, shows each target at one precision with its unit, and names the target no XI reaches when none does. Exact assignment under explicit requirements, structural deficits, lock/exclude/reoptimize, tie-aware stability, equivalent XIs and a separate progression-under-hard-floors query. Four exact additions sit under the main solve: the attainable range of each requirement, a certified minimal conflicting set when the minima cannot all hold, the nondominated sums of two or three declared requirements (never ranked), and declared-risk selection over resampled matches. The two side requirements enter them only with the experimental opt-in. Two pre-match Madrid scenarios support 4-3-3 and 4-3-1-2, including explicit BBC and Isco constraints.
- **Squad depth** (Squad Lab) — "Where is cover thin?": for a declared squad, template and minima: who is eligible where and why not, which absences raise the declared shortfall or leave no fieldable XI, and what an addition at a slot would have to supply. Real Madrid at the end of 2017/18 by default; any league club under an unreviewed position rule.
- **Signings** (Transfer Lab) — "Who could fill this position?": for a slot you declare, or the one Squad depth hands over in the link (where the targets leave no gap there, it opens on the absences Squad depth named for that position, each a removable chip, and says so): every gated player eligible there, listed by a declared factual key (minutes, age or name, never by the outcome), each added to the squad with the rates he recorded at his club and re-solved exactly, with one sentence on what that did to the gap and, under Advanced, the smallest share of his recorded rates that must carry over for the conclusion to hold. It carries rates over unchanged and says so. Whether a rate repeats after a move has not been tested.

XI Lab does **not** identify the best football XI. Its default solve finds XIs with the
least shortfall against declared progression and pass-origin requirements.
Thresholds and eligibility are inspectable rules; finishing, defensive structure,
goalkeeping quality and fitness are not modeled.

![Check against targets (XI Lab)](docs/screenshots/11-xi-lab.png)

Open **Other XIs that meet your targets just as closely** under Advanced to inspect different
personnel with the same certified shortfall objective. Each alternative replaces at least two players;
the search is not a ranking or exhaustive catalogue of every optimum.
[Search contract](docs/research/XI-EQUIVALENT-ALTERNATIVES.md)

Open **Most ball progression with every target as a hard limit** for a different,
deliberately narrow question: how much summed historical passing progression can this squad accommodate
while preserving your explicit hard floors? Its own XI, floor ledger and maximizing
certificate stay separate from the main pitch and its uncertainty. Finishing,
creation, defending and keeper quality do not enter this objective. This is neither
a strongest-XI recommendation nor a complete Pareto frontier.
[Hard-floor query contract](docs/research/XI-PROGRESSION-UNDER-FLOORS.md)

Squad Lab and Transfer Lab do **not** say whom to keep, sell or sign. They are
exact arithmetic on a declared, gated model, and most of what they find about
Madrid is the gate. At the end of 2017/18 it takes three absences inside one slot
group before no XI can be fielded under the eligibility rules, and two once the
900-minute evidence gate has left five players out. Excluding Cristiano Ronaldo
leaves the declared shortfall where it was, because nothing here measures
finishing. A page that printed a shortlist would be answering a question this
data cannot. These print the question back, with what it is conditional on.
[Decisions](DECISIONS.md) ADR-0018 to ADR-0031 ·
[what they cannot say](KNOWN_LIMITATIONS.md)

![Squad depth](docs/screenshots/17-squad-lab.png)

Squad depth with Cristiano Ronaldo left out and a ball progression target of 4, opened from
the link `/squad?exclude=3322&target=progression:EXPLICIT:4`. The sentence is the server's:
where cover is thinnest, and what that leaves. On the pitch, one ring per player and position
he is eligible for: dashed under 900 minutes, struck when left out; a dashed box marks a
thinnest position. Gold is the selected player, at every position he can fill. Each "Find
cover" link carries the problem to Signings.

![Signings](docs/screenshots/18-transfer-lab.png)

Signings on the same departure with a target of 4.2, recruiting at centre forward. The
candidates are listed by minutes played, a declared factual key the page states, never by what
the re-solve returned; each row says in one sentence what placing him there does to the gap.
The selected candidate's panel shows the exact re-solve with him; under Advanced, the
break-even carry-over fraction is the smallest share of his recorded rates that must carry over
for the conclusion to hold. It predicts nothing, and whether a rate repeats after a move has
not been tested here.

Most football analytics projects ask what statistics they can calculate.
Galáctico first asks whether the statistic means what its name implies.

That question has killed more metrics here than noise has.

---

## Three ways a football metric fails

**Metronome Fit** — reliable, and measuring the wrong thing. Split-half **0.94**,
higher than expected threat, with a leaderboard of Kroos, Iniesta, Busquets and
Modrić. Exactly the players you would name. It was measuring touch volume: among
deep players it correlated **0.93** with raw touch count, and touch volume plus
team identity explained ~90% of its variance. A preregistered replication on a
different provider and season did not reject it either — two of five tests failed
and the frozen rule required a different combination. It is not shipped, and it is
not closed. [E-01](docs/research/E-01-metronome-fit.md) ·
[E-02](experiments/preregistered/E-02-metronome-confirmatory/analysis.md)

**Ball retention** — reliable, honest, and redundant. Reliability 0.87–0.90 in all
five leagues, and a **0.93–0.95** correlation with plain pass completion
percentage in every one of them. The threat-weighting that justified its existence
moved about 5% of its variance. Pass completion already exists and is simpler.
[E-03](docs/research/E-03-ball-retention-incremental-value.md)

**Verticality** — reliable, and mostly geometry. Reliability 0.97, and roughly
**83%** of its variance is where the player receives the ball. Within a
field-position stratum the relationship largely vanishes.

Reliability tells you a measurement is repeatable. It does not tell you what is
being repeated.

---

## What survives

<!-- generated:claims -->
- **Progression** — Realised possession value added through territorial advancement.
- **Progression per action** — Efficiency of territorial advancement, independent of ball-touching opportunity.
- **Chance creation** — Creating shooting opportunities for team-mates, weighted by threat added.
- **Half-space pass-origin share** — Share of completed passes originating in the defined half-space channels.
- **Wide-channel pass-origin share** — Share of completed passes originating in the defined wide channels.
<!-- /generated:claims -->

<!-- generated:constructs -->
| Construct | Family | Denominator | Minutes floor | External replication |
|---|---|---|---:|---|
| `progression` — Progression | quality | per 90 minutes | — | robust with shift |
| `progression_per_action` — Progression per action | quality | completed passes | — | robust with shift |
| `chance_creation` — Chance creation | quality | per 90 minutes | 1800 | robust with shift |
| `half_space_share` — Half-space pass-origin share | style | completed passes | — | robust with shift |
| `width` — Wide-channel pass-origin share | style | completed passes | — | robust |
<!-- /generated:constructs -->

The two spatial constructs are deliberately named after what enters the numerator.
They describe **where completed passes originated**, which includes where the
player was deployed. They do not establish a preference — that would need
[E-04](experiments/preregistered/E-04-conditional-spatial-tendency/preregistration.md),
which has not been run. Calling them "width" and "half-space preference" would
repeat the verticality error with a different name.

<!-- generated:rejected -->
| Construct | Status | Why |
|---|---|---|
| `ball_retention` | rejected | Too similar to ordinary pass completion |
| `verticality` | rejected | Mostly explained by starting field position |
| `metronome_fit` | research only | Construct validity unresolved after preregistered replication |
<!-- /generated:rejected -->

**There is no overall rating**, and a test fails the build if one appears.

---

## Running it

```bash
uv venv
uv pip install -e ".[dev,api]"
uv run python scripts/fetch_pappalardo.py
uv run python scripts/prepare_lab.py
uv run python scripts/prepare_planning.py
uv run uvicorn galactico.api.player_lab:app --host 127.0.0.1 --port 8090
```

Open `http://127.0.0.1:8090/player`, `/match?id=2565907`, `/xi`, `/squad` or `/transfer`
(`/` is the current-season match board on this app too).
Four labs run on Spain alone (`fetch_pappalardo.py --only Spain`, then
`prepare_lab.py`). Transfer Lab needs all five leagues, because a candidate's club
is the club of his latest appearance in any of them; without them it answers 503,
and Squad Lab serves its role brief without the candidate count and says so.
The first match/snapshot request loads the historical corpus and fits its xT surface;
The XI page's main solve asks for no resampled season. "How often each player is picked"
asks for 12 shared worlds only when it is opened; they are deliberately coarse exploratory
diagnostics. They report **necessary–possible frequencies across equally optimal solutions**,
not probabilities of being the best player. More worlds are available through the API.

```bash
uv run ruff check galactico tests scripts
uv run pytest -q
uv run python scripts/check_licensing.py
npm install
npx playwright install chromium
npm test
```

Playwright starts its own local server and tests the actual historical data surfaces.
`npm test` runs every spec. `e2e/labs.spec.js` (also in `make e2e`) and
`e2e/screenshots.spec.js` rewrite the tracked images under `docs/screenshots`:
`git restore docs/screenshots` afterwards unless the change is intended and inspected.
`make install`, `make prepare`, `make serve`, `make check` and `make e2e` are shortcuts
where Make is available. No API key is needed for this public historical release.

Every test stubs the current-season sources. `uv run python scripts/upstream_smoke.py` asks each
live one (OpenFootball, OpenLigaDB, the Wikipedia squad page) once through the project's own
feed code and prints its status, row count and latest result date; a failed or empty source
fails it. With `FOOTBALL_DATA_KEY` set it also asks football-data.org three times (the
competitions, one table, the day) and checks each reply against the field-names contract,
printing counts only; without the key that row says "skipped". `.github/workflows/upstream-smoke.yml`
runs it once a day, apart from the test job, with the key from the repository secret
`FOOTBALL_DATA_KEY` (added by the repository's owner, never committed). No test calls
football-data.org: under pytest a client without an injected transport is off.

The repository contains **no football data**. Corpora are downloaded at runtime
into a gitignored cache under each provider's own terms, and a CI guard fails on
any attempt to commit one.

## Deploying

The hosted site is the Vercel project built from `vercel.json` (`api/index.py`, the hosted app
`galactico.match_centre.public:app`, region `fra1`). It runs with no key at all: the pages then
read the free sources only (above). These are the steps for the owner; no key's value belongs
in a file, a commit, a chat or a log.

1. **The football-data.org key.** In the Vercel project, Settings, Environment Variables: add
   `FOOTBALL_DATA_KEY` with your free football-data.org key, for **Production only**, marked
   Sensitive, then redeploy. Preview deployments stay keyless on purpose, so they never spend
   production's ten requests a minute. The key is read from the environment by name and never
   written anywhere.
2. **Re-read football-data.org's terms in a browser** (<https://www.football-data.org/client/register>,
   clauses 2.3, 6.1, 7.1, 9.1 and 9.2) and confirm ADR-0036's reading: public, non-commercial
   display with the attribution, runtime caching only, no export, page-shaped JSON (every
   `/api/season/*` reply carries `X-Robots-Tag: noindex`, and `/robots.txt` keeps crawlers off
   `/api/` and the builder's links). If anything is doubtful, ask football-data.org in writing.
3. **Before giving the site to Real Madrid** (commercial use): get football-data.org's written
   permission for that use, or a paid plan that grants it, and move the Vercel project to Pro
   (Hobby is for personal, non-commercial use). The code needs no change; Wikipedia's CC BY-SA
   and OpenLigaDB's ODbL credits stay as they are.
4. **One key is shared** by production, your local machine and anything else that uses it: ten
   requests a minute in all. If football-data.org allows a second key for development, set it
   locally only.
5. **Check the platform on a preview deployment** (or give the maintainer a Vercel token to do
   it): `curl -sI https://<deployment>/static/tokens.css?v=<the hash a page writes>` shows
   `cache-control: public, max-age=31536000, immutable` and, on a second request,
   `x-vercel-cache: HIT`; a page shows `vercel-cdn-cache-control: s-maxage=600, …`; the
   function runs in `fra1` with the legacy `builds` key; a Vercel schedule can call the warm
   route with a secret header; Vercel Runtime Cache is reachable from Python.
6. **If the schedule and Runtime Cache work:** set `SEASON_WARM_SECRET` (any long random
   string) and `SEASON_RUNTIME_CACHE=1` for Production; schedule a GET of `/api/season/warm`
   every 15 minutes carrying `Authorization: Bearer <that secret>` (or
   `X-Season-Warm-Secret`); and add the pinned `vercel-cache` package to
   `api/requirements.txt`. Without the secret the route answers 404. The warm run is what
   fills Real Madrid's matchday squads, the builder's named criteria and the past seasons of
   the head-to-head on the hosted site; if the platform cannot run it, the site stays correct
   and those facts say they are still being read.
7. **Optional:** add `FOOTBALL_DATA_KEY` as a GitHub Actions secret for the daily upstream probe
   (`.github/workflows/upstream-smoke.yml`, at most three requests a day).
8. **Watch Vercel Usage weekly** after launch: going over the Hobby caps pauses the project for
   up to 30 days.
9. **Deploy** by merging the branch the maintainer reports green; the season browser tests and
   the unit tests run in CI first.

---

## Where the data comes from, and what it costs

| Tier | Source | Licence |
|---|---|---|
| LAB, public | Pappalardo/Wyscout 2017/18, five leagues | CC BY 4.0 |
| LAB, local only | StatsBomb open 2015/16, four leagues | restrictive EULA |
| VISION | SkillCorner, DFL/Sportec | MIT, CC BY 4.0 |
| This season, public | OpenFootball, OpenLigaDB, English Wikipedia, Wikidata | CC0 1.0, ODbL 1.0, CC BY-SA 4.0, CC0 1.0 |
| This season, hosted display | football-data.org API v4, free plan (with a key) | its terms: shown with its credit, never redistributed or committed ([LICENSING](LICENSING.md)) |

<img src="docs/assets/statsbomb/statsbomb-logo.png" alt="StatsBomb" width="170">

Data source: **StatsBomb** open data, read locally under the StatsBomb Public Data
User Agreement. Two things on this page are analysis formed from StatsBomb data and
carry the StatsBomb logo as clause 1.4 of that agreement requires: the Metronome Fit
result ([E-01](docs/research/E-01-metronome-fit.md)) and the external-replication
column of the construct table
([Stage 1C](docs/research/STAGE-1C-EXTERNAL-REPLICATION.md)). A hosted instance serves
the external-replication labels and the Metronome Fit conclusion, with this credit,
and no StatsBomb-derived number. No StatsBomb data is in this repository, and no
machine-readable table derived from it is in the tree. The StatsBomb-side figures
printed here are published analysis.

All five shipped labs are **historical**. They run on 2017/18 event data and carry the season
chip "2017/18 archive · La Liga" in the interface. A LIVE regime would use a different estimator with different
uncertainty and different sample thresholds, which is why constructs and
estimators are separate objects in the registry.

Two things verified and closed: **FotMob** exposes a season-scope shotmap with
coordinates, and its terms and `robots.txt` forbid the use — it is Opta underneath,
unhidden. **UEFA** publishes exactly the physical metrics this project wanted,
through keyless JSON, and clause 6.2 of its terms bars systematic collection,
scripted access, and using the content to develop or train any model. UEFA carries
the `REFERENCE_ONLY` tier in the provider registry. FotMob has no entry there;
[LICENSING](LICENSING.md) lists it among the sources not used. Neither has an
adapter. **No LIVE model is shipped; its planned scope excludes a physical axis
without a permitted source.**
[FotMob](docs/research/FOTMOB-RECON.md) ·
[UEFA](docs/research/UEFA-PHYSICAL-DATA.md) ·
[gap matrix](docs/LIVE-DATA-GAP-MATRIX.md)

---

## State

| Stage | | |
|---|---|---|
| 0 | Foundations | complete |
| 1 | Measurement — five leagues | complete |
| 1B | Replication + reconnaissance | complete |
| 1C | External provider + season shift | complete |
| 2 | Player Lab | frozen since ADR-0011, except the corrections of ADR-0025 and ADR-0027 (October 2026) and the answer-first page of ADR-0034 (markup and copy; the API is unchanged); statistical/API/browser gates repaired and verified |
| Match | Match Lab | public historical v1 implemented |
| 3 | XI Lab | experimental requirement engine implemented |
| 4 | Squad Lab / Transfer Lab | exact tools implemented; nothing about carry-over is validated |
| Next | Opponent Lab, five drafted protocols | [drafted, not frozen, not run](docs/research/north-star/README.md) |

Independent agent reviews and actual browser inspection were performed. External
human football/statistical acceptance has **not** been claimed; `make release-check`
keeps that distinction explicit. Implementation status is not decision validation.

Two important negative results accompany this release:

- A role-standardized match-score candidate correlated **0.988 / 0.982** with ordinary positive pass-xT in Spain / England. It is a renamed reference scale, not an identified overall contribution score. Match Lab stays vector-valued. [E-05](docs/research/E-05-match-score.md)
- In 12 late-season Madrid fixtures, the requirement engine's representative XI matched **6.00** actual starters on average, below the eligible prior-minutes baseline's **6.83**. This development diagnostic measures manager agreement, not counterfactual quality. [E-06](docs/research/E-06-lineup-requirements.md)

The next preregistered forecast study could not fit its model: requiring all ten
starters to meet the current evidence floor left **3 development observations**, below
the frozen minimum of 50. No forecast skill or failure is inferred from that lack of
coverage. [E-07](experiments/preregistered/E-07-lineup-transport/analysis.md)

The partial-history follow-up reached **272 development observations**, but
development-only tuning selected **context only**, not any player-history variant.
Incremental prediction was not established; no learned XI rating ships.
[E-08](experiments/preregistered/E-08-partial-history/analysis.md)

![Match reports (Match Lab)](docs/screenshots/10-match-lab.png)

Shots have no invented xG. Networks identify inferred rather than observed
recipients. Threat flow is positive completed-pass xT, **not momentum**.
[Capability matrix](docs/research/MATCH-INTELLIGENCE-CAPABILITY-MATRIX.md) ·
[Exact continuation checkpoint](docs/ASTRA-CHECKPOINT.md)

---

## Method notes

The failures were more instructive than the successes, so they are kept.

- [M-01](docs/research/M-01-self-consistent-tests-can-be-wrong.md) — a test suite can be consistent with the code while both are wrong about reality
- [M-02](docs/research/M-02-definition-code-divergence.md) — a metric can be validated and stable while its public definition describes a different quantity
- [M-03](docs/research/M-03-shell-is-not-product.md) — a 200 response is not a working application
- [M-04](docs/research/M-04-shared-match-worlds.md) — independent teammate bootstraps destroy the covariance needed for comparisons
- [M-05](docs/research/M-05-optimizer-selection-bias.md) — exact optimization still selects positive estimation noise
- [M-06](docs/research/M-06-a-guard-that-never-runs.md) — the test behind "no overall rating" had never run in CI
- [M-07](docs/research/M-07-rank-ties.md) — a rank correlation that changed with the order of the rows; an erratum to the published figures
- [M-08](docs/research/M-08-reliability-pool.md) — a reliability served on outfield rows had been taken over a pool with goalkeepers in it

Every one is the same shape: **verification placement matters as much as
verification existence.**

Full results: [Stage 1](docs/research/STAGE-1-MEASUREMENT-REPORT.md) ·
[Stage 1B](docs/research/STAGE-1B-REPLICATION-REPORT.md) ·
[Stage 1C](docs/research/STAGE-1C-EXTERNAL-REPLICATION.md) ·
[decisions](DECISIONS.md) · [limitations](KNOWN_LIMITATIONS.md)

---

## Licence

MIT, for the code.

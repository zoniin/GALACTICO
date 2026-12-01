# Architecture

## Layers

The tree below is the long-term module map, not a completeness claim. `bridge`,
VISION, learned role fit, embeddings and opponent utility remain research/stubs.

```
providers/   adapters; provider quirks terminate here
ingestion/   raw -> provider-neutral schema -> Parquet; the Wyscout tag sidecar beside it
storage/     DuckDB over Parquet, three tiers kept apart
features/    quality / style / spatial / physical / team
reliability/ the gate; runs before axes are designed
models/      xt, embeddings, role_fit, similarity, complementarity, opponent
bridge/      LIVE aggregates -> LAB axes, with measured error
optimization/xi, squad, transfers, sensitivity
vision/      calibration, detection, tracking, projection, shape
validation/  pre-registered experiments and baselines
api/         FastAPI over prepared state
```

## Pages, shell and design system

Two apps serve the pages: the full local app (`galactico.api.player_lab:app`) and the hosted
one (`galactico.match_centre.public:app`, deployed on Vercel). Both serve every page through
one shell (ADR-0033).

| Module or file | Responsibility |
|---|---|
| `site_nav.py` | The shell: skip link, header (wordmark, navigation, search, season chip, theme switch), the phone tab bar and the footer ("About the numbers", the page's data credits, football-data.org's line where its data shows). The five destinations (ADR-0037): Matches, Leagues, Real Madrid, Lineup, Following, each with its sub-navigation row of the pages the app serves; an entity view names its destination where it depends on the entity (a Real Madrid player is Real Madrid's, another club's Leagues'). Fills the `<!--shell:head-->`, `<!--shell:header-->` and `<!--shell:footer-->` placeholders of every page file. The navigation is deployment-aware: it lists a destination only when the serving app answers its route, and each destination opens its current-season page first where one exists (ADR-0035, D1). It writes each page's meta description and Open Graph card (a route may pass its server sentence). Every served page loads the shell's sheets, scripts and icon at content-versioned addresses, and a page file names its own as `<!--asset:name-->`; page files and the app's served paths are worked out once per content and per set of routes. An entity page (`Page.pattern`, one file for many addresses) hands `page()` its view's `name`, the `sources` its reply used (the footer credits those alone) and its `canonical` address. Standard library only, so the hosted function ships it (`vercel.json` `includeFiles`) |
| `match_centre/routes.py` | The current-season pages and their APIs, included by both apps: `/` and `/match-centre` (the season Matches page; the old board only for `/?match=` links not joined and, with the private feed, `?source=api_football`), `/match-centre/leagues` (the tables worked out from results), `/match-centre/scouting`, `/lineup`, `/about`, and the season router (`season/routes.py`); an old Player Lab link to `/` opens `/player` where the app serves it. Public replies carry `Vercel-CDN-Cache-Control` (stale-while-revalidate, stale-if-error), never with a warning or the private feed. `make_router(private, football=)` also builds the app's season catalogue on the board's own OpenFootball reader and squad list (`router.catalog`, kept on `app.state.catalog`), and its lifespan closes the football-data.org client; `public.create_centre` passes `FootballData.from_env()` (or a stub), and so does the local app. The hosted app (`public.py`) also serves `/robots.txt` (`Disallow: /api/`, `Disallow: /lineup/builder?`) and no `/docs`, `/redoc` or `/openapi.json` |
| `match_centre/assets.py` | What `/static` serves: never a page template (every page goes through the shell), on both apps; on the hosted app only the files its pages load (`HOSTED`, plus the whole `season/` folder), which is also what `vercel.json` ships of `web/` (R7). How long each may be kept (PLATFORM 3.6): a file at its content-versioned address (`?v=` the first eight hex digits of its SHA-256, which `site_nav` writes into every page) a year, `immutable`; at its plain address ten minutes in the browser and a day on the CDN; the hosted app's pages ten minutes on the CDN, stale for an hour while it asks again (`PageCache`, installed where no private feed is mounted); every cacheable reply `stale-if-error` for a day |
| `match_centre/season/` | The season data layer (ADR-0036), hosted-safe: it imports only the standard library, `httpx`, `fastapi`/`starlette`, the match centre's feed, kick-off, names, OpenFootball, OpenLigaDB, freshness and studio modules, `providers` and `site_nav` (pinned by the whitelist test). `model.py` (one frozen domain model, JSON with safe keys), `competitions.py`, `keys.py`; `budget.py` (the key's ten requests a minute, priority reserves, a per-view cap and deadline) and `store.py` (the shared cache tier, off unless verified); `football_data.py` (the football-data.org v4 client: licence gate, two cache tiers, status map, normalisers); `wiki_season.py`, `revisions.py`, `infobox.py`, `wikidata.py` (Real Madrid's season article, appearances by match from its revisions, infoboxes and Wikidata, all through MediaWiki; an infobox batch Wikipedia refuses makes Real Madrid's view partial, so it is never kept as if whole); `adapters.py`, `crosswalk.py`, `goals.py`, `derive.py` (the free feeds' rows in the model, the declared joins, goal events with coverage, tables, form and head-to-head worked out from results); `catalog.py`, the one API the season pages read, with its source chain, today overlay, versions and credits by rows shown: where football-data.org answers 429, 5xx, a timeout or garbage and nothing is held, the day, season matches and tables fall through to OpenFootball and OpenLigaDB (and Real Madrid's views to Wikipedia), and the freshness line names the source used; a 403 on a listed competition is an outage held briefly, never "not covered"; `warm.py`, the plan a scheduled run warms the caches by. Wikipedia answering 429, 5xx or a `maxlag` error is not retried through `index.php?action=raw`: the read waits for its `Retry-After` (`WikiWait`), and the app keeps serving a copy it already held with that copy's own "as of". `infobox.py` parses each fetched article once (the parsed fields are kept with the snapshot), so a warm Real Madrid view parses no infobox |
| `match_centre/kickoff.py`, `names.py` | Each kick-off as one UTC instant from its source's known zone (OpenFootball's Premier League in UK time, its other leagues in Central European time, by the European summer-time rule written out; OpenLigaDB's own UTC), shown in the reader's zone; and one name per Real Madrid scorer, the squad list's where the surname and first initial match one squad player (ADR-0035, D2 and D3) |
| `match_centre/openfootball.py`, `openligadb.py`, `freshness.py` | This season's fixtures and results: OpenFootball's files, a Bundesliga and Premier League result they lack filled from OpenLigaDB once both clubs and the matchday match (never replacing a reported one), the Champions League from OpenLigaDB alone in the same row shape, and how current each competition is, said from its own rows ("Results through …", "Table after matchday N of M") |
| `match_centre/answers.py`, `goal_scout.py`, `scouting.py`, `studio.py` | The answer sentences of Matches, Table, Players and Lineup, composed on the server (R10). The hosted function cannot import `galactico.domain`, so their tests run every sentence shape through `scan_labels` |
| `match_centre/errors.py`, `methods.py` | The designed page for an address the app does not serve (installed on both apps; API paths and static files keep the JSON 404, a page path such as `/teams/…`, `/players/…`, `/matches/…` or `/competitions/…` answers its 404 as the HTML page to every client, any other negotiated 404 says `Vary: Accept`, and an entity view raises its own variant). `errors.install` also adds the middleware that writes `X-Robots-Tag: noindex` on every `/api/season/*` reply, redirects and 404s included. `methods.py` writes the season sections of "About the numbers": how this season's results, tables and goals are gathered, which source covers each competition (built from `season.competitions` and the catalogue's gates), football-data.org's terms, freshness and gaps where the app reads it, and the independence line; with football-data.org on, its points name it first and the free feeds as the fallback, with a point for the lineup builder; the coverage table names a source once per group of competitions with the same sources |
| `match_centre/season/routes.py`, `http.py`, `canon.py`, `markup.py`, `zones.py` | The season pages' server (ADR-0037): the router binding each view to its app's catalogue, cache lifetimes by state (PLATFORM 3.6) with `noindex` on `/api/season/*`; a view that prints an outage or still-loading line (Wikipedia or its revision history unreadable, a copy served stale, a budget deferral, a free feed that couldn't be loaded, the partial line) is served with the degraded lifetime, `s-maxage=30` and no stale-while-revalidate (`http.degrade_on`); the 308s to each address's canonical form (a spelling fix only), and a 307 with `no-store` and no CDN lifetime for a hop between a football-data.org key and a slug key, whose direction depends on whether football-data.org answers; the shared components (club plate, status, match row and card, form strip, table, follow button, freshness line), and table zones from each organiser's cited rules |
| `match_centre/season/views/` | One module per page group, each with its `*_copy.py` of sentences: `matches` (Matches), `match` (Match, with the matchday squad gate), `competitions` (Leagues and Competition), `team` (Team and the Real Madrid page), `player`, `search`, `following`. Each composes its page, its page-shaped JSON (`/api/season/...`) and its tab and live fragments on the server: every football sentence and every order is written here (R10) |
| `match_centre/builder/` | The Real Madrid lineup builder (ADR-0038, R1a), hosted-safe like `season/`. `criteria.py`: the catalogue of named criteria (each one fact, with its definition, source, what it is out of and its as-of rule), the presets (`PRESETS`, as E-14 registered them; the product offers `offered(id)`, where `PRODUCT_AMENDED` leads Season use and Recent appearances with a floor on having appeared, ADR-0038's Phase V note), the six position families and the slot-to-family map, the listed-position classes A to D read two ways (`READINGS`: `REGISTERED_READING`, the first listed position, as E-14 registered it and the default, so E-14's pipeline reads it with no argument; `PRODUCT_READING`, any listed position, ADR-0038's Phase W note, passed on every product path through `routes._class` and `Pick._solve`), and the link grammar (`lists=GK:pos,apps;…`, PLAN 6.1) with `normalise` to its one canonical spelling or a plain refusal. `assign.py`: each position's list (the reader's criteria compared in his order, a floor as yes or no, missing values last, dense whole-number levels) and the exact XI: a maximum-weight assignment in whole numbers (the Hungarian method) giving the most positions their first player, then their second, and so on, ties broken by the lower shirt numbers and then the slot order (line by line from the back, left to right); a conflict's empty positions and its smallest repairs as an exact set cover over at most 2^11 masks of empty slots, plus one assignment; the tied XIs and who is in every one (`Pick.membership`). A squad is picked in about 1 ms and the worst adversarial conflict in 12 ms; `tests/builder_oracle.py`, written from the contract alone by another author, agrees on 3,000 of 3,000 instances. `facts.py`: each squad player's facts as of the fixture's day (R9), from the season catalogue (Wikipedia's tables and revision history, football-data.org's matchday squads where held and P-D7's checks pass, the tables worked out from results). `opponent.py`: the opponent's card (facts only). `sentences.py`: every sentence of a pick, each number a reply value. `routes.py`: `/api/season/lineup/builder/` `options`, `pick`, `check` (an edited lineup against the pick), `opponent`, `list` (one position's whole list by level, with the criterion that decides each level), `ties` (who is in every tied XI and who in some, worked out when asked), `facts` (every criterion for every squad player as of the fixture's day, in squad order) and `replay` (the pick from the facts before a played match, each pick marked appeared or not; served since E-14 ran, B12); 308s to each link's canonical form, an LRU per canonical query and data version, at most two football-data.org requests cold and none warm. `rules.py`: the reader's own formation rules (PLAN L5, REC 4.5): the `rule=mine:<fact>.<op>.<value>.<shape>` grammar (up to three clauses, tried in the order written; a form's four fields `rule_fact`, `rule_op`, `rule_value`, `rule_shape` append one, and a 308 writes the canonical link), the opponent's eight facts before the fixture's day by the opponent card's derivations (place, points, goals scored and conceded, the same home or away as in this fixture, wins and defeats in the last five), each clause's verdict and its sentence, the rules against Real Madrid's next fixtures, and HEURISTIC on any pick whose link carries one; no rule ships (a test scans every server module, the page's modules and the scripts for one). `page.py`, `page_copy.py`: the page (`/lineup/builder`) and its fragment (`/api/season/lineup/builder/panel`), from the same objects through `routes`' public functions (the fragment sends Adjust criteria's body empty, `data-bd-lazy`, and `part=adjust` returns it byte for byte, so a change costs one GET for the view and, with Adjust open, one for its body; the first HTML keeps the body for a reader without script); a link naming a fixture since played answers the same criteria against the next fixture with one line, and the saved criteria carry no fixture; a replay picks from the squad as of the match (a player who joined after it is left out; one who left since is named in a line); every control a link or GET form the server wrote; the board carries, above the pitch, what a reader must see before the shirts (the players' articles or the revision history refused and what that leaves the lists, what the reader's locks and unavailable players moved, a replay's line, which says so where the history can't be read right now); the opponent and criteria steps each sit in a fold whose summary says what is chosen (`_fold`; on a phone, 640 px and below, they come under the board, closed, and the criteria's summary counts the criteria off for the pick; wider, the summary is not drawn); the rule card (the editor as a sentence, the rules in force with Move up and Remove, the next fixtures each with the shape the rules name) is drawn from `/options`' `mine` and the reply's `formation.readings` and `formation.mine` alone. Nothing here imports `galactico.validation` (the research firewall scans `match_centre`) |
| `api/about.py` | The archive's sections of "About the numbers", read from the registries where they are defined; the local app hands them to the shell, after them the season section |
| `api/player_answers.py`, `xi_answers.py`, `planning_answers.py` | The archive pages' answer sentences and hand-offs (ADR-0034), beside the frozen lab APIs: each asks the lab route itself, so a sentence is about the reply the page holds, and passes `runtime.finalize`. Since ADR-0035 they also serve the page's view of the reply: one map of measure names (`/api/answers/measures`), figures at one precision with units, slot and position words, and the "Why only five?" words (`/api/answers/why`) |
| `web/tokens.css`, `base.css`, `components.css` | The design system: every colour literal and its light and dark role (`tokens.css`); fonts, type scale, links and the focus ring (`base.css`); the shell, the page-header slot order and the `ui-*` components (`components.css`). Cascade order `tokens, base, legacy, components, page` |
| `web/matches.css`, `goals.css`, `lineup.css`, `player-lab.css`, `match-lab.css`, `xi.css`, `planning-pages.css` | Each page's own sheet, in the `page` layer, on the system's roles |
| `web/labs.css`, `labs-shared.css`, `planning.css`, `xi-extensions.css` | The sheets written before the system, in the `legacy` layer, reading its roles (`labs.css` re-points the labs' old names at them) |
| `web/theme.js` | Applies a reader's stored theme choice before paint |
| `web/season/` | The season pages' templates (one per page group, the ADR-0034 slot order), `season-components.css` (the shared components), each group's sheet, `builder.js` (the lineup builder's: asks the page's own fragment for each change, one GET, and swaps it in, then Adjust criteria's body when it is open or first opened; keeps the history and the spoken line, and hands focus to the control's successor after every change (lock and unlock, a chip and its neighbour, a mini board, a repair), never to the page; closes Another club and Past matches once used, on Escape and on a click outside; moves plates to their new places, measured from the pitch's corner so a line that comes above the pitch moves none; the Why sheet on a phone, swaps by tapping, copy, save and undo; on a phone puts the steps after the board in the page and closes their folds, keeping open one the reader had open, `arrange`; never picks and never sorts), and `kit.js` (inserts the server's fragments, swaps only same-origin `/api/season/*/panel`, polls only what the server marks live while the page is in view and keeps a live region whose results, statuses and announcement are unchanged, giving focus back to the same control when it does replace one; writes local and relative times, "Starts tomorrow" by the reader's calendar days; keeps the Following list on the device; never sorts; `site.js`, loaded in the head, catches a cross-document view transition the browser aborts) and `search.js` (the header's suggestions, a server fragment) |

| Page file | Route | Page | Place in the navigation | Season | Answer sentence from |
|---|---|---|---|---|---|
| `season/matches.html` | `/`, `/match-centre` | Matches | Matches | 2026/27 | `views/matches.py` |
| `season/match.html` | `/matches/{key}` | Match | Matches | 2026/27 | `views/match.py` |
| `match-centre.html` | `/?match=` not joined; `?source=api_football` (private) | the old match board | Matches | 2026/27 | `GET /api/match-centre/summary` |
| `season/competitions.html` | `/competitions` | Leagues | Leagues | 2026/27 | `views/competitions.py` |
| `season/competition.html` | `/competitions/{slug}` | Competition | Leagues | 2026/27 | `views/competitions.py` |
| `season/team.html` | `/teams/{key}` | Club | Leagues (Real Madrid's own: Real Madrid) | 2026/27 | `views/team.py` |
| `leagues.html` | `/match-centre/leagues` | Table (worked out from results) | Leagues | 2026/27 | `GET /api/match-centre/standings`, `/api/match-centre/leagues/{code}` |
| `season/team.html` | `/teams/86-real-madrid` | Real Madrid | Real Madrid | 2026/27 | `views/team.py` |
| `season/player.html` | `/players/{key}` | Player | Real Madrid (another club's player: Leagues) | 2026/27 | `views/player.py` |
| `scouting.html` | `/match-centre/scouting` | Goals by opponent | Real Madrid | 2026/27 | `GET /api/match-centre/goal-scout[/{league}]`, `/api/studio/scorers` |
| `season/builder.html` | `/lineup/builder` (`?match=` replays a played match) | Lineup builder | Lineup (its first page) | 2026/27 | `builder/page.py` (`builder/routes.py`'s `compose`, `check`, `replay`) |
| `studio.html` | `/lineup` | Lineup board | Lineup | 2026/27 | `GET /api/studio/squad`, `/api/studio/lineup` |
| `season/following.html` | `/following` | Following | Following | 2026/27 | `views/following.py` |
| `season/search.html` | `/search` | Search | — (the header's form) | 2026/27 | `views/search.py` |
| `index.html` | `/player` (local) | Player profiles | Real Madrid | 2017/18 archive | `GET /api/answers/player/{id}`, `/compare`, `/explore/{construct}` |
| `match.html` | `/match` (local) | Match reports | Matches | 2017/18 archive | `GET /api/answers/matches`, `/api/answers/match/{id}` |
| `xi.html` | `/xi` (local) | Check against targets | Lineup | 2017/18 archive | `GET /api/answers/xi/scenarios`, `POST /api/answers/xi` |
| `squad.html` | `/squad` (local) | Squad depth | Real Madrid | 2017/18 archive | `POST /api/squad/answer` |
| `transfer.html` | `/transfer` (local) | Signings | Real Madrid | 2017/18 archive | `POST /api/transfer/answer` |
| `about.html` | `/about` | About the numbers | the footer of every page | — | the shell |
| `missing.html` | any address the app does not serve | That page isn’t here | — | — | `site_nav.not_found` |

Every page follows one template (ADR-0034): the season chip, an H1 naming the object or the
question, one answer sentence from the server, the primary visual, detail in closed tabs or
disclosures, and "About these numbers", closed. Squad depth hands a position to Signings in the
URL (`planning_answers.handoff_query`: scenario, formation, departures, targets, opt-in, slot),
and Signings solves it on arrival; where those targets leave no gap there, it opens on the
absences Squad depth named for that position (ADR-0035, D4). `scripts/upstream_smoke.py` probes the live current-season
sources once a day (`.github/workflows/upstream-smoke.yml`), since every test stubs them.

## Implemented historical decision path

`api/player_lab.py` serves Player Lab at `/player` and registers `api/decision_lab.py`. Player
Lab is frozen since ADR-0011, except the corrections of ADR-0025 and ADR-0027
(October 2026) and the answer-first page of ADR-0034 (its markup and copy; its API is
unchanged).
This path renders three code-native pages under `web/` (the planning path below
adds two); JavaScript presents server decisions and never computes eligibility,
coverage or an objective, and writes no football sentence: each page's answer is
`api/player_answers.py`'s or `api/xi_answers.py`'s.

| Module | Responsibility |
|---|---|
| `profiles/` | Versioned season estimates, gates and shared-match uncertainty |
| `match_lab/service.py` | Public Pappalardo-only loading, retained provider tags, retrospective xT and file hashes |
| `match_lab/model.py` | Provider-neutral `MatchIntelligence`: timelines, shot locations, positive pass-xT flow, inferred networks and contribution vectors. On a player row a registry construct is served only inside its declared context; the timeline, the network and team rows are not gated |
| `optimization/historical.py` | Strict prior-date snapshot, independent pre-cutoff xT fit, versioned eligibility, heuristic minima and coherent team-match worlds |
| `optimization/xi/domain.py` | Typed candidates, role-slot templates, requirements, assessments and `XIResult` |
| `optimization/xi/solver.py` | Exact quantized CP-SAT; lexicographic deficits, certification, tie-aware membership, removal and candidate-injection re-solves |
| `optimization/xi/ceilings.py`, `conflict.py`, `frontier.py`, `risk.py` | The exact additions of ADR-0030: the attainable range of each requirement sum; a certified minimal conflicting set in the arithmetic of the solve it explains; the complete nondominated requirement-sum vectors of declared dimensions; declared-risk selection over shared worlds. Each is checked against the brute-force oracle `tests/xi_exact_oracle.py`, written by an author who built none of them |
| `api/xi_extensions.py` | Their router: one corpus-free menu route and four POST routes through `runtime.finalize`, the declared-inputs ledger and the build-gated snapshot loader |

`GET /api/matches` and `/api/matches/{id}` expose the historical match artifacts;
`/{id}/{timeline,shots,network,players,flow,teams}` expose individual sections.
`GET /api/xi/scenarios`, `POST /api/xi/solve` and `POST /api/xi/sensitivity`
serve the decision model. There is no persistent XI store or separate explain
service: the solve returns the contributions, requirements, changes and provenance.

Match Lab's full-season xT is retrospective and cannot feed a historical decision
backtest. XI snapshots refit only on earlier calendar dates. All world inputs,
requirement inputs, formation rules, solver versions and seeds enter provenance;
missing exposure stays missing. Necessary–possible membership bounds include
equivalent optima; a deterministic displayed XI does not resolve those ties.

Opponent conditioning is designed to change requirements, not player ratings.
Only its descriptive team inputs exist. Candidate injection is a transfer
foundation, not a validated recruitment ranking. No universal utility, overall
match rating, learned role adjustment or robust-risk product mode is implemented.

## Implemented planning path

Squad Lab and Transfer Lab stand beside the historical decision path and edit none
of it. `historical.py`, the XI solver and the xT grid are imported from, never
changed: their bytes are hashed into published experiment results.

| Module | Responsibility |
|---|---|
| `storage/public.py` | The one guarded reader of the public frames: hosting guard first, provider column checked, explicit files only |
| `ingestion/sidecar.py` | The Wyscout tags and match-sheet fields the neutral frames drop, as three tables per competition joined on `event_id`; facts with the provider's meaning, no construct (ADR-0028) |
| `optimization/snapshots.py` | Pre-decision snapshot for any club and decision match or cutoff date under a named eligibility rule set; byte parity with `historical.build_snapshot` for Madrid; `TEAM_MATCHES` or `LEAGUE_MATCHES` worlds |
| `optimization/reference.py` | League distributions of starting-XI requirement sums before a cutoff (descriptive) |
| `optimization/squad/kernel.py` | The exact lexicographic shortfall as a linear epigraph; the same integers as `solve_xi`; conservative floor/ceil for hard statements |
| `optimization/squad/depth.py`, `stress.py`, `brief.py` | Slot depth with attributed drops; exact k-absence stress; the role brief (inverse problem per slot) |
| `optimization/transfers/universe.py`, `injection.py`, `retention.py` | Gated candidate universe; exact forced-inclusion re-solves; the break-even carry-over fraction |
| `domain/evidence.py` | The one mapping from shipped vocabularies to `EvidenceClass`, and composition by the weakest |
| `domain/verdicts.py` | One typed record per preregistered claim; a LOCAL-tier record can label, never gate. Holds E-11's sixteen LOCAL records (ADR-0029) and E-10's seven PUBLIC records (ADR-0031), registered and not run |
| `domain/thesis.py` | Walks any payload for rating-like keys by exact key and, at the planning boundary, by key part |
| `domain/labels.py` | The copy guard: words a served string may not contain outside a named denial. Run on the string values of every new 200 reply outside its provenance blocks |
| `api/runtime.py` | How every new request runs: error mapping, budgets that start with the request, result cache with single-flight, sixteen requests past the cache lookup and two long computations at a time, the boundary check `finalize` (providers, keys, served words), NaN-free responses |
| `api/shell.py` | What every new lab page shows: the not-measured list, evidence and verdict payloads, the copy guard's scan of visible text. The navigation is `site_nav.py`'s |
| `api/planning.py`, `squad_lab.py`, `transfer_lab.py` | The declared planning problem, the build gate (one build per key, the key holding the identity of the corpus files read; two at once; 429 after the wait), cache keys on the request as resolved, and the two lab routers |

Every new 200 reply passes `runtime.finalize`, computed or read from the result
store. The provider set at any depth of the payload must be exactly the hosted
one. No key is one of thirteen banned keys, and no key holds as a part one of
rating, ratings, rank, ranks, ranking, ranked, merit or overall; a rating under
another name passes. The copy guard runs there too (`domain/labels.py`): in every
string value outside a provenance block a word such as "best", "weakness" or
"forecast" may appear only inside a named denial. It reads no key and no string
under provenance, and an error body passes none of these checks. Product code
imports nothing from `galactico.validation` or `experiments`;
`tests/test_research_firewall.py` parses the imports.

`GET /api/evidence/verdicts` returns the registry. `/squad` and `/transfer` and
their endpoints are listed in the routers. The two planning pages compute nothing
about football; `web/labs-shared.js` and `web/planning.js` are render functions
over server payloads. Their sentences, the declared order of the candidates (minutes, age
or name, never a modelled change) and the hand-off link are `api/planning_answers.py`'s.

## Research pipelines

Each preregistered experiment has its pipeline under `galactico/validation/` and a
runner under `experiments/`. They are built and tested on synthetic data only, run on
the real corpus once after the protocol commit, and firewalled from product code
(`tests/test_research_firewall.py` lists every one). E-11's, built against its frozen
`PIPELINE.md`, has not run:

| Module | Responsibility |
|---|---|
| `validation/sb_reader.py` | LOCAL tier: the licensed provider's double-coded folders read from their match index only; team sheets, events, the closed vocabulary and the folder digest |
| `validation/provider_crosswalk.py` | The public provider's sheets and people; match and team-sheet crosswalks and the name-and-nationality link, in memory only; no function takes an event frame |
| `validation/provider_inputs.py` | Both providers' events harmonised under two readers, reference xT surfaces on the frozen fit, player and team inputs, event pairing and divergence tables |
| `validation/provider_agreement.py` | Rank and level agreement, one weight array per axis, the decision rule (`classify`), the permuted controls, admission and the registry tokens |
| `validation/provider_agreement_synthetic.py` | Planted corpora, population values and the acceptance run |
| `experiments/run_provider_agreement.py` | `preflight`, `acceptance` and `execute`, with the refusal checks of the protocol; writes aggregates only, under the gitignored local root |
| `validation/builder_agreement.py` | E-14 (ADR-0039): the lineup builder's picks against who appeared (part A, 2026/27) and who started (part B, the 2017/18 archive, information-matched): the facts before each decision by the catalogue's definitions, the builder's own picks in four arms, the exact random draw, the baselines, the sign test and its fixed verdicts, consequence (2), and the split of what may be committed (Wikipedia and archive rows only) |
| `experiments/run_builder_agreement.py` | `acceptance`, `config` and `execute --part a\|b` (with `--verify` for the determinism re-run); refuses unless the protocol commit is the first to add the registered files and the frozen config is the pipeline's; part A's reads go through the season catalogue on polite transports (Wikipedia one request at a time with a wait on 429 and revision contents kept outside the repository; football-data.org through the environment's proxy, a deferred read waited for) |

## The provenance core

`galactico.domain.provenance` holds the project's defining abstraction.
`MetricResult` carries value, evidence class, uncertainty, sample size,
reliability and a provenance DAG, and arithmetic propagates all of them.

Three laws, each covered by property tests:

1. **Composition never strengthens.** `(a + b).evidence >= max(a, b)`. No
   sequence of operations can turn a prediction into an observation.
2. **Correlation is preserved where it is known.** Two results carrying draws from
   the same bootstrap replicate set combine element-wise. Different replicate sets
   fall back to quadrature and record `independence-assumed`, because for football
   metrics derived from the same events that assumption is usually false.
3. **Precision follows the uncertainty.** `render()` derives decimal places from
   the standard deviation. Quoting 78.43 when the sd is 6 is a lie about
   precision and is not reachable through the public API.

`explain()` returns value, evidence, grade, reliability, sample size, assumptions
and the full lineage. The question "where did this number come from" always has a
complete answer.

## Comparability

`MetricDefinition.comparable_across` declares which providers may be pooled for a
given metric; `assert_comparable` raises otherwise. Definitions are
content-addressed over formula, inputs and normalisation, so changing what is
computed changes the version hash and invalidates stored results.

## Data tiers

`PUBLIC` may be hosted and is what the demo runs on. `HOSTED_DISPLAY` may be shown on the
hosted pages under the provider's terms and attribution and nothing more: never redistributed,
never committed, held only in a runtime cache (football-data.org, ADR-0036). `REFERENCE_ONLY` is reachable
and not ours to use: never ingested, never hosted, no adapter, and an entry at
that tier cannot be written with a permission on. `LOCAL_LICENSED` is downloaded
at runtime into a gitignored cache and never served. `TRIAL` is time-boxed and
never a dependency. The readers of the public frames call `assert_may_host`.
`assert_may_ingest` and `assert_may_commit` are the guards for a fetch and for a write
to the tree; nothing outside the tests calls either yet. `scripts/check_licensing.py` guards
the repository in CI.

## Storage

DuckDB over Parquet. Read-heavy analytical workload, one writer, no server to run
or back up. Partitioned by competition-season and provider, because those are the
boundaries that matter for both queries and licensing.

## Testing

Eight categories, and one of them behaves differently from the rest.

| Category | Fails the build? |
|---|---|
| Unit, data/schema, statistical, regression, solver, leakage, licensing | yes |
| Research acceptance | **no** |

The season pages' browser tests (`npx playwright test --project=season`) run against
`e2e/season_stub_app.py`: the hosted app as it ships, its upstreams replaced in process by an
invented world (every competition Leagues lists with a few matchdays, twelve players a club,
Real Madrid's fixtures into December against several clubs, and the matchday squads read at
start, so the squad sheet, the named criteria and the builder's next fixtures show).
`GALACTICO_STUB_MODE=keyless` builds it with no football-data.org client. `e2e/season-gates.js`
holds the shared layout gates (no horizontal scroll, 44 px targets on a phone, no text running
into text or plates, no name broken inside a word). The archive project (`--project=archive`)
runs the other specs on the local app with the corpus.

A research acceptance test asks whether a model beats its baseline. When it does
not, the model is wrong, not the code. Those are marked `@pytest.mark.research`
and reported separately: a null result is an output, and a build that goes red
because reality disagreed with a hypothesis trains you to stop asking.


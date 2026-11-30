"""E-14 builder agreement: the synthetic acceptance run and the one execution of each part.

Claim: ``acceptance`` runs the known-answer cases of the protocol on invented seasons and prints
the stamp (``builder_agreement.acceptance``). ``execute`` refuses, exit 2 with one line, unless
the protocol commit, the registered ``preregistration.md`` and ``config.json``, the config's
frozen rules (which must equal the pipeline's, presets included) and the acceptance cases are
what the protocol requires; then it reads one part's inputs through the project's own readers,
runs the part, and writes the committable report (``--results``) and the whole one
(``--local-out``, which must be outside the repository). ``--verify`` re-runs a part and
compares the digest of its report with a results file already written: the determinism re-run.

- **Part A** reads Real Madrid's season through the season catalogue, built as the apps build
  it (``match_centre.routes.season_catalog``) on polite transports: the article, its history and the
  players' infoboxes from Wikipedia (MediaWiki only, ``studio.AGENT``, ``maxlag=5``, one request
  at a time, a wait and up to four retries on a 429 or a 503, revision contents kept by request
  under ``--local-out``), each squad player's named list from football-data.org (the key injected
  by the proxy, at most ten requests a minute) through the product's matchday-squad gate
  (P-D7, ``following.matchday_squad``) and La Liga's results for the bands. No
  football-data.org reply, row or per-player value is written anywhere: the local results hold
  the report only, and the committable results drop every row that read it.
- **Part B** reads the public archive (Pappalardo/Wyscout) through the project's provider: the
  raw La Liga match records and the players' role codes, and, for E-06's prior-minutes XI, the
  parquet frames through E-06's harness (``experiments/run_xi_backtest.py``), which must first
  give E-06's published 6.00 and 6.83 again. Without the corpus, part B is not run.

Non-claim: nothing here may run on real data before the protocol commit except the refusals;
the figures are counts of who appeared, named and started among eleven picks, never a measure
of the picks, a prediction or a quality. No model identifier, key or reply is printed.

    python -X utf8 experiments/run_builder_agreement.py acceptance
    python -X utf8 experiments/run_builder_agreement.py config      # the config to register
    python -X utf8 experiments/run_builder_agreement.py execute --part a \\
        --protocol-commit <sha> --results <file> --local-out <dir outside the repository>
    python -X utf8 experiments/run_builder_agreement.py execute --part b ... --verify <file>
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import httpx

from galactico.domain.labels import scan_labels
from galactico.domain.thesis import BANNED_KEY_PARTS, banned_key_paths
from galactico.validation import builder_agreement as E
from galactico.validation.digests import lf_sha256, lf_sha256_text

ROOT = Path(__file__).resolve().parents[1]

EXPERIMENT = ROOT / "experiments" / "preregistered" / "E-14-builder-agreement"
PROTOCOL_FILES = ("preregistration.md", "config.json")
SOURCES = (
    "galactico/validation/builder_agreement.py",
    "experiments/run_builder_agreement.py",
    "galactico/match_centre/builder/criteria.py",
    "galactico/match_centre/builder/assign.py",
    "galactico/match_centre/studio.py",
)
"""The files whose digests every stamp and results file records: the pipeline, this runner,
and the builder and Lineup code the picks and the baseline run."""

WIKI_HOSTS = ("en.wikipedia.org", "www.wikidata.org")
RETRIES = 4
WAIT = 30.0
SPACING = 1.0


def source_hashes(root: Path = ROOT) -> dict[str, str]:
    return {path: lf_sha256(root / path) for path in SOURCES}


def draft_config() -> dict:
    """The config the protocol registers: its ``frozen`` block is the pipeline's
    ``frozen_config()`` on this checkout (``config`` prints it, for the registration commit)."""
    folder = EXPERIMENT.relative_to(ROOT).as_posix()
    run = "python -X utf8 experiments/run_builder_agreement.py execute"
    local = "<a folder outside the repository>"
    return {
        "experiment": E.EXPERIMENT,
        "title": ("The lineup builder's picks against who played: a sanity check of the "
                  "machinery, never a measure of the picks"),
        "registered_as": f"{folder}/config.json",
        "protocol": f"{folder}/preregistration.md",
        "decision_record": "ADR-0039",
        "pipeline": SOURCES[0], "runner": SOURCES[1],
        "frozen": E.frozen_config(),
        "commands": {
            "acceptance": "python -X utf8 experiments/run_builder_agreement.py acceptance",
            **{f"part_{p}": (f"{run} --part {p} --protocol-commit <sha> --results "
                             f"{folder}/results.part_{p}.json --local-out {local}")
               for p in "ab"},
            **{f"part_{p}_determinism": (f"{run} --part {p} --protocol-commit <sha> "
                                         f"--local-out {local} --verify "
                                         f"{folder}/results.part_{p}.json")
               for p in "ab"},
        },
        "outputs": {
            "committed": ["results.part_a.json", "results.part_b.json", "analysis.md"],
            "local_only": ["results.local.part_a.json", "results.local.part_b.json",
                           "wikipedia-revisions/"],
        },
    }


# ------------------------------------------------------------------------------ refusals


def _git(root: Path, *args: str) -> bytes | None:
    """A read-only git command's output, or None when git or the command fails."""
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True,
                              check=True).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None


def refusal(protocol_commit: str | None, *, root: Path = ROOT,
            directory: Path = EXPERIMENT) -> str | None:
    """The first check that does not hold, as one line, or None.

    1. The protocol commit is a full sha, a commit, and an ancestor of HEAD.
    2. It is the first commit to add each registered file, no later commit touches one, and
       the working copies equal the registered ones.
    3. The config's ``frozen`` block equals the pipeline's ``frozen_config()``, presets
       included (presets change only by a new protocol version, REC 6.4).
    4. The synthetic acceptance cases pass on this checkout."""
    if _git(root, "--version") is None:
        return "git is not available"
    if not protocol_commit or not re.fullmatch(r"[0-9a-f]{40}", protocol_commit):
        return "--protocol-commit must be a full lower-case commit sha"
    resolved = _git(root, "rev-parse", "--verify", "--quiet", f"{protocol_commit}^{{commit}}")
    if resolved is None or resolved.decode().strip() != protocol_commit:
        return "the protocol commit is not a commit"
    if _git(root, "merge-base", "--is-ancestor", protocol_commit, "HEAD") is None:
        return "the protocol commit is not an ancestor of HEAD"
    folder = directory.relative_to(root).as_posix()
    for name in PROTOCOL_FILES:
        path = f"{folder}/{name}"
        added = (_git(root, "log", "--diff-filter=A", "--format=%H", "--", path) or b"")
        lines = added.decode().split()
        if not lines or lines[-1] != protocol_commit:
            return f"the protocol commit is not the first to add {name}"
        later = _git(root, "log", f"{protocol_commit}..HEAD", "--format=%H", "--", path)
        if later is None or later.strip():
            return f"a later commit touches {name}"
        registered = _git(root, "show", f"{protocol_commit}:{path}")
        working = directory / name
        if registered is None or not working.is_file() or (
                lf_sha256(working) != lf_sha256_text(registered.decode("utf-8"))):
            return f"{name} differs from the registered file"
    try:
        config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    except ValueError:
        return "config.json is not JSON"
    reason = config_refusal(config)
    if reason is not None:
        return reason
    if not E.acceptance()["passed"]:
        return "the synthetic acceptance cases do not pass on this checkout"
    return None


def config_refusal(config: Mapping) -> str | None:
    """Why a config does not freeze what the pipeline runs, or None."""
    frozen = config.get("frozen")
    if not isinstance(frozen, Mapping):
        return "the config has no frozen block"
    live = E.frozen_config()
    for key in sorted(set(live) | set(frozen)):
        if frozen.get(key) != live.get(key):
            return f"the config's frozen {key} is not the pipeline's"
    return None


def outside(path: Path, root: Path = ROOT) -> bool:
    resolved = path.resolve()
    return resolved != root.resolve() and root.resolve() not in resolved.parents


# ------------------------------------------------------------------------------ part A's reads


class Patient(httpx.AsyncBaseTransport):
    """One request at a time to the hosts it guards, at least ``spacing`` seconds apart; a
    429 or a 503 waits (``Retry-After``, else ``wait`` doubling) and retries up to ``retries``
    times; a MediaWiki revision-content reply (``prop=revisions`` with ``revids``) is kept on
    disk under ``cache`` by its request, since a revision never changes. Only Wikipedia and
    Wikidata replies are ever written."""

    def __init__(self, inner: httpx.AsyncBaseTransport, *, cache: Path | None = None,
                 spacing: float = SPACING, wait: float = WAIT, retries: int = RETRIES,
                 sleep=asyncio.sleep, clock=None) -> None:
        self.inner, self.cache = inner, cache
        self.spacing, self.wait, self.retries = spacing, wait, retries
        self.sleep = sleep
        self.clock = clock or (lambda: asyncio.get_running_loop().time())
        self._lock = asyncio.Lock()
        self._last: float | None = None

    @staticmethod
    def kept(request: httpx.Request) -> bool:
        params = request.url.params
        return (request.url.host in WIKI_HOSTS and params.get("prop") == "revisions"
                and "revids" in params and params.get("rvprop", "").find("content") >= 0)

    def _file(self, request: httpx.Request) -> Path | None:
        if self.cache is None or not self.kept(request):
            return None
        name = hashlib.sha256(str(request.url).encode("utf-8")).hexdigest()
        return self.cache / f"{name}.json"

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        stored = self._file(request)
        if stored is not None and stored.is_file():
            return httpx.Response(200, content=stored.read_bytes(),
                                  headers={"content-type": "application/json"},
                                  request=request)
        async with self._lock:
            for attempt in range(self.retries + 1):
                if self._last is not None:
                    gap = self.spacing - (self.clock() - self._last)
                    if gap > 0:
                        await self.sleep(gap)
                response = await self.inner.handle_async_request(request)
                self._last = self.clock()
                if response.status_code not in (429, 503) or attempt == self.retries:
                    break
                await response.aread()
                await response.aclose()
                after = response.headers.get("retry-after", "")
                await self.sleep(float(after) if after.isdecimal() else
                                 self.wait * 2 ** attempt)
        if stored is not None and response.status_code == 200:
            body = await response.aread()
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_bytes(body)
            return httpx.Response(200, content=body, headers=response.headers,
                                  request=request)
        return response

    async def aclose(self) -> None:
        await self.inner.aclose()


def outbound() -> httpx.AsyncHTTPTransport:
    """The network under a ``Patient``: through the environment's HTTPS proxy where one is
    set (``HTTPS_PROXY``), as an ``httpx.AsyncClient`` would go. A bare transport ignores the
    environment, so football-data.org's key, which the proxy injects (PLAN 0), never reached
    it; the run's first try met "refused this client's credential" (E-14 section 8: a runner
    defect, fixed before the run; it changes no rule and no figure)."""
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    return httpx.AsyncHTTPTransport(proxy=proxy, trust_env=True)


def band_of(table, opponent) -> str | None:
    """A league opponent's band from ``season.derive.table``'s rows before the match: none
    before any result (the builder's rule), else his place by id, then by club name."""
    from galactico.match_centre.season import crosswalk

    if not any(row.played for row in table.rows):
        return None
    for row in table.rows:
        if (row.team.key == opponent.key
                or (row.team.fd_id is not None and row.team.fd_id == opponent.fd_id)
                or crosswalk.same_club(row.team, opponent)):
            return E.band_of_place(row.position)
    return None


def by_article_keys(facts) -> tuple[tuple, tuple, tuple]:
    """The revision grid's appearances, match checks and unattributed units, each keyed as the
    article's boxes are once the schedule is held (``Catalog.madrid`` re-keys a box to the
    schedule's match and keeps its own key in ``legacy_keys``; the grid keeps the box's)."""
    keys = {old: m.key for m in facts.article.matches for old in m.legacy_keys}
    grid = facts.grid
    return (tuple(replace(a, match=keys.get(a.match, a.match)) for a in grid.appearances),
            tuple(replace(c, match=keys.get(c.match, c.match)) for c in grid.checks),
            tuple(replace(u, matches=tuple(keys.get(k, k) for k in u.matches))
                  for u in grid.unattributed))


async def product_squads(catalog, facts) -> dict[str, frozenset[str] | None]:
    """Each Madrid match's matchday squad as the product shows it: football-data.org's named
    lists as held (``following.read_named``) through P-D7's checks
    (``following.matchday_squad``); ``None`` where it is withheld or not worked out."""
    from galactico.match_centre.season.views import following

    found: dict[str, frozenset[str] | None] = {}
    appearances = by_article_keys(facts)[0]
    for match in facts.article.matches:
        lists = await following.read_named(catalog, facts, match)
        squad = following.matchday_squad(
            match, facts, lists, appeared=[a for a in appearances if a.match == match.key],
            fd_on=catalog.football is not None)
        found[match.key] = (frozenset(p.ref.key for p in squad.named)
                            if squad is not None and squad.shown else None)
    return found


WAITS = (30.0, 60.0, 60.0, 120.0)
"""How long a read football-data.org's minute budget defers waits before it is asked again."""


async def patiently(call, *, waits=WAITS, sleep=asyncio.sleep):
    """``await call()``, waiting and asking again while football-data.org's minute budget
    defers it (``budget.Deferred``: the client keeps two of the key's ten requests a minute
    for its other users and answers the rest with a deferral, not a wait)."""
    from galactico.match_centre.season.budget import Deferred

    for wait in (*waits, None):
        try:
            return await call()
        except Deferred as deferred:
            if wait is None:
                raise
            await sleep(max(wait, deferred.retry_after))


async def gather_part_a(catalog, *, squads=product_squads) -> E.Season:
    """Part A's record through ``catalog`` (the season catalogue, or a stand-in with its
    methods): ``teams("la-liga")`` first, so that football-data.org's Real Madrid squad is held
    and the squad list's players join it (the warm run's read; ``madrid()`` reads it only where
    held, and without it no player has a named list); La Liga's and the Champions League's
    seasons, so that the article's boxes are keyed as the schedule keys them (``madrid()``
    reads the schedules only where held); ``madrid()``; ``named(key)`` for each
    joined squad player, so that his list is held; each match's matchday squad by ``squads``
    (the product's gate by default); and La Liga's season matches for the bands."""
    from galactico.match_centre.feed import FeedError
    from galactico.match_centre.openfootball import NoSeason
    from galactico.match_centre.season import derive
    from galactico.match_centre.season.budget import Deferred
    from galactico.match_centre.season.football_data import Unknown
    from galactico.match_centre.season.goals import madrid_side

    await patiently(lambda: catalog.teams("la-liga"))
    # The two seasons before ``madrid()``, as the builder reads them (``routes.read``): the
    # article's boxes are then keyed as the schedule keys them, so each carries its
    # football-data.org id and its matchday squad can be worked out. A season the source
    # cannot give is left out, as there.
    for slug in ("la-liga", "champions-league"):
        try:
            await patiently(lambda slug=slug: catalog.season_matches(slug))
        except Deferred:
            raise
        except (Unknown, NoSeason, FeedError):
            continue
    view = await catalog.madrid()
    facts = view.value
    if facts.grid is None:
        raise RuntimeError("the revision history was not read")
    for person in facts.people:
        if person.fd_id is not None:
            await patiently(lambda key=person.ref.key: catalog.named(key))
    named = await squads(catalog, facts)
    league = await patiently(lambda: catalog.season_matches("la-liga"))
    bands: dict[str, str | None] = {}
    for match in facts.article.matches:
        side = madrid_side(match)
        if match.competition != "la-liga" or side is None:
            continue
        day = derive.day_of(match)
        table = (derive.table(league.value, view="all", before=day, competition="la-liga")
                 if day is not None and league.value else None)
        bands[match.key] = None if table is None else band_of(
            table, match.away if side == "home" else match.home)
    sources = {"appearances": "wikipedia", "goals": "wikipedia", "named": "football_data_org",
               "bands": "football_data_org" if "football_data_org" in league.credits
               else (league.credits[0] if league.credits else "openfootball")}
    grid = facts.grid
    appearances, checks, unattributed = by_article_keys(facts)
    return E.season_from_catalog(
        squad=facts.squad, people=facts.people, matches=facts.article.matches,
        appearances=appearances, checks=checks, unattributed=unattributed,
        first=grid.first, goals=facts.article.goals, named=named, bands=bands,
        label=facts.article.season, sources=sources)


async def read_part_a(local: Path) -> E.Season:  # pragma: no cover - the root's one run
    """Part A's record from the live sources, through the catalogue the apps build."""
    from galactico.match_centre.openfootball import OpenFootball
    from galactico.match_centre.season.catalog import PASSED_GATES, Catalog
    from galactico.match_centre.season.football_data import FootballData
    from galactico.match_centre.season.infobox import Infoboxes
    from galactico.match_centre.season.revisions import Revisions
    from galactico.match_centre.season.wiki_season import MadridSeason
    from galactico.match_centre.studio import Studio

    cache = local / "wikipedia-revisions"

    def wiki() -> Patient:
        return Patient(outbound(), cache=cache)

    football = FootballData("proxy-injected", transport=Patient(outbound(), spacing=8.0))
    studio = Studio()
    catalog = Catalog(football=football, openfootball=OpenFootball(
        names=lambda day: studio.squad_names(day)), studio=studio,
        madrid=MadridSeason(transport=wiki()), wikidata=None,
        infoboxes=Infoboxes(transport=wiki()), revisions=Revisions(transport=wiki()),
        gates=PASSED_GATES)
    try:
        return await gather_part_a(catalog)
    finally:
        await football.aclose()


# ------------------------------------------------------------------------------ part B's reads


def load_backtest(root: Path = ROOT):
    """E-06's harness module (``experiments/run_xi_backtest.py``)."""
    spec = importlib.util.spec_from_file_location("run_xi_backtest",
                                                  root / "experiments" / "run_xi_backtest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def harness_refusal(published: Mapping[str, str], found: Mapping[str, float]) -> str | None:
    """Why E-06's harness does not give its published means again, or None."""
    for key, value in published.items():
        if key not in found or f"{found[key]:.2f}" != value:
            return f"E-06's harness gives {key} other than its published {value}"
    return None


def read_part_b(root: Path = ROOT) -> tuple[E.Season, dict]:  # pragma: no cover - the root's
    """Part B's record and E-06's prior-minutes XI per decision, from the installed corpus."""
    import pandas as pd

    from galactico.api.decision_lab import decision_inputs
    from galactico.optimization.historical import PUBLIC, TEAM_ID, build_snapshot
    from galactico.optimization.xi import TacticalRequirement, solve_xi
    from galactico.providers.pappalardo import PappalardoProvider

    provider = PappalardoProvider(root / "data" / "public" / "pappalardo")
    records = provider._load("matches_Spain.json")  # the provider's own raw reader
    groups = {int(row.player_id): row.position for row in provider.players().itertuples()}
    season = E.season_from_archive(records, groups, team=TEAM_ID)
    backtest = load_backtest(root)
    reason = harness_refusal(E.E06_PUBLISHED,
                             backtest.run(E.E06_WINDOW.isoformat())["mean_overlap_out_of_11"])
    if reason is not None:
        raise RuntimeError(reason)
    directory = PUBLIC / "competition=Spain"
    corpus = {"actions": pd.read_parquet(directory / "actions.parquet"),
              "matches": pd.read_parquet(directory / "matches.parquet"),
              "lineups": pd.read_parquet(directory / "lineups.parquet"),
              "players": pd.read_parquet(PUBLIC / "players.parquet")}
    prior: dict[str, frozenset[str] | None] = {}
    for k in E.decisions(season):
        game = season.games[k]
        try:
            snapshot = build_snapshot(**corpus, match_id=int(game.key), worlds=0)
        except ValueError:
            prior[game.key] = None          # fewer than eight earlier matches
            continue
        candidates, _ = decision_inputs(snapshot, E.FORMATION)
        # E-06's comparator, as run_xi_backtest.py writes it: prior minutes, same eligibility.
        minutes = solve_xi(
            [replace(p, values={"prior_minutes": float(p.minutes)}) for p in candidates],
            [TacticalRequirement("minutes", "Prior minutes baseline", "prior_minutes",
                                 100_000, 100_000)], analyze_ties=False)
        prior[game.key] = (frozenset(str(a.player_id) for a in minutes.assignments)
                           if minutes.assignments else None)
    return season, {"prior_minutes": prior}


# ------------------------------------------------------------------------------ the run


def guards(report: Mapping) -> list[str]:
    """Every key the key guard bans, and every banned word in a sentence the page may print."""
    found = [f"key {path}" for path in banned_key_paths(report, parts=BANNED_KEY_PARTS)]
    return found + [f"copy {hit}" for hit in scan_labels(report.get("about", []))]


def results(part: str, report: dict, *, protocol_commit: str | None,
            directory: Path = EXPERIMENT) -> tuple[dict, dict]:
    """(committable, local) results files for one part's report."""
    public, local = E.split_for_commit(report)
    head = {"experiment": E.EXPERIMENT, "part": part, "version": E.AGREEMENT_VERSION,
            "protocol_commit": protocol_commit,
            "protocol_hashes": {name: lf_sha256(directory / name) for name in PROTOCOL_FILES
                                if (directory / name).is_file()},
            "source_hashes": source_hashes()}
    about = E.about_lines(public if part == "A" else None, public if part == "B" else None)
    return ({**head, "report": public, "digest": E.digest(public), "about": about},
            {**head, "report": local, "digest": E.digest(local)})


def run_part(part: str, local: Path) -> dict:  # pragma: no cover - the root's one run
    if part == "a":
        return E.run_part_a(asyncio.run(read_part_a(local)))
    season, handed = read_part_b()
    return E.run_part_b(season, handed=handed)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("acceptance")
    sub.add_parser("config")
    executing = sub.add_parser("execute")
    executing.add_argument("--part", choices=("a", "b"), required=True)
    executing.add_argument("--protocol-commit", default=None)
    executing.add_argument("--results", type=Path, default=None)
    executing.add_argument("--local-out", type=Path, default=None)
    executing.add_argument("--verify", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.command == "config":
        print(json.dumps(draft_config(), indent=2, ensure_ascii=False))
        return 0
    if args.command == "acceptance":
        stamp = {**E.acceptance(), "frozen_config_hash": lf_sha256_text(json.dumps(
            E.frozen_config(), sort_keys=True, ensure_ascii=False)),
            "source_hashes": source_hashes()}
        print(json.dumps(stamp, indent=2, ensure_ascii=False))
        return 0 if stamp["passed"] else 1

    reason = refusal(args.protocol_commit)
    if reason is None and (args.local_out is None or not outside(args.local_out)):
        reason = "--local-out must name a folder outside the repository"
    if reason is None and args.verify is None and args.results is None:
        reason = "--results names the committable results file"
    if reason is not None:
        print(f"refused: {reason}", file=sys.stderr)
        return 2
    args.local_out.mkdir(parents=True, exist_ok=True)
    report = run_part(args.part, args.local_out)
    public, local = results(args.part.upper(), report, protocol_commit=args.protocol_commit)
    problems = guards(public)
    if problems:
        print(f"refused: the report fails a guard ({problems[0]})", file=sys.stderr)
        return 2
    if args.verify is not None:
        written = json.loads(args.verify.read_text(encoding="utf-8"))
        same = written.get("digest") == public["digest"]
        print(f"determinism: {'the same report' if same else 'a different report'} "
              f"({public['digest']})")
        return 0 if same else 1
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.results.write_text(json.dumps(public, indent=2, ensure_ascii=False) + "\n",
                            encoding="utf-8")
    (args.local_out / f"results.local.part_{args.part}.json").write_text(
        json.dumps(local, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"part {args.part.upper()}: {public['digest']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

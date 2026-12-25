"""Release publishing -- per-file ``gh release upload --clobber`` (create-if-missing).

Port of the R ``sportsdataverse_save`` upload. Multi-asset globs silently drop
large files, so upload one file at a time -- and uploads never delete-then-
upload, they overwrite in place via ``--clobber``. ``runner``/``exists_check``
are injectable for hermetic tests.

Assets are parquet (in-repo, always present) + csv + rds (release staging,
gitignored, written by ``io.write_dataset(release=True)`` / ``rds.to_rds``).
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import time
from functools import partial
from pathlib import Path
from typing import Callable

from sportsdataverse.release import upload_release_sidecars

from ncaa_mfb_data_build._logging import get_logger, human_size
from ncaa_mfb_data_build.config import PKG_FUNCTION, DatasetSpec
from ncaa_mfb_data_build.io import CSV_SUFFIX  # single source of the csv extension

_LEAGUE = "mfb"

DEFAULT_REPO = "sportsdataverse/sportsdataverse-data"

#: Datasets that BUILD but do not upload. Held so a release tag is never created
#: by a cron run nobody decided to run; ``ncaa_mfb_qa`` was held through V2 and
#: released deliberately for 2026, so the set is empty again. Add a name here to
#: hold a new dataset's first publish the same way.
PUBLISH_HELD: frozenset[str] = frozenset()

log = get_logger()


# Bound each `gh` shell-out so a network stall / hung invocation can't block the
# whole publish run indefinitely (a failed upload is safe to re-run -- every
# upload is idempotent via --clobber).
#
# Metadata calls (release view/create) answer in seconds, so a short bound is a
# real hang detector for them. UPLOADS are a different workload: a single pbp
# season ships a ~50MB parquet, a ~68MB csv.gz and a ~59MB rds, and on
# 2026-08-18 the shared 180s bound aborted `pbp 2013` mid-upload -- 279s of
# build work discarded because the transfer was merely slow, not stuck. One
# timeout cannot serve both; sizing the shared bound for uploads would have
# made it useless as a hang detector for the metadata calls.
_GH_TIMEOUT = 180
_GH_UPLOAD_TIMEOUT = 1800


#: Retry only what a repeat can fix: a 5xx or a dropped connection. A 4xx (auth,
#: 404, 422 "already exists") fails the same way every time, so it raises at once.
#: Every upload is --clobber, so repeating one that half-landed is safe.
_GH_RETRY_ATTEMPTS = 3
_GH_RETRY_BACKOFF_S = 5.0
_PERMANENT = re.compile(r"HTTP 4\d\d")
_TRANSIENT = re.compile(
    r"HTTP 5\d\d|connection (reset|refused)|timed? ?out|unexpected EOF|TLS handshake"
    r"|no such host|temporary failure|the release exists",
    re.IGNORECASE,
)


def _is_transient(stderr: str) -> bool:
    return not _PERMANENT.search(stderr) and bool(_TRANSIENT.search(stderr))


def _why_not_found(args: list[str]) -> str:
    """The real reason behind a ``gh release`` command's "release not found".

    gh looks a tag up twice at once, REST for a published release and GraphQL for a draft, and says
    "release not found" when either one does. A spent hourly request limit (GraphQL has its own) or a
    5xx is hidden that way for a release that exists, so ask REST alone: only its 404 means missing.
    """
    flag = "--repo" if "--repo" in args else "-R"
    repo = args[args.index(flag) + 1]
    try:
        p = subprocess.run(
            ["gh", "api", f"repos/{repo}/releases/tags/{args[2]}", "--silent"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "release lookup timed out"
    if p.returncode == 0:
        return "gh missed the tag, but the release exists"
    why = (p.stderr or "").strip()
    if "HTTP 404" in why:
        return "release not found"
    return why or "gh failed without a reason"


def _gh(args: list[str], *, timeout: int = _GH_TIMEOUT) -> None:
    """Run ``gh``; retry a transient failure up to 3 times with backoff, never a 4xx."""
    for attempt in range(1, _GH_RETRY_ATTEMPTS + 1):
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
        if proc.returncode == 0:
            return
        err = proc.stderr or ""
        if args[0] == "release" and "release not found" in err.lower():
            err = _why_not_found(args)
        if attempt == _GH_RETRY_ATTEMPTS or not _is_transient(err):
            log.error("gh %s: %s", " ".join(args[:3]), err.strip())  # the traceback leaves it out
            raise subprocess.CalledProcessError(proc.returncode, ["gh", *args], proc.stdout, err)
        log.warning(
            "gh %s: transient failure (attempt %d/%d), retrying: %s",
            " ".join(args[:2]),
            attempt,
            _GH_RETRY_ATTEMPTS,
            err.strip()[:200],
        )
        time.sleep(_GH_RETRY_BACKOFF_S * attempt)


def _report_missing(tag: str, repo: str, name: str, listing) -> None:
    """After a failed upload, say loudly if ``--clobber`` deleted the asset and nothing replaced it."""
    try:
        now = listing(tag, repo)
    except GhUnavailable as exc:
        log.error("%s: upload of %s failed and the tag cannot be re-listed: %s", tag, name, exc)
        return
    if now is None or name not in now:
        log.error(
            "ASSET MISSING: %s:%s was deleted by --clobber and not re-uploaded; "
            "consumers get a 404 until the next publish",
            tag,
            name,
        )


class GhUnavailable(RuntimeError):
    """``gh`` could not answer -- callers must NOT infer release state from it.

    The whole point of this type is that "I don't know" is not "it's empty".
    Collapsing the two is what makes a resume gate silently re-upload a full
    history.
    """


# `gh api` prints "gh: Not Found (HTTP 404)" to stderr when the tag does not
# exist. It is the ONLY confirmation of absence: a nonzero exit alone is not,
# because gh also exits nonzero for auth failures, rate limits, and bad repos.
_NOT_FOUND = "http 404"


def _gh_release_digests(tag: str, repo: str) -> dict[str, str] | None:
    """``{asset name: "sha256:<hex>"}`` for ``tag``, or ``None`` when CONFIRMED absent.

    ONE REST call (``gh api``, the core quota -- not ``gh release view``'s
    GraphQL): the release object embeds every asset with a GitHub-computed
    ``digest``, so this is both the existence probe and the change check.

    Raises:
        GhUnavailable: gh could not answer -- ambiguous exit, launch failure, or
            timeout, each retried once first.

    Absence is proven by the ``HTTP 404`` stderr line, never by an exit code. On
    2026-08-18 02:53:17 a transient Windows STATUS_DLL_INIT_FAILED
    (0xC0000142 = exit 3221225794) hit Rscript and gh in the same second; a
    code-only check read it as "tag missing" and killed ``team_ids 2022`` on a
    redundant ``release create``.
    """
    last: str = "unknown"
    for attempt in (1, 2):
        try:
            proc = subprocess.run(
                [
                    "gh",
                    "api",
                    f"repos/{repo}/releases/tags/{tag}",
                    "--jq",
                    r'.assets[] | "\(.name)\t\(.digest)"',
                ],
                capture_output=True,
                text=True,
                timeout=_GH_TIMEOUT,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            # gh failed to LAUNCH or hung -- never an exit code, so an
            # rc-only check would not see these at all.
            last = f"{type(exc).__name__}: {exc}"
            log.warning("gh api release %s: %s (attempt %d/2)", tag, last, attempt)
            continue
        if proc.returncode == 0:
            return dict(ln.split("\t", 1) for ln in proc.stdout.splitlines() if "\t" in ln)
        err = (proc.stderr or "").strip()
        if _NOT_FOUND in err.lower():
            return None  # confirmed absent
        last = f"exit {proc.returncode}: {err[:200]}"
        log.warning("gh api release %s: %s (attempt %d/2)", tag, last, attempt)
    raise GhUnavailable(f"cannot resolve release {tag} on {repo} -- {last}")


def _gh_release_assets(tag: str, repo: str) -> set[str] | None:
    """Asset names for ``tag``, or ``None`` when the release is CONFIRMED absent."""
    digests = _gh_release_digests(tag, repo)
    return None if digests is None else set(digests)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()  # chunked: hashlib.file_digest is 3.11+, this package is >=3.9
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _gh_release_exists(tag: str, repo: str) -> bool:
    """True when ``tag`` exists. An unanswerable gh is NOT reported as absent.

    When gh cannot answer, assume the release EXISTS: if it really is missing,
    the upload that follows fails loudly and the unit retries, whereas assuming
    absence makes the caller ``release create`` over a live tag and takes an
    otherwise-good unit down.
    """
    try:
        return _gh_release_assets(tag, repo) is not None
    except GhUnavailable as exc:
        log.warning(
            "%s -- assuming the release exists, so a real upload error surfaces "
            "instead of a bogus 'release create'",
            exc,
        )
        return True


def published_assets(tag: str, repo: str = DEFAULT_REPO) -> set[str]:
    """Asset names attached to ``tag``; empty set only when it is CONFIRMED absent.

    Raises:
        GhUnavailable: gh could not answer. This MUST propagate -- it is the
            difference between "this tag has nothing" and "I could not look".
            Returning an empty set on failure would make ``check --porcelain``
            emit an empty resume index and exit 0, so
            ``run_historical_publish.sh`` would rebuild and re-upload the entire
            history while reporting a clean run.

    ONE ``gh`` call per TAG, not per (dataset, season): a sweep costs 11 calls
    instead of 187, and the 2026-08-12 MBB publish burned its API quota on
    per-unit polling and earned a 403 partway through.
    """
    return _gh_release_assets(tag, repo) or set()


def published_seasons(
    spec: DatasetSpec,
    *,
    repo: str = DEFAULT_REPO,
    assets: set[str] | None = None,
) -> set[int]:
    """Seasons of ``spec`` whose REQUIRED assets are actually on the release.

    Required = parquet AND csv; ``.rds`` is best-effort (``publish_dataset``
    already degrades to a warning when no R install has arrow), so demanding it
    would make every season look unpublished on a machine without R.

    This exists because **a manifest row proves a BUILD, not a PUBLISH.**
    ``io.write_dataset`` upserts the manifest before ``publish_dataset`` runs,
    so a season whose upload failed still leaves a manifest row behind -- and a
    resume check keyed on the manifest skips it forever, silently. Ask the
    release what it actually has.
    """
    names = published_assets(spec.tag, repo) if assets is None else assets
    out: set[int] = set()
    prefix, suffix = f"{spec.tag}_", ".parquet"
    for n in names:
        if not (n.startswith(prefix) and n.endswith(suffix)):
            continue
        season = n[len(prefix) : -len(suffix)]
        if season.isdigit() and f"{prefix}{season}{CSV_SUFFIX}" in names:
            out.add(int(season))
    return out


def _dataset_files(spec: DatasetSpec, season: int, base: Path) -> list[Path]:
    release_dir = base / _LEAGUE / "_release_build" / spec.name
    cands = [
        base / _LEAGUE / spec.name / "parquet" / f"{spec.tag}_{season}.parquet",
        release_dir / f"{spec.tag}_{season}{CSV_SUFFIX}",
        release_dir / f"{spec.tag}_{season}.rds",
        # the QA season summary (error-free share + drift findings) is part of
        # the ncaa_mfb_qa asset, not a build artefact
        base / _LEAGUE / spec.name / "parquet" / f"{spec.tag}_{season}_summary.json",
    ]
    return [f for f in cands if f.exists()]


def _stamp(tag: str, run: Callable[[list[str]], None], repo: str) -> None:
    """Re-stamp a tag's timestamp / package_function sidecars after an upload.

    R's sportsdataverse_save() attaches these to every published tag; the
    Python publisher dropped them, which left the tag carrying a timestamp.json
    frozen at the last R run while the data kept moving. Runs LAST so the stamp
    reflects the finished upload, and only when something actually uploaded --
    a stamp on a no-op run would claim data moved when it did not. Goes through
    the same injected ``run`` as the data assets so tests stay offline.
    """
    uploaded = upload_release_sidecars(
        tag, runner=run, pkg_function=PKG_FUNCTION.get(tag), repo=repo
    )
    log.info("stamped %s with %s", tag, ", ".join(uploaded))


def publish_dataset(
    spec: DatasetSpec,
    season: int,
    *,
    base: str | Path,
    repo: str = DEFAULT_REPO,
    dry_run: bool = False,
    runner: Callable[[list[str]], None] | None = None,
    exists_check: Callable[[str, str], bool] | None = None,
    make_rds: bool = True,
    digests: Callable[[str, str], dict[str, str] | None] | None = None,
) -> dict:
    """Upload a dataset/season's parquet + csv + rds to the release, creating it if missing.

    Args:
        spec: Dataset spec (``dataset``/``stem``/``tag``) from ``config.REGISTRY``.
        season: Season year; must match the files already written by ``io.write_dataset``.
        base: Root directory containing ``mfb/{dataset}/parquet`` + ``mfb/_release_build/{dataset}``.
        repo: ``owner/repo`` slug for the release target.
        dry_run: If True, skip all ``gh`` calls and log the would-be uploads.
        runner: Injectable ``gh`` arg-list executor; defaults to a real subprocess call.
        exists_check: Injectable ``(tag, repo) -> bool`` release-existence check.
            Injected alone, it keeps the old probe-and-upload-everything path.
        make_rds: If True, stage the rds asset from the parquet (via ``rds.to_rds``)
            when missing. RDS failure (e.g. no Rscript/arrow) only logs a warning --
            it never blocks the parquet+csv upload.
        digests: Injectable ``(tag, repo) -> {name: "sha256:..."} | None``
            release listing (``None`` = no release). Default: ONE ``gh api``
            call per publish, and only changed files upload -- the csv.gz (gzip
            mtime) and rds (write time) re-stamp every build but derive from the
            parquet, so all formats are skipped when the parquet matches and
            every file is already on the release. The parquet uploads LAST, so a
            matching parquet always means the previous upload finished.

    Returns:
        dict: ``{"tag": ..., "files": [...], "uploaded": <count>}``.

    Example:
        Quick start::

            from ncaa_mfb_data_build.config import REGISTRY
            from ncaa_mfb_data_build import publish
            publish.publish_dataset(REGISTRY["team_stats"], 2026, base="build")
    """
    run = runner or _gh
    # Uploads move tens of MB and need a far longer bound than the metadata
    # calls (see _GH_UPLOAD_TIMEOUT). Bind it here rather than widening `_gh`'s
    # default, so release view/create keep a bound short enough to still detect
    # a hang. An INJECTED runner is passed through untouched -- its signature is
    # the documented `Callable[[list[str]], None]` and tests' fakes take no
    # timeout kwarg.
    upload = runner or partial(_gh, timeout=_GH_UPLOAD_TIMEOUT)
    if digests is None and exists_check is not None:
        digests = lambda t, r: {} if exists_check(t, r) else None  # noqa: E731
    base = Path(base)

    if make_rds:
        parquet = base / _LEAGUE / spec.name / "parquet" / f"{spec.tag}_{season}.parquet"
        rds_path = base / _LEAGUE / "_release_build" / spec.name / f"{spec.tag}_{season}.rds"
        # Regenerate the rds when it's missing OR stale (parquet rebuilt since):
        # a prior run's rds must never be uploaded against a freshly written parquet.
        if parquet.exists() and (
            not rds_path.exists() or rds_path.stat().st_mtime < parquet.stat().st_mtime
        ):
            from ncaa_mfb_data_build import rds

            try:
                rds.to_rds(parquet, rds_path)
            except Exception as e:  # noqa: BLE001 -- R may be absent in CI
                log.warning(
                    "%s %s: rds conversion failed, skipping rds asset: %s",
                    spec.name,
                    season,
                    e,
                )

    files = _dataset_files(spec, season, base)
    if not files:
        log.warning("%s %s: no files to publish under %s", spec.name, season, base)

    files.sort(key=lambda f: f.suffix == ".parquet")  # parquet LAST
    remote: dict[str, str] = {}
    if not dry_run:
        try:
            got = (digests or _gh_release_digests)(spec.tag, repo)
        except GhUnavailable as exc:
            # same safe default as _gh_release_exists: assume it exists, upload all
            log.warning("%s -- assuming the release exists, uploading every file", exc)
            got = {}
        remote = got if got is not None else {}
    listing = digests or _gh_release_digests
    if not dry_run and got is None:
        log.info("release %s missing on %s -- creating it", spec.tag, repo)
        try:
            run(
                [
                    "release",
                    "create",
                    spec.tag,
                    "--repo",
                    repo,
                    "--title",
                    spec.tag,
                    "--notes",
                    f"{spec.tag} (NCAA MFB dataset, Python-built).",
                ]
            )
        except subprocess.CalledProcessError:
            # a 5xx can land the create and still fail; a repeat then gets 422
            if listing(spec.tag, repo) is None:
                raise
            log.warning("release %s create failed but the tag exists; continuing", spec.tag)

    pq = next((f for f in files if f.suffix == ".parquet"), None)
    if (
        pq is not None
        and remote.get(pq.name) == _sha256(pq)
        and all(f.name in remote for f in files)
    ):
        log.info("%s: %d unchanged asset(s) skipped", spec.tag, len(files))
        todo: list[Path] = []
    else:
        todo = [f for f in files if f is pq or remote.get(f.name) != _sha256(f)]

    count = 0
    for f in todo:  # a failed upload raises before the parquet goes
        if dry_run:
            size = human_size(f.stat().st_size)
            log.info("[dry-run] upload %s (%s) -> %s:%s", f, size, repo, spec.tag)
            continue
        size = human_size(f.stat().st_size)
        log.info("uploading %s (%s) -> %s:%s", f.name, size, repo, spec.tag)
        try:
            upload(["release", "upload", spec.tag, str(f), "--repo", repo, "--clobber"])
        except subprocess.CalledProcessError:
            _report_missing(spec.tag, repo, f.name, listing)
            raise
        count += 1
        log.info("uploaded %s -> %s (asset %d/%d)", f.name, spec.tag, count, len(todo))

    if count:
        _stamp(spec.tag, run, repo)
    return {"tag": spec.tag, "files": [str(f) for f in files], "uploaded": count}

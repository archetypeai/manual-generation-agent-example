#!/usr/bin/env python3
"""The Agent API calls this example makes, on the official Archetype AI python client
(https://github.com/archetypeai/python-client, `pip install -r requirements.txt`).

Shared by run_mga_example.py, sweep_serve.py and cleanup.py. Auth and endpoint come from
the environment, else from the nearest .env (this folder or one above it): ATAI_API_KEY,
ATAI_API_ENDPOINT. A variable already set in the shell wins. Every call is tagged
`agent_skills`.

Agent Lifecycle 2.0: a copy of `mga` in a project, with this run's values set on it, is
packaged (its models resolved once), the package is deployed as `batch` or `serving`, and
work runs in sessions on the deployment. A batch session is one run over one video; a
serving session answers `/query` until it is cancelled. mga_project.py keeps the ids. MGA
is zero-shot: nothing is fitted, so there is no optimization, promotion or artifact.
"""
from __future__ import annotations

import datetime
import os
import re
import sys
import tempfile
import time

import requests
from archetypeai import ApiError, ArchetypeAI

# A session's terminal statuses.
TERMINAL = {"completed", "failed", "cancelled"}
# X-Atai-Client: the platform attributes these calls to the examples, not an unknown client.
CLIENT = "agent_skills"
# What a platform call can raise: the platform's refusal or no answer at all (ApiError, and
# ApiConnectionError, a subclass), or, from clients before 26.12.7.0, a 5xx it gave up on
# (ValueError) or the network itself.
ERRORS = (ApiError, ValueError, requests.RequestException)
_LOADED = False
_CLIENT: ArchetypeAI | None = None


def find_dotenv(start: str | None = None) -> str | None:
    """The nearest .env, from the current folder upwards."""
    d = os.path.abspath(start or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(d, ".env")):
            return os.path.join(d, ".env")
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


def load_dotenv(path: str | None = None) -> None:
    """Fill ATAI_* from `path`, or the nearest .env upwards, once. A variable already set in
    the shell wins. A quoted value loses its quotes: `"https://…"` is not a URL."""
    global _LOADED
    if _LOADED and path is None:
        return
    _LOADED = True
    path = path or find_dotenv()
    if path and os.path.exists(path):
        for line in open(path):
            m = re.match(r"\s*(ATAI_API_KEY|ATAI_API_ENDPOINT)\s*=\s*(.*)", line)
            if m and not os.environ.get(m[1]):     # the shell wins
                os.environ[m[1]] = m[2].strip().strip("'\"")


def api_root() -> str:
    """The deployment root, whatever form ATAI_API_ENDPOINT takes (bare, /api or /vX.Y)."""
    load_dotenv()
    endpoint = os.environ.get("ATAI_API_ENDPOINT", "").strip().rstrip("/")
    if not endpoint:
        sys.exit("ATAI_API_ENDPOINT is not set (put it in .env)")
    endpoint = re.sub(r"/api$", "", endpoint)
    return re.sub(r"/v[0-9]+(\.[0-9]+)*$", "", endpoint)


def api_base() -> str:
    """{root}/api: every surface lives under it."""
    return f"{api_root()}/api"


def require_key() -> str:
    load_dotenv()
    key = os.environ.get("ATAI_API_KEY", "")
    if not key or key.startswith("<"):
        sys.exit("ATAI_API_KEY is not set (put it in .env)")
    return key


def client() -> ArchetypeAI:
    """One client per run, tagged `agent_skills`. The first call checks the key with one
    cheap request, so a wrong key, endpoint or deployment says so plainly."""
    global _CLIENT
    if _CLIENT is None:
        key, base = require_key(), api_base()
        print(f"using {base} with key …{key[-4:]}", flush=True)
        c = ArchetypeAI(key, api_endpoint=base, client=CLIENT)
        try:
            c.agents.sessions.list(limit=1)
        except ApiError as e:
            sys.exit(f"{base}: {e}. The key is not accepted there (a wrong key, a key for "
                     "another deployment, or an expired trial). Check .env.")
        _CLIENT = c
    return _CLIENT


def agents():
    return client().agents


def agents_base() -> str:
    return f"{api_base()}/agents"


def sessions_url(session_id: str = "") -> str:
    """Where a session lives, for printing."""
    base = f"{agents_base()}/sessions"
    return f"{base}/{session_id}" if session_id else base


def transient(e: Exception) -> bool:
    """A failure worth trying again: no answer, or a 5xx; never a 4xx."""
    if isinstance(e, (requests.ConnectionError, requests.Timeout)):
        return True
    if isinstance(e, ApiError):
        status = getattr(e, "status_code", None)
        return type(e).__name__ == "ApiConnectionError" or (status is not None and status >= 500)
    return isinstance(e, ValueError)            # a client before 26.12.7.0 giving up on a 5xx


def status_code(e: Exception) -> int | None:
    """The HTTP status of a refusal: the client's status_code, or, before 26.12.7.0, read
    from the platform's error code."""
    if getattr(e, "status_code", None):
        return e.status_code
    codes = {x.get("code") for x in getattr(e, "errors", None) or [] if isinstance(x, dict)}
    return 404 if "not_found" in codes else None


def alive(get, obj_id: str) -> dict | None:
    """The object, from e.g. agents().packages.get, or None if it is gone."""
    try:
        return get(obj_id)
    except ApiError as e:
        if status_code(e) == 404:
            return None
        raise


def list_all(list_fn, **filters) -> list:
    """Every item of a paginated list; the cursor is opaque and passed back as is."""
    items, after = [], None
    while True:
        page = list_fn(limit=1000, after=after, **filters)
        items += page.get("data", [])
        if not page.get("has_more"):
            return items
        after = page["next_cursor"]


def _wait_for(get, obj_id: str, status: str, waiting: str, timeout_s: int, every_s: int = 5,
              exit: bool = True) -> dict:
    """Poll while `waiting`; exit unless it then reaches `status` (exit=False: return it as
    is). No answer or a 5xx is polled again; a refusal (4xx) is raised."""
    t0 = time.time()
    while True:
        try:
            obj = get(obj_id)
            if obj["status"] != waiting:
                if obj["status"] != status and exit:
                    sys.exit(f"{obj_id} is {obj['status']}, not {status}: {obj.get('error')}")
                return obj
        except ERRORS as e:
            if not transient(e):
                raise
            print(f"  {obj_id}: {str(e)[:200]}; polling again", flush=True)
        if time.time() - t0 > timeout_s:
            if not exit:
                return get(obj_id)
            sys.exit(f"{obj_id} still {waiting} after {timeout_s} s")
        time.sleep(every_s)


def upload_file(path: str, rename: str | None = None, retries: int = 3) -> dict:
    """Upload a file, under `rename` if given (the file id is the name).

    The client uploads a file under its own basename, so a renamed upload is handed a link
    with the new name. The client declares the type from the extension (.mp4 -> video/mp4):
    the files API checks the declared type, not the bytes. A unique name makes sending it
    again harmless, so an upload that got no answer or a 5xx is sent again."""
    if not os.path.exists(path):
        sys.exit(f"no such file: {path}")
    with tempfile.TemporaryDirectory() as d:
        link = os.path.join(d, rename or os.path.basename(path))
        os.symlink(os.path.abspath(path), link)
        for attempt in range(retries + 1):
            try:
                return client().files.local.upload(link)
            except ERRORS as e:
                if not transient(e) or attempt == retries:
                    sys.exit(f"upload of {path} failed: {e}")
                wait = 5 * (2 ** attempt)
                print(f"  upload: {str(e)[:200]}; retrying in {wait}s [{attempt + 1}/{retries}]")
                time.sleep(wait)


def get_blueprint(reference: str) -> dict:
    """Fetch a blueprint by key or `blp_` id, exiting with guidance if it is not visible."""
    try:
        return agents().blueprints.get(reference)
    except ApiError as e:
        if status_code(e) == 404:
            sys.exit(f"blueprint '{reference}' is not visible to this API key — list what "
                     f"is with GET {agents_base()}/blueprints")
        sys.exit(f"GET blueprints/{reference} failed: {e}")


def find_copy(project_id: str, key: str) -> dict | None:
    """The project's copy under `key`, if there is one."""
    found = [b for b in agents().blueprints.list(project_id=project_id, key=key).get("data") or []
             if b.get("blueprint_key") == key]
    return found[0] if found else None


def copy_blueprint(source: str, project_id: str, key: str, values: dict,
                   name: str | None = None) -> dict:
    """A copy of `source` in `project_id`, under `key`, with `values` set in it.

    Each value must be one the blueprint declares (an undeclared key is a 400). `mga` fits
    nothing, so any of its values may be overridden. A key already in use in the project
    is a 409."""
    return agents().blueprints.copy(source, project_id=project_id, blueprint_key=key, name=name,
                                    overrides={"values": values})


def ready_package(rec: dict, blueprint_id: str, name: str, save, log=print) -> dict:
    """rec["package"] once ready, created (and saved) first if there is none. A failed
    package never becomes ready, so it is deleted and built again, once. A package pins
    one blueprint and the models it resolves to; it carries no values."""
    packages = agents().packages
    for attempt in range(2):
        if not rec.get("package"):
            rec["package"] = packages.create(blueprint_id, name=name[:128])["id"]
            for kind in ("batch", "serving"):
                rec.pop(kind, None)
            save()
            log(f"package {rec['package']} building (models resolved once) ...")
        pkg = _wait_for(packages.get, rec["package"], "ready", "building", 900, exit=False)
        if pkg["status"] == "ready":
            return pkg
        if pkg["status"] != "failed" or attempt:
            sys.exit(f"{rec['package']} is {pkg['status']}, not ready: {pkg.get('error')}")
        log(f"{rec['package']} failed ({pkg.get('error')}): deleting it and building a new one")
        end("packages", rec["package"])
        rec.pop("package")
        save()


def deploy(package_id: str, kind: str) -> dict:
    """Deploy a ready package as `batch` or `serving`; it starts `deploying`.

    A batch deployment is ready at once; a serving one is placed on a GPU worker
    first. Record its id before deployment_ready()."""
    return agents().deployments.create(package_id, kind=kind)


def deployment_ready(deployment_id: str, timeout_s: int = 900) -> dict:
    return _wait_for(agents().deployments.get, deployment_id, "ready", "deploying", timeout_s, every_s=10)


def open_session(deployment_id: str, video_file_id: str | None = None) -> dict:
    """A batch session over one video, or a serving session with none.

    The video goes in `connectors.source`. MGA takes no text input: the instruction is the
    copy's `prompt` value."""
    source = [{"type": "file", "id": video_file_id, "format": "mp4"}] if video_file_id else None
    return agents().sessions.create(deployment_id, source=source)


def wait_running(session_id: str, timeout_s: int = 1800) -> dict:
    """A serving session takes queries once it is `running`."""
    return _wait_for(agents().sessions.get, session_id, "running", "pending", timeout_s, every_s=10)


def events(session_id: str) -> list:
    """The session's latest events, newest first; none when they could not be read."""
    try:
        return agents().sessions.get_events(session_id, limit=100).get("data") or []
    except ERRORS:
        return []


def poll_session(session_id: str, timeout_s: int = 3600, interval_s: int = 20) -> str:
    """Poll a batch session until it ends, printing its events as they appear.

    Returns the final status (`completed`, `failed`, `cancelled`), or `timeout`.

    A session has no /logs, only /events: what the platform records about the
    session (opened, dispatched, failed with a reason). A manual that came back
    empty still ends `completed`, so count its steps.
    """
    seen: set[str] = set()
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            ses = agents().sessions.get(session_id)
        except ERRORS as e:
            if not transient(e):
                raise
            print(f"  {session_id}: {str(e)[:200]}; polling again")
            time.sleep(interval_s)
            continue
        for ev in reversed(events(session_id)):          # newest first
            marker = f"{ev.get('created_at')}|{ev.get('message')}"
            if marker in seen:
                continue
            seen.add(marker)
            print(f"  {local_time(ev.get('created_at'))} "
                  f"{str(ev.get('level', 'info')):7} {ev.get('message')}")
        if ses["status"] in TERMINAL:
            if ses.get("error"):
                print(f"  {session_id}: {ses['error']}")
            return ses["status"]
        time.sleep(interval_s)
    return "timeout"


def local_time(stamp) -> str:
    """An event's UTC `created_at` as local HH:MM:SS, like the script's own lines."""
    try:
        return datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00")) \
            .astimezone().strftime("%H:%M:%S")
    except ValueError:
        return str(stamp)[11:19]


def fetch_ref(ref: str) -> bytes:
    """Download a /results ref.

    An absolute ref is presigned and must NOT get the bearer header. A session's
    relative ref is a root path, `/api/files/<id>/content`, not one under the
    endpoint, and needs the token: the client's download helper sends it."""
    if ref.startswith("http"):
        r = requests.get(ref, timeout=300)
        r.raise_for_status()
        return r.content
    url = f"{api_root()}{ref}" if ref.startswith("/api/") else f"{api_base()}{ref}"
    r = client().files.local.requests_download(url)
    if r.status_code != 200:                    # clients before 26.12.7.0 return the refusal
        sys.exit(f"download of {ref} failed ({r.status_code})")
    return r.content


def fetch_results(session_id: str) -> bytes | None:
    """The session's manual: the first output it wrote."""
    items = agents().sessions.get_results(session_id).get("data") or []
    if not items:
        print("  no results (a failed session leaves none)")
        return None
    inner = items[-1].get("data") or {}           # newest first: the last is the first written
    if not inner.get("ref"):
        print("  results carried no download ref")
        return None
    return fetch_ref(inner["ref"])


def cancel_session(session_id: str) -> None:
    """POST /cancel. Do NOT send DELETE expecting a no-op — it removes the session."""
    try:
        agents().sessions.cancel(session_id)
    except ERRORS as e:
        print(f"  cancel {session_id}: {str(e)[:200]}")


def end(kind: str, obj_id: str) -> str | None:
    """Cancel a session still going, or stop a deployment still up, then delete it; a
    package is deleted as it is. None once it is gone (a 404 counts), else why not."""
    api = getattr(agents(), kind)
    try:
        obj = alive(api.get, obj_id)
        if obj is None:
            return None
        if kind == "sessions" and obj.get("status") not in TERMINAL:
            api.cancel(obj_id)
        if kind == "deployments" and obj.get("status") not in ("stopped", "failed"):
            api.stop(obj_id)
        api.delete(obj_id)
        return None
    except ERRORS as e:
        return None if status_code(e) == 404 else str(e)[:200]


def end_session(session_id: str) -> None:
    """Cancel a session that is still going, then delete it."""
    why = end("sessions", session_id)
    if why:
        print(f"  {session_id}: {why}")


def end_deployment(deployment_id: str) -> None:
    """Stop a deployment that is still up, then delete it."""
    why = end("deployments", deployment_id)
    if why:
        print(f"  {deployment_id}: {why}")

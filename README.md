# Manual Generation Agent — End-to-End Example

Run Archetype AI's **Manual Generation Agent (MGA)** on a procedure video and get back
an ordered, timestamped manual, then score it against reference annotations. The
example runs on Agent Lifecycle 2.0 (projects, packages, deployments and sessions),
in batch and in serving.

The video is a 2:53 roadside tire change from [CrossTask](#data-attribution), with
11 reference steps.

```
video ─► sample frames ─┐
                        ├─► Newton ─► parse ─► steps + timestamps
        speech-to-text ─┘
```

MGA is zero-shot: the `mga` blueprint brings its own models, so there is nothing to
fit and no data to prepare. You set three values, run it on a video, and read the
manual.

## The app

[`app/`](app/) is a web app built on the same flow: upload any procedure video, the
agent runs in serving, and you edit the steps and download a PDF manual. See
[`app/README.md`](app/README.md).

## Verified on production

Run against `https://platform.u1.archetypeai.app/api` on 2026-12-08, from a fresh
project and copy:

| | Batch (`run_mga_example.py`) | Serving (`sweep_serve.py`) |
|---|---|---|
| steps | 15, over 14–139 s of the 173 s clip | 21, over 14–133 s |
| reference steps found at IoU ≥ 0.3 | 11/11 | 9/11 |
| … at IoU ≥ 0.5 | 4/11 | 4/11 |
| time | 10.8 min for the session | 697 s for the deployment to start, then 10.7 s for the query |
| output | [`reference/mga-output-tire_i2JWkDyg26A-batch.json`](reference/mga-output-tire_i2JWkDyg26A-batch.json) | [`reference/mga-output-tire_i2JWkDyg26A-serving.json`](reference/mga-output-tire_i2JWkDyg26A-serving.json) |

Generation is deterministic for a given `mga`: the batch run returned the same manual
as the agent skill's run that day (content md5 `e80a07c0…`), and the scripts on the
official client returned the same manuals as the earlier standard-library ones. The
clip's first 14 s are an intro and its last 35 s are branding, so 14–138 s is the
whole procedure.

The manual changes when `mga` is republished. On 2026-11-12, before the 2026-12-02
republication, the batch run gave 16 steps, 7/11 at IoU ≥ 0.5. A copy made then
keeps working but doesn't freeze the output: packaged again on 2026-12-08 it gave
17 steps. Re-score after a republication.

## Quick start

You need Python 3.10+, the official python client, an API key, and `yt-dlp`
2026.12.12 or later, with a JavaScript runtime, and `ffmpeg` to fetch the video.

```sh
brew install yt-dlp ffmpeg     # yt-dlp brings deno, its JavaScript runtime
python3 -m venv .venv          # once
source .venv/bin/activate      # in every new terminal
pip install -r requirements.txt
cp .env.example .env           # set ATAI_API_KEY and ATAI_API_ENDPOINT

python3 run_mga_example.py --download-only   # fetch the video into data/clips/
python3 run_mga_example.py
```

Install into a virtual environment: Homebrew's and Debian's Python refuse a
system-wide `pip install` (`externally-managed-environment`).

`--download-only` fetches the one sample video, the tire change, as
`data/clips/tire_i2JWkDyg26A.mp4` with yt-dlp, and makes no API calls. The video
isn't in the repo (see [Data attribution](#data-attribution)). The second command
fetches it too if it's missing. For more videos, see [Get the videos](#get-the-videos).

The run uploads the video, makes the agent (a copy of `mga` with the values
set, its package and a batch deployment), opens a session, prints the session's
events while it runs, then downloads the manual and prints it:

```
[  14.0 -   19.0s] (frames  350- 475)  Stop the car safely on a firm level surface, away from traffic if possible.
…
[ 129.0 -  139.0s] (frames 3225-3475)  Do not exceed 80 km/h when driving with a compact spare wheel.

content md5 e80a07c058f96aff3563ff5183dc0525
  matches the reference run exactly (generation is deterministic)
```

Then score it, offline:

```sh
python3 evaluate.py data/mga-output.json
```

`ffmpeg` is required: the video comes as separate video and audio streams, and
without ffmpeg yt-dlp downloads both, skips the merge and still exits 0. Already have
the clip? Pass `--video <path>`.

## Get the videos

```sh
python3 fetch_videos.py          # all 10 sample videos, once
python3 fetch_videos.py --list   # each video's source and expected md5
python3 fetch_videos.py pickles  # only the ones named
```

It downloads 10 procedure videos from YouTube with yt-dlp, skipping any already
there, and checks each against the md5 of the copy measured here. YouTube
re-encodes now and then, so a mismatch is reported but not fatal.

| Folder | Videos |
|---|---|
| `data/clips/` | `tire_i2JWkDyg26A` (scored by `evaluate.py`), `french-toast`, `jack-up-a-car`, and `tire_i2JWkDyg26A-silent`, the tire clip without audio |
| `data/clips-more/` | `check-engine-oil`, `jello-shots`, `pickles`, `rotate-tires`, and three 9–10 minute ones: `change-a-tire-long`, `oil-change-long`, `floating-shelf-long` |

Only the tire clip has reference steps, so only it can be scored; read the other
manuals yourself.

yt-dlp has to be current and able to run JavaScript: YouTube sends a challenge that
yt-dlp answers with a JavaScript runtime such as deno. Without one, downloads fail
with `HTTP Error 403: Forbidden` or "Sign in to confirm you're not a bot". On
2026-12-17, yt-dlp 2026.08.19 got both on some of the sample videos, and 2026.12.12
from Homebrew, which installs deno with it, fetched every sample video from scratch. A
`pip install yt-dlp` 2026.12.12 with no runtime got 403. Off Homebrew, see
yt-dlp's [EJS page](https://github.com/yt-dlp/yt-dlp/wiki/EJS). Distribution
packages (`apt install yt-dlp`) are often too old.

## Run in batch

`run_mga_example.py` runs one batch session per video. Each session loads the
model, so a video takes about 11 minutes. Videos must be under about 5 minutes.

One video:

```sh
python3 run_mga_example.py --video data/clips/french-toast.mp4 \
  --output data/mga-output-french-toast.json
```

Every video in `data/clips/`, one after another (about an hour):

```sh
for f in data/clips/*.mp4; do
  python3 run_mga_example.py --video "$f" --output "data/mga-output-$(basename "$f" .mp4).json"
done
```

The videos in `data/clips-more/` that batch can take. The three `-long` ones are
over 5 minutes and fail partway: run them in [serving](#run-in-serving), in chunks.

```sh
for f in data/clips-more/{check-engine-oil,jello-shots,pickles,rotate-tires}.mp4; do
  python3 run_mga_example.py --video "$f" --output "data/mga-output-$(basename "$f" .mp4).json"
done
```

Every run reuses the same copy, package and deployment, so only the first makes
them. Print a manual again with `python3 run_mga_example.py --show <output>`.

## Run in serving

`sweep_serve.py` starts a serving deployment, which loads the model once (about 15
minutes), then answers each video in seconds. It reads videos from `--dir`
(default `data/clips/`) and writes one manual per video to `eval_serving/`.

One video:

```sh
python3 sweep_serve.py --clips tire_i2JWkDyg26A
python3 evaluate.py eval_serving/mga-output-tire_i2JWkDyg26A.json
```

Every video in `data/clips/`:

```sh
python3 sweep_serve.py --all
```

Every video in `data/clips-more/`, in 90 s chunks, since the `-long` ones are too
big to send whole. The chunk answers go to `eval_serving_c90o15/`, and
`merge_chunks.py` stitches them into one manual per video:

```sh
python3 sweep_serve.py --all --dir data/clips-more --chunk 90 --overlap 15
python3 merge_chunks.py eval_serving_c90o15
```

Each command starts its own deployment and deletes it at the end; Ctrl-C and
`kill` do the same. To pay for the model load once, add `--keep` to a run and pass
the session it prints to the next with `--session ses_…`; leave `--keep` off the
last, or run `python3 cleanup.py --yes` after. `--dry-run` re-encodes the videos
and prints the plan without calling the platform.

- **The video goes inline, and a request is capped at 2 MiB**, so each video is
  re-encoded to fit (frames are resized to 224 px for the model anyway). A long
  video squeezed into one request loses detail, hence the chunks.
- **Chunks overlap** so a step at a boundary is seen whole; `merge_chunks.py`
  drops the duplicates.
- **A session with no query for 30 minutes is closed.**
- Queries go to `POST /agents/sessions/{id}/query`, on the same setting's package
  deployed as `serving`.

## How it works

`run_mga_example.py` makes these calls. `--dry-run` prints them without making any.
The scripts send them with the official python client,
[`archetypeai`](https://github.com/archetypeai/python-client) (26.12.7.0 or later), tagged
`agent_skills`; [the app](app/) sends them as plain HTTP, with `Authorization: Bearer <key>`
and `X-Atai-Client: agent_skills`.

| Step | Call | Notes |
|---|---|---|
| 1. Upload | `POST /files` | Under a unique name: `file_id` is the filename, shared across your organization, so reusing a name replaces the file under any run still reading it. |
| 2. Project | `POST /projects` | `MGA CrossTask`, found by name after the first run. |
| 3. Copy of `mga` | `POST /agents/blueprints/mga/copy` | With `max_frames`, `max_new_tokens` and `prompt` as `overrides.values`. One copy per setting, keyed `mga-f64-t16384-pc647bb`. |
| 4. Package | `POST /agents/packages` | Poll until `ready`. |
| 5. Deployment | `POST /agents/deployments` | `kind: batch`; ready at once. |
| 6. Session | `POST /agents/sessions` | One per video: `connectors.source` names the uploaded file. |
| 7. Watch | `GET /agents/sessions/{id}` and `/events` | `pending → running → completed`, or `failed` with an `error`. |
| 8. Results | `GET /agents/sessions/{id}/results` | The manual is a file: `ref` is a root path (`/api/files/…/content`), so resolve it against the host. |

Steps 2–5 happen once per setting. `state/lifecycle.json` (gitignored) keeps the ids,
and later runs reuse them.

### The three values

| Value | This example sends | Why |
|---|---|---|
| `max_frames` | 64 | Frames sampled evenly across the video. The blueprint default is 16; prod accepts 1–64. |
| `max_new_tokens` | 16384 | The model reasons before it answers, out of this same budget. The blueprint default is 8192; on this clip 2048 and 4096 returned an **empty** manual, and 16384 and above returned the same full one. |
| `prompt` | [`DEFAULT_PROMPT`](run_mga_example.py) | Say what to **cover**, never how to format: the results parser owns the output format, and a prompt that sets its own (markdown headings, say) returns zero steps. The blueprint's default asks for "10 steps or less". |

A package, a deployment and a batch session take no values, so they go on the copy.
Before uploading, the script checks that `mga` actually uses each of the three.

### The output

One JSON document per run:

```json
{"id": "tire_i2JWkDyg26A", "results": [
  {"step": 0, "instruction": "Stop your car safely on a firm level surface, away from traffic if possible.",
   "frame_start": 350.0, "frame_end": 475.0, "timestamp_start": 14.0, "timestamp_end": 19.0},
  …]}
```

- `step` is 0-based. Frame indices are the source video's.
- The steps tile the timeline with no gaps, so a spoken caution becomes its own step.

## Things to know

- **Keep videos under about 5 minutes** in batch. Longer runs fail partway through.
- **Use a video with narration.** Step boundaries come from the speech. A silent
  video gets steps of equal length and a manual written largely from what the model
  expects, not from the footage; the script warns when every step is the same length.
- **A `completed` session can hold an empty manual.** The script counts the steps and
  exits non-zero when there are none.
- **Reference the blueprint by key (`mga`)**, which resolves to the current version.
  When `mga` is updated, the manual can change, and the md5 with it.
- **Score with care.** `evaluate.py` reports reference-step recall and temporal IoU,
  not precision: CrossTask lists a fixed procedure per task, so real steps it omits
  (removing a hubcap, a spoken caution) are shown but not counted against the manual.
  A manual with fewer, longer steps can score better and be harder to follow.

## Cleanup

```sh
python3 cleanup.py          # list what would be deleted
python3 cleanup.py --yes    # delete it
```

It deletes the sessions, deployments and packages this example made, in that order,
starting from the packages in `state/lifecycle.json`. The project and its copies of
`mga` stay, so the next run only packages again. Downloaded manuals and uploaded
videos are not touched. `state/` belongs to one platform endpoint: to run against
another, move it aside.

## Repo layout

| File | |
|---|---|
| `run_mga_example.py` | Batch: one session per video, end to end. |
| `sweep_serve.py` | Serving: one deployment and session, a query per video or chunk. |
| `merge_chunks.py` | Stitches chunked serving answers into one manual per clip. Offline. |
| `evaluate.py` | Scores a manual against the CrossTask annotations. Offline. |
| `cleanup.py` | Deletes what the scripts made. |
| `fetch_videos.py` | Downloads the sample videos into `data/`. Standard library only. |
| `mga_api.py`, `mga_project.py` | The platform calls, on the official python client, and the project, copy, package and deployment bookkeeping. |
| `requirements.txt` | `archetypeai>=26.12.7.0`; `evaluate.py` and `merge_chunks.py` need nothing. |
| `background.py` | `--background` for `sweep_serve.py`. |
| `reference/` | The verified batch and serving manuals. |
| `LICENSE` | Apache License 2.0, for the code. |

## Licence

The code is under the [Apache License 2.0](LICENSE). The annotations and step lists
come from CrossTask (BSD-3-Clause), and the video is copyrighted by its uploader and
isn't included: see [Data attribution](#data-attribution).

## Data attribution

Annotations and step lists come from **CrossTask**:

> D. Zhukov, J.-B. Alayrac, R. G. Cinbis, D. Fouhey, I. Laptev, J. Sivic.
> "Cross-task weakly supervised learning from instructional videos", CVPR 2019.
> https://github.com/DmZhukov/CrossTask · https://arxiv.org/abs/1903.08225

The CrossTask repository is BSD-3-Clause. The videos are not distributed by the
authors and are copyrighted by their uploaders; this repo commits neither the videos
nor the annotation dump, only the code that fetches the video and the 11 reference
intervals `evaluate.py` scores against. The other sample videos `fetch_videos.py`
downloads are also copyrighted by their uploaders and aren't included. To score other CrossTask videos, point
`evaluate.py --annotations` at a
[CrossTask release](https://www.di.ens.fr/~dzhukov/crosstask/crosstask_release.zip).

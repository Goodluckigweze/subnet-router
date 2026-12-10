# Track 2 filming prep report

Date: 10 December 2026. Status: prep batch committed locally,
not pushed. The push waits for the user's go, because it
triggers a Codespace restart and his single port flip.

## State verified before touching anything

- Project: ~/workspace/hackathons/bittensor-router, branch main,
  remote github.com/Goodluckigweze/subnet-router.
- The held blank model fix was present exactly as described:
  uncommitted changes in router/app.py, router/providers.py,
  router/static/index.html and the two test files. A caller who
  names no model now gets each provider's own default for its
  attempt, declared in an X-Model-Default header, so a failover
  never inherits the previous provider's model name. Fortytwo's
  default is qwen/qwen3.8-27b while its catalog lists it, and
  free variants are never picked silently.
- Tests before the batch: 60 passed. Tests after the batch:
  60 passed. No live paid calls are made by the test suite.
- Two stale README lines were found and fixed in the batch: the
  test count said 58, and the limitations section still claimed
  the Fortytwo key had not been delivered. It now records the
  live proof from 10 December 2026 and states plainly that any
  provider without a key in a deployment shows not_configured.
- Not verified in this prep, labelled ASSUMED: which provider
  keys besides Fortytwo are set inside the Codespace. The demo
  script carries a preflight check of /v1/status and an alternate
  voiceover line for the case where Chutes shows not_configured,
  so filming does not depend on the answer.

## What the batch contains

1. The held blank model default route fix, integrated as held.
2. README corrections above.
3. DECK.md: eleven slide submission deck, one idea per slide,
   with speaker notes. It leads with the problem, names the
   honest limitations on their own slide, and closes on the live
   link and repo.
4. DEMO_SCRIPT.md: about 3 minutes, voiceover throughout, timed
   beats, an off camera preflight, and recovery lines if
   something misbehaves on camera.
5. This report.

## What the demo run will show

- The public scoreboard: every provider scored on success rate,
  speed, freshness and stability, refreshed by 30 second probes.
- A live chat answer with the model field left blank, served by
  a real provider, with the served by and default model declared
  on screen. This is the held fix doing its job on camera.
- The red Break Subnet 64 button taking subnet 64 out of
  rotation, the scoreboard showing it, and the same question
  answered by the next best provider with no caller change.
- Restore, and the honesty panel: one verified storage provider,
  search coverage differences, the labelled simulated stand-in.

## Exact remaining sequence

1. User gives the go. Push the one batch commit.
2. Restart the silver capybara Codespace so it picks up the push.
3. User flips port 8090 to Public. This is his manual step, once.
4. Preflight from DEMO_SCRIPT.md: public link loads, /v1/status
   checked, two probe cycles waited out, admin key pasted into
   the demo page field off camera.
5. Full demo run once, unrecorded, including the break and
   restore beats.
6. Film the take with voiceover. Fortytwo credits expire
   4 January 2027, so filming stays in December.
7. Submit on HackQuest with the deck, video, live link and repo.
8. Only after Track 2 submission is confirmed does Track 3, the
   subnet build, start.

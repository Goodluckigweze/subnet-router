# Subnet Router

A reliability layer in front of live Bittensor subnet services.

Bittensor subnets sell useful services to the outside world: AI
inference, web search, file storage and more. Each one is a separate
operation with its own API, its own keys and its own uptime. A
developer who builds on one of them carries all the risk alone: if
that service slows down, shuts down or retires its API, the app
breaks and there is no fallback. That has already happened. One well
known subnet inference API now answers 410 Gone, and another subnet
service has announced its public API closes on 1 January 2027 with
new developer keys already shut.

Subnet Router fixes that. A developer calls one endpoint, with one
key, in one well known format. The router keeps score of which
subnet services are up, fast and answering right now, sends each
request to the best one, and if that one fails mid flight, quietly
sends it to the next one. The caller sees one steady service. The
subnets still get the traffic and the payment. The router is a front
door, not a replacement.

Built for the Build with Subnets track of the 2026 Bittensor Global
Hackathon. The full design and feasibility record is in DESIGN.md.

## Routes

- GET /: the demo page. Chat box, search box, file drop, live
  scoreboard strip, the red break Subnet 64 button, and the why
  this exists panel, all wired to the routes below.
- GET /v1: the JSON service description (service name, status
  endpoint, demo page address and route list).
- GET /v1/chat/models: model names from the live Chutes catalog
  as read by the last probe, so the demo page offers real model
  names instead of hard coding one. Empty until the first probe
  lands.
- POST /v1/chat/completions: OpenAI compatible chat. Routed to
  Chutes (subnet 64) and Fortytwo, which are scored against each
  other on every request. Fortytwo is not a subnet service: it is
  an OpenAI compatible inference API funded from the operator's
  existing Fortytwo platform credits, so chat has a second real
  provider with no new spend.
- POST /v1/search: one search shape (query, count, optional
  summary). Routed to Desearch (subnet 22) and Data Universe
  (subnet 13), each normalised from its own API shape. The two
  cover different ground: Desearch is web and social search,
  while Data Universe is social search only and fetches X and
  Reddit posts. They are not like for like replacements, and a
  failover between them changes the kind of results a search
  returns. Where Desearch reports a per request cost in dollars,
  the router passes it through; Data Universe reports no per call
  cost, so its answers carry none.
- PUT and GET /v1/files/{name}: store and fetch a file. Routed to
  Hippius (subnet 75) over its S3 API, so the caller never sees S3.
- GET /v1/status: the public scoreboard. Every provider, its state,
  its score and the parts of the score, its recent latency and
  success rate, when it was last checked, the current routing
  choice per capability, and the on-chain health of the four
  subnets. Each search provider also carries a plain words
  coverage field, so the difference between web and social
  search and social search only is visible on the scoreboard
  itself. It reads from memory, so it stays up even when every
  provider behind it is down.

The caller uses one router key. The router holds the per provider
keys on the server side. Callers never touch a subnet, a wallet or
TAO.

## Quick start

    python3 -m venv venv
    ./venv/bin/pip install -r requirements-full.txt
    cp .env.example .env   # fill in the keys you have; all optional
    ./run.sh               # serves on port 8090

Then open http://localhost:8090/ for the demo page, or
http://localhost:8090/v1/status for the scoreboard as JSON.

Provider keys come only from environment variables (or the local
.env file, which is never committed). A provider with no key
configured shows as not_configured on the status endpoint. It is
never probed and never routed to, and the router never pretends it
is healthy.

## How scoring works

Each provider carries a score from 0 to 100, recomputed on every
probe and every real request:

- 50 points: success rate over the last 50 calls (probes plus real
  traffic), scaled.
- 30 points: speed. Full marks at or under the per class target
  latency (chat 1.5 seconds, search 2 seconds, storage 1 second),
  falling to zero at 4 times the target. Chat probes score the
  models call; real chat calls score time to first byte.
- 10 points: freshness. Full marks when the last successful check
  landed within one probe interval, falling to zero at 10
  intervals.
- 10 points: stability. Full marks with no state changes in the
  last hour, minus 2 points per change.

Routing picks the highest scored eligible real provider. Scores
stay exactly as measured, but they never put the simulated
stand-in ahead of a real provider: every eligible real provider
is tried before the stand-in, even when the stand-in scores 100
or answers faster. The score and its parts are printed on the
status endpoint, because trust the router is the product and a
black box score would defeat it.

## Failover and the circuit breaker

- A request that fails with a network error, a timeout, a provider
  5xx or a rejected key is retried once against the next best
  provider in the class. The response carries an X-Served-By header
  naming the provider that actually served it, so failover is
  visible, not magic.
- Inside Chutes, if the requested model errors, the router retries
  once with a named equivalent model taken from the live catalog
  and says so in the X-Model-Fallback header.
- A provider that fails 3 probes in a row leaves rotation for 60
  seconds, then gets one trial probe. Success returns it. Failure
  doubles the wait, up to 15 minutes.
- When everything in a class is down, the router answers 503 in the
  route's normal error shape, naming the providers tried and their
  last known states, with a retry hint taken from the breaker
  timers. It never fabricates an answer.
- Search results are cached for 10 minutes. Stale results are only
  served when the caller opts in with the X-Allow-Stale header, and
  the response is then labelled stale with its age. Chat is never
  cached. Files pass through with no local copy kept.

## Probes

Every 30 seconds, using the cheapest real call each service offers:

- Chutes: GET /v1/models. Free and keyless. Proves the gateway and
  the catalog are alive, and refreshes the model list used for the
  model fallback.
- Fortytwo: GET /v1/models, with the router's key. Fortytwo
  requires a key on every request, the models list included, so
  it is only ever probed when a key is configured.
- Desearch: GET /openapi.json on most cycles (free), and one paid
  one page search on a fixed harmless query every 10 cycles to
  prove the full path. A paid probe never runs without a key.
- Data Universe: every documented call is a billable on demand
  fetch, and the service documents no free or metadata call, so
  its probe is the cheapest real call (one X result on a fixed
  popular keyword) on a slow cadence only, every 10 cycles by
  default. The in between cycles are skipped and record nothing,
  so the score never counts a check that did not happen. A probe
  never runs without a key.
- Hippius: an S3 HeadBucket on the router's own bucket, once
  credentials are configured.

## On-chain health

On a slower cycle (15 minutes by default) the router reads finney
directly, the same pinned block storage read pattern as the Miner
Pay Scanner from track 1 of this hackathon. For subnets 64, 22, 75
and 13 it records the miner count, the active validators, the
emission share and the tempo. A provider whose gateway answers
but whose
subnet shows no miners or no active validators on chain is marked
degraded before it fails outright. If the chain read fails, the
status endpoint says so plainly and shows the last good values with
their block number. Nothing is invented.

One honest note: at the time of writing, every subnet's per block
alpha emission on finney is the same value, so emission share is
currently uniform across subnets and carries little signal. It is
still reported exactly as read.

## The simulated provider, labelled

Storage still has one verified provider, so cross provider
failover inside that class cannot be real yet. Search now has
two real providers, but with different coverage, as described
above. To prove the failover path end to end for storage, and to
keep a last resort behind the real chat providers, the router
ships a simulated chat provider: a local stub that speaks the
OpenAI chat shape. It is labelled as a stand-in in its name, in
every answer it gives, in the X-Simulated response header and on
the status endpoint. It only ever serves when no real chat
provider is available, behind both Chutes and Fortytwo.

## The demo kill switch

POST /v1/admin/break-subnet-64, protected by the admin key in the
ROUTER_ADMIN_KEY environment variable (header X-Admin-Key), takes
Subnet 64 out of rotation. The next chat request visibly fails over
and the scoreboard shows the subnet out of rotation. POST
/v1/admin/providers/chutes/restore brings it back. The same kill
and restore endpoints exist for every provider under
/v1/admin/providers/{id}/. If no admin key is configured, the kill
switch endpoints answer 503 and stay disabled. The demo page at
GET / has the red break button and a restore button, with a field
for the admin key; when the router has no admin key the page says
so instead of pretending the button works.

## Shared miner compatibility check

Subnet Router was tested with TaoShield, an independent tool that
checks whether two Chutes models depend on the same visible miner
identities. The first fallback was tested offline against Subnet
Router commit f26781e with a synthetic catalog, mocked responses
and a historical snapshot. Both TaoShield predictions matched the
router retry behaviour and the X-Model-Fallback header.

> "In three offline checks, Subnet Router's retry behaviour and
> X-Model-Fallback header matched the calls I recorded."
> Zhenyu Zhu, [TaoShield](https://github.com/Shang627/TaoShield)
>
> Offline checks against Subnet Router with synthetic catalogs and
> mocked Chutes responses. Historical snapshot for shared miner
> figures. Live failover and production adoption are outside the
> result.

One tested pair had 100 percent shared miner concentration in the
historical snapshot and was marked blocked. Changing the catalog
order produced a fallback pair with 0 percent shared identity.
The optional GitHub Action trial repeats that check on a test
branch. It is non blocking, needs no provider key and does not
change routing. The trial verdict was blocked at 100 percent
common share on the historical snapshot, with a GLM model pair
suggested on the same evidence.

This is compatibility evidence, not production adoption. It does
not prove live miner overlap today, live failover, physical
independence or that two models would fail together. Shared miner
concentration is one signal to weigh beside cost, quality,
latency and capability.

- TaoShield: https://github.com/Shang627/TaoShield
- Trial pull request: https://github.com/Goodluckigweze/subnet-router/pull/1
- Trial workflow run: https://github.com/Goodluckigweze/subnet-router/actions/runs/52926391204

## Honest limitations

- Chat has two real providers today: Chutes (subnet 64) and
  Fortytwo. Fortytwo is not a Bittensor subnet; it is an OpenAI
  compatible inference API funded from the operator's existing
  platform credits. Search has two real providers, Desearch
  (subnet 22) and Data Universe (subnet 13), but they cover
  different ground (web and social versus social only), so search
  failover is real while the kind of results can change when it
  happens. Storage still has one verified provider, Hippius
  (subnet 75), so cross provider failover inside storage is
  proven with the labelled simulated provider described above,
  not with a second real provider.
- Data Universe is social search only: it fetches X and Reddit
  posts by keyword or username. It has no web index, no
  summary feature and no per call cost in its answers. Its own
  documentation warns that username only queries and narrow or
  low volume keywords can run long or time out, and that wider
  date ranges return more, so the router searches a 7 day window
  and treats a timeout as a failover worthy failure, like any
  other provider failure. No rate limits are stated in the
  operator documentation checked. Its docs offer a free tier
  with 5 dollars of starter credits, and its key creation page
  also asks for credit card details before the key dashboard
  opens, so the free start is not card free.
- Provider keys arrive one at a time. The Fortytwo key is
  delivered and proven live: a real qwen/qwen3.8-27b answer came
  through the public demo link on 10 December 2026. Any provider
  without a key in a given deployment shows as not_configured,
  is never probed or routed to, and its class answers through
  the next real provider or an honest 503. The probes, scoring,
  breaker, cache and chain signal all run for real regardless,
  and the Chutes probe needs no key.
- Desearch accepts result counts of 10, 15 or 20 only (from its own
  published API spec), so the router maps a caller's count to the
  nearest allowed value at or above it.
- Chat streaming is not supported yet. Requests with stream set to
  true get a clear 400 saying so, rather than a wrong answer.
- Whether the providers' terms treat a billing router as resale is
  still to be confirmed with each provider in Phase 1. If needed,
  the product shape becomes bring your own keys, where the router
  holds the user's own provider keys and charges only for the
  routing layer.
- The router's provider calls honor the standard HTTPS_PROXY style
  environment variables when the operator sets them, and go direct
  otherwise.

## Tests

    ./venv/bin/pip install -r requirements-dev.txt
    ./venv/bin/python -m pytest tests/ -q

63 tests cover the scoring function, the circuit breaker, failover
(including the within Chutes model fallback, the blank model
default route, real providers always ranking ahead of the
simulated stand-in and failover between the two search
providers), the Fortytwo adapter and its probe gating without a
key, the Data Universe adapter (X and Reddit
normalisation, its minimal paid probe, and partial failure when
one platform is down), the search cache and stale opt in, the 503
shape, not_configured handling, the kill switch, the chain
read against a fake chain, subnet 13 included, and the demo page
(GET / serves the page with scoreboard, chat, search, file and
kill switch elements, GET /v1 keeps the JSON service
description, and GET /v1/chat/models lists the live catalog).
Tests use recorded or fixture provider responses and never make
live paid calls. See tests/fixtures/README.md for where each
fixture came from.

## Layout

- router/app.py: the FastAPI service and routes
- router/static/index.html: the demo page, plain HTML, CSS and
  JavaScript, no build step
- router/providers.py: the provider adapters plus the simulated
  stand-in
- router/core.py: per provider state, routing and the status model
- router/scoring.py: the score as a pure, unit tested function
- router/breaker.py: the circuit breaker
- router/cache.py: the search cache
- router/chain.py: the on-chain health read
- router/config.py: settings from environment variables
- DESIGN.md: the design and feasibility record this was built from

## Hosted demo

The demo also runs on Vercel as a serverless FastAPI app, with the
function duration raised to the 300 second Hobby ceiling and a
270 second total request deadline inside the router, so sequential
failover finishes inside the platform limit or answers with the
router deadline error shape instead of being cut off mid flight.

Background probe and chain loops do not run inside Vercel. In
their place, free probes run on demand: a status or models request
runs them at most once per 60 seconds per instance, single flight.
The Chutes catalog and the Desearch openapi check are free and
keyless, so the live model list can show even while Chutes chat
stays not_configured for lack of a key, and the payload says so.
Paid probes never run on demand. Data Universe, whose every probe
call is billable, is never probed on demand at all.

Chain health comes from a scheduled snapshot. A GitHub Actions
workflow reads finney every 15 minutes with no keys and no paid
calls and commits router/chain_snapshot.json. The hosted demo
serves it with its block number and age, labels it stale after
30 minutes, and only trusts the collapsed subnet signal from a
read under an hour old. GitHub may delay scheduled runs, and the
age label makes that visible instead of hiding it.

Provider state is held in memory per instance and resets when an
instance is replaced. Scores, breaker state, kill switch flags and
the search cache can differ between concurrent instances. The kill
switch is per instance, not global, until state is shared, and the
status payload and demo page say so. File uploads are limited to
4.5 MB, the Vercel Hobby request body ceiling, enforced by the
router with a clean 413 and stated on the demo page.

The simulated provider works with no provider keys configured.
Providers with no key show as not configured and are never routed
to. The Codespace demo remains a backup with the full background
loops, and its start hook installs requirements-full.txt so the
chain loop has its reader. Local full runs use
requirements-full.txt. The web demo uses the lighter
requirements.txt.

## Network status banner

The status payload and demo page now carry a network signal
from one cached finney head read. It tells callers whether the
chain underneath looks live or unreadable, so a chain halt is
not mistaken for a provider failure. Routing is untouched:
providers serve or fail on their own probes. Disable the banner
with ROUTER_NETWORK_STATUS=0.

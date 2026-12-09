# Subnet Router: design and feasibility

Track: Build with Subnets, 2026 Bittensor Global Hackathon.
Status: feasibility checked on 2026-12-09 against primary sources and live endpoints. Nothing built yet.
Working name: Subnet Router (a reliability layer in front of live Bittensor subnet services).

## The problem, in plain words

Bittensor has over a hundred subnets, and a growing number of them sell a usable service to the outside world: AI chat and image models, web search, file storage, and more. Each one is a separate company-like operation with its own website, its own API shape, its own keys, its own pricing, and its own uptime. A developer who wants to build on Bittensor today has to find these services one by one, sign up to each one, learn each API, and then carry all the risk personally: if the one service they wired in goes down, slows down, or shuts down, their app breaks and there is no fallback.

That risk is not theoretical. During this feasibility check, two well known subnet services failed it for exactly this reason: one has retired its public inference API (the old address answers "410 Gone"), and another has announced on its own documentation that its public API closes on 1 January 2027, with new developer keys already closed. A builder who integrated either one is now migrating under pressure.

The router fixes that. A developer calls one endpoint, with one key, in one well known format. The router knows which subnets offer the service being asked for, keeps score of which ones are up, fast and answering correctly right now, sends the request to the best one, and if that one fails mid-flight, quietly sends it to the next one. The caller sees one steady service. The subnets still get the traffic and the payment; the router is a front door, not a replacement.

## Feasibility verdict

The 3 subnet bar for the track bonus is met, but only just, and only in a specific shape.

Three subnets passed a hard test on 2026-12-09: a third party can call the service today, without registering as a miner or validator and without staking TAO, verified from the operator's own documentation plus a live call to the real endpoint. They are one inference service, one search service and one storage service (details and evidence below). So the honest product is a capability router: one endpoint per kind of job (chat, search, store), routing and failing over inside and across a small set of verified subnet providers, with the scoring and health layer shared by all of them.

The original shape, several interchangeable chat providers behind one chat endpoint, did not survive verification. Only one chat provider passed. The candidates that failed, and why, are listed below because that list is itself the strongest evidence that this product needs to exist.

## Verified subnet set (checked 2026-12-09)

### 1. Subnet 64, Chutes (Rayon Labs): AI inference

What it does: serverless inference for open source AI models. Chat completions, image generation and embeddings through an OpenAI compatible API. Miners on subnet 64 supply the GPUs.

Access: base URL https://llm.chutes.ai/v1. Chat and image calls need a Chutes API key (prefix cpk_) in the Authorization header. The model catalog at GET https://llm.chutes.ai/v1/models needs no key at all.

Key, payment, TAO: a free account on chutes.ai gives the key. Usage is pay per token in US dollars, topped up by card (their starter guide lists 25 plus payment methods, crypto among them). A Bittensor wallet is explicitly optional in their own guide. No staking, no miner or validator registration.

Evidence checked: Chutes' own starter guide and FAQ at chutes.ai/docs (account, key, base URL, wallet optional, pay per token). Live calls from this machine on 2026-12-09: GET /v1/models returned HTTP 200 with no key, 27 models listed with per model USD and TAO prices (DeepSeek, Qwen, GLM, Gemma and others, most flagged as running in trusted execution environments). POST /v1/chat/completions without a key returned HTTP 401 with an auth error, which confirms the paid path is live and gated, not dead.

### 2. Subnet 22, Desearch: web and social search

What it does: live web search, page extraction, and search across X and other social platforms, over an index built by subnet 22 miners. One REST API.

Access: base URL https://api.desearch.ai. Every call needs an API key from the Desearch Console in the Authorization header. Main routes: POST /search (ranked web results, optional AI summary), GET /web (SERP search), GET /web/extract (clean page text), GET /twitter (X posts).

Key, payment, TAO: key from a Console account. Their own pricing page publishes plain US dollar rates (search 0.30 USD per 1,000 results, a default search costs 0.003 USD, no results is free) and card top-up. TAO and Bittensor gamma top-ups exist as options, not requirements. No staking, no registration on the subnet.

Evidence checked: Desearch's own documentation at desearch.ai/docs (API overview, endpoint list, authentication, and the pricing and billing page with per request cost fields). Live calls on 2026-12-09: GET https://api.desearch.ai/openapi.json returned HTTP 200 and the full 746 KB OpenAPI 3.1 specification. GET /web without a key returned HTTP 401 Unauthorized, endpoint live and gated as documented.

### 3. Subnet 75, Hippius: object storage

What it does: S3 compatible object storage on a distributed network of storage miners (459 plus nodes by their own count). Anything that works with Amazon S3 works with it by changing the endpoint and keys.

Access: endpoint https://s3.hippius.com, region "decentralized", path style addressing, standard S3 operations (buckets, put, get, head, list, multipart). Credentials are a master token created in their console.

Key, payment, TAO: account at console.hippius.com (Google or GitHub sign in), then create the S3 master token. Paid storage by their published pricing; gamma top-up exists as an option, not a requirement. No staking, no miner or validator registration.

Evidence checked: Hippius's own blog post on hippius.com (S3 drop-in replacement, get started steps, supported operations, rate limit of 100 requests per minute per account) and their documentation index at docs.hippius.com (endpoint, region, key format hip_). Live call on 2026-12-09: an unauthenticated ListBuckets request to https://s3.hippius.com/ returned a proper S3 XML AccessDenied error with HTTP 403, which is exactly what a live S3 gateway answers without credentials.

### Candidates that failed verification (checked 2026-12-09)

Subnet 4, Targon. Was a well known OpenAI compatible inference API at api.targon.com. Live check: /v1/models and /v1/chat/completions both return HTTP 410 Gone, with and without a key. The company's current site and documentation describe a GPU cloud (virtual machines, bare metal, sandboxes) with no per request inference API. Verdict: the subnet service pivoted away from callable inference. Excluded.

Subnet 34, BitMind. AI generated media detection API at api.bitmind.ai. The endpoint is still live (an unauthenticated call returns HTTP 401 "API key is required"), but BitMind's own documentation announces the public Detection API retires on 1 January 2027, new developer keys and paid plans are already closed, and renewals are off. The hackathon submission window opens 10 January 2027, after the shutdown. Verdict: unusable for this project. Excluded, and kept as exhibit A in the pitch: this is the failure mode the router protects builders from.

Subnet 1, Apex (Macrocosmos). The operator publishes a Python SDK on PyPI whose ApexClient takes an API key and offers chat completions. But their own subnet 1 API documentation describes the public inference endpoint (called FIRE) as under construction, the SDK API page no longer exists on docs.macrocosmos.ai, and probes of api.macrocosmos.ai returned HTTP 404. Verdict: not verified as callable today. Revisit in the build phase; one working call with a real key would settle it.

Subnet 47, Condenses.ai. Text compression API; documentation at docs.condenses.ai names the production server api.condenses.ai. Live check: the API host did not answer at all on 2026-12-09 (connection failure on repeated tries), and the docs copy available is from September 2026. Verdict: not verified live. Excluded.

Subnet 5, OpenKaito. Embedding and search subnet. Their own GitHub repository shows access runs through an API server that a validator hosts themselves, configured with that validator's wallet and API keys. No public hosted gateway was found. Verdict: fails the "callable by a third party without registering" test. Excluded.

Subnet 32, It's AI. AI text detection. Their README lists an API and a Python SDK among their products, but no public endpoint address or self serve developer key flow appears in their primary material; the public face is a consumer web app. Verdict: not verified to the standard used here. Excluded for now.

Subnet 120, Affine. A model competition subnet. It has no consumer API of its own; its winning models are deployed onto Chutes (subnet 64) for public inference. It adds no independent route, but it is a good story inside the demo: some models in the Chutes catalog exist because another subnet produced them.

Prior art, stated honestly: at least one third party (OpenTau, opentau.ai) already markets a cross subnet API, and a community registry (metagraphed) already maps subnet APIs and probes their health every 15 minutes. Neither removes the need for this entry, but they shape it: the router must win on being open source and self hostable, on published scoring anyone can audit, on real failover proven live in the demo, and on the on-chain health signal described below, which neither of them leads with.

## Router design

### Shape

One small service (Python, FastAPI) exposing three OpenAI flavoured routes plus one status route:

- POST /v1/chat/completions: OpenAI compatible chat. Routed to Chutes today. The request keeps the caller's model name where the provider has it; a model map translates names when a future second chat provider joins.
- POST /v1/search: one search request shape (query, count, optional summary). Routed to Desearch today, normalised from its /search route.
- PUT and GET /v1/files/{name}: store and fetch a file. Routed to Hippius over its S3 API (boto3), so the caller never sees S3.
- GET /v1/status: the public scoreboard. Every provider, its state (healthy, degraded, down), its recent latency, its success rate, when it was last checked, and the current routing choice per capability. This page is the demo's centre of gravity.

The caller uses one router key. The router holds the per provider keys server side. Callers never touch a subnet, a wallet, or TAO.

### Health checking

Two signals, because each catches failures the other misses.

Off-chain probes, every 30 seconds per provider, using the cheapest real call each service offers: for Chutes, GET /v1/models (free, no key, proves the gateway and catalog are alive); for Desearch, a one result search on a fixed harmless query every few minutes (costs a fraction of a cent and proves the full path, with cheap openapi.json fetches in between); for Hippius, an S3 HeadBucket on the router's own bucket. Probe results record latency and success into a rolling window.

On-chain health, refreshed on the same cycle as the Miner Pay Scanner data (see Reuse): is the subnet itself alive and worth routing to? Miner count, active validators, emission share and tempo read straight from finney. A provider whose gateway answers but whose subnet has collapsed on chain gets marked degraded before it fails outright. This is the signal no generic API gateway has, and it is already built.

### Scoring

Each provider in a capability class carries a score from 0 to 100, recomputed on every probe and every real request:

- 50 points: success rate over the last 50 calls (probes plus real traffic), scaled.
- 30 points: speed, full marks at or under a per class target latency (chat 1.5 s to first token is unrealistic to probe cheaply, so chat probes score the models call; real chat calls score time to first byte), falling to zero at 4 times the target.
- 20 points: freshness and stability, full marks when the last probe passed within its interval, docked for flapping (state changes in the last hour).

Routing picks the highest scored healthy provider. Scores and the reasons behind them are shown on the status page in plain words, because "trust the router" is the product, and a black box score would defeat it.

### Failover

- A request that fails with a network error, a timeout, or a provider 5xx is retried once against the next best provider in the class, if one exists, before the caller sees anything. The caller response carries a small header naming the provider that actually served it, so failover is visible, not magic.
- A provider that fails 3 probes in a row is marked down and leaves rotation for 60 seconds, then gets one trial probe; success returns it, failure doubles the wait up to 15 minutes (a simple circuit breaker).
- Honest limit, stated in the demo and the README: today each capability class has one verified provider, so cross provider failover inside a class is proven with a simulated second provider (a local stub that speaks the same API shape, clearly labelled as a stand-in) and becomes real the day a second provider in a class passes verification. Within Chutes, failover is already real at the model level: if the requested model errors, the router can fall back to a named equivalent model and says so in the response header.

### Caching

- Search results cached for 10 minutes keyed on the normalised query; news style queries marked fresh by the caller skip the cache. This cuts Desearch cost and makes repeat demo queries instant.
- Chat is never cached (answers differ, and caching chat would be dishonest in a reliability demo), except the health probe path.
- Files are pass through, no local copy kept after the response completes.
- The status page reads from memory, never from the providers, so it stays up even when everything behind it is down.

### When everything is down

The router answers with a clear 503 in the same shape as the route's normal errors, naming which providers were tried and their last known states, plus a retry-after hint taken from the circuit breaker timers. It never fabricates an answer, never silently serves stale search results as if fresh (stale cache may be served only when the caller opted in with a header, and the response is labelled stale with its age). The status page keeps working and shows the outage plainly. For the demo, this is a feature: killing every provider produces a judge visible, honest failure instead of a hang.

## Demo shape (what a judge clicks)

A single static page (same build discipline as the Miner Pay Scanner app) backed by the live router:

1. A chat box. The judge asks anything; the answer streams back with a badge naming the subnet that served it (Subnet 64, Chutes) and its latency.
2. A search box. Results arrive with sources, a badge naming Subnet 22, and the per request cost in dollars, which Desearch itself reports.
3. A file drop. The file lands in Hippius storage (Subnet 75) and the page shows the S3 proof: bucket, key, size, and a fetch back that returns the same bytes.
4. The scoreboard strip across the top: all three subnets with live state, score and latency, refreshing as probes land.
5. The red button: "Break Subnet 64". It flips the router's kill switch for Chutes. The next chat request visibly fails over to the fallback path, the scoreboard shows the subnet draining out of rotation, and turning it back on shows it rejoin after a passing probe. This one interaction teaches the whole product in ten seconds.
6. A short "why this exists" panel using the two verified failures found in feasibility: a subnet API that now answers 410 Gone, and one closing on 1 January 2027 with new keys already shut. Both checked live, both citable.

## Reuse from Track 1 (Miner Pay Scanner)

- The chain reading layer: minerpay/pull.py (chunked metagraph pulls pinned to one block) and the finney connection setup carry over directly for the on-chain health signal. Same isolated venv pattern and the same pinned bittensor version (11.3.8) avoid dependency surprises.
- The refresh discipline: pinned block snapshots, tests gating publication, and the 6 hourly scheduled refresh pattern from refresh.py and its cron job become the router's provider registry refresh (re-probing the public catalogs, for example the Chutes model list, and re-reading subnet health).
- The verdict pattern: minerpay/verdict.py's pure function traffic light rule is the template for the provider score: a pure function, unit tested, with the rule stated once and shown to the user.
- The app discipline: plain static page, no build step, every number on screen taken from a data file or a live status call, honest limitations written in the README rather than discovered by judges.
- The writing rules: plain human punctuation throughout, no decorative dashes, in the README, the app copy and the submission text.

## Build phases and honest effort

Phase 1, accounts and keys (half a day, mostly waiting): create the Chutes, Desearch and Hippius accounts, mint keys, small top-ups (Chutes pay per token and Desearch per call are cents at demo scale; Hippius storage pricing to confirm at signup). Make one real paid call to each provider by hand and record the exact request and response shapes. This phase settles most of the ASSUMED list below and cannot be skipped or faked.

Phase 2, router core (2 to 3 days): FastAPI service, provider adapters for the three services, probe loop, scoring as a pure tested function, circuit breaker, search cache, status endpoint. Unit tests for scoring and failover using recorded provider responses, so tests never spend money.

Phase 3, demo page (1 to 2 days): the static page with chat, search, file drop, scoreboard and the kill switch, wired to the router.

Phase 4, hardening and submission pack (1 to 2 days): a day of soak probing to get real uptime numbers for the deck, README with the honest limitations, demo video under 3 minutes, slide deck with the business sketch (router takes a small margin over provider prices, or a flat developer subscription; the providers keep their own billing relationship via pass through keys as the alternative model).

Total: about 5 to 8 working days, comfortably inside the window before the 10 to 12 January submission dates, with Track 1 already shipped.

## Open risks, labelled

ASSUMED: that a fresh Chutes account can make paid chat calls after a small card top-up with no extra review or wait. Their guide says the flow is signup, key, top up, call. What would settle it: Phase 1, one real paid chat call.

ASSUMED: that Desearch gives a new Console account enough starting credit, or a small enough minimum top-up, for demo scale testing. Their pricing page gives per call rates but the material checked does not state signup credit or a minimum top-up; a third party integration page mentioned signup credit, which is not verification. What would settle it: Phase 1 signup and one paid search.

ASSUMED: that Hippius has a free tier or a small minimum spend that fits demo scale (a few small files). Their blog points to a pricing page that was not read in this pass. What would settle it: read hippius.com/pricing and the Phase 1 signup.

ASSUMED: that the three providers' terms allow a routing layer in front of them. Nothing in the documents checked forbids building an application on the APIs, which is their normal use, but resale style terms were not read in full (one third party page noted Desearch requires authorization to resell its service; a router that bills its own users could count as resale). What would settle it: read each provider's terms of service in Phase 1, and if needed shape the product as bring your own keys, where the router holds the user's own provider keys and charges only for the routing layer.

ASSUMED: that Chutes model names and availability stay stable enough across the judging window for the demo script. The catalog is live and changes as miners come and go. What would settle it: the router already reads the catalog at runtime; the demo should pick models from the live list, never a hard coded name.

ASSUMED: that judges will credit the 3 subnet bonus for three subnets in three different capability classes, rather than expecting three interchangeable providers of one service. The track text asks for building with subnets and gives bonus points for using 3 or more; three genuinely integrated subnet services is a fair reading, but it is the organiser's call. What would settle it: the hackathon's own rules page and, if a channel exists, one question to the organisers before the build starts.

Risk, not assumption: prior art exists (a cross subnet API is already marketed by a third party, and a community registry already probes subnet API health). The entry must lead with what those do not do: open source, self hostable, published scoring, an on-chain health signal, and a live failover demonstration. If the build cannot make that difference obvious in the first minute of the demo, the innovation score will suffer.

Risk, not assumption: provider keys and balances are a single point of failure for the demo. Mitigation is cheap: keys created in Phase 1, balances checked in the soak day of Phase 4, and the status page shows balance warnings for the router's own accounts where the provider exposes them.

## Bottom line

Feasible, with the shape corrected by evidence. Three subnets are verified callable today with no wallet, no staking and no subnet registration: Chutes (subnet 64, inference), Desearch (subnet 22, search) and Hippius (subnet 75, storage). The router is a capability router with a shared health, scoring and failover layer, an on-chain health signal reused from Track 1, and a demo built around a kill switch that proves failover live. The two dead ends found on the way (subnet 4's retired API, subnet 34's announced shutdown) are not wasted work: they are the opening slide.

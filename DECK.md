# Subnet Router: submission deck

Track: Build with Subnets, 2026 Bittensor Global Hackathon.
One idea per slide. Speaker notes are the short version of the
demo script in DEMO_SCRIPT.md.

## Slide 1: Title

Subnet Router. One front door for Bittensor subnet services,
with failover built in.

Notes: Built by a solo student builder. Live demo link and public
repo on the last slide.

## Slide 2: The problem

Subnets sell real services: inference, search, storage. Each one
is its own API, its own keys, its own uptime. Build on one and
you carry all the risk alone. This is not theory. One well known
subnet inference API now answers 410 Gone, and another subnet
service has announced its public API closes on 1 January 2027
with new developer keys already shut.

Notes: When a subnet service dies, every app built on it breaks
the same day. There is no fallback layer today.

## Slide 3: The product

One endpoint, one key, one well known format. The router scores
every provider behind it on success rate, speed, freshness and
stability, sends each request to the best one, and if that one
fails mid flight, quietly retries the next. The caller sees one
steady service. The subnets still get the traffic and the
payment. The router is a front door, not a replacement.

Notes: Callers never touch a subnet, a wallet or TAO.

## Slide 4: What is live today

Chat: Chutes (subnet 64) and Fortytwo, scored against each
other on every request. Fortytwo is named honestly in the README
as a non subnet inference API funded from existing platform
credits, so chat failover is real with no new spend. A real
answer from qwen/qwen3.8-27b was proven through the public demo
link on 10 December 2026.

Search: Desearch (subnet 22, web and social) and Data Universe
(subnet 13, social only), normalised into one shape, with the
coverage difference printed on the scoreboard.

Storage: Hippius (subnet 75) over its S3 API. One verified
provider so far, and the README says so plainly.

## Slide 5: How routing decides

Every provider carries a public score from 0 to 100: 50 points
success rate over the last 50 calls, 30 speed against a per
class target, 10 freshness, 10 stability. Probes run every 30
seconds using the cheapest real call each service offers. A
provider that fails 3 probes in a row leaves rotation for 60
seconds, then earns its way back with one trial probe. Scores
order real providers against each other, but they never put the
simulated stand-in ahead of a real provider, even on a tie or a
faster local answer. The score and its parts are printed on the
status endpoint, because trust the router is the product and a
black box score would defeat it.

## Slide 6: Failover you can see

Failures retry once against the next best provider. Every
response carries an X-Served-By header naming who actually
served it, so failover is visible, not magic. Inside Chutes, a
model error retries once with a named equivalent from the live
catalog, declared in an X-Model-Fallback header. A caller who
names no model still reaches a real provider: each provider
supplies its own default for its attempt, declared in an
X-Model-Default header. When everything in a class is down, the
router answers an honest 503 naming who was tried. It never
fabricates an answer.

## Slide 7: On chain health

On a slower cycle the router reads finney directly, the same
pinned block storage read pattern as the Miner Pay Scanner from
track 1 of this hackathon. For subnets 64, 22, 75 and 13 it
records miner count, active validators, emission share and
tempo. A gateway that answers while its subnet shows no miners
or no active validators is marked degraded before it fails
outright. If the chain read fails, the status page says so and
shows the last good values with their block number.

## Slide 8: Honesty as a feature

A provider with no key shows as not_configured. It is never
probed, never routed to, and never dressed up as healthy. The
one simulated provider is labelled as a stand-in in its name, in
every answer, in a response header and on the status page, and
it only serves when no real chat provider is available. Search
coverage differences are printed, not hidden. Limitations live
in the README, not in a footnote nobody reads.

## Slide 9: Proof

63 automated tests cover scoring, the circuit breaker, failover
between providers, the within Chutes model fallback, the blank
model default route, real providers always ranking ahead of the
simulated stand-in, search normalisation and cache rules, the
503 shape, the kill switch, the chain read against a fake chain
and the demo page. Tests use recorded fixtures and never make
live paid calls. The demo page carries a red Break Subnet 64
button so a judge can watch failover happen instead of taking
our word for it.

## Slide 10: Why this wins

The hackathon asks builders to build with subnets. Subnet Router
is the layer that makes building with subnets safe for everyone
else. It turns four separate services with four separate failure
modes into one dependable product, it pays the subnets their
traffic, and every claim it makes about itself is printed on its
own scoreboard where a judge can check it live.

## Slide 11: Links

Live demo: the Codespaces public link on port 8090, kept awake
through judging.
Repo: github.com/Goodluckigweze/subnet-router
Design record: DESIGN.md in the repo.
Track 1 companion: Miner Pay Scanner, already submitted.

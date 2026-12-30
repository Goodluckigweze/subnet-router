# HackQuest submission pack: Subnet Router

Track: Track 2, Developer Tools and Infrastructure, 2026
Bittensor Global Hackathon.
Paste each block into the matching form field. Check the live
link still loads before pressing submit.

## Title

Subnet Router: one front door for Bittensor subnet services, with failover built in

## Short description

Bittensor subnets sell real services: inference, search and
storage. Each one is its own API with its own keys and its own
uptime, so a developer who builds on one carries all the risk
alone. Subnet Router is the reliability layer in front of them.
One endpoint, one key, one well known format. The router probes
every provider every 30 seconds, scores each one in public on
success rate, speed, freshness and stability, sends each request
to the best one, and if that one fails mid flight, quietly
retries the next. The caller sees one steady service. The
subnets still get the traffic and the payment. Callers never
touch a subnet, a wallet or TAO.

## What is live today

Chat runs through Chutes on subnet 64 and Fortytwo, scored
against each other on every request. Fortytwo is named honestly
as a non subnet inference API funded from existing platform
credits, so chat failover is real with no new spend. A caller who
names no model still reaches a real provider: each provider
supplies its own default model for its attempt, declared in a
response header. A real answer from qwen/qwen3.8-27b through the
public demo link was proven on 10 December 2026.

Search runs through Desearch on subnet 22 and Data Universe on
subnet 13, normalised into one shape, with the coverage
difference printed on the scoreboard: Desearch covers web and
social search, Data Universe is social only.

Storage runs through Hippius on subnet 75 over its S3 API. One
verified provider so far, and the README says so plainly.

On a slower cycle the router also reads finney directly and
records miner count, active validators, emission share and tempo
for subnets 64, 22, 75 and 13. A gateway that answers while its
subnet shows no miners or no active validators is marked
degraded before it fails outright.

## Why it matters

This is not theory. One well known subnet inference API now
answers 410 Gone, and another subnet service has announced its
public API closes on 1 January 2027 with new developer keys
already shut. When a subnet service dies, every app built on it
breaks the same day. There is no fallback layer today. Subnet
Router is that layer: it turns separate services with separate
failure modes into one dependable product, and every claim it
makes about itself is printed on its own public scoreboard where
a judge can check it live. The demo page even carries a red
Break Subnet 64 button, so failover can be watched instead of
taken on trust.

## Honest limitations

A provider with no key in a deployment shows as not configured.
It is never probed, never routed to and never dressed up as
healthy. In the current public deployment only Fortytwo has a
key configured, so Chutes, Desearch, Data Universe and Hippius
show as not configured on the scoreboard and chat is served by
Fortytwo. The probes, scoring, circuit breaker, cache and chain
signal all run for real regardless.

Storage has one verified provider, so cross provider failover
inside that class cannot be real yet. Search failover is real
but can change the kind of results, because the two search
providers cover different ground. The one simulated chat
provider is a local stand-in, labelled in its name, in every
answer it gives, in a response header and on the status page.
Scores never put it ahead of a real provider, even on a tie or a
faster local answer. It only serves when no real chat provider
is available. When everything in a class is down, the router
answers an honest 503 naming who was tried. It never fabricates
an answer.

Chat streaming is not supported yet and says so with a clear
400. Whether each provider's terms treat a billing router as
resale is still to be confirmed; if needed, the product shape
becomes bring your own keys.

## Tech

Python and FastAPI, plain HTML, CSS and JavaScript for the demo
page with no build step. 63 automated tests cover scoring, the
circuit breaker, failover between providers, the within Chutes
model fallback, the blank model default route, real providers
always ranking ahead of the simulated stand-in, search
normalisation and cache rules, the 503 shape, the kill switch,
the chain read against a fake chain and the demo page. Tests use
recorded fixtures and never make live paid calls.

## Links

Live demo: https://subnet-router.vercel.app
Scoreboard JSON: https://subnet-router.vercel.app/v1/status
Backup demo: https://silver-capybara-gwwg76v94v9c9p95-8090.app.github.dev
Repo: https://github.com/Goodluckigweze/subnet-router
Demo video: attach demo_final.mp4 from this folder, or paste
the uploaded video link here before submitting.
Track 1 companion: Miner Pay Scanner, already submitted.

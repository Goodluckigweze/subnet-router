# Subnet Router: demo script

Target length: about 3 minutes. Voiceover throughout. One clean
take is the goal; every step below was chosen so nothing on
screen depends on luck.

## Before recording (preflight, off camera)

1. Push the batch commit, restart the Codespace, flip port 8090
   to Public. Open the public link and confirm the demo page
   loads.
2. Open /v1/status and note which providers show configured and
   healthy. The script below assumes Fortytwo is healthy, which
   was proven live on 10 December 2026. If Chutes also shows
   configured, the failover beat plays exactly as written. If
   Chutes shows not_configured, use the alternate line marked
   with a star.
3. Wait for at least two probe cycles (about a minute) so the
   scoreboard shows fresh scores, not a cold start.
4. Type the admin key into the demo page field before recording
   so the Break Subnet 64 button works first click. Never show
   the key value on screen; paste it, do not type it slowly.
5. Have the chat question ready to paste: "In two sentences,
   why does an app need a fallback when it depends on one API?"

## The take

0:00 to 0:20, the problem. Screen: demo page, scoreboard strip
visible.

Voiceover: "Bittensor subnets sell real services: inference,
search, storage. But each one is its own API with its own
uptime, and when one dies, every app built on it breaks the same
day. That has already happened to subnet services this year.
Subnet Router is the missing front door."

0:20 to 0:50, the scoreboard. Screen: scroll the scoreboard,
then open /v1/status briefly.

Voiceover: "Behind this one endpoint sit Chutes on subnet 64 and
Fortytwo for chat, Desearch on subnet 22 and Data Universe on
subnet 13 for search, and Hippius on subnet 75 for storage.
Every provider is probed every 30 seconds and scored in public:
success rate, speed, freshness, stability. Nothing here is a
black box. A provider with no key says not configured, in plain
words, instead of pretending to be healthy."

0:50 to 1:30, a live answer. Screen: paste the chat question,
leave the model field blank, send. Show the answer and the
served by line.

Voiceover: "One call, OpenAI format, and I am not even naming a
model. The router picks the best scored real provider, supplies
that provider's own default model, and tells me exactly who served
the answer and which model it used. That is a real answer from a
real provider, through one key, with no wallet and no TAO on my
side."

1:30 to 2:20, break it live. Screen: click Break Subnet 64.
Show the scoreboard marking subnet 64 out of rotation. Send the
same chat question again. Show the answer arriving from the
other provider.

Voiceover: "Now the part most demos skip. I am taking subnet 64
out of rotation, live. Watch the scoreboard. Same question
again, and the answer still arrives, served by the next best
provider. The caller changed nothing. That is the whole product:
when a subnet service fails, your app does not."

Star alternate line if Chutes is not configured: "Subnet 64 has
no key in this deployment, so the scoreboard already shows it
out of rotation and chat is served by Fortytwo. The break button
proves the same path the circuit breaker takes on its own after
three failed probes."

2:20 to 2:45, restore and honesty. Screen: click Restore
Subnet 64. Show it returning. Brief shot of the why this exists
panel.

Voiceover: "Restore it, and it earns its way back through the
same probes. And where the router cannot be real yet, it says
so: storage has one verified provider today, search failover can
change the kind of results, and the one simulated stand-in is
labelled everywhere it appears and only answers when no real
provider can. It never fabricates an answer."

2:45 to 3:00, close. Screen: demo page top, scoreboard green.

Voiceover: "Subnet Router. One front door for subnet services,
failover built in, and every claim printed on its own scoreboard
where you can check it. The link is live. Break it yourself."

## If something misbehaves on camera

- Slow first answer: keep talking over the scoreboard beat; the
  script has slack built in before the chat send.
- Chat error: do not cut. Read the error shape aloud; an honest
  503 naming who was tried is itself a designed behaviour, then
  send once more.
- Scoreboard stale: wait one probe cycle on camera and say the
  probes run every 30 seconds. It proves the claim.

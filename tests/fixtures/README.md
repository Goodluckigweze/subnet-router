# Test fixtures and where each one came from

Tests never make live calls and never spend money. These fixtures
stand in for provider responses.

- chutes_models.json: recorded live on 2026-12-09 from the free,
  keyless GET https://llm.chutes.ai/v1/models endpoint, trimmed to
  the first 3 of 27 models.
- chutes_chat_completion.json: built to the OpenAI chat completion
  shape that Chutes implements. A recorded real response needs a
  paid API key, which the tests must never use, so this one is
  constructed, not recorded.
- fortytwo_models.json: built from the model list shape in
  Fortytwo's own published API documentation (entries carry id,
  object, created and owned_by, and the example model id is the
  one their docs use). Fortytwo requires an API key even for the
  models list, so this one is constructed, not recorded.
- fortytwo_chat_completion.json: built to the OpenAI chat
  completion shape that Fortytwo implements. A recorded real
  response needs a paid API key, which the tests must never use,
  so this one is constructed, not recorded.
- desearch_search_response.json: built from the SearchResponse
  schema in Desearch's own published OpenAPI specification
  (GET https://api.desearch.ai/openapi.json, fetched 2026-12-09).
  A recorded real response needs a paid API key, so this one is
  constructed from the schema, not recorded.
- datauniverse_x_response.json and
  datauniverse_reddit_response.json: built from Macrocosmos'
  published Sn13Service protobuf definition (package sn13.v1,
  OnDemandData returns status, data and meta) and the subnet's
  published output models: the nested X post shape (text,
  datetime, uri, user and tweet objects) and the Reddit post
  shape (url, communityName, body, createdAt, dataType, title).
  The X fixture also carries one item in the older flat post
  shape, which the adapter maps as a fallback. A recorded real
  response needs a paid MC_API key, which no one created for
  this project, so these are constructed from the published
  shapes, not recorded.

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

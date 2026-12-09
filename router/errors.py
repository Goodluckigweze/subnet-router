"""Provider failure types shared by the adapters and the routes.

kind values:
  network          connection failed before any answer
  timeout          no answer inside the timeout
  server           provider answered 5xx
  auth             provider answered 401 or 403 (our key is rejected)
  model            the requested model is not available on the provider
  client           provider answered another 4xx (caller's request is
                   at fault, so failover would not help)
  not_configured   the provider has no key configured on this router
"""

FAILOVER_KINDS = {"network", "timeout", "server", "auth", "model"}


class ProviderError(Exception):
    def __init__(self, kind, message, status=None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.status = status

    @property
    def failover_worthy(self):
        return self.kind in FAILOVER_KINDS

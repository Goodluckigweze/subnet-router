"""Vercel entrypoint.

Serverless requests serve the demo and API. Background probe and
chain loops do not run inside Vercel. Provider state is held in
memory per instance and resets when an instance is replaced.
The simulated provider works with no provider keys configured.
"""
import os

os.environ.setdefault("ROUTER_BACKGROUND", "0")

from router.app import app

__all__ = ["app"]

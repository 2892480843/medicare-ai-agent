"""Factory selecting between live KnowsClient and MockKnowsClient.

Mode is taken from settings.knows_mode (loaded from .env by pydantic-settings):
  - "live" (default): real KnowS Evidence Search API
  - "mock": canned fixtures for the 5 demo cases (offline development)
"""
from app.config import settings
from app.core.logger import logger


def make_knows_client():
    mode = (settings.knows_mode or "live").lower()
    if mode == "mock":
        from .mock_client import MockKnowsClient
        return MockKnowsClient()
    logger.info(f"KnowS mode={mode} — connecting to live API")
    from .client import KnowsClient
    return KnowsClient()

import logging
import sys

from app.config import settings

logger = logging.getLogger("evidence_sentinel")


def setup_logging():
    if logger.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    )
    logger.addHandler(handler)
    logger.setLevel(settings.log_level)
    logger.propagate = False

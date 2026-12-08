import asyncio
import logging
import sys

from config import settings
from modules.core.orchestrator import Orchestrator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)-40s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger(__name__)


async def main():
    logger.info("=" * 60)
    logger.info("🤖 Telegram Quality Analyzer")
    logger.info("Сборщик корпоративных переписок с анализом качества")
    logger.info("Google Gemini + Telegram + PostgreSQL + SQLAlchemy")
    logger.info("=" * 60)

    orchestrator = Orchestrator(settings)
    await orchestrator.run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("🛑 Остановка по Ctrl+C")
    except Exception as e:
        logger.critical(f"Критическая ошибка: {e}", exc_info=True)
        sys.exit(1)
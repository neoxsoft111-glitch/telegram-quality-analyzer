"""Оркестратор — соединяет все модули."""

import asyncio
import logging
import signal
import sys

from modules.database.repository import DatabaseRepository
from modules.telegram_collector.collector import CollectorBot
from modules.telegram_admin.admin_bot import AdminBot
from modules.quality_analyzer.analyzer import QualityAnalyzer

logger = logging.getLogger(__name__)


class Orchestrator:
    """Главный оркестратор приложения."""

    def __init__(self, config):
        self.config = config

        self.db = DatabaseRepository(config.database_url)
        self.collector = CollectorBot(config.collector_bot_token, self.db)
        self.admin = AdminBot(
            config.admin_bot_token,
            self.db,
            config.admin_ids_list,
        )
        self.analyzer = QualityAnalyzer(
            api_key=config.gemini_api_key,
            model=config.gemini_model,
        )

        self._running = False
        self._analysis_interval = 60

    async def _periodic_analysis(self):
        """Цикл анализа: проверяет новые сообщения каждые 60 секунд."""
        logger.info(f"Анализатор запущен (интервал: {self._analysis_interval}с)")

        while self._running:
            try:
                trigger = self.admin.dp.get("trigger_analysis", False)
                if trigger:
                    self.admin.dp["trigger_analysis"] = False
                    logger.info("Получен ручной запрос на анализ от админа")

                unanalyzed = await self.db.get_unanalyzed_messages(limit=50)

                if unanalyzed:
                    logger.info(f"Найдено {len(unanalyzed)} непроанализированных сообщений")
                    stats = await self.analyzer.analyze_batch(unanalyzed, self.db)
                    total_stats = await self.db.get_analysis_stats()
                    stats["total"] = total_stats["total"]

                    logger.info(
                        f"Анализ завершён: "
                        f"проанализировано={stats['analyzed']}, "
                        f"ошибок={stats['errors']}, "
                        f"пропущено={stats['skipped']}, "
                        f"найдено проблем={stats['issues_found']}"
                    )

                    await self.admin.send_analysis_complete(stats)
                else:
                    logger.debug("Нет новых сообщений для анализа")

            except Exception as e:
                logger.error(f"Ошибка в цикле анализа: {e}", exc_info=True)

            await asyncio.sleep(self._analysis_interval)

    async def run(self):
        """Запуск всех модулей приложения."""
        self._running = True

        await self.db.init_db()
        logger.info("База данных инициализирована")

        loop = asyncio.get_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, lambda: asyncio.create_task(self.shutdown()))
            except NotImplementedError:
                pass

        # ЗАПУСКАЕМ ВСЕ ТРИ ЗАДАЧИ
        tasks = [
            asyncio.create_task(self.collector.start(), name="collector"),
            asyncio.create_task(self.admin.start(), name="admin"),
            asyncio.create_task(self._periodic_analysis(), name="analyzer"),
        ]

        logger.info("🚀 Все модули запущены")

        results = await asyncio.gather(*tasks, return_exceptions=True)
        for task, result in zip(tasks, results):
            if isinstance(result, Exception):
                logger.error(
                    f"Задача '{task.get_name()}' упала с ошибкой: {result}",
                    exc_info=result,
                )

    async def shutdown(self):
        """Корректное завершение работы приложения."""
        if not self._running:
            return

        logger.info("🛑 Остановка приложения...")
        self._running = False

        await self.collector.stop()
        await self.admin.stop()
        await self.analyzer.close()
        await self.db.close()

        logger.info("✅ Приложение остановлено")
        sys.exit(0)
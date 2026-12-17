import logging
from typing import Optional, List

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from telegram.error import TelegramError

from modules.database.repository import DatabaseRepository

logger = logging.getLogger(__name__)

SEVERITY_EMOJI = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🟢",
}

# Хранилище для связи запроса анализа с chat_id админа
_analysis_requests = {}


class AdminBot:
    """Административный бот."""

    def __init__(self, token: str, db: DatabaseRepository, admin_ids: List[int]):
        self.token = token
        self.db = db
        self.admin_ids = admin_ids
        self.dp: dict = {"trigger_analysis": False, "analysis_request_chat_id": None}
        self.application: Optional[Application] = None

    def _is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    def _check_private_chat(self, update: Update) -> bool:
        """Проверяет, что команда вызвана в ЛС (замечание 3)."""
        if update.effective_chat.type != "private":
            return False
        return True

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        await update.message.reply_text(
            "🤖 Telegram Quality Analyzer\n\n"
            "Команды:\n"
            "/analyze — запустить анализ\n"
            "/issues <chat_id> [параметры] — проблемы качества\n"
            "/summary <chat_id> [параметры] — статистика\n"
            "/history <chat_id> [параметры] — история\n"
            "/export <chat_id> — экспорт в CSV\n"
            "/chats — список чатов\n\n"
            "Параметры для /issues, /summary, /history:\n"
            "  --days N — за последние N дней\n"
            "  --author username — фильтр по автору\n"
            "  --category toxicity|impoliteness|... — по категории\n"
            "  --severity low|medium|high|critical — по серьёзности"
        )

    async def cmd_analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        # Сохраняем chat_id админа для отправки уведомления об окончании (замечание 1)
        self.dp["trigger_analysis"] = True
        self.dp["analysis_request_chat_id"] = update.effective_chat.id

        await update.message.reply_text(
            "⏳ Запуск анализа новых сообщений...\n"
            "✅ Анализ запущен. Вы получите уведомление по завершении.\n"
            "Результаты будут доступны через /issues и /summary"
        )

    async def _notify_analysis_complete(self, stats: dict):
        """Отправить уведомление об окончании анализа админу (замечание 1)."""
        chat_id = self.dp.get("analysis_request_chat_id")
        if not chat_id or not self.application:
            return

        total = stats.get("total", 0)
        analyzed = stats.get("analyzed", 0)
        errors = stats.get("errors", 0)
        issues = stats.get("issues_found", 0)

        text = (
            f"✅ Анализ завершён!\n\n"
            f"📊 Результаты:\n"
            f"• Проанализировано сообщений: {analyzed}\n"
            f"• Найдено проблем: {issues}\n"
            f"• Ошибок анализа: {errors}\n"
            f"• Всего сообщений в БД: {total}\n\n"
            f"Используйте /issues и /summary для просмотра результатов."
        )

        try:
            await self.application.bot.send_message(chat_id=chat_id, text=text)
        except TelegramError as e:
            logger.error(f"Не удалось отправить уведомление: {e}")

    async def cmd_issues(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        if not context.args:
            await update.message.reply_text(
                "Использование: /issues <chat_id> [параметры]\n"
                "Пример: /issues -5435090976 --days 7 --severity high\n\n"
                "Параметры:\n"
                "  --days N — за последние N дней\n"
                "  --author username — фильтр по автору\n"
                "  --category name — по категории\n"
                "  --severity level — по серьёзности"
            )
            return

        chat_id = context.args[0]
        params = self._parse_params(context.args[1:])

        issues = await self.db.get_issues_by_chat(
            chat_id, limit=10,
            period_days=params.get("days"),
            author_username=params.get("author"),
            category=params.get("category"),
            severity=params.get("severity"),
        )

        if not issues:
            filter_info = self._format_filters(params)
            await update.message.reply_text(
                f"✅ Проблем качества не обнаружено.{filter_info}"
            )
            return

        filter_info = self._format_filters(params)
        text = f"⚠️ Проблемы качества{filter_info} (последние {len(issues)}):\n\n"
        for issue in issues:
            emoji = SEVERITY_EMOJI.get(issue["severity"], "⚪")
            text += (
                f"{emoji} [{issue['category']}] {issue['severity'].upper()}\n"
                f"   👤 {issue['username']}: {issue['message_text'][:80]}\n"
                f"   📝 {issue['description']}\n"
                f"   🕐 {issue['created_at'].strftime('%d.%m.%Y %H:%M')}\n\n"
            )

        await update.message.reply_text(text[:4000])

    async def cmd_summary(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        if not context.args:
            await update.message.reply_text("Использование: /summary <chat_id> [параметры]")
            return

        chat_id = context.args[0]
        params = self._parse_params(context.args[1:])

        summary = await self.db.get_summary_by_chat(
            chat_id,
            period_days=params.get("days"),
            category=params.get("category"),
        )

        if summary["total"] == 0:
            filter_info = self._format_filters(params)
            await update.message.reply_text(f"✅ Проблем качества не обнаружено.{filter_info}")
            return

        filter_info = self._format_filters(params)
        text = (
            f"📊 Сводная статистика{filter_info}\n"
            f"Чат: {chat_id}\n\n"
            f"Всего проблем: {summary['total']}\n\n"
            f"По категориям:\n"
        )
        for cat, count in summary["categories"].items():
            text += f"  • {cat}: {count}\n"

        text += "\nПо серьёзности:\n"
        for sev, count in summary["severities"].items():
            text += f"  • {sev}: {count}\n"

        await update.message.reply_text(text)

    async def cmd_history(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        if not context.args:
            await update.message.reply_text(
                "Использование: /history <chat_id> [limit] [параметры]\n"
                "Пример: /history -5435090976 20 --days 3 --author sxeghost\n\n"
                "Параметры:\n"
                "  --days N — за последние N дней\n"
                "  --author username — фильтр по автору"
            )
            return

        chat_id = context.args[0]
        limit = 20
        params_start = 1

        # Проверяем, второй аргумент — число (limit) или параметр
        if len(context.args) > 1 and context.args[1].isdigit():
            limit = int(context.args[1])
            params_start = 2

        params = self._parse_params(context.args[params_start:])

        history = await self.db.get_history_by_chat(
            chat_id, limit=limit,
            period_days=params.get("days"),
            author_username=params.get("author"),
        )

        if not history:
            filter_info = self._format_filters(params)
            await update.message.reply_text(f"📭 История пуста.{filter_info}")
            return

        filter_info = self._format_filters(params)
        text = f"📨 История чата {chat_id}{filter_info} (последние {len(history)}):\n\n"
        for item in history:
            mark = f" ⚠️{item['issue_count']}" if item["issue_count"] > 0 else " ✅"
            media_mark = item.get("media_mark", "")
            edit_mark = item.get("edit_mark", "")
            text += (
                f"{item['username']}: {item['text'][:80]}{media_mark}{edit_mark}{mark}\n"
                f"  🕐 {item['created_at'].strftime('%d.%m.%Y %H:%M')}\n\n"
            )

        await update.message.reply_text(text[:4000])

    async def cmd_export(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Экспорт истории или проблем в CSV (замечание 4 — большой ответ)."""
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        if not context.args:
            await update.message.reply_text(
                "Использование:\n"
                "/export history <chat_id> [параметры] — экспорт истории\n"
                "/export issues <chat_id> [параметры] — экспорт проблем"
            )
            return

        export_type = context.args[0]
        if export_type not in ("history", "issues"):
            await update.message.reply_text("Тип должен быть 'history' или 'issues'")
            return

        if len(context.args) < 2:
            await update.message.reply_text("Укажите chat_id")
            return

        chat_id = context.args[1]
        params = self._parse_params(context.args[2:])

        if export_type == "history":
            csv_data = await self.db.export_history_csv(
                chat_id,
                period_days=params.get("days"),
                author_username=params.get("author"),
            )
            filename = f"history_{chat_id}.csv"
        else:
            csv_data = await self.db.export_issues_csv(
                chat_id,
                period_days=params.get("days"),
                author_username=params.get("author"),
                category=params.get("category"),
                severity=params.get("severity"),
            )
            filename = f"issues_{chat_id}.csv"

        # Отправляем CSV файл
        import io
        csv_bytes = csv_data.encode("utf-8-sig")
        file_obj = io.BytesIO(csv_bytes)
        file_obj.name = filename

        await update.message.reply_document(
            document=file_obj,
            caption=f"📊 Экспорт: {filename}\nЗаписей: {csv_data.count(chr(10)) - 1}",
        )

    async def cmd_chats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        if not self._check_private_chat(update):
            await update.message.reply_text("⚠️ Используйте эту команду в личных сообщениях с ботом")
            return

        chats = await self.db.get_all_chats()

        if not chats:
            await update.message.reply_text("📭 Отслеживаемых чатов нет.")
            return

        text = "📁 Отслеживаемые чаты:\n\n"
        for chat in chats:
            title = chat["title"] or f"Чат #{chat['telegram_id']}"
            text += f"• {title} ({chat['telegram_id']})\n"

        await update.message.reply_text(text)

    def _parse_params(self, args: List[str]) -> dict:
        """Парсинг параметров команд (--days N, --author name, --category X, --severity Y)."""
        params = {}
        i = 0
        while i < len(args):
            if args[i] == "--days" and i + 1 < len(args):
                try:
                    params["days"] = int(args[i + 1])
                except ValueError:
                    pass
                i += 2
            elif args[i] == "--author" and i + 1 < len(args):
                params["author"] = args[i + 1]
                i += 2
            elif args[i] == "--category" and i + 1 < len(args):
                params["category"] = args[i + 1]
                i += 2
            elif args[i] == "--severity" and i + 1 < len(args):
                params["severity"] = args[i + 1]
                i += 2
            else:
                i += 1
        return params

    def _format_filters(self, params: dict) -> str:
        """Форматирует применённые фильтры для отображения."""
        parts = []
        if params.get("days"):
            parts.append(f"за {params['days']} дн.")
        if params.get("author"):
            parts.append(f"автор: {params['author']}")
        if params.get("category"):
            parts.append(f"категория: {params['category']}")
        if params.get("severity"):
            parts.append(f"серьёзность: {params['severity']}")
        if parts:
            return f" ({', '.join(parts)})"
        return ""

    async def start(self):
        self.application = Application.builder().token(self.token).build()

        self.application.add_handler(CommandHandler("start", self.cmd_start))
        self.application.add_handler(CommandHandler("analyze", self.cmd_analyze))
        self.application.add_handler(CommandHandler("issues", self.cmd_issues))
        self.application.add_handler(CommandHandler("summary", self.cmd_summary))
        self.application.add_handler(CommandHandler("history", self.cmd_history))
        self.application.add_handler(CommandHandler("export", self.cmd_export))
        self.application.add_handler(CommandHandler("chats", self.cmd_chats))

        logger.info("Запуск админ-бота...")
        await self.application.initialize()
        await self.application.start()
        await self.application.updater.start_polling(drop_pending_updates=True)

    async def stop(self):
        if self.application:
            await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
            logger.info("Админ-бот остановлен")

    async def send_analysis_complete(self, stats: dict):
        """Публичный метод для отправки уведомления об окончании анализа."""
        await self._notify_analysis_complete(stats)
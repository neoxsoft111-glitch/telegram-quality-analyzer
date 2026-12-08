import logging
from typing import Optional, List

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from modules.database.repository import DatabaseRepository

logger = logging.getLogger(__name__)

SEVERITY_EMOJI = {
    "critical": "🔴",
    "high": "🟠",
    "medium": "🟡",
    "low": "🟢",
}


class AdminBot:
    """Административный бот."""

    def __init__(self, token: str, db: DatabaseRepository, admin_ids: List[int]):
        self.token = token
        self.db = db
        self.admin_ids = admin_ids
        self.dp: dict = {"trigger_analysis": False}
        self.application: Optional[Application] = None

    def _is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_ids

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return
        await update.message.reply_text(
            "🤖 Telegram Quality Analyzer\n\n"
            "Команды:\n"
            "/analyze — запустить анализ\n"
            "/issues <chat_id> — проблемы качества\n"
            "/summary <chat_id> — статистика\n"
            "/history <chat_id> [limit] — история\n"
            "/chats — список чатов"
        )

    async def cmd_analyze(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return

        self.dp["trigger_analysis"] = True
        await update.message.reply_text(
            "⏳ Запуск анализа новых сообщений...\n"
            "✅ Анализ запущен. Результаты будут доступны через /issues и /summary"
        )

    async def cmd_issues(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
            return

        if not context.args:
            await update.message.reply_text(
                "Использование: /issues <chat_id>\nПример: /issues -5435090976"
            )
            return

        chat_id = context.args[0]
        issues = await self.db.get_issues_by_chat(chat_id, limit=10)

        if not issues:
            await update.message.reply_text("✅ Проблем качества не обнаружено.")
            return

        text = f"⚠️ Проблемы качества (последние {len(issues)}):\n\n"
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

        if not context.args:
            await update.message.reply_text("Использование: /summary <chat_id>")
            return

        chat_id = context.args[0]
        summary = await self.db.get_summary_by_chat(chat_id)

        if summary["total"] == 0:
            await update.message.reply_text("✅ Проблем качества не обнаружено.")
            return

        text = (
            f"📊 Сводная статистика\n"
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

        if not context.args:
            await update.message.reply_text("Использование: /history <chat_id> [limit]")
            return

        chat_id = context.args[0]
        limit = int(context.args[1]) if len(context.args) > 1 else 20

        history = await self.db.get_history_by_chat(chat_id, limit)

        if not history:
            await update.message.reply_text("📭 История пуста.")
            return

        text = f"📨 История чата {chat_id} (последние {len(history)}):\n\n"
        for item in history:
            mark = f" ⚠️{item['issue_count']}" if item["issue_count"] > 0 else " ✅"
            text += (
                f"{item['username']}: {item['text'][:80]}{mark}\n"
                f"  🕐 {item['created_at'].strftime('%d.%m.%Y %H:%M')}\n\n"
            )

        await update.message.reply_text(text[:4000])

    async def cmd_chats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_admin(update.effective_user.id):
            await update.message.reply_text("❌ Доступ запрещён")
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

    async def start(self):
        self.application = Application.builder().token(self.token).build()

        self.application.add_handler(CommandHandler("start", self.cmd_start))
        self.application.add_handler(CommandHandler("analyze", self.cmd_analyze))
        self.application.add_handler(CommandHandler("issues", self.cmd_issues))
        self.application.add_handler(CommandHandler("summary", self.cmd_summary))
        self.application.add_handler(CommandHandler("history", self.cmd_history))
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
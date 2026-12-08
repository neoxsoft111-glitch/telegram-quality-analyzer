import logging
from datetime import datetime, timezone
from typing import Optional

from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

from modules.database.repository import DatabaseRepository

logger = logging.getLogger(__name__)


def to_naive(dt) -> Optional[datetime]:
    """Конвертирует datetime в naive (без timezone) для PostgreSQL."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


class CollectorBot:
    """Бот для сбора сообщений из групп."""

    def __init__(self, token: str, db: DatabaseRepository):
        self.token = token
        self.db = db
        self.application: Optional[Application] = None

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not update.message or not update.message.text:
            return

        message = update.message
        chat = message.chat
        user = message.from_user

        if not user:
            return

        try:
            chat_obj = await self.db.get_or_create_chat(
                telegram_id=chat.id,
                title=chat.title,
            )
            user_obj = await self.db.get_or_create_user(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
            )
            await self.db.save_message(
                chat=chat_obj,
                user=user_obj,
                text=message.text,
                message_date=to_naive(message.date),
            )
            logger.info(
                f"Сообщение сохранено: msg_id={message.message_id}, "
                f"chat={chat.title or chat.id}, "
                f"user={user.username or user.first_name}"
            )
        except Exception as e:
            logger.error(f"Ошибка сохранения сообщения: {e}", exc_info=True)

    async def start(self):
        self.application = Application.builder().token(self.token).build()
        self.application.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
        )
        logger.info("Запуск бота-сборщика сообщений...")
        await self.application.initialize()
        await self.application.start()
        await self.application.updater.start_polling(
            allowed_updates=["message"],
            drop_pending_updates=True,
        )

    async def stop(self):
        if self.application:
            await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
            logger.info("Бот-сборщик остановлен")
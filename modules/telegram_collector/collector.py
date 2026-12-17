"""Бот-сборщик сообщений из групповых чатов."""

import asyncio
import logging
import traceback
from datetime import datetime
from typing import Optional

from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

from modules.database.repository import DatabaseRepository

logger = logging.getLogger(__name__)


def to_naive(dt) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.replace(tzinfo=None)
    return dt


def get_media_info(message) -> tuple:
    if message.photo:
        return True, "photo", message.photo[-1].file_id, message.caption
    if message.video:
        return True, "video", message.video.file_id, message.caption
    if message.document:
        return True, "document", message.document.file_id, message.caption
    if message.voice:
        return True, "voice", message.voice.file_id, message.caption
    if message.audio:
        return True, "audio", message.audio.file_id, message.caption
    if message.sticker:
        return True, "sticker", message.sticker.file_id, None
    return False, None, None, None


class CollectorBot:
    def __init__(self, token: str, db: DatabaseRepository):
        self.token = token
        self.db = db
        self.application: Optional[Application] = None

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.message
        if not message:
            return
        if message.text and message.text.startswith("/"):
            return
        chat = message.chat
        user = message.from_user
        if not user:
            return
        try:
            chat_obj = await self.db.get_or_create_chat(telegram_id=chat.id, title=chat.title)
            user_obj = await self.db.get_or_create_user(
                telegram_id=user.id, username=user.username, first_name=user.first_name
            )
            has_media, media_type, media_file_id, caption = get_media_info(message)
            await self.db.save_message(
                chat=chat_obj, user=user_obj, text=message.text or "",
                message_date=to_naive(message.date), has_media=has_media,
                media_type=media_type, media_file_id=media_file_id, caption=caption,
            )
            media_log = f" [{media_type}]" if has_media else ""
            logger.info(
                f"Сообщение сохранено: msg_id={message.message_id}, "
                f"chat={chat.title or chat.id}, "
                f"user={user.username or user.first_name}{media_log}"
            )
        except Exception as e:
            logger.error(f"Ошибка сохранения сообщения: {e}", exc_info=True)

    async def _handle_edited(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.edited_message
        if not message:
            return
        logger.info(
            f"Сообщение отредактировано: msg_id={message.message_id}, "
            f"chat={message.chat.title or message.chat.id}"
        )

    async def start(self):
        try:
            logger.info("Запуск бота-сборщика сообщений...")
            self.application = Application.builder().token(self.token).build()

            # ОДИН обработчик на все сообщения (текст + медиа)
            self.application.add_handler(
                MessageHandler(filters.ALL & ~filters.COMMAND, self._handle_message)
            )

            # Отдельный обработчик на редактирование
            self.application.add_handler(
                MessageHandler(filters.UpdateType.EDITED_MESSAGE, self._handle_edited)
            )

            await self.application.initialize()
            await self.application.start()
            await self.application.updater.start_polling(
                allowed_updates=["message", "edited_message"],
                drop_pending_updates=True,
            )
            logger.info("✅ Бот-сборщик успешно запущен")

            while True:
                await asyncio.sleep(1)
        except Exception as e:
            logger.error(f"❌ ОШИБКА COLLECTOR: {e}", exc_info=True)
            print("=" * 60)
            print("❌ ОШИБКА COLLECTOR:")
            traceback.print_exc()
            print("=" * 60)

    async def stop(self):
        if self.application:
            await self.application.updater.stop()
            await self.application.stop()
            await self.application.shutdown()
            logger.info("Бот-сборщик остановлен")
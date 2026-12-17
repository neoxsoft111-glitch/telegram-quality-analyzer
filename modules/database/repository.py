import csv
import io
import logging
from datetime import datetime
from typing import List, Optional, Dict, Any

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, selectinload

from modules.database.models import Base, Chat, User, Message, QualityIssue

logger = logging.getLogger(__name__)


class DatabaseRepository:
    """Репозиторий для работы с БД."""

    def __init__(self, database_url: str):
        self.engine = create_async_engine(database_url, echo=False)
        self.async_session = sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def init_db(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self):
        await self.engine.dispose()

    async def get_or_create_chat(self, telegram_id, title: Optional[str] = None) -> Chat:
        async with self.async_session() as session:
            result = await session.execute(
                select(Chat).where(Chat.telegram_id == str(telegram_id))
            )
            chat = result.scalar_one_or_none()
            if not chat:
                chat = Chat(telegram_id=str(telegram_id), title=title)
                session.add(chat)
                await session.commit()
                await session.refresh(chat)
            return chat

    async def get_or_create_user(self, telegram_id, username: Optional[str] = None,
                                  first_name: Optional[str] = None) -> User:
        async with self.async_session() as session:
            result = await session.execute(
                select(User).where(User.telegram_id == str(telegram_id))
            )
            user = result.scalar_one_or_none()
            if not user:
                user = User(
                    telegram_id=str(telegram_id),
                    username=username,
                    first_name=first_name,
                )
                session.add(user)
                await session.commit()
                await session.refresh(user)
            return user

    async def save_message(self, chat: Chat, user: User, text: str,
                           message_date: Optional[datetime] = None,
                           has_media: bool = False, media_type: Optional[str] = None,
                           media_file_id: Optional[str] = None,
                           caption: Optional[str] = None) -> Message:
        async with self.async_session() as session:
            message = Message(
                chat_id=chat.id,
                user_id=user.id,
                text=text,
                message_date=message_date or datetime.utcnow(),
                has_media=has_media,
                media_type=media_type,
                media_file_id=media_file_id,
                caption=caption,
            )
            session.add(message)
            await session.commit()
            await session.refresh(message)
            return message

    async def update_message(self, message_id: int, new_text: str):
        """Обновление текста сообщения (при редактировании)."""
        async with self.async_session() as session:
            result = await session.execute(
                select(Message).where(Message.id == message_id)
            )
            message = result.scalar_one_or_none()
            if message:
                message.text = new_text
                message.is_edited = True
                message.edited_at = datetime.utcnow()
                message.analyzed = False  # Сбросить анализ — нужно переанализировать
                await session.commit()

    async def get_unanalyzed_messages(self, limit: int = 50) -> List[Message]:
        async with self.async_session() as session:
            result = await session.execute(
                select(Message)
                .options(selectinload(Message.user), selectinload(Message.chat))
                .where(Message.analyzed == False)
                .order_by(Message.created_at.asc())
                .limit(limit)
            )
            return list(result.scalars().unique().all())

    async def mark_message_analyzed(self, message_id: int, error: bool = False):
        async with self.async_session() as session:
            result = await session.execute(
                select(Message).where(Message.id == message_id)
            )
            message = result.scalar_one_or_none()
            if message:
                message.analyzed = True
                message.analysis_error = error
                await session.commit()

    async def save_quality_issue(self, message_id: int, category: str,
                                  severity: str, description: str, score: float):
        async with self.async_session() as session:
            issue = QualityIssue(
                message_id=message_id,
                category=category,
                severity=severity,
                description=description,
                score=score,
            )
            session.add(issue)
            await session.commit()

    async def get_issues_by_chat(self, chat_telegram_id: str, limit: int = 10,
                                  period_days: Optional[int] = None,
                                  author_username: Optional[str] = None,
                                  category: Optional[str] = None,
                                  severity: Optional[str] = None) -> List[dict]:
        """Получение проблем с фильтрами (замечание 6)."""
        async with self.async_session() as session:
            query = (
                select(QualityIssue, Message, User, Chat)
                .join(Message, QualityIssue.message_id == Message.id)
                .join(User, Message.user_id == User.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )

            if period_days is not None:
                from datetime import timedelta
                cutoff = datetime.utcnow() - timedelta(days=period_days)
                query = query.where(QualityIssue.created_at >= cutoff)

            if author_username:
                query = query.where(User.username.ilike(f"%{author_username}%"))

            if category:
                query = query.where(QualityIssue.category == category)

            if severity:
                query = query.where(QualityIssue.severity == severity)

            query = query.order_by(QualityIssue.created_at.desc()).limit(limit)
            result = await session.execute(query)
            rows = result.all()

            issues = []
            for issue, message, user, chat in rows:
                issues.append({
                    "id": issue.id,
                    "category": issue.category,
                    "severity": issue.severity,
                    "description": issue.description,
                    "score": issue.score,
                    "message_text": message.text or "(медиа)",
                    "username": user.username or user.first_name or "Неизвестный",
                    "chat_title": chat.title or f"Чат #{chat.telegram_id}",
                    "created_at": issue.created_at,
                })
            return issues

    async def get_summary_by_chat(self, chat_telegram_id: str,
                                   period_days: Optional[int] = None,
                                   category: Optional[str] = None) -> dict:
        """Статистика с фильтрами (замечание 7)."""
        async with self.async_session() as session:
            base_query = (
                select(func.count(QualityIssue.id).label("total"))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )

            if period_days is not None:
                from datetime import timedelta
                cutoff = datetime.utcnow() - timedelta(days=period_days)
                base_query = base_query.where(QualityIssue.created_at >= cutoff)

            if category:
                base_query = base_query.where(QualityIssue.category == category)

            result = await session.execute(base_query)
            total = result.scalar() or 0

            # Категории
            cat_query = (
                select(QualityIssue.category, func.count(QualityIssue.id))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )
            if period_days is not None:
                from datetime import timedelta
                cutoff = datetime.utcnow() - timedelta(days=period_days)
                cat_query = cat_query.where(QualityIssue.created_at >= cutoff)
            if category:
                cat_query = cat_query.where(QualityIssue.category == category)
            cat_query = cat_query.group_by(QualityIssue.category)

            cat_result = await session.execute(cat_query)
            categories = dict(cat_result.all())

            # Серьёзности
            sev_query = (
                select(QualityIssue.severity, func.count(QualityIssue.id))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )
            if period_days is not None:
                from datetime import timedelta
                cutoff = datetime.utcnow() - timedelta(days=period_days)
                sev_query = sev_query.where(QualityIssue.created_at >= cutoff)
            if category:
                sev_query = sev_query.where(QualityIssue.category == category)
            sev_query = sev_query.group_by(QualityIssue.severity)

            sev_result = await session.execute(sev_query)
            severities = dict(sev_result.all())

            return {
                "total": total,
                "categories": categories,
                "severities": severities,
            }

    async def get_history_by_chat(self, chat_telegram_id: str, limit: int = 20,
                                   period_days: Optional[int] = None,
                                   author_username: Optional[str] = None) -> List[dict]:
        """История с фильтрами (замечание 4)."""
        async with self.async_session() as session:
            query = (
                select(Message, User)
                .join(User, Message.user_id == User.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )

            if period_days is not None:
                from datetime import timedelta
                cutoff = datetime.utcnow() - timedelta(days=period_days)
                query = query.where(Message.created_at >= cutoff)

            if author_username:
                query = query.where(User.username.ilike(f"%{author_username}%"))

            query = query.order_by(Message.created_at.desc()).limit(limit)
            result = await session.execute(query)
            rows = result.all()

            history = []
            for message, user in rows:
                issue_count = len(message.issues) if message.issues else 0
                media_mark = ""
                if message.has_media:
                    media_mark = f" [{message.media_type}]"
                edit_mark = " ✏️" if message.is_edited else ""
                history.append({
                    "text": message.text or "(медиа)",
                    "username": user.username or user.first_name or "Неизвестный",
                    "issue_count": issue_count,
                    "created_at": message.message_date or message.created_at,
                    "has_media": message.has_media,
                    "media_type": message.media_type,
                    "is_edited": message.is_edited,
                    "media_mark": media_mark,
                    "edit_mark": edit_mark,
                })
            return history

    async def export_history_csv(self, chat_telegram_id: str,
                                  period_days: Optional[int] = None,
                                  author_username: Optional[str] = None) -> str:
        """Экспорт истории в CSV (замечание 4 — большой ответ)."""
        history = await self.get_history_by_chat(
            chat_telegram_id, limit=10000,
            period_days=period_days, author_username=author_username
        )
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Дата", "Автор", "Текст", "Проблем", "Медиа", "Редактировано"])
        for item in history:
            writer.writerow([
                item["created_at"].strftime("%d.%m.%Y %H:%M"),
                item["username"],
                item["text"][:200] if item["text"] else "",
                item["issue_count"],
                item["media_type"] or "",
                "Да" if item["is_edited"] else "Нет",
            ])
        return output.getvalue()

    async def export_issues_csv(self, chat_telegram_id: str,
                                 period_days: Optional[int] = None,
                                 author_username: Optional[str] = None,
                                 category: Optional[str] = None,
                                 severity: Optional[str] = None) -> str:
        """Экспорт проблем в CSV."""
        issues = await self.get_issues_by_chat(
            chat_telegram_id, limit=10000,
            period_days=period_days, author_username=author_username,
            category=category, severity=severity
        )
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Дата", "Автор", "Текст", "Категория", "Серьёзность", "Описание", "Оценка"])
        for issue in issues:
            writer.writerow([
                issue["created_at"].strftime("%d.%m.%Y %H:%M"),
                issue["username"],
                issue["message_text"][:200] if issue["message_text"] else "",
                issue["category"],
                issue["severity"],
                issue["description"],
                issue["score"],
            ])
        return output.getvalue()

    async def get_all_chats(self) -> List[dict]:
        async with self.async_session() as session:
            result = await session.execute(select(Chat).order_by(Chat.created_at.desc()))
            chats = result.scalars().all()
            return [
                {"id": chat.id, "telegram_id": chat.telegram_id, "title": chat.title}
                for chat in chats
            ]

    async def get_analysis_stats(self) -> Dict[str, int]:
        """Статистика анализа (для уведомления)."""
        async with self.async_session() as session:
            total = await session.execute(select(func.count(Message.id)))
            total = total.scalar() or 0

            analyzed = await session.execute(
                select(func.count(Message.id)).where(Message.analyzed == True)
            )
            analyzed = analyzed.scalar() or 0

            errors = await session.execute(
                select(func.count(Message.id)).where(Message.analysis_error == True)
            )
            errors = errors.scalar() or 0

            return {"total": total, "analyzed": analyzed, "errors": errors}
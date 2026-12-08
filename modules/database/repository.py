import logging
from datetime import datetime
from typing import List, Optional

from sqlalchemy import select, func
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
                           message_date: Optional[datetime] = None) -> Message:
        async with self.async_session() as session:
            message = Message(
                chat_id=chat.id,
                user_id=user.id,
                text=text,
                message_date=message_date or datetime.utcnow(),
            )
            session.add(message)
            await session.commit()
            await session.refresh(message)
            return message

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

    async def mark_message_analyzed(self, message_id: int):
        async with self.async_session() as session:
            result = await session.execute(
                select(Message).where(Message.id == message_id)
            )
            message = result.scalar_one_or_none()
            if message:
                message.analyzed = True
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

    async def get_issues_by_chat(self, chat_telegram_id: str, limit: int = 10) -> List[dict]:
        async with self.async_session() as session:
            result = await session.execute(
                select(QualityIssue, Message, User, Chat)
                .join(Message, QualityIssue.message_id == Message.id)
                .join(User, Message.user_id == User.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
                .order_by(QualityIssue.created_at.desc())
                .limit(limit)
            )
            rows = result.all()

            issues = []
            for issue, message, user, chat in rows:
                issues.append({
                    "id": issue.id,
                    "category": issue.category,
                    "severity": issue.severity,
                    "description": issue.description,
                    "score": issue.score,
                    "message_text": message.text,
                    "username": user.username or user.first_name or "Неизвестный",
                    "chat_title": chat.title or f"Чат #{chat.telegram_id}",
                    "created_at": issue.created_at,
                })
            return issues

    async def get_summary_by_chat(self, chat_telegram_id: str) -> dict:
        async with self.async_session() as session:
            result = await session.execute(
                select(func.count(QualityIssue.id).label("total"))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
            )
            total = result.scalar() or 0

            cat_result = await session.execute(
                select(QualityIssue.category, func.count(QualityIssue.id))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
                .group_by(QualityIssue.category)
            )
            categories = dict(cat_result.all())

            sev_result = await session.execute(
                select(QualityIssue.severity, func.count(QualityIssue.id))
                .join(Message, QualityIssue.message_id == Message.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
                .group_by(QualityIssue.severity)
            )
            severities = dict(sev_result.all())

            return {
                "total": total,
                "categories": categories,
                "severities": severities,
            }

    async def get_history_by_chat(self, chat_telegram_id: str, limit: int = 20) -> List[dict]:
        async with self.async_session() as session:
            result = await session.execute(
                select(Message, User)
                .join(User, Message.user_id == User.id)
                .join(Chat, Message.chat_id == Chat.id)
                .where(Chat.telegram_id == str(chat_telegram_id))
                .order_by(Message.created_at.desc())
                .limit(limit)
            )
            rows = result.all()

            history = []
            for message, user in rows:
                issue_count = len(message.issues) if message.issues else 0
                history.append({
                    "text": message.text or "(без текста)",
                    "username": user.username or user.first_name or "Неизвестный",
                    "issue_count": issue_count,
                    "created_at": message.message_date or message.created_at,
                })
            return history

    async def get_all_chats(self) -> List[dict]:
        async with self.async_session() as session:
            result = await session.execute(select(Chat).order_by(Chat.created_at.desc()))
            chats = result.scalars().all()
            return [
                {"id": chat.id, "telegram_id": chat.telegram_id, "title": chat.title}
                for chat in chats
            ]
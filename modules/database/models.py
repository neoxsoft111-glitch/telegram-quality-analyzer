from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, Boolean, ForeignKey, Float
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class Chat(Base):
    __tablename__ = "chats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(String, unique=True, nullable=False)
    title = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    messages = relationship("Message", back_populates="chat")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telegram_id = Column(String, unique=True, nullable=False)
    username = Column(String, nullable=True)
    first_name = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    messages = relationship("Message", back_populates="user")


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(Integer, ForeignKey("chats.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    text = Column(Text, nullable=True)
    message_date = Column(DateTime, default=datetime.utcnow)
    analyzed = Column(Boolean, default=False)
    analysis_error = Column(Boolean, default=False)  # NEW: флаг ошибки анализа
    created_at = Column(DateTime, default=datetime.utcnow)

    # NEW: поля для медиа
    has_media = Column(Boolean, default=False)
    media_type = Column(String, nullable=True)  # photo, video, document, voice, sticker
    media_file_id = Column(String, nullable=True)
    caption = Column(Text, nullable=True)

    # NEW: поля для редактирования
    is_edited = Column(Boolean, default=False)
    edited_at = Column(DateTime, nullable=True)

    chat = relationship("Chat", back_populates="messages")
    user = relationship("User", back_populates="messages")
    issues = relationship("QualityIssue", back_populates="message", lazy="selectin")


class QualityIssue(Base):
    __tablename__ = "quality_issues"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False)
    category = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    score = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    message = relationship("Message", back_populates="issues")
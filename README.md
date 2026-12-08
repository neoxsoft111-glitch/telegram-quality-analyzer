# 🤖 Telegram Quality Analyzer

Система автоматического анализа качества корпоративных коммуникаций в Telegram-группах с использованием **Google Gemini AI**.

Бот собирает сообщения из групповых чатов, анализирует их на предмет токсичности, невежливости, нарушений корпоративного стиля и формирует отчёты для руководителей.

---

## 📋 Возможности

- 📥 **Автоматический сбор** сообщений из групповых Telegram-чатов
- 🤖 **AI-анализ** качества через Google Gemini (токсичность, невежливость, стиль)
- 📊 **Статистика и отчёты** по проблемам качества
- 📱 **Управление через Telegram-бот** (команды `/analyze`, `/issues`, `/summary`, `/history`)
- 💾 **Хранение данных** в PostgreSQL через SQLAlchemy ORM
- 🔄 **Асинхронная архитектура** (aiohttp + asyncpg)

---

## 🛠 Технологии

| Компонент | Технология |
|-----------|-----------|
| Язык | Python 3.12 |
| AI-модель | Google Gemini API (`gemini-3.5-flash-lite`) |
| Мессенджер | Telegram Bot API |
| База данных | PostgreSQL + SQLAlchemy (async) |
| HTTP-клиент | aiohttp |
| Конфигурация | pydantic-settings + python-dotenv |

---

## 📁 Структура проекта
telegram_quality_analyzer/
├── видео проекта.mp4 # Отчет о проделанной работе
├── .env.example # Шаблон конфигурации
├── .gitignore
├── config.py # Настройки приложения (Pydantic)
├── main.py # Точка входа
├── requirements.txt # Зависимости
├── README.md
├── reset_analyzed.py # Утилита сброса флага анализа
└── modules/
├── init.py
├── core/
│ ├── init.py
│ └── orchestrator.py # Оркестратор (связывает все модули)
├── database/
│ ├── init.py
│ ├── models.py # SQLAlchemy-модели (Chat, User, Message, QualityIssue)
│ └── repository.py # Репозиторий для работы с БД
├── telegram_collector/
│ ├── init.py
│ └── collector.py # Бот-сборщик сообщений из групп
├── telegram_admin/
│ ├── init.py
│ └── admin_bot.py # Админ-бот с командами управления
└── quality_analyzer/
├── init.py
└── analyzer.py # AI-анализатор через Google Gemini


---

## 🏗 Архитектура
┌─────────────────┐ ┌──────────────────┐ ┌─────────────────┐
│ Telegram Group │──────▶│ Collector Bot │──────▶│ PostgreSQL │
│ (сообщения) │ │ (@oktagonuser12)│ │ Database │
└─────────────────┘ └──────────────────┘ └────────┬────────┘
│
┌─────────────────┐ ┌──────────────────┐ ┌────────▼────────┐
│ Admin User │◀──────│ Admin Bot │◀──────│ Quality │
│ (команды) │ │ (@oktagon12) │ │ Analyzer │
└─────────────────┘ └──────────────────┘ │ (Gemini AI) │
└─────────────────┘


**Поток данных:**
1. Пользователи пишут в группу → Collector Bot сохраняет в БД
2. Админ запускает `/analyze` → Orchestrator берёт непроанализированные сообщения
3. Quality Analyzer отправляет каждое сообщение в Google Gemini
4. Gemini возвращает JSON с найденными проблемами
5. Проблемы сохраняются в БД, сообщение помечается как проанализированное
6. Админ смотрит результаты через `/issues`, `/summary`, `/history`

---

## 🚀 Установка и запуск (Windows)

### Шаг 1: Установка PostgreSQL

1. Скачайте установщик: https://www.postgresql.org/download/windows/
2. Запустите установщик, запомните пароль пользователя `postgres`
3. Откройте pgAdmin 4
4. Правой кнопкой на **Databases** → **Create** → **Database** → имя: `telegram_quality_analyzer`

### Шаг 2: Клонирование репозитория

```bash
git clone https://github.com/neoxsoft111-glitch/telegram-quality-analyzer.git
cd telegram-quality-analyzer

## 🎥 Демонстрация

Смотрите видео с демонстрацией работы проекта:  
📹 [Скачать видео проекта](https://github.com/neoxsoft111-glitch/telegram-quality-analyzer/releases/download/v1.0.0/default.mp4)
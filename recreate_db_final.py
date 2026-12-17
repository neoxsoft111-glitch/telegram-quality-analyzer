"""Полное пересоздание БД с новой схемой."""
import asyncio
import asyncpg

SYSTEM_URL = "postgresql://postgres:root@127.0.0.1:5432/postgres"
TARGET_DB = "telegram_quality_analyzer"

async def recreate():
    conn = await asyncpg.connect(SYSTEM_URL)
    try:
        await conn.execute(f"""
            SELECT pg_terminate_backend(pg_stat_activity.pid)
            FROM pg_stat_activity
            WHERE pg_stat_activity.datname = '{TARGET_DB}'
            AND pid <> pg_backend_pid()
        """)
        await conn.execute(f"DROP DATABASE IF EXISTS {TARGET_DB}")
        print(f"✅ База '{TARGET_DB}' удалена")
        await conn.execute(f"CREATE DATABASE {TARGET_DB}")
        print(f"✅ База '{TARGET_DB}' создана")
    finally:
        await conn.close()

asyncio.run(recreate())
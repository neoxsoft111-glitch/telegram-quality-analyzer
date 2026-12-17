import asyncio
import json
import logging
import re
from typing import List, Dict, Any, Optional, Tuple
import aiohttp

from modules.database.models import Message
from modules.database.repository import DatabaseRepository

logger = logging.getLogger(__name__)

QUALITY_ANALYSIS_PROMPT = """Ты — эксперт по контролю качества корпоративных коммуникаций.
Проанализируй сообщение сотрудника и найди проблемы с качеством.

Оценивай по следующим критериям:
1. Токсичность — грубость, оскорбления, агрессивный тон
2. Невежливость — отсутствие приветствия/прощания, резкий тон
3. Некорректность — фактические ошибки, противоречия
4. Скорость ответа — оценивай по контексту
5. Стиль общения — соответствие деловому стилю, грамотность
6. Корпоративные стандарты — соответствие внутренним правилам

Для каждого нарушения укажи:
- category: (toxicity, impoliteness, incorrectness, slow_response, style_violation, corporate_standard, other)
- severity: (low, medium, high, critical)
- description: краткое описание на русском
- score: от 0.0 до 1.0

Верни СТРОГО JSON массив. Если проблем нет — [].

Пример:
[{"category": "impoliteness", "severity": "medium", "description": "Резкий тон", "score": 0.6}]

НЕ добавляй текст кроме JSON."""


class QualityAnalyzer:
    """Анализатор качества сообщений через Google Gemini."""

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite"):
        self.api_key = api_key
        self.model = model
        self.api_url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        )
        self._session: Optional[aiohttp.ClientSession] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def analyze_message(self, message: Message) -> Tuple[List[Dict[str, Any]], bool]:
        """
        Возвращает (список_проблем, флаг_ошибки).
        Если флаг_ошибки=True — анализ не удался, сообщение не должно считаться проверенным.
        """
        if not message.text or len(message.text.strip()) < 5:
            return [], False  # Пропускаем, не ошибка

        try:
            user_name = message.user.username if message.user else None
            if not user_name:
                user_name = message.user.first_name if message.user else None
            if not user_name:
                user_name = "Неизвестный"
        except Exception:
            user_name = "Неизвестный"

        try:
            chat_title = message.chat.title if message.chat else None
            if not chat_title:
                chat_title = f"Чат #{message.chat_id}"
        except Exception:
            chat_title = f"Чат #{message.chat_id}"

        user_prompt = (
            f"Контекст: корпоративный чат '{chat_title}'.\n"
            f"Автор: {user_name}\n"
            f"Текст:\n\"\"\"\n{message.text}\n\"\"\""
        )

        try:
            issues, error = await self._call_gemini(user_prompt)
            return issues, error
        except Exception as e:
            logger.error(f"Ошибка анализа #{message.id}: {e}", exc_info=True)
            return [], True  # Ошибка — не помечать как проанализированное

    async def _call_gemini(self, user_prompt: str) -> Tuple[List[Dict[str, Any]], bool]:
        """Возвращает (issues, is_error)."""
        headers = {"Content-Type": "application/json"}

        payload = {
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "systemInstruction": {"parts": [{"text": QUALITY_ANALYSIS_PROMPT}]},
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 1000},
        }

        session = await self._get_session()
        url = f"{self.api_url}?key={self.api_key}"

        max_retries = 3
        for attempt in range(max_retries):
            try:
                async with session.post(url, headers=headers, json=payload) as response:
                    if response.status == 503:
                        wait_time = 5 * (attempt + 1)
                        logger.warning(f"Gemini перегружен (503). Повтор {attempt + 1}/{max_retries} через {wait_time}с...")
                        await asyncio.sleep(wait_time)
                        continue
                    if response.status == 429:
                        wait_time = 10 * (attempt + 1)
                        logger.warning(f"Gemini rate limit (429). Ждём {wait_time}с...")
                        await asyncio.sleep(wait_time)
                        continue
                    if response.status != 200:
                        error_text = await response.text()
                        logger.error(f"Gemini API error {response.status}: {error_text}")
                        return [], True  # Ошибка API
                    data = await response.json()

                # Проверяем, что ответ валидный
                candidates = data.get("candidates", [])
                if not candidates:
                    logger.warning(f"Gemini вернул пустой candidates для сообщения")
                    return [], True

                raw_text = (
                    candidates[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )

                if not raw_text.strip():
                    logger.warning(f"Gemini вернул пустой текст")
                    return [], True

                issues = self._parse_gemini_response(raw_text)
                return issues, False  # Успех

            except Exception as e:
                logger.error(f"Ошибка запроса к Gemini (попытка {attempt + 1}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(5)
                else:
                    return [], True

        return [], True

    def _parse_gemini_response(self, raw_text: str) -> List[Dict[str, Any]]:
        try:
            json_match = re.search(r"\[.*\]", raw_text, re.DOTALL)
            if json_match:
                issues = json.loads(json_match.group(0))
                return self._validate_issues(issues)
        except json.JSONDecodeError as e:
            logger.warning(f"Не удалось распарсить JSON: {e}")
        return []

    def _validate_issues(self, issues: List[Dict]) -> List[Dict[str, Any]]:
        valid_categories = {
            "toxicity", "impoliteness", "incorrectness",
            "slow_response", "style_violation", "corporate_standard", "other"
        }
        valid_severities = {"low", "medium", "high", "critical"}

        validated = []
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            category = issue.get("category", "other")
            if category not in valid_categories:
                category = "other"
            severity = issue.get("severity", "medium")
            if severity not in valid_severities:
                severity = "medium"
            validated.append({
                "category": category,
                "severity": severity,
                "description": issue.get("description", "Не описано"),
                "score": float(issue.get("score", 0.5)),
            })
        return validated

    async def analyze_batch(self, messages: List[Message], db: DatabaseRepository) -> Dict[str, int]:
        """Возвращает статистику: {analyzed, errors, skipped}."""
        stats = {"analyzed": 0, "errors": 0, "skipped": 0, "issues_found": 0}

        for message in messages:
            issues, error = await self.analyze_message(message)

            if error:
                # Ошибка анализа — НЕ помечаем как проанализированное
                logger.warning(f"Сообщение #{message.id}: ошибка анализа, будет повторено")
                stats["errors"] += 1
                continue

            # Сохраняем проблемы (если есть)
            for issue in issues:
                await db.save_quality_issue(
                    message_id=message.id,
                    category=issue["category"],
                    severity=issue["severity"],
                    description=issue["description"],
                    score=issue["score"],
                )

            # Помечаем как проанализированное (даже если проблем нет)
            await db.mark_message_analyzed(message.id, error=False)
            stats["analyzed"] += 1
            stats["issues_found"] += len(issues)

            if issues:
                logger.info(f"Сообщение #{message.id}: найдено {len(issues)} проблем")

        return stats
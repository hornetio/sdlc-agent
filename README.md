# SDLC Coding Agent — автоматизация полного цикла разработки в GitHub

Этот репозиторий содержит реализацию автоматизированной агентной системы,
поддерживающей **полный цикл разработки программного обеспечения (SDLC)** внутри GitHub.

Решение разработано в рамках трека **«Coding Agents»** и демонстрирует,
как можно имитировать работу разработчика и ревьюера
с использованием стандартных механизмов GitHub:
**Issues, Pull Requests и GitHub Actions**.

---

## 🎯 Цель проекта

Цель проекта — показать работающий, воспроизводимый SDLC-пайплайн, в котором:

1. Пользователь создаёт **Issue** с описанием задачи  
2. **Code Agent** автоматически:
   - читает Issue
   - анализирует требования
   - вносит изменения в репозиторий
   - создаёт Pull Request
3. **CI/CD pipeline** автоматически запускается
4. **AI Reviewer Agent**:
   - анализирует изменения
   - учитывает результаты CI
   - публикует review и summary в Pull Request
5. При необходимости цикл повторяется (с ограничением по итерациям)

---

## 🧠 Что реализовано

### Code Agent
- Получение и парсинг текста Issue
- Генерация и модификация кода с помощью LLM
- Работа через git:
  - создание ветки
  - commit
  - push
  - Pull Request
- Гарантированное создание PR даже при отсутствии изменений
- Ограничение количества итераций

### AI Reviewer Agent
- Запуск в GitHub Actions
- Анализ diff Pull Request
- Учёт результатов CI/CD
- Публикация summary и комментариев в PR

---

## 🚀 Быстрый запуск

```bash
git clone https://github.com/hornetio/sdlc-agent.git
cd sdlc-agent
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Создайте `.env`:

```env
GITHUB_TOKEN=...
LLM_PROVIDER=openai_compat
LLM_API_KEY=...
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_MODEL=gpt-4o-mini
```

Запуск агента:

```bash
python -m sdlc_agent.cli run-issue --repo hornetio/sdlc-agent --issue 1
```

---

## 🐳 Docker

```bash
docker-compose up -d
```

---

## ✅ Соответствие требованиям

- Полный SDLC внутри GitHub
- Issues / PR / Actions
- CLI Code Agent
- AI Reviewer Agent
- CI/CD
- Воспроизводимость

---

MIT License

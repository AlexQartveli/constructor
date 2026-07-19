# 🇬🇪 AI ვებ-საიტის კონსტრუქტორი / Georgian AI Site Builder

Генератор лендингов на грузинском языке: описание на ქართული → JSON-структура сайта → рендер блоков Hero, Features, Contacts, Booking и Payment.

## Архитектура

```
┌─────────────┐     POST /api/generate      ┌──────────────┐     /api/chat      ┌──────────────┐
│  gui.py     │ ──────────────────────────► │   main.py    │ ─────────────────► │    Ollama    │
│  Streamlit  │ ◄── JSON (UTF-8, U+10A0+)  │   FastAPI    │ ◄───────────────── │ qwen2.5-coder│
│  :8501      │                             │   :8000      │                    │   :11434     │
└─────────────┘                             └──────────────┘                    └──────────────┘
       │                                           │
       │  HTML + Tailwind CDN                      │  1) System prompt → JSON
       ▼                                           │  2) enforce_payment_compliance
  Hero / Features / Contacts                       │  3) force_sanitize_json (glyph map)
  Booking / Payment                                │  4) UTF8JSONResponse (ensure_ascii=False)
```

| Компонент | Файл | Назначение |
|-----------|------|------------|
| **Backend** | `main.py` | FastAPI, Ollama, валидация Pydantic, санитизация грузинского текста |
| **Frontend** | `gui.py` | Streamlit UI, HTML/Tailwind-рендер блоков |
| **LLM** | Ollama | Локальная модель `qwen2.5-coder:7b` |

## Требования

- Windows 10/11
- Python 3.10+ (рекомендуется 3.12)
- [Ollama](https://ollama.com/) с моделью **`qwen2.5-coder:7b`**
- GPU рекомендуется (генерация ~4–15 с в зависимости от промпта)

## Установка (Windows)

```powershell
cd "D:\projects\georgian ai"

python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r requirements.txt

# Модель Ollama (один раз)
ollama pull qwen2.5-coder:7b
```

> **Важно:** backend и frontend запускайте только из `.venv`. Версия `starlette==0.37.2` зафиксирована — более новая ломает `streamlit==1.35.0` (`DEFAULT_EXCLUDED_CONTENT_TYPES`).

## Запуск (Windows)

**Терминал 1 — Ollama** (если ещё не запущен как служба):

```powershell
ollama serve
```

**Терминал 2 — backend (FastAPI):**

```powershell
cd "D:\projects\georgian ai"
.venv\Scripts\Activate.ps1
.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

**Терминал 3 — frontend (Streamlit):**

```powershell
cd "D:\projects\georgian ai"
.venv\Scripts\Activate.ps1
.venv\Scripts\streamlit.exe run gui.py
```

Откройте http://localhost:8501, введите описание на грузинском и нажмите **«Генерировать»**.

## API

### `POST /api/generate`

**Запрос:**

```json
{
  "user_prompt": "სასტუმრო ბათუმში ზღვასთან ახლოს, დაჯავშნა და TBC გადახდა"
}
```

**Ответ:** JSON со структурой `hero`, `features` (3 элемента), `contacts`, опционально `booking` и `payment`. Оплата — только фиат GEL (TBC/BOG), без крипто.

### `GET /api/calendar/export/{room_id}`

Экспорт занятых дат номера в формате `.ics`.

### `POST /api/calendar/import`

Импорт внешнего iCal URL в шахматку бронирования.

### `GET /`

Health-check: `{"status": "ok"}`.

## Структура проекта

```
georgian ai/
├── main.py           # FastAPI backend
├── gui.py            # Streamlit frontend
├── assets/hotel/     # Фото клиента (см. ниже)
├── requirements.txt  # Зависимости Python (pinned)
└── README.md         # Документация
```

## Медиа шаблона (`assets/hotel/`)

В `gui.py` флаг **`USE_DEMO_HOTEL_MEDIA = True`** подключает демо-фото (стоковые URL). Для продакшена установите **`False`** и положите файлы клиента:

| Путь | Назначение | Рекомендуемый размер | Формат |
|------|------------|----------------------|--------|
| `hero/hero.webp` | Hero-баннер | 1920×1080 (16:9), ≥1200 px по ширине | WebP или JPEG |
| `rooms/room-1.webp` … `room-3.webp` | Карточки номеров | 1200×800 (3:2) | WebP или JPEG |
| `gallery/gallery-1.webp` … `gallery-6.webp` | Сетка галереи | 1000×1000 или 1200×900 | WebP или JPEG |
| `services/services.webp` | Блок «სერვისები» | 1200×900 | WebP или JPEG |
| `location/location.webp` | Блок «მდებარეობა» | 1200×800 | WebP или JPEG |

Оптимизация: качество 80–85 для WebP/JPEG, вес до ~300 KB на hero и до ~150 KB на остальные. Имена файлов должны совпадать с путями в `_hotel_media()` в `gui.py`.

Демо-фото — иллюстрации для прототипа и **не** заявляют принадлежность к одному реальному объекту.

## Проверка синтаксиса

```powershell
.venv\Scripts\python.exe -m compileall main.py gui.py
```

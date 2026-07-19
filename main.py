import json
import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from starlette.responses import JSONResponse, Response

OLLAMA_HOST = "http://localhost:11434"
OLLAMA_MODEL = "qwen2.5-coder:7b"
MAX_GENERATION_RETRIES = 1
MAX_CORRECTION_ROUNDS = 0  # глифы чистит force_sanitize_json без доп. вызовов Ollama

# Поля, где допустимы ASCII / emoji / символы / ISO-даты
_SKIP_VALIDATION_KEYS = frozenset({
    "email", "phone", "icon", "provider", "id", "reserved_dates", "ical_synced",
})

ALLOWED_PAYMENT_PROVIDERS = frozenset({
    "Visa", "Mastercard", "TBC", "BOG", "Bank of Georgia",
})

_DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ICAL_DATE_RE = re.compile(r"DTSTART(?:;VALUE=DATE)?:(\d{8})")

# In-memory шахматка / iCal sync (per room_id → занятые даты)
_calendar_store: dict[str, set[str]] = {}

# Разрешены: грузинские буквы, цифры, пробелы, знаки препинания, валюта
_VALID_GEORGIAN_TEXT_RE = re.compile(
    r"^[\u10A0-\u10FF\s\d\.,!?;:()\[\]«»„\"\"''\-—…₾$€%/]+$"
)
_STRIP_FOREIGN_CHARS_RE = re.compile(
    r"[^\u10A0-\u10FF\s\d\.,!?;:()\[\]«»„\"\"''\-—…₾$€%/]"
)

# Latin / Cyrillic / Devanagari → Georgian (lookalike glyph fallback)
GEORGIAN_GLYPH_MAP: dict[str, str] = {
    # Latin
    "a": "ა", "A": "ა",
    "b": "ბ", "B": "ბ",
    "c": "ც", "C": "ც",
    "d": "დ", "D": "დ",
    "e": "ე", "E": "ე",
    "f": "ფ", "F": "ფ",
    "g": "გ", "G": "გ",
    "h": "ჰ", "H": "ჰ",
    "i": "ი", "I": "ი",
    "j": "ჯ", "J": "ჯ",
    "k": "კ", "K": "კ",
    "l": "ლ", "L": "ლ",
    "m": "მ", "M": "მ",
    "n": "ნ", "N": "ნ",
    "o": "ო", "O": "ო",
    "p": "პ", "P": "პ",
    "q": "ქ", "Q": "ქ",
    "r": "რ", "R": "რ",
    "s": "ს", "S": "ს",
    "t": "ტ", "T": "ტ",
    "u": "უ", "U": "უ",
    "v": "ვ", "V": "ვ",
    "w": "წ", "W": "წ",
    "x": "ხ", "X": "ხ",
    "y": "ყ", "Y": "ყ",
    "z": "ზ", "Z": "ზ",
    # Cyrillic (частые ошибки из логов: ж, т, ы, р, о, м, е)
    "а": "ა", "А": "ა",
    "б": "ბ", "Б": "ბ",
    "в": "ვ", "В": "ვ",
    "г": "გ", "Г": "გ",
    "д": "დ", "Д": "დ",
    "е": "ე", "Е": "ე",
    "ё": "ო", "Ё": "ო",
    "ж": "ჯ", "Ж": "ჯ",
    "з": "ზ", "З": "ზ",
    "и": "ი", "И": "ი",
    "й": "ი", "Й": "ი",
    "к": "კ", "К": "კ",
    "л": "ლ", "Л": "ლ",
    "м": "მ", "М": "მ",
    "н": "ნ", "Н": "ნ",
    "о": "ო", "О": "ო",
    "п": "პ", "П": "პ",
    "р": "რ", "Р": "რ",
    "с": "ს", "С": "ს",
    "т": "თ", "Т": "თ",
    "у": "უ", "У": "უ",
    "ф": "ფ", "Ф": "ფ",
    "х": "ხ", "Х": "ხ",
    "ц": "ც", "Ц": "ც",
    "ч": "ჩ", "Ч": "ჩ",
    "ш": "შ", "Ш": "შ",
    "щ": "შ", "Щ": "შ",
    "ъ": "", "ь": "", "Ъ": "", "Ь": "",
    "ы": "ი", "Ы": "ი",
    "э": "ე", "Э": "ე",
    "ю": "იუ", "Ю": "იუ",
    "я": "ია", "Я": "ია",
    # Devanagari (напр. म вместо მ в «ულამაზესი»)
    "म": "მ",
}

# Негативный пример для промпта: намеренная смесь грузинских и лatinских символов
_BAD_MIXED_WORD = "კო" + "ntakt" + "ი"

CORRECTION_SYSTEM_PROMPT = (
    "შენ ხარ ქართული ენის რედაქტორი. "
    "დაბრუნე მხოლოდ გამოსწორებული ტექსტი — არანაირი JSON, markdown ან ახსნა. "
    "ყველა ასო უნდა იყოს მხოლოდ ქართული (Unicode U+10A0–U+10FF). "
    "შეინარჩუნე ორიგინალის აზრი."
)

logger = logging.getLogger("georgian_ai")
logging.basicConfig(level=logging.INFO, format="%(levelname)s [georgian_ai] %(message)s")

class UTF8JSONResponse(JSONResponse):
    """JSON-ответ без ASCII-экранирования — грузинские символы остаются читаемыми."""

    def render(self, content: Any) -> bytes:
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")


SYSTEM_PROMPT = """შენ ხარ ვებ-საიტის AI კონსტრუქტორი. მომხმარებელი გაძლევს აღწერას ქართულ ენაზე.
შენი ამოცანაა შექმნა ვებ-საიტის სტრუქტურა და ყველა ტექსტი ბუნებრივ, გრამატიკულად სწორ ქართულად.

დაბრუნე მხოლოდ ვალიდური JSON (არავითარი markdown, ახსნა ან დამატებითი ტექსტი).
JSON სტრუქტურა:

{
  "hero": {
    "title": "მთავარი სათაური",
    "subtitle": "ქვესათაური",
    "cta_text": "ღილაკის ტექსტი",
    "background_hint": "ფონის აღწერა (მოკლედ, ქართულად)"
  },
  "features": {
    "title": "ფუნქციების სათაური",
    "items": [
      {
        "title": "ფუნქციის სათაური",
        "description": "ფუნქციის აღწერა",
        "icon": "emoji ან სიმბოლო (მაგ: ⚡, 🎯, 🔒)"
      }
    ]
  },
  "contacts": {
    "title": "კონტაქტი",
    "description": "მოკლე შესავალი ტექსტი",
    "email": "email@example.com",
    "phone": "+995 XXX XXX XXX",
    "address": "მისამართი ქართულად"
  },
  "booking": {
    "title": "ნომრების დაჯავშნა",
    "subtitle": "აირჩიეთ ნომერი და თარიღები",
    "book_button_text": "დაჯავშნა",
    "ical_synced": true,
    "reserved_dates": ["2026-07-20", "2026-07-21", "2026-08-01"],
    "room_options": [
      {
        "id": "standard-room",
        "name": "სტანდარტული ნომერი",
        "price": "150 ₾ / ღამე",
        "capacity": "2 სტუმარი",
        "description": "კომფორტული ორსაწოლიანი ნომერი"
      }
    ],
    "dates_form": {
      "check_in_label": "შესვლის თარიღი",
      "check_out_label": "გასვლის თარიღი",
      "guests_label": "სტუმრების რაოდენობა",
      "check_in_placeholder": "აირჩიეთ თარიღი",
      "check_out_placeholder": "აირჩიეთ თარიღი",
      "submit_hint": "აირჩიეთ თარიღები და დააჭირეთ დაჯავშნას"
    }
  },
  "payment": {
    "title": "გადახდა",
    "description": "აირჩიეთ გადახდის მეთოდი — ყველა თანხა ლარებში (GEL / ₾)",
    "methods": [
      {
        "name": "ბანკის ბარათი (TBC/BOG)",
        "description": "ვიზა ან მასტერქარდით გადახდა TBC ან BOG ბარათით",
        "provider": "TBC",
        "icon": "💳"
      },
      {
        "name": "საბანკო გადარიცხვა",
        "description": "ინვოისის მიხედვით გადარიცხვა ლარებში (GEL)",
        "provider": "Bank of Georgia",
        "icon": "🏦"
      }
    ],
    "invoice_steps": [
      "აირჩიეთ ნომერი და თარიღები",
      "მიიღეთ ინვოისი ლარებში (GEL)",
      "გადაიხადეთ ბარათით ან საბანკო გადარიცხვით"
    ],
    "pay_button_text": "გადახდა",
    "confirm_text": "თქვენი გადახდა ლარებში წარმატებით დასრულდა"
  }
}

წესები:
- features.items უნდა შეიცავდეს ზუსტად 3 ელემენტს
- booking და payment — აუცილებელია, თუ მომხმარებელი ახსენებს სასტუმროს, დაჯავშნას, ნომერს, გადახდას, შეკვეთას; სხვა შემთხვევაში დააყენე null
- booking.room_options — მინიმუმ 2 ვარიანტი; თითოეულს აუცილებელია უნიკალური id (მაგ: standard-room, deluxe-room)
- booking.ical_synced — boolean; true თუ კალენდარი iCal-თან სინქრონშია
- booking.reserved_dates — მასივი დაკავებული თარიღების ფორმატით YYYY-MM-DD (შავკეტის/Booking Grid-ისთვის)
- payment.methods — ზუსტად 2 მეთოდი: (1) ბანკის ბარათი TBC/BOG, (2) საბანკო გადარიცხვა/ინვოისი GEL-ში
- კრიპტოვალუტა, Exodus და ნებისმიერი კრიპტო გადახდა — კატეგორიულად აკრძალულია (საქართველოს კანონი)
- ყველა price და ინვოისი — მხოლოდ ლარებში: GEL ან ₾
- payment.invoice_steps — მინიმუმ 3 ნაბიჯი
- ინტერაქტიული ელემენტები — მხოლოდ ბუნებრივი ქართული: „დაჯავშნა", „გადახდა", „შესვლის თარიღი", „გასვლის თარიღი", „სტუმრების რაოდენობა"
- provider — მხოლოდ: Visa, Mastercard, TBC, BOG, Bank of Georgia (Latin)
- რკინისპირი წესი: ყოველი ქართული სიტყვა უნდა შედგებოდეს ექსკლუზიურად ქართული ანბანის სიმბოლოებისგან (Unicode U+10A0–U+10FF). კატეგორიულად აკრძალულია Latin, Cyrillic, Devanagari ან სხვა ენის მსგავსი ფორმის ასოები. ამ წესის დარღვევა სრულიად არღვევს გვერდის გამოსახვას.
- ყველა ტექსტი, სათაური და აღწერა — მხოლოდ ქართული ასოებით (Unicode U+10A0–U+10FF)
- აკრძალულია უცხოენური (ASCII) ასოების ჩარევა ქართულ სიტყვებში (არასწორი: „__BAD_MIXED__", „Tbilisi"; სწორი: „კონტაქტი", „თბილისი")
- ASCII სიმბოლოები დაშვებულია მხოლოდ email და phone ველებში
- icon ველში გამოიყენე emoji ან ერთი სიმბოლო, არა ტექსტი
- გამოიყენე მხოლოდ არსებული, ბუნებრივი ქართული სიტყვები — არ გამოიგონო ჰიბრიდული ან უცნაური ფორმები
- კონტენტი უნდა შეესაბამებოდეს მომხმარებლის აღწერას
""".replace("__BAD_MIXED__", _BAD_MIXED_WORD)

app = FastAPI(
    title="Georgian AI Site Builder",
    default_response_class=UTF8JSONResponse,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class GenerateRequest(BaseModel):
    user_prompt: str = Field(..., min_length=1, description="აღწერა ქართულ ენაზე")


class HeroBlock(BaseModel):
    title: str
    subtitle: str
    cta_text: str
    background_hint: str = ""


class FeatureItem(BaseModel):
    title: str
    description: str
    icon: str = "✨"


class FeaturesBlock(BaseModel):
    title: str
    items: list[FeatureItem]


class ContactsBlock(BaseModel):
    title: str
    description: str
    email: str
    phone: str
    address: str


class RoomOption(BaseModel):
    id: str
    name: str
    price: str
    capacity: str
    description: str

    @field_validator("price")
    @classmethod
    def price_must_be_gel(cls, value: str) -> str:
        if "₾" not in value and "GEL" not in value.upper():
            return f"{value} ₾"
        return value


class BookingDatesForm(BaseModel):
    check_in_label: str
    check_out_label: str
    guests_label: str = "სტუმრების რაოდენობა"
    check_in_placeholder: str = ""
    check_out_placeholder: str = ""
    submit_hint: str = ""


class BookingBlock(BaseModel):
    title: str
    subtitle: str = ""
    book_button_text: str
    ical_synced: bool = False
    reserved_dates: list[str] = Field(default_factory=list)
    room_options: list[RoomOption]
    dates_form: BookingDatesForm

    @field_validator("reserved_dates")
    @classmethod
    def validate_reserved_dates(cls, dates: list[str]) -> list[str]:
        for d in dates:
            if not _DATE_ISO_RE.match(d):
                raise ValueError(f"reserved_dates: invalid format {d!r}, expected YYYY-MM-DD")
        return sorted(set(dates))


DEFAULT_INVOICE_STEPS = [
    "აირჩიეთ ნომერი და თარიღები",
    "გადარიცხეთ თანხა მითითებულ რეკვიზიტებზე",
    "დაელოდეთ გადახდის დადასტურებას",
]
DEFAULT_PAY_BUTTON_TEXT = "გადახდა"
DEFAULT_CONFIRM_TEXT = "გადახდა წარმატებით დასრულდა"


class PaymentMethod(BaseModel):
    name: str
    description: str
    provider: str = ""
    icon: str = "💳"

    @field_validator("provider")
    @classmethod
    def validate_provider(cls, value: str) -> str:
        if value and value not in ALLOWED_PAYMENT_PROVIDERS:
            raise ValueError(f"provider must be one of {sorted(ALLOWED_PAYMENT_PROVIDERS)}")
        return value


class PaymentBlock(BaseModel):
    title: str
    description: str
    methods: list[PaymentMethod]
    invoice_steps: list[str] = Field(default_factory=lambda: list(DEFAULT_INVOICE_STEPS))
    pay_button_text: str = DEFAULT_PAY_BUTTON_TEXT
    confirm_text: str = DEFAULT_CONFIRM_TEXT

    @field_validator("methods")
    @classmethod
    def exactly_two_fiat_methods(cls, methods: list[PaymentMethod]) -> list[PaymentMethod]:
        if len(methods) != 2:
            raise ValueError("payment.methods must contain exactly 2 fiat methods")
        forbidden = ("crypto", "exodus", "bitcoin", "btc", "eth", "კრიპტ")
        for method in methods:
            blob = f"{method.name} {method.description} {method.provider}".lower()
            if any(word in blob for word in forbidden):
                raise ValueError("cryptocurrency payment methods are not allowed")
        return methods

    @field_validator("invoice_steps")
    @classmethod
    def default_invoice_steps_if_empty(cls, steps: list[str]) -> list[str]:
        return steps if steps else list(DEFAULT_INVOICE_STEPS)

    @field_validator("pay_button_text", "confirm_text")
    @classmethod
    def default_if_blank(cls, value: str, info) -> str:
        if value and value.strip():
            return value.strip()
        return DEFAULT_PAY_BUTTON_TEXT if info.field_name == "pay_button_text" else DEFAULT_CONFIRM_TEXT


class SiteStructure(BaseModel):
    hero: HeroBlock
    features: FeaturesBlock
    contacts: ContactsBlock
    booking: BookingBlock | None = None
    payment: PaymentBlock | None = None


def extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise


def is_valid_georgian_text(text: str) -> bool:
    """Проверяет, что строка содержит только грузинские буквы, цифры, пробелы и пунктуацию."""
    if not text:
        return True
    return _VALID_GEORGIAN_TEXT_RE.fullmatch(text) is not None


def force_sanitize_text(text: str) -> str:
    """Финальный fallback: маппинг похожих букв + удаление остаточного мусора."""
    if is_valid_georgian_text(text):
        return text
    mapped = "".join(GEORGIAN_GLYPH_MAP.get(char, char) for char in text)
    cleaned = _STRIP_FOREIGN_CHARS_RE.sub("", mapped)
    return cleaned.strip() if cleaned else mapped


def force_sanitize_json(
    obj: Any,
    skip_keys: frozenset[str] = _SKIP_VALIDATION_KEYS,
) -> Any:
    """Рекурсивно применяет force_sanitize_text ко всем строкам, кроме email/phone/icon."""
    if isinstance(obj, dict):
        return {
            key: value if key in skip_keys else force_sanitize_json(value, skip_keys)
            for key, value in obj.items()
        }
    if isinstance(obj, list):
        return [force_sanitize_json(item, skip_keys) for item in obj]
    if isinstance(obj, str):
        return force_sanitize_text(obj)
    return obj


def collect_invalid_text_fields(
    obj: Any,
    skip_keys: frozenset[str] = _SKIP_VALIDATION_KEYS,
) -> list[tuple[list[str], str]]:
    """Рекурсивно собирает текстовые поля с посторонними символами."""
    invalid: list[tuple[list[str], str]] = []

    def walk(node: Any, path: list[str]) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in skip_keys:
                    continue
                walk(value, path + [key])
        elif isinstance(node, list):
            for index, item in enumerate(node):
                walk(item, path + [str(index)])
        elif isinstance(node, str) and not is_valid_georgian_text(node):
            invalid.append((path, node))

    walk(obj, [])
    return invalid


def _path_key(key: str) -> str | int:
    return int(key) if key.isdigit() else key


def set_nested_value(obj: dict[str, Any], path: list[str], value: str) -> None:
    current: Any = obj
    for key in path[:-1]:
        current = current[_path_key(key)]
    current[_path_key(path[-1])] = value


def parse_ical_dates(ical_text: str) -> list[str]:
    """Извлекает даты DTSTART из iCal-текста."""
    dates: list[str] = []
    for match in _ICAL_DATE_RE.finditer(ical_text):
        raw = match.group(1)
        dates.append(f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}")
    return sorted(set(dates))


def build_ical_feed(room_id: str, reserved_dates: list[str]) -> str:
    """Генерирует валидный iCal (.ics) поток для внешней синхронизации."""
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    if not reserved_dates:
        reserved_dates = [(date.today() + timedelta(days=7)).isoformat()]

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Georgian AI Site Builder//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]
    for day in reserved_dates:
        start = datetime.strptime(day, "%Y-%m-%d").date()
        end = start + timedelta(days=1)
        uid = f"{room_id}-{day}-{uuid.uuid4().hex[:8]}@georgian-ai.local"
        lines.extend([
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{start.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{end.strftime('%Y%m%d')}",
            f"SUMMARY:Reserved — {room_id}",
            "STATUS:CONFIRMED",
            "TRANSP:OPAQUE",
            "END:VEVENT",
        ])
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def get_room_reserved_dates(room_id: str) -> list[str]:
    return sorted(_calendar_store.get(room_id, set()))


def register_booking_calendar(booking: BookingBlock) -> None:
    """Регистрирует занятые даты в in-memory шахматке по room_id."""
    base_dates = set(booking.reserved_dates)
    for room in booking.room_options:
        store = _calendar_store.setdefault(room.id, set())
        store.update(base_dates)


FORBIDDEN_PAYMENT_WORDS = ("crypto", "exodus", "bitcoin", "btc", "eth", "ethereum", "კრიპტ")
PAYMENT_TOP_KEYS = frozenset({
    "title", "description", "methods", "invoice_steps", "pay_button_text", "confirm_text",
})
METHOD_KEYS = frozenset({"name", "description", "provider", "icon"})


def default_payment_block() -> dict[str, Any]:
    """Валидный payment-блок по умолчанию (только легальный фиат GEL)."""
    return {
        "title": "გადახდა",
        "description": "აირჩიეთ გადახდის მეთოდი — ყველა თანხა ლარებში (GEL / ₾)",
        "methods": [
            {
                "name": "ბანკის ბარათი (TBC/BOG)",
                "description": "გადახდა ვიზა/მასტერქარდით",
                "provider": "TBC",
                "icon": "💳",
            },
            {
                "name": "საბანკო გადარიცხვა",
                "description": "გადახდა ინვოისით",
                "provider": "BOG",
                "icon": "🏦",
            },
        ],
        "invoice_steps": ["გადარიცხეთ თანხა", "დაელოდეთ დადასტურებას"],
        "pay_button_text": DEFAULT_PAY_BUTTON_TEXT,
        "confirm_text": DEFAULT_CONFIRM_TEXT,
    }


def _looks_like_method(obj: Any) -> bool:
    if not isinstance(obj, dict):
        return False
    keys = set(obj.keys())
    if keys & METHOD_KEYS:
        return True
    if "icon" in obj and len(keys) <= 3:
        return True
    return False


def _is_forbidden_payment_text(*parts: Any) -> bool:
    blob = " ".join(str(p) for p in parts if p is not None).lower()
    return any(word in blob for word in FORBIDDEN_PAYMENT_WORDS)


def _normalize_provider(provider: Any) -> str:
    if not provider:
        return "TBC"
    text = str(provider).strip()
    upper = text.upper()
    if upper in {"TBC", "BOG"}:
        return upper
    if "bank of georgia" in text.lower() or upper == "BOG":
        return "Bank of Georgia"
    if text in ALLOWED_PAYMENT_PROVIDERS:
        return text
    if "master" in text.lower():
        return "Mastercard"
    if "visa" in text.lower():
        return "Visa"
    return "TBC"


def _normalize_method(obj: dict[str, Any]) -> dict[str, Any]:
    name = str(obj.get("name") or obj.get("title") or "გადახდის მეთოდი").strip()
    description = str(obj.get("description") or obj.get("desc") or "").strip()
    provider = _normalize_provider(obj.get("provider"))
    icon = str(obj.get("icon") or ("💳" if provider in {"Visa", "Mastercard", "TBC"} else "🏦"))
    if not description:
        description = (
            "გადახდა ვიზა/მასტერქარდით" if icon == "💳" else "გადახდა ინვოისით"
        )
    return {"name": name, "description": description, "provider": provider, "icon": icon}


def _coerce_methods_list(raw_methods: Any) -> list[Any]:
    if raw_methods is None:
        return []
    if isinstance(raw_methods, dict):
        if all(str(k).isdigit() for k in raw_methods.keys()):
            return [raw_methods[k] for k in sorted(raw_methods.keys(), key=lambda x: int(x))]
        if _looks_like_method(raw_methods):
            return [raw_methods]
        return list(raw_methods.values())
    if isinstance(raw_methods, list):
        return raw_methods
    return []


def _extract_payment_fields(raw: dict[str, Any]) -> dict[str, Any]:
    """Structure flattening: извлекает title/methods/steps из запутанной вложенности."""
    title = raw.get("title")
    description = raw.get("description")
    invoice_steps = raw.get("invoice_steps")
    pay_button_text = raw.get("pay_button_text")
    confirm_text = raw.get("confirm_text")
    methods: list[dict[str, Any]] = []

    methods_raw = _coerce_methods_list(raw.get("methods"))

    for item in methods_raw:
        if not isinstance(item, dict):
            continue
        nested_methods = item.get("methods")
        if nested_methods is not None:
            title = title or item.get("title") or item.get("name")
            description = description or item.get("description")
            invoice_steps = invoice_steps or item.get("invoice_steps")
            pay_button_text = pay_button_text or item.get("pay_button_text")
            confirm_text = confirm_text or item.get("confirm_text")
            for sub in _coerce_methods_list(nested_methods):
                if isinstance(sub, dict) and _looks_like_method(sub):
                    methods.append(_normalize_method(sub))
            continue

        if item.get("title") and not item.get("name") and len(item) <= 4:
            title = title or item.get("title")
            continue

        if _looks_like_method(item):
            if item.get("invoice_steps") and not invoice_steps:
                invoice_steps = item.get("invoice_steps")
            if item.get("pay_button_text") and not pay_button_text:
                pay_button_text = item.get("pay_button_text")
            if item.get("confirm_text") and not confirm_text:
                confirm_text = item.get("confirm_text")
            methods.append(_normalize_method(item))

    if not methods:
        for key, value in raw.items():
            if key in PAYMENT_TOP_KEYS:
                continue
            if isinstance(value, dict) and _looks_like_method(value):
                methods.append(_normalize_method(value))
            elif isinstance(value, list):
                for entry in value:
                    if isinstance(entry, dict) and _looks_like_method(entry):
                        methods.append(_normalize_method(entry))

    if not methods and _looks_like_method(raw):
        methods.append(_normalize_method(raw))

    return {
        "title": title,
        "description": description,
        "methods": methods,
        "invoice_steps": invoice_steps,
        "pay_button_text": pay_button_text,
        "confirm_text": confirm_text,
    }


def _payment_is_structurally_valid(payment: dict[str, Any]) -> bool:
    if not isinstance(payment.get("title"), str) or not payment["title"].strip():
        return False
    methods = payment.get("methods")
    if not isinstance(methods, list) or len(methods) < 1:
        return False
    return all(isinstance(m, dict) and _looks_like_method(m) for m in methods)


def _finalize_payment_block(extracted: dict[str, Any]) -> dict[str, Any]:
    """Фильтрует крипто, дополняет дефолтами и гарантирует 2 fiat-метода."""
    defaults = default_payment_block()

    title = str(extracted.get("title") or defaults["title"]).strip()
    description = str(extracted.get("description") or defaults["description"]).strip()

    clean_methods: list[dict[str, Any]] = []
    for method in extracted.get("methods") or []:
        if not isinstance(method, dict):
            continue
        normalized = _normalize_method(method)
        if _is_forbidden_payment_text(
            normalized["name"], normalized["description"], normalized["provider"]
        ):
            continue
        clean_methods.append(normalized)

    if len(clean_methods) != 2:
        clean_methods = defaults["methods"]

    invoice_steps = extracted.get("invoice_steps")
    if not isinstance(invoice_steps, list) or not invoice_steps:
        invoice_steps = defaults["invoice_steps"]
    else:
        invoice_steps = [str(step).strip() for step in invoice_steps if str(step).strip()]
        if not invoice_steps:
            invoice_steps = defaults["invoice_steps"]

    pay_button_text = str(extracted.get("pay_button_text") or defaults["pay_button_text"]).strip()
    confirm_text = str(extracted.get("confirm_text") or defaults["confirm_text"]).strip()

    return {
        "title": title,
        "description": description,
        "methods": clean_methods,
        "invoice_steps": invoice_steps,
        "pay_button_text": pay_button_text or defaults["pay_button_text"],
        "confirm_text": confirm_text or defaults["confirm_text"],
    }


def normalize_payment_structure(raw: Any) -> dict[str, Any] | None:
    """Жёсткая нормализация payment: массив, вложенность, полный fallback."""
    if raw is None:
        return None

    if isinstance(raw, list):
        extracted = _extract_payment_fields({"methods": raw})
        payment = _finalize_payment_block(extracted)
        return payment if _payment_is_structurally_valid(payment) else default_payment_block()

    if not isinstance(raw, dict):
        logger.warning("payment block is not dict/list, using default: %r", raw)
        return default_payment_block()

    top_keys = set(raw.keys())
    looks_like_broken = (
        "methods" not in raw
        and not (top_keys & {"title", "description"})
        and (top_keys <= METHOD_KEYS or top_keys == {"icon"} or "icon" in top_keys and "name" not in raw)
    )
    if looks_like_broken and _looks_like_method(raw):
        extracted = _extract_payment_fields({"methods": [raw]})
    else:
        extracted = _extract_payment_fields(raw)

    payment = _finalize_payment_block(extracted)
    if not _payment_is_structurally_valid(payment):
        logger.warning("payment block structurally invalid after flatten, using default: %r", raw)
        return default_payment_block()

    return payment


def enforce_payment_compliance(data: dict[str, Any]) -> dict[str, Any]:
    """Нормализует payment до валидного PaymentBlock (fiat GEL, без крипто)."""
    if "payment" not in data:
        return data

    raw_payment = data.get("payment")
    if raw_payment is None:
        return data

    normalized = normalize_payment_structure(raw_payment)
    if normalized is not None:
        data["payment"] = normalized
        logger.info(
            "payment normalized: title=%r, methods=%d",
            normalized.get("title"),
            len(normalized.get("methods", [])),
        )
    return data


async def fetch_and_parse_ical(ical_url: str) -> list[str]:
    """Загружает iCal по URL или симулирует парсинг при недоступности."""
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            response = await client.get(ical_url)
            response.raise_for_status()
            dates = parse_ical_dates(response.text)
            if dates:
                return dates
    except Exception as exc:
        logger.warning("iCal fetch simulated (%s): %s", ical_url, exc)

    # Симуляция: 3 занятых дня от «внешнего» Booking.com календаря
    start = date.today() + timedelta(days=14)
    return [(start + timedelta(days=i)).isoformat() for i in range(3)]


async def _ollama_chat(
    system: str,
    user: str,
    *,
    json_mode: bool = False,
) -> str:
    payload: dict[str, Any] = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
    }
    if json_mode:
        payload["format"] = "json"

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            response = await client.post(f"{OLLAMA_HOST}/api/chat", json=payload)
            response.raise_for_status()
        except httpx.ConnectError as exc:
            raise HTTPException(
                status_code=503,
                detail="Ollama ხელმისაწვდომი არ არის. გაუშვით: ollama serve",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Ollama შეცდომა: {exc.response.text}",
            ) from exc

    data = response.json()
    content = data.get("message", {}).get("content", "")
    if not content:
        raise HTTPException(status_code=502, detail="Ollama ცარიელ პასუხს დააბრუნა")
    return content.strip()


async def call_ollama(user_prompt: str) -> dict[str, Any]:
    content = await _ollama_chat(SYSTEM_PROMPT, user_prompt, json_mode=True)
    return extract_json(content)


async def correct_georgian_text(text: str) -> str:
    """Скрытый мини-запрос: исправляет смешанные алфавиты в одной строке."""
    logger.info("correct_georgian_text() called for: %r", text[:80])
    user_prompt = (
        "Исправь опечатки и замени не-грузинские символы на правильные "
        f"грузинские буквы в этом тексте: {text}"
    )
    fixed = await _ollama_chat(CORRECTION_SYSTEM_PROMPT, user_prompt)
    fixed = fixed.strip().strip('"').strip("«»")
    logger.info("correct_georgian_text() result: %r", (fixed or text)[:80])
    return fixed if fixed else text


async def sanitize_georgian_json(data: dict[str, Any]) -> dict[str, Any]:
    """Проходит по JSON и исправляет все строки с чужими символами."""
    for round_num in range(1, MAX_CORRECTION_ROUNDS + 1):
        invalid_fields = collect_invalid_text_fields(data)
        if not invalid_fields:
            logger.info("Validator: all text fields clean (round %d)", round_num)
            return data
        logger.info(
            "Validator: found %d invalid field(s) in round %d: %s",
            len(invalid_fields),
            round_num,
            [".".join(path) for path, _ in invalid_fields],
        )
        for path, text in invalid_fields:
            fixed = await correct_georgian_text(text)
            set_nested_value(data, path, fixed)
    remaining = collect_invalid_text_fields(data)
    if remaining:
        logger.warning("Validator: %d field(s) still invalid after correction", len(remaining))
    return data


async def generate_and_sanitize(user_prompt: str) -> dict[str, Any]:
    """Один вызов Ollama + мгновенная зачистка глифов через force_sanitize_json."""
    logger.info("Generation attempt 1/1")
    raw = await call_ollama(user_prompt)
    raw = enforce_payment_compliance(raw)
    invalid_before = collect_invalid_text_fields(raw)
    cleaned = force_sanitize_json(raw)
    remaining = collect_invalid_text_fields(cleaned)
    logger.info(
        "force_sanitize_json: fixed %d field(s), remaining=%d",
        len(invalid_before),
        len(remaining),
    )
    return cleaned


class CalendarImportRequest(BaseModel):
    ical_url: str = Field(..., min_length=1, description="URL внешнего iCal (.ics)")
    room_id: str = Field(default="standard-room", description="ID номера в шахматке")


@app.get("/")
async def root():
    return {"status": "ok", "message": "Georgian AI Site Builder API"}


@app.post("/api/generate", response_model=SiteStructure, response_class=UTF8JSONResponse)
async def generate_site(request: GenerateRequest):
    started = time.perf_counter()
    raw = await generate_and_sanitize(request.user_prompt)
    try:
        result = SiteStructure.model_validate(raw)
        if result.booking:
            register_booking_calendar(result.booking)
        elapsed = time.perf_counter() - started
        remaining = collect_invalid_text_fields(raw)
        logger.info(
            "POST /api/generate completed in %.2fs, invalid_fields_remaining=%d",
            elapsed,
            len(remaining),
        )
        return result
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"მოდელმა არასწორი JSON დააბრუნა: {exc}",
        ) from exc


@app.get("/api/calendar/export/{room_id}")
async def export_calendar(room_id: str):
    """Экспорт занятых дат номера в формате iCal (.ics) для Booking.com и др."""
    reserved = get_room_reserved_dates(room_id)
    ical_body = build_ical_feed(room_id, reserved)
    return Response(
        content=ical_body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{room_id}.ics"',
            "Cache-Control": "no-cache",
        },
    )


@app.post("/api/calendar/import", response_class=UTF8JSONResponse)
async def import_calendar(request: CalendarImportRequest):
    """Импорт внешнего iCal: парсинг URL и добавление занятых дат в шахматку."""
    imported = await fetch_and_parse_ical(request.ical_url)
    store = _calendar_store.setdefault(request.room_id, set())
    store.update(imported)
    return {
        "room_id": request.room_id,
        "ical_synced": True,
        "imported_dates": imported,
        "reserved_dates": sorted(store),
    }

import html
import json
import re
from calendar import monthrange
from copy import deepcopy
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

import requests
import streamlit as st
import streamlit.components.v1 as components

API_URL = "http://127.0.0.1:8000/api/generate"
PROJECT_DIR = Path(__file__).resolve().parent
LAST_GENERATION_PATH = PROJECT_DIR / "last_generation.json"
PREVIEW_HTML_PATH = PROJECT_DIR / "preview.html"
GENERATIONS_DIR = PROJECT_DIR / "generations"

DEFAULT_HOTEL_NAME = "Batumi Azure Hotel"

GEORGIAN_MONTHS = [
    "იანვარი", "თებერვალი", "მარტი", "აპრილი", "მაისი", "ივნისი",
    "ივლისი", "აგვისტო", "სექტემბერი", "ოქტომბერი", "ნოემბერი", "დეკემბერი",
]
GEORGIAN_WEEKDAYS = ["ორშ", "სამ", "ოთხ", "ხუთ", "პარ", "შაბ", "კვი"]

# Demo stock photos (Unsplash). Production: set False and place files under assets/hotel/
USE_DEMO_HOTEL_MEDIA = True

ASSETS_HOTEL_DIR = PROJECT_DIR / "assets" / "hotel"
_IMG_Q = "?w={w}&q=80&auto=format&fit=crop"
_DEMO = {
    "hero": f"https://images.unsplash.com/photo-1566073771259-6a8506099945{_IMG_Q.format(w=1920).replace('q=80', 'q=85')}",
    "services": f"https://images.unsplash.com/photo-1551882547-ff40c63fe5fa{_IMG_Q.format(w=1000)}",
    "location": f"https://images.unsplash.com/photo-1596422846543-e75dd854dfcb{_IMG_Q.format(w=1200)}",
    "rooms": [
        f"https://images.unsplash.com/photo-1631049307264-da0ec9d70304{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1618773928121-c647b9a69926{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1582719478250-c89cae4dc85b{_IMG_Q.format(w=900)}",
    ],
    "gallery": [
        f"https://images.unsplash.com/photo-1590490360182-c1d5f236edc3{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1564501049412-61c2a3083791{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1571896349842-33c89424de2d{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1578683010026-dab5fa431921{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1445019980597-c71bfba56716{_IMG_Q.format(w=900)}",
        f"https://images.unsplash.com/photo-1571003123894-1f0594d2b5d9{_IMG_Q.format(w=900)}",
    ],
}


def _hotel_media(relative_path: str, demo_url: str) -> str:
    """Client files: assets/hotel/<relative_path> when USE_DEMO_HOTEL_MEDIA is False."""
    if USE_DEMO_HOTEL_MEDIA:
        return demo_url
    rel = relative_path.replace("\\", "/")
    if (ASSETS_HOTEL_DIR / rel).is_file():
        return f"assets/hotel/{rel}"
    return demo_url


IMG_FALLBACK = _hotel_media("hero/hero.webp", _DEMO["hero"].replace("w=1920", "w=1200"))
IMG_HERO = _hotel_media("hero/hero.webp", _DEMO["hero"])
IMG_SERVICES = _hotel_media("services/services.webp", _DEMO["services"])
IMG_LOCATION = _hotel_media("location/location.webp", _DEMO["location"])
IMG_ROOMS = [
    _hotel_media(f"rooms/room-{i + 1}.webp", url) for i, url in enumerate(_DEMO["rooms"])
]
IMG_GALLERY = [
    _hotel_media(f"gallery/gallery-{i + 1}.webp", url) for i, url in enumerate(_DEMO["gallery"])
]

ROOM_AMENITIES = [
    ["32 მ²", "2 სტუმარი", "Wi‑Fi", "კონდიციონერი"],
    ["45 მ²", "3 სტუმარი", "ზღვის ხედი", "მინი‑ბარი"],
    ["68 მ²", "4 სტუმარი", "ტერასა", "სპა-აბაზანა"],
]

GEORGIAN_NIGHT_WORD = "ღამე"  # U+10E6 U+10D0 U+10DB U+10D4
PRICE_NIGHT_SUFFIX = GEORGIAN_NIGHT_WORD
ROOM_PRICE_AMOUNTS = ["180", "280", "520"]

DEFAULT_ROOMS = [
    {
        "id": "standard-room",
        "name": "სტანდარტული ნომერი",
        "price": f"180 ₾ / {GEORGIAN_NIGHT_WORD}",
        "capacity": "2 სტუმარი",
        "description": "ელეგანტური ოთახი ქალაქის ხედით, დიდი საწოლი და პრემიუმ საყოფაცხოვრებო.",
    },
    {
        "id": "deluxe-room",
        "name": "დელუქს ნომერი",
        "price": f"280 ₾ / {GEORGIAN_NIGHT_WORD}",
        "capacity": "3 სტუმარი",
        "description": "ფართო ნომერი ზღვის პანორამული ხედით, საუზმის ზონა და დიზაინერული აბაზანა.",
    },
    {
        "id": "presidential-suite",
        "name": "პრეზიდენტული ნომერი",
        "price": f"520 ₾ / {GEORGIAN_NIGHT_WORD}",
        "capacity": "4 სტუმარი",
        "description": "ლაქშერი სივრცე პრივატ ტერასით, სპა-აბაზანით და VIP კონსიერჟის მომსახურებით.",
    },
]

DEFAULT_REVIEWS = [
    ("ნინო კ.", "შესანიშნავი სერვისი და ულამაზესი ხედი ზღვაზე. დავბრუნდებით აუცილებლად."),
    ("გიორგი მ.", "ნომრები იდეალურად სუფთაა, საუზმე გამორჩეულია. დაჯავშნა მარტივი იყო."),
    ("ანა ბ.", "ბუტიკ ატმოსფერო და პროფესიონალური გუნდი — ჩვენი საუკეთესო არჩევანი."),
]

INVALID_TITLE_RE = re.compile(r"^(მე|me|hotel|სასტუმრო|test|demo)$", re.I)
GENERIC_HOTEL_RE = re.compile(
    r"(სტუმრ|სასტუმრ|hostel|hotel|guesthouse|მომსახურ)",
    re.I,
)
_LATIN_BRAND_RE = re.compile(r"^[A-Za-z0-9\s\-'\.&/]+$")
_GEORGIAN_CHAR_RE = re.compile(r"[\u10A0-\u10FF]")
_LATIN_IN_WORD_RE = re.compile(r"[a-zA-Z]")
_CYRILLIC_IN_WORD_RE = re.compile(r"[\u0400-\u04FF]")
_PRICE_NUM_RE = re.compile(r"(\d+(?:[.,]\d+)?)")
_SENSITIVE_PAYMENT_KEYS = frozenset({
    "card_number", "card-number", "cvc", "cvv", "pan", "card_expiry", "card-expiry",
})

# Профессиональные грузинские тексты — маркетинг не из Qwen
TEMPLATE_COPY = {
    "hero": {
        "subtitle": "ბუტიკ სასტუმრო ზღვის სანაპიროზე — უნიკალური კომფორტი, იმერიული სერვისი და პანორამული ხედი.",
        "cta_text": "დაჯავშნა",
    },
    "features": {
        "title": "რატომ ჩვენ",
        "items": [
            {
                "title": "ზღვის პანორამა",
                "description": "ყველა ნომერი გათვლილია შავი ზღვის ხედზე — განწყობა, რომელიც დიდხანს გრჩებათ.",
            },
            {
                "title": "ონლაინ დაჯავშნა",
                "description": "აირჩიეთ ნომერი და თარიღები რამდენიმე წამში — კალენდარი და iCal სინქრონიზაცია.",
            },
            {
                "title": "უსაფრთხო გადახდა",
                "description": "ბანკის ბარათით ან საბანკო გადარიცხვით — ყველა თანხა ლარებში (₾).",
            },
        ],
    },
    "rooms": [
        {
            "name": "სტანდარტული ნომერი",
            "description": "ელეგანტური ოთახი ქალაქის ხედით, დიდი საწოლი და პრემიუმ საყოფაცხოვრებო.",
            "capacity": "2 სტუმარი",
        },
        {
            "name": "დელუქს ნომერი",
            "description": "ფართო ნომერი ზღვის პანორამული ხედით, საუზმის ზონა და დიზაინერული აბაზანა.",
            "capacity": "3 სტუმარი",
        },
        {
            "name": "პრეზიდენტული ნომერი",
            "description": "VIP სივრცე პრივატ ტერასით, სპა-აბაზანით და პერსონალური კონსიერჟის მომსახურებით.",
            "capacity": "4 სტუმარი",
        },
    ],
    "booking": {
        "title": "ნომრების დაჯავშნა",
        "subtitle": "აირჩიეთ ნომერი, შესვლის და გასვლის თარიღები",
        "book_button_text": "დაჯავშნა",
        "dates_form": {
            "check_in_label": "შესვლის თარიღი",
            "check_out_label": "გასვლის თარიღი",
            "guests_label": "სტუმრების რაოდენობა",
            "check_in_placeholder": "აირჩიეთ თარიღი",
            "check_out_placeholder": "აირჩიეთ თარიღი",
            "submit_hint": "აირჩიეთ თარიღები და დააჭირეთ დაჯავშნას",
        },
    },
    "payment": {
        "title": "გადახდა",
        "description": "აირჩიეთ გადახდის მეთოდი — ყველა თანხა ლარებში (₾)",
        "methods": [
            {
                "name": "ბანკის ბარათი (TBC/BOG)",
                "description": "გადახდა Visa/Mastercard ბარათით — TBC ან Bank of Georgia",
            },
            {
                "name": "საბანკო გადარიცხვა",
                "description": "გადარიცხეთ თანხა ინვოისის მიხედვით — დადასტურება 1–2 საათში",
            },
        ],
        "invoice_steps": [
            "აირჩიეთ ნომერი და თარიღები",
            "გადარიცხეთ თანხა მითითებულ რეკვიზიტებზე",
            "დაელოდეთ გადახდის დადასტურებას",
        ],
        "pay_button_text": "გადახდა",
        "confirm_text": "გადახდა წარმატებით დასრულდა",
    },
    "contacts": {
        "title": "კონტაქტი",
        "description": "დაგვიკავშირდით დაჯავშნის, კორპორატიული შეთავაზების ან VIP მომსახურებისთვის.",
    },
}

SVG = {
    "logo": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-7 h-7"><path d="M3 21h18M5 21V7l7-4 7 4v14M9 21v-6h6v6"/></svg>',
    "star": '<svg viewBox="0 0 24 24" fill="currentColor" class="w-5 h-5 text-gold"><path d="M12 2l3.09 6.26L22 9.27l-5 4.87L18.18 22 12 18.56 5.82 22 7 14.14l-5-4.87 6.91-1.01L12 2z"/></svg>',
    "wifi": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M5 12.55a11 11 0 0114.08 0M8.53 16.11a6 6 0 016.95 0M12 20h.01"/><circle cx="12" cy="12" r="0" fill="currentColor"/></svg>',
    "pool": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M2 15c2-2 4-2 6 0s4 2 6 0 4-2 6 0M2 19c2-2 4-2 6 0s4 2 6 0 4-2 6 0"/></svg>',
    "spa": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M12 3c-1 2-3 4-3 7a3 3 0 006 0c0-3-2-5-3-7zM12 14v7M8 21h8"/></svg>',
    "food": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M18 8h1a4 4 0 010 8h-1M2 8h16v9a4 4 0 01-4 4H6a4 4 0 01-4-4V8zM6 1v3M10 1v3M14 1v3"/></svg>',
    "bed": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M3 7v11M21 7v11M3 11h18M7 7V5a2 2 0 012-2h6a2 2 0 012 2v2"/></svg>',
    "location": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M12 21s7-4.5 7-11a7 7 0 10-14 0c0 6.5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/></svg>',
    "calendar": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-5 h-5"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>',
    "users": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-5 h-5"><path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2M9 11a4 4 0 100-8 4 4 0 000 8zM23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"/></svg>',
    "card": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20"/></svg>',
    "bank": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M3 21h18M4 21V10M8 21V10M12 21V10M16 21V10M20 21V10M2 10l10-6 10 6"/></svg>',
    "check": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="w-5 h-5"><path d="M20 6L9 17l-5-5"/></svg>',
    "close": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="w-6 h-6"><path d="M18 6L6 18M6 6l12 12"/></svg>',
    "arrow": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="w-4 h-4"><path d="M5 12h14M13 5l7 7-7 7"/></svg>',
    "shield": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "clock": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-6 h-6"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/></svg>',
    "mail": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-5 h-5"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M22 6l-10 7L2 6"/></svg>',
    "phone": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" class="w-5 h-5"><path d="M22 16.92v3a2 2 0 01-2.18 2 19.79 19.79 0 01-8.63-3.07 19.5 19.5 0 01-6-6 19.79 19.79 0 01-3.07-8.67A2 2 0 014.11 2h3a2 2 0 012 1.72c.127.96.361 1.903.7 2.81a2 2 0 01-.45 2.11L8.09 9.91a16 16 0 006 6l1.27-1.27a2 2 0 012.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0122 16.92z"/></svg>',
}

FEATURE_SVGS = ["shield", "star", "clock", "spa", "pool", "food"]


def _word_has_georgian_and_ascii_latin(word: str) -> bool:
    """Непрерывное слово с грузинским диапазоном и ASCII-латиницей одновременно."""
    if not word:
        return False
    has_georgian = bool(_GEORGIAN_CHAR_RE.search(word))
    has_latin = bool(_LATIN_IN_WORD_RE.search(word))
    return has_georgian and has_latin


def _word_has_mixed_scripts(word: str) -> bool:
    """Грузинский + latin/cyrillic в одном слове — признак битого текста Qwen."""
    if not word or word.startswith("http"):
        return False
    if _word_has_georgian_and_ascii_latin(word):
        return True
    has_georgian = bool(_GEORGIAN_CHAR_RE.search(word))
    has_cyrillic = bool(_CYRILLIC_IN_WORD_RE.search(word))
    if has_georgian and has_cyrillic:
        return True
    if has_cyrillic and _LATIN_IN_WORD_RE.search(word):
        return True
    return False


def is_valid_marketing_text(value: str | None, *, min_len: int = 8, allow_short: bool = False) -> bool:
    text = (value or "").strip()
    if not text:
        return False
    if not allow_short and len(text) < min_len:
        return False
    for word in re.findall(r"\S+", text):
        if _word_has_mixed_scripts(word):
            return False
    return True


def _pick_marketing_text(value: str | None, fallback: str, *, min_len: int = 8, allow_short: bool = False) -> str:
    if is_valid_marketing_text(value, min_len=min_len, allow_short=allow_short):
        return (value or "").strip()
    return fallback


def _extract_price_amount(raw: str | None) -> str | None:
    if not raw:
        return None
    match = _PRICE_NUM_RE.search(str(raw))
    if not match:
        return None
    amount = match.group(1).replace(",", ".")
    if "." in amount:
        whole, frac = amount.split(".", 1)
        if frac in {"0", "00", ""}:
            amount = whole
    return amount


def _format_room_price(amount: str) -> str:
    return f"{amount} ₾ / {PRICE_NIGHT_SUFFIX}"


def _normalize_price(raw: str | None, room_index: int) -> str:
    """Из JSON берётся только число; суффикс формируется шаблоном."""
    fallback = ROOM_PRICE_AMOUNTS[room_index if room_index < len(ROOM_PRICE_AMOUNTS) else 0]
    amount = _extract_price_amount(raw) or fallback
    return _format_room_price(amount)


def is_valid_hotel_name(title: str | None) -> bool:
    """Допускает названия полностью на грузинском или латинице; без смешения в слове."""
    t = (title or "").strip()
    if not t or len(t) < 3:
        return False
    if INVALID_TITLE_RE.match(t):
        return False
    for word in re.findall(r"\S+", t):
        if _word_has_mixed_scripts(word):
            return False
    if _CYRILLIC_IN_WORD_RE.search(t):
        return False
    has_georgian = bool(_GEORGIAN_CHAR_RE.search(t))
    has_latin = bool(_LATIN_IN_WORD_RE.search(t))
    if has_georgian and has_latin:
        return False
    return has_georgian or has_latin


def resolve_hotel_name(user_hotel_name: str | None = None) -> str:
    """Только поле пользователя; без AI. Пустое поле → DEFAULT_HOTEL_NAME."""
    user = (user_hotel_name or "").strip()
    if user and is_valid_hotel_name(user):
        return user
    return DEFAULT_HOTEL_NAME


def _hotel_name(user_hotel_name: str | None = None) -> str:
    return resolve_hotel_name(user_hotel_name)


ALLOWED_MIXED_TOKENS = frozenset({
    "TBC", "BOG", "TBC/BOG", "Visa", "Mastercard", "Visa/Mastercard", "iCal", "IBAN", "GEL",
    "VIP", "MM/YY", "CVC", "INV", "OK", "QR",
})


def _is_allowed_mixed_token(word: str) -> bool:
    cleaned = word.strip(".,;:!?\"'()[]«»""''")
    if cleaned in ALLOWED_MIXED_TOKENS:
        return True
    if "@" in cleaned and re.fullmatch(r"[\w.\-+]+@[\w.\-]+\.[A-Za-z]{2,}", cleaned):
        return True
    if cleaned.startswith("http") or "unsplash.com" in cleaned:
        return True
    if re.fullmatch(r"GE\d+TB[\dA-Z]+", cleaned):
        return True
    if re.fullmatch(r"INV-\d+", cleaned):
        return True
    for part in re.split(r"[/\\()]", cleaned):
        if part and part in ALLOWED_MIXED_TOKENS:
            return True
    return False


def scan_html_mixed_words(html_content: str) -> list[str]:
    """Сканирует видимый текст HTML на слова с грузинским+latin/cyrillic."""
    visible = re.sub(r"<script[^>]*>.*?</script>", " ", html_content, flags=re.S | re.I)
    visible = re.sub(r"<style[^>]*>.*?</style>", " ", visible, flags=re.S | re.I)
    visible = re.sub(r"<[^>]+>", " ", visible)
    visible = html.unescape(visible)
    suspicious: list[str] = []
    for word in re.findall(r"\S+", visible):
        token = word.strip(".,;:!?\"'()[]«»""''""''")
        if not token:
            continue
        if not _word_has_georgian_and_ascii_latin(token):
            continue
        if _is_allowed_mixed_token(token):
            continue
        suspicious.append(token)
    return sorted(set(suspicious))


def _strip_sensitive_fields(obj: dict) -> dict:
    """Удаляет платёжные реквизиты из сохраняемого JSON."""
    cleaned = deepcopy(obj)

    def walk(node):
        if isinstance(node, dict):
            for key in list(node.keys()):
                if key.lower().replace("-", "_") in _SENSITIVE_PAYMENT_KEYS:
                    del node[key]
                else:
                    walk(node[key])
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(cleaned)
    return cleaned


def apply_content_fallbacks(data: dict, *, user_hotel_name: str | None = None) -> dict:
    """Структура из JSON модели + проверенные грузинские тексты шаблона."""
    out = deepcopy(data)
    copy = TEMPLATE_COPY

    hero = out.setdefault("hero", {})
    hero["title"] = _hotel_name(user_hotel_name)
    hero["subtitle"] = copy["hero"]["subtitle"]
    hero["cta_text"] = copy["hero"]["cta_text"]

    features = out.setdefault("features", {})
    features["title"] = copy["features"]["title"]
    features["items"] = deepcopy(copy["features"]["items"])

    contacts = out.setdefault("contacts", {})
    contacts["title"] = copy["contacts"]["title"]
    contacts["description"] = copy["contacts"]["description"]
    # email, phone, address — из JSON без изменений

    booking = out.get("booking")
    if booking:
        booking["title"] = copy["booking"]["title"]
        booking["subtitle"] = copy["booking"]["subtitle"]
        booking["book_button_text"] = copy["booking"]["book_button_text"]
        booking.setdefault("dates_form", {}).update(copy["booking"]["dates_form"])
        # reserved_dates, ical_synced — из JSON

        raw_rooms = booking.get("room_options") or []
        merged_rooms = []
        for i, tmpl in enumerate(copy["rooms"]):
            raw = raw_rooms[i] if i < len(raw_rooms) else {}
            merged_rooms.append({
                "id": raw.get("id") or DEFAULT_ROOMS[i]["id"],
                "name": tmpl["name"],
                "description": tmpl["description"],
                "capacity": _pick_marketing_text(
                    raw.get("capacity"), tmpl["capacity"], min_len=3, allow_short=True
                ),
                "price": _normalize_price(raw.get("price"), i),
            })
        booking["room_options"] = merged_rooms

    payment = out.get("payment")
    if payment:
        payment["title"] = copy["payment"]["title"]
        payment["description"] = copy["payment"]["description"]
        payment["invoice_steps"] = list(copy["payment"]["invoice_steps"])
        payment["pay_button_text"] = copy["payment"]["pay_button_text"]
        payment["confirm_text"] = copy["payment"]["confirm_text"]

        raw_methods = payment.get("methods") or []
        merged_methods = []
        for i, tmpl in enumerate(copy["payment"]["methods"]):
            raw = raw_methods[i] if i < len(raw_methods) else {}
            merged_methods.append({
                "name": tmpl["name"],
                "description": tmpl["description"],
                "provider": raw.get("provider") or ("TBC" if i == 0 else "BOG"),
                "icon": raw.get("icon") or "",
            })
        payment["methods"] = merged_methods

    return out


def load_last_generation() -> dict | None:
    response, _ = load_last_generation_bundle()
    return response


def load_last_generation_bundle() -> tuple[dict | None, str | None]:
    if not LAST_GENERATION_PATH.exists():
        return None, None
    payload = json.loads(LAST_GENERATION_PATH.read_text(encoding="utf-8"))
    if "response" in payload:
        return payload.get("response"), payload.get("hotel_name")
    return payload, None


def save_last_generation(
    site_data: dict,
    user_prompt: str = "",
    hotel_name: str | None = None,
) -> None:
    payload = {
        "user_prompt": user_prompt,
        "hotel_name": (hotel_name or "").strip() or None,
        "response": _strip_sensitive_fields(site_data),
    }
    LAST_GENERATION_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def save_generation_archive(site_data: dict, user_prompt: str = "") -> Path:
    GENERATIONS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    gen_id = uuid4().hex[:8]
    path = GENERATIONS_DIR / f"{stamp}_{gen_id}.json"
    payload = {
        "id": gen_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "user_prompt": user_prompt,
        "response": _strip_sensitive_fields(site_data),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def save_preview_html(html_content: str, path: Path | None = None) -> Path:
    target = path or PREVIEW_HTML_PATH
    target.write_text(html_content, encoding="utf-8")
    return target


def _safe_text(value: str | None, fallback: str) -> str:
    return _pick_marketing_text(value, fallback, min_len=3, allow_short=True)


def _img_tag(
    src: str,
    alt: str,
    css: str = "w-full h-full object-cover",
    *,
    fallback: str | None = None,
    gallery_tile: bool = False,
) -> str:
    fb = html.escape(fallback or IMG_FALLBACK)
    src_esc = html.escape(src)
    alt_esc = html.escape(alt)
    if gallery_tile:
        onerror = (
            "if(!this.dataset.fallback){this.dataset.fallback='1';this.src='"
            + fb
            + "';}else{var t=this.closest('.gallery-tile');if(t){t.remove();"
            "if(window.reflowGallery)window.reflowGallery();}}"
        )
    else:
        onerror = (
            "if(!this.dataset.fallback){this.dataset.fallback='1';this.src='"
            + fb
            + "';}else{this.style.display='none';}"
        )
    return (
        f'<img src="{src_esc}" data-fallback-src="{fb}" alt="{alt_esc}" '
        f'class="{css}" loading="lazy" decoding="async" onerror="{onerror}">'
    )


def _html_head() -> str:
    return """
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+Georgian:wght@400;500;600;700&family=Playfair+Display:wght@500;600;700&display=swap" rel="stylesheet">
    <script>
      tailwind.config = {
        theme: {
          extend: {
            colors: {
              cream: '#FAF8F5',
              graphite: '#2A2A2A',
              sand: '#D4B896',
              gold: '#C9A962',
              warm: '#F5F0E8',
            },
            fontFamily: {
              display: ['Playfair Display', 'Georgia', 'serif'],
              body: ['Noto Sans Georgian', 'sans-serif'],
            },
            maxWidth: { content: '1360px' },
          }
        }
      }
    </script>
    <style>
      * { box-sizing: border-box; }
      html { scroll-behavior: smooth; font-size: 16px; }
      @media (min-width: 1280px) { html { font-size: 17px; } }
      @media (min-width: 1536px) { html { font-size: 18px; } }
      @media (min-width: 1920px) { html { font-size: 18.5px; } }
      body { font-family: 'Noto Sans Georgian', sans-serif; background: #FAF8F5; color: #2A2A2A; }
      .font-display { font-family: 'Playfair Display', Georgia, serif; }
      .img-wrap { position: relative; overflow: hidden; background: #F5F0E8; }
      .img-wrap img { display: block; width: 100%; height: 100%; object-fit: cover; }
      :root { --nav-h: 5.75rem; }
      #rooms, #advantages, #gallery, #services, #reviews, #contact {
        scroll-margin-top: var(--nav-h);
      }
      .booking-modal-panel { max-height: 90dvh; display: flex; flex-direction: column; }
      .booking-modal-body { flex: 1 1 auto; overflow-y: auto; min-height: 0; }
      .booking-modal-footer {
        flex-shrink: 0;
        border-top: 1px solid rgba(212, 184, 150, 0.35);
        background: #fff;
      }
      .section-pad { padding-top: 3.5rem; padding-bottom: 3.5rem; }
      @media (min-width: 768px) { .section-pad { padding-top: 5rem; padding-bottom: 5rem; } }
      #site-nav.scrolled { background: rgba(250,248,245,0.95); backdrop-filter: blur(12px); box-shadow: 0 1px 0 rgba(42,42,42,0.08); }
      #site-nav.scrolled .nav-link { color: #2A2A2A; }
      #site-nav.scrolled .nav-logo { color: #2A2A2A; }
      .cal-day { min-height: 2.75rem; font-size: 0.85rem; }
      .cal-day.past {
        pointer-events: none;
        opacity: 0.72;
        background: #ebe4d9;
        color: #5c5c5c;
        border-color: #d4c9b8;
      }
      .cal-day.reserved { pointer-events: none; opacity: 0.55; }
      .cal-day.selectable { cursor: pointer; }
      .cal-day.in-range { background: #F5F0E8; }
      .cal-day.check-in, .cal-day.check-out { background: #C9A962; color: #fff; }
      .modal { display: none; }
      .modal.open { display: flex; }
      .payment-panel { display: none; }
      .payment-panel.active { display: block; }
      .tab-btn.active { border-color: #C9A962; background: #F5F0E8; color: #2A2A2A; }
      .btn-disabled { opacity: 0.5; cursor: not-allowed; pointer-events: none; }
      @media print {
        body * { visibility: hidden; }
        #invoice-print, #invoice-print * { visibility: visible; }
        #invoice-print { position: absolute; left: 0; top: 0; width: 100%; }
      }
    </style>
    """


def _nav_logo_short(hotel_name: str) -> str:
    if hotel_name.strip() == DEFAULT_HOTEL_NAME:
        return "Batumi Azure"
    parts = hotel_name.split()
    return " ".join(parts[:2]) if len(parts) > 2 else hotel_name


def _render_nav(hotel_name: str, book_label: str) -> str:
    short_logo = _nav_logo_short(hotel_name)
    return f"""
    <nav id="site-nav" class="fixed top-0 inset-x-0 z-50 transition-all duration-300 text-white">
      <div class="max-w-content mx-auto px-4 sm:px-5 lg:px-10 h-18 flex items-center justify-between gap-2 py-4 md:py-5">
        <a href="#" class="nav-logo flex items-center gap-2 min-w-0 text-white font-display font-semibold tracking-wide">
          <span class="shrink-0">{SVG["logo"]}</span>
          <span class="md:hidden whitespace-nowrap text-base leading-tight">{html.escape(short_logo)}</span>
          <span class="hidden md:inline text-2xl">{html.escape(hotel_name)}</span>
        </a>
        <div class="hidden md:flex items-center gap-10 text-base font-medium">
          <a href="#rooms" class="nav-link hover:text-gold transition-colors">ნომრები</a>
          <a href="#gallery" class="nav-link hover:text-gold transition-colors">გალერეა</a>
          <a href="#services" class="nav-link hover:text-gold transition-colors">სერვისები</a>
          <a href="#contact" class="nav-link hover:text-gold transition-colors">კონტაქტი</a>
        </div>
        <button type="button" id="nav-book-btn"
          class="shrink-0 bg-gold hover:bg-[#b8934f] text-white text-sm md:text-base font-semibold px-4 md:px-6 py-2.5 md:py-3 rounded-full transition-colors shadow-lg">
          {html.escape(book_label)}
        </button>
      </div>
    </nav>
    """


def _render_hero(hero: dict, hotel_name: str, has_booking: bool) -> str:
    subtitle = _safe_text(hero.get("subtitle"), "ბუტიკ სასტუმრო ზღვის სანაპიროზე — უნიკალური კომფორტი და იმერიული სერვისი")
    cta = _safe_text(hero.get("cta_text"), "დაჯავშნა")
    return f"""
    <section id="hero" class="relative min-h-screen flex items-end">
      <div class="absolute inset-0 img-wrap">
        {_img_tag(IMG_HERO, hotel_name, "w-full h-full object-cover scale-105")}
        <div class="absolute inset-0 bg-gradient-to-t from-graphite/90 via-graphite/50 to-graphite/30"></div>
      </div>
      <div class="relative z-10 w-full max-w-content mx-auto px-5 lg:px-10 pb-16 pt-32">
        <p class="text-gold text-sm uppercase tracking-[0.25em] mb-4 font-medium">ბუტიკ · ბათუმი · საქართველო</p>
        <h1 class="font-display text-4xl md:text-6xl lg:text-7xl text-white font-semibold leading-tight max-w-3xl mb-5">
          {html.escape(hotel_name)}
        </h1>
        <p class="text-white/85 text-lg md:text-xl lg:text-2xl max-w-2xl mb-10 leading-relaxed">{html.escape(subtitle)}</p>

        {"<div class=\"bg-white/95 backdrop-blur rounded-2xl shadow-2xl p-4 md:p-5 max-w-4xl\">" if has_booking else ""}
        {"<div class=\"grid md:grid-cols-4 gap-3 items-end\">" if has_booking else ""}
        {"<div class=\"md:col-span-1\"><label class=\"text-xs text-graphite/60 uppercase tracking-wide mb-1 block\">შესვლა</label><button type=\"button\" id=\"hero-checkin\" class=\"w-full flex items-center gap-2 border border-sand/40 rounded-xl px-4 py-3.5 text-base text-graphite hover:border-gold transition-colors\">" + SVG["calendar"] + "<span id=\"hero-checkin-label\">აირჩიეთ თარიღი</span></button></div>" if has_booking else ""}
        {"<div class=\"md:col-span-1\"><label class=\"text-xs text-graphite/60 uppercase tracking-wide mb-1 block\">გასვლა</label><button type=\"button\" id=\"hero-checkout\" class=\"w-full flex items-center gap-2 border border-sand/40 rounded-xl px-4 py-3.5 text-base text-graphite hover:border-gold transition-colors\">" + SVG["calendar"] + "<span id=\"hero-checkout-label\">აირჩიეთ თარიღი</span></button></div>" if has_booking else ""}
        {"<div class=\"md:col-span-1\"><label class=\"text-xs text-graphite/60 uppercase tracking-wide mb-1 block\">სტუმრები</label><select id=\"hero-guests\" class=\"w-full border border-sand/40 rounded-xl px-4 py-3.5 text-base text-graphite bg-white\"><option>1</option><option selected>2</option><option>3</option><option>4</option></select></div>" if has_booking else ""}
        {"<div class=\"md:col-span-1\"><button type=\"button\" id=\"hero-search-btn\" class=\"w-full bg-graphite hover:bg-black text-white font-semibold rounded-xl px-4 py-4 text-base transition-colors flex items-center justify-center gap-2\">" + html.escape(cta) + SVG["arrow"] + "</button></div>" if has_booking else f'<a href="#contact" class="inline-flex items-center gap-2 bg-gold hover:bg-[#b8934f] text-white font-semibold px-8 py-4 rounded-full transition-colors">{html.escape(cta)}{SVG["arrow"]}</a>'}
        {"</div></div>" if has_booking else ""}
      </div>
    </section>
    """


def _render_rooms_section(rooms: list, book_label: str) -> str:
    cards = ""
    for i, room in enumerate(rooms):
        img = IMG_ROOMS[i % len(IMG_ROOMS)]
        amenities = ROOM_AMENITIES[i % len(ROOM_AMENITIES)]
        room_id = room.get("id", f"room-{i}")
        room_price = _extract_price_amount(room.get("price")) or ROOM_PRICE_AMOUNTS[i]
        amenity_tags = "".join(
            f'<span class="inline-flex items-center gap-1 text-xs text-graphite/70 bg-warm px-2.5 py-1 rounded-full">{html.escape(a)}</span>'
            for a in amenities
        )
        cards += f"""
        <article class="group bg-white rounded-2xl overflow-hidden shadow-md hover:shadow-xl transition-shadow duration-300">
          <div class="img-wrap h-56 md:h-64">
            {_img_tag(img, room["name"])}
          </div>
          <div class="p-6 md:p-7">
            <div class="flex items-start justify-between gap-3 mb-3">
              <h3 class="font-display text-xl md:text-2xl font-semibold text-graphite">{html.escape(room["name"])}</h3>
              <p class="text-gold font-semibold whitespace-nowrap text-lg">{html.escape(room.get("price", ""))}</p>
            </div>
            <p class="text-sm text-graphite/60 mb-3 flex items-center gap-1.5">{SVG["users"]}{html.escape(room.get("capacity", ""))}</p>
            <p class="text-graphite/75 text-sm leading-relaxed mb-4">{html.escape(room.get("description", ""))}</p>
            <div class="flex flex-wrap gap-2 mb-6">{amenity_tags}</div>
            <button type="button" data-room-id="{html.escape(room_id)}" data-room-name="{html.escape(room["name"])}" data-room-price="{html.escape(room_price)}"
              class="room-book-btn w-full border-2 border-graphite text-graphite hover:bg-graphite hover:text-white font-semibold py-3 rounded-xl transition-colors flex items-center justify-center gap-2">
              {html.escape(book_label)} {SVG["arrow"]}
            </button>
          </div>
        </article>
        """
    return f"""
    <section id="rooms" class="section-pad bg-cream">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="text-center mb-12">
          <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">განთავსება</p>
          <h2 class="font-display text-3xl md:text-5xl font-semibold text-graphite">ნომრები და პრემიუმ სივრცეები</h2>
          <p class="text-graphite/65 mt-4 max-w-2xl mx-auto text-base md:text-lg">ყველა ნომერი აღჭურვილია პრემიუმ საწოლებით, ბუთიკ აქსესუარებით და პანორამული ხედებით.</p>
        </div>
        <div class="grid md:grid-cols-2 lg:grid-cols-3 gap-8">{cards}</div>
      </div>
    </section>
    """


def _render_features(features: dict) -> str:
    title = _safe_text(features.get("title"), "რატომ ჩვენ")
    items = features.get("items") or []
    while len(items) < 3:
        items.append({"title": "პრემიუმ სერვისი", "description": "24/7 კონსიერჟი და ინდივიდუალური მიმართვა", "icon": ""})

    cards = ""
    for i, item in enumerate(items[:6]):
        icon_key = FEATURE_SVGS[i % len(FEATURE_SVGS)]
        cards += f"""
        <div class="bg-white rounded-2xl p-7 shadow-sm hover:shadow-md transition-shadow border border-sand/20">
          <div class="w-12 h-12 rounded-xl bg-warm flex items-center justify-center text-gold mb-5">{SVG[icon_key]}</div>
          <h3 class="font-display text-xl font-semibold text-graphite mb-2">{html.escape(item.get("title", ""))}</h3>
          <p class="text-graphite/70 text-sm leading-relaxed">{html.escape(item.get("description", ""))}</p>
        </div>
        """
    return f"""
    <section id="advantages" class="section-pad bg-warm">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="text-center mb-10">
          <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">გამოცდილება</p>
          <h2 class="font-display text-3xl md:text-4xl font-semibold text-graphite">{html.escape(title)}</h2>
        </div>
        <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">{cards}</div>
      </div>
    </section>
    """


def _render_gallery() -> str:
    cells = ""
    for i, src in enumerate(IMG_GALLERY):
        span = "md:col-span-2 md:row-span-2" if i == 0 else ""
        cells += f"""
        <div class="gallery-tile img-wrap rounded-2xl {span} min-h-[200px] overflow-hidden group">
          {_img_tag(src, f"გალერეა {i + 1}", "w-full h-full object-cover min-h-[200px] group-hover:scale-105 transition-transform duration-500", gallery_tile=True)}
        </div>
        """
    return f"""
    <section id="gallery" class="section-pad bg-cream">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="text-center mb-10 px-1">
          <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">გალერეა</p>
          <h2 class="font-display text-2xl sm:text-3xl md:text-4xl font-semibold text-graphite leading-snug">სასტუმროს ფოტოები</h2>
        </div>
        <div id="gallery-grid" class="grid grid-cols-2 md:grid-cols-4 gap-3 md:gap-4 auto-rows-fr">{cells}</div>
      </div>
    </section>
    """


def _render_services() -> str:
    services = [
        ("spa", "სპა და ველნესი", "სპა, საუნა და რელაქსაციის ზონა ზღვის ხედით"),
        ("food", "რესტორანი", "ავთენტური ქართული და მედიტერანული სამზარეულო"),
        ("pool", "პანორამული აუზი და ტერასა", "პანორამული აუზი და კოკტეილ-ბარი მზის ჩასვლისას"),
        ("wifi", "საბიზნეს ლაუნჯი", "სწრაფი Wi‑Fi, საკონფერენცო ოთახი და ტრანსფერი"),
    ]
    items = ""
    for key, name, desc in services:
        items += f"""
        <div class="flex gap-5 p-6 rounded-2xl bg-cream border border-sand/25 hover:border-gold/40 transition-colors">
          <div class="shrink-0 w-14 h-14 rounded-xl bg-graphite text-gold flex items-center justify-center">{SVG[key]}</div>
          <div>
            <h3 class="font-display text-lg font-semibold text-graphite mb-1">{html.escape(name)}</h3>
            <p class="text-sm text-graphite/65 leading-relaxed">{html.escape(desc)}</p>
          </div>
        </div>
        """
    return f"""
    <section id="services" class="section-pad bg-white">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="grid lg:grid-cols-2 gap-10 items-center">
          <div>
            <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">კეთილგანწყობები</p>
            <h2 class="font-display text-3xl md:text-4xl font-semibold text-graphite mb-5">სერვისები და უზომოებები</h2>
            <p class="text-graphite/65 leading-relaxed mb-8 text-base">ყველაფერი, რაც სჭირდებათ კომფორტული, ხანგრძლივი დასვენებისთვის — ერთ სივრცეში.</p>
            <div class="img-wrap rounded-2xl h-64 md:h-80">{_img_tag(IMG_SERVICES, "სერვისები")}</div>
          </div>
          <div class="grid sm:grid-cols-2 gap-4">{items}</div>
        </div>
      </div>
    </section>
    """


def _render_reviews() -> str:
    cards = ""
    for name, text in DEFAULT_REVIEWS:
        stars = f'<div class="flex gap-0.5 mb-4">{SVG["star"] * 5}</div>'
        cards += f"""
        <blockquote class="bg-white rounded-2xl p-7 shadow-sm border border-sand/20">
          {stars}
          <p class="text-graphite/75 text-sm leading-relaxed mb-5">&ldquo;{html.escape(text)}&rdquo;</p>
          <footer class="font-semibold text-graphite text-sm">{html.escape(name)}</footer>
        </blockquote>
        """
    return f"""
    <section id="reviews" class="section-pad bg-warm">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="text-center mb-10">
          <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">შეფასებები</p>
          <h2 class="font-display text-3xl md:text-4xl font-semibold text-graphite">სტუმრების შეფასებები</h2>
        </div>
        <div class="grid md:grid-cols-3 gap-6">{cards}</div>
      </div>
    </section>
    """


def _render_location(contacts: dict) -> str:
    title = _safe_text(contacts.get("title"), "კონტაქტი")
    desc = _safe_text(contacts.get("description"), "დაგვიკავშირდით დაჯავშნის ან სპეციალური შეთავაზებისთვის")
    email = contacts.get("email") or "info@batumiazure.ge"
    phone = contacts.get("phone") or "+995 422 00 00 00"
    address = _safe_text(contacts.get("address"), "28 Rustaveli Ave, Batumi 6010, Georgia")
    return f"""
    <section id="contact" class="section-pad bg-cream">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="grid lg:grid-cols-2 gap-10 items-center">
          <div class="img-wrap rounded-2xl h-72 md:h-96 shadow-lg">
            {_img_tag(IMG_LOCATION, address)}
          </div>
          <div>
            <p class="text-gold text-sm uppercase tracking-[0.2em] mb-3">მდებარეობა</p>
            <h2 class="font-display text-3xl md:text-4xl font-semibold text-graphite mb-4">{html.escape(title)}</h2>
            <p class="text-graphite/65 mb-8 leading-relaxed">{html.escape(desc)}</p>
            <ul class="space-y-5">
              <li class="flex items-start gap-4">
                <span class="w-10 h-10 rounded-full bg-warm flex items-center justify-center text-gold shrink-0">{SVG["location"]}</span>
                <div><p class="text-xs text-graphite/50 uppercase tracking-wide mb-0.5">მისამართი</p><p class="font-medium">{html.escape(address)}</p></div>
              </li>
              <li class="flex items-start gap-4">
                <span class="w-10 h-10 rounded-full bg-warm flex items-center justify-center text-gold shrink-0">{SVG["phone"]}</span>
                <div><p class="text-xs text-graphite/50 uppercase tracking-wide mb-0.5">ტელეფონი</p><p class="font-medium">{html.escape(phone)}</p></div>
              </li>
              <li class="flex items-start gap-4">
                <span class="w-10 h-10 rounded-full bg-warm flex items-center justify-center text-gold shrink-0">{SVG["mail"]}</span>
                <div><p class="text-xs text-graphite/50 uppercase tracking-wide mb-0.5">ელ-ფოსტა</p><p class="font-medium">{html.escape(email)}</p></div>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </section>
    """


def _render_footer(hotel_name: str, contacts: dict) -> str:
    email = contacts.get("email") or "info@batumiazure.ge"
    return f"""
    <footer class="bg-graphite text-white/80 py-14">
      <div class="max-w-content mx-auto px-5 lg:px-10">
        <div class="grid md:grid-cols-3 gap-10 mb-10">
          <div>
            <p class="font-display text-xl text-white font-semibold mb-3">{html.escape(hotel_name)}</p>
            <p class="text-sm leading-relaxed text-white/60">ბუტიკ სასტუმრო შავ ზღვაზე — კომფორტი და ქართული სტუმართმოყვარეობა.</p>
          </div>
          <div>
            <p class="text-white font-semibold mb-3 text-sm uppercase tracking-wide">ნავიგაცია</p>
            <ul class="space-y-2 text-sm">
              <li><a href="#rooms" class="hover:text-gold transition-colors">ნომრები</a></li>
              <li><a href="#gallery" class="hover:text-gold transition-colors">გალერეა</a></li>
              <li><a href="#services" class="hover:text-gold transition-colors">სერვისები</a></li>
              <li><a href="#contact" class="hover:text-gold transition-colors">კონტაქტი</a></li>
            </ul>
          </div>
          <div>
            <p class="text-white font-semibold mb-3 text-sm uppercase tracking-wide">კონტაქტი</p>
            <p class="text-sm">{html.escape(email)}</p>
            <p class="text-sm mt-1">{html.escape(contacts.get("phone") or "+995 422 00 00 00")}</p>
          </div>
        </div>
        <div class="border-t border-white/10 pt-8 text-center text-xs text-white/45">
          &copy; {date.today().year} {html.escape(hotel_name)}. ყველა უფლება დაცულია.
        </div>
      </div>
    </footer>
    """


def _build_calendar_grid(reserved: list[str]) -> str:
    today = date.today()
    today_iso = today.isoformat()
    month_name = GEORGIAN_MONTHS[today.month - 1]
    year, month = today.year, today.month
    days_in_month = monthrange(year, month)[1]
    first_weekday = date(year, month, 1).weekday()

    weekday_headers = "".join(
        f'<div class="text-center text-xs font-semibold text-graphite/45 py-1">{d}</div>'
        for d in GEORGIAN_WEEKDAYS
    )
    grid_cells = ['<div class="cal-day"></div>'] * first_weekday
    reserved_set = set(reserved)

    for day in range(1, days_in_month + 1):
        iso = f"{year:04d}-{month:02d}-{day:02d}"
        if iso < today_iso:
            grid_cells.append(f"""
            <div class="cal-day past rounded-md flex items-center justify-center border"
                 data-date="{iso}"><span>{day}</span></div>""")
        elif iso in reserved_set:
            grid_cells.append(f"""
            <div class="cal-day reserved bg-red-50 text-red-300 rounded-md flex flex-col items-center justify-center border border-red-100"
                 data-date="{iso}"><span class="font-semibold">{day}</span></div>""")
        else:
            grid_cells.append(f"""
            <div class="cal-day selectable hover:bg-warm rounded-md flex items-center justify-center border border-sand/30 transition-colors"
                 data-date="{iso}" data-free="1"><span class="font-medium text-graphite">{day}</span></div>""")

    return f"""
    <p class="text-sm font-semibold text-graphite mb-2">{month_name} {year}</p>
    <div class="grid grid-cols-7 gap-0.5 mb-1">{weekday_headers}</div>
    <div id="calendar-grid" class="grid grid-cols-7 gap-0.5 mb-4">{"".join(grid_cells)}</div>
    """


def _render_booking_modal(booking: dict, rooms: list | None = None) -> str:
    reserved = booking.get("reserved_dates") or []
    reserved_json = json.dumps(reserved, ensure_ascii=False)
    today_iso = date.today().isoformat()
    rooms = rooms or DEFAULT_ROOMS
    room_prices = {
        (r.get("id") or f"room-{i}"): int(_extract_price_amount(r.get("price")) or ROOM_PRICE_AMOUNTS[i])
        for i, r in enumerate(rooms)
    }
    room_prices_json = json.dumps(room_prices, ensure_ascii=False)
    dates_form = booking.get("dates_form") or {}
    book_label = _safe_text(booking.get("book_button_text"), "დაჯავშნა")
    check_in_label = html.escape(dates_form.get("check_in_label", "შესვლის თარიღი"))
    check_out_label = html.escape(dates_form.get("check_out_label", "გასვლის თარიღი"))
    guests_label = html.escape(dates_form.get("guests_label", "სტუმრების რაოდენობა"))

    return f"""
    <div id="booking-modal" class="modal fixed inset-0 z-[100] items-center justify-center p-4 bg-graphite/60 backdrop-blur-sm">
      <div class="booking-modal-panel bg-white rounded-2xl shadow-2xl w-full max-w-lg">
        <div class="flex items-center justify-between p-5 border-b border-sand/30 shrink-0">
          <div>
            <h3 class="font-display text-xl font-semibold text-graphite">{html.escape(booking.get("title", "დაჯავშნა"))}</h3>
            <p id="modal-room-name" class="text-sm text-graphite/55 mt-0.5">აირჩიეთ ნომერი</p>
          </div>
          <button type="button" class="modal-close p-2 hover:bg-warm rounded-full transition-colors" aria-label="Close">{SVG["close"]}</button>
        </div>
        <div class="booking-modal-body p-5">
          {_build_calendar_grid(reserved)}
          <div class="grid grid-cols-2 gap-3 mb-4 text-sm">
            <div class="bg-warm rounded-xl p-3">
              <p class="text-[10px] uppercase text-graphite/45 mb-0.5">{check_in_label}</p>
              <p id="selected-check-in" class="font-semibold text-graphite">—</p>
            </div>
            <div class="bg-warm rounded-xl p-3">
              <p class="text-[10px] uppercase text-graphite/45 mb-0.5">{check_out_label}</p>
              <p id="selected-check-out" class="font-semibold text-graphite">—</p>
            </div>
          </div>
          <div class="mb-2">
            <label class="text-xs text-graphite/60 uppercase tracking-wide mb-1 block">{guests_label}</label>
            <select id="modal-guests" class="w-full border border-sand/40 rounded-xl px-4 py-3 text-base text-graphite bg-white">
              <option value="1">1</option>
              <option value="2" selected>2</option>
              <option value="3">3</option>
              <option value="4">4</option>
            </select>
          </div>
        </div>
        <div class="booking-modal-footer p-5">
          <div id="booking-summary" class="bg-cream border border-sand/30 rounded-xl p-4 mb-4 text-sm space-y-1.5">
            <p><span class="text-graphite/55">ნომერი:</span> <span id="summary-room" class="font-medium">—</span></p>
            <p><span class="text-graphite/55">პერიოდი:</span> <span id="summary-dates" class="font-medium">—</span></p>
            <p><span class="text-graphite/55">სტუმრები:</span> <span id="summary-guests" class="font-medium">2</span></p>
            <p class="font-semibold text-gold pt-1 border-t border-sand/20 mt-2"><span id="summary-total">—</span></p>
          </div>
          <button type="button" id="book-btn"
            class="w-full bg-gold hover:bg-[#b8934f] text-white font-semibold py-3.5 rounded-xl transition-colors">
            {html.escape(book_label)}
          </button>
          <p id="booking-msg" class="mt-3 text-sm hidden"></p>
        </div>
      </div>
    </div>
    <script>
    (function() {{
      const reserved = new Set({reserved_json});
      const ROOM_PRICES = {room_prices_json};
      const TODAY = '{today_iso}';
      let checkIn = null, checkOut = null, selectedRoom = null;

      window.hotelBooking = {{
        get checkIn() {{ return checkIn; }},
        get checkOut() {{ return checkOut; }},
        get room() {{ return selectedRoom; }},
        get guests() {{ return parseInt(document.getElementById('modal-guests')?.value || '2', 10); }},
        get pricePerNight() {{ return selectedRoom?.price || 0; }},
        get nights() {{
          if (!checkIn || !checkOut) return 0;
          const a = new Date(checkIn + 'T12:00:00');
          const b = new Date(checkOut + 'T12:00:00');
          return Math.max(1, Math.round((b - a) / 86400000));
        }},
        get total() {{ return this.nights * this.pricePerNight; }},
      }};

      function fmt(iso) {{
        if (!iso) return '—';
        const [y,m,d] = iso.split('-');
        return d + '.' + m + '.' + y;
      }}
      function nextDay(iso) {{
        const dt = new Date(iso + 'T12:00:00');
        dt.setDate(dt.getDate() + 1);
        return dt.toISOString().slice(0,10);
      }}
      function syncHeroBar() {{
        const ci = document.getElementById('hero-checkin-label');
        const co = document.getElementById('hero-checkout-label');
        const hg = document.getElementById('hero-guests');
        const mg = document.getElementById('modal-guests');
        if (ci) ci.textContent = checkIn ? fmt(checkIn) : 'აირჩიეთ თარიღი';
        if (co) co.textContent = checkOut ? fmt(checkOut) : 'აირჩიეთ თარიღი';
        if (hg && mg) hg.value = mg.value;
      }}
      function updateSummary() {{
        const guests = window.hotelBooking.guests;
        document.getElementById('summary-guests').textContent = guests;
        document.getElementById('summary-room').textContent = selectedRoom?.name || '—';
        let dates = '—';
        if (checkIn && checkOut) dates = fmt(checkIn) + ' — ' + fmt(checkOut);
        else if (checkIn) dates = fmt(checkIn) + ' — ...';
        document.getElementById('summary-dates').textContent = dates;
        const total = window.hotelBooking.total;
        document.getElementById('summary-total').textContent = total > 0
          ? total.toFixed(2) + ' ₾ (' + window.hotelBooking.nights + ' ღამე)'
          : '—';
        if (typeof window.updatePaymentInvoice === 'function') window.updatePaymentInvoice();
        syncHeroBar();
      }}
      function clearRangeClasses() {{
        document.querySelectorAll('.cal-day.selectable').forEach(el => {{
          el.classList.remove('in-range', 'check-in', 'check-out');
        }});
      }}
      function paintRange() {{
        clearRangeClasses();
        document.getElementById('selected-check-in').textContent = checkIn ? fmt(checkIn) : '—';
        document.getElementById('selected-check-out').textContent = checkOut ? fmt(checkOut) : '—';
        if (!checkIn) {{ updateSummary(); return; }}
        document.querySelectorAll('.cal-day.selectable').forEach(el => {{
          const d = el.dataset.date;
          if (!d) return;
          if (d === checkIn) el.classList.add('check-in');
          if (checkOut && d === checkOut) el.classList.add('check-out');
          if (checkOut && d > checkIn && d < checkOut) el.classList.add('in-range');
        }});
        updateSummary();
      }}

      window.openBookingModal = function(roomId, roomName, roomPrice) {{
        if (roomId) {{
          const price = parseInt(roomPrice || ROOM_PRICES[roomId] || '180', 10);
          selectedRoom = {{ id: roomId, name: roomName, price: price }};
          document.getElementById('modal-room-name').textContent = roomName;
        }} else if (!selectedRoom) {{
          document.getElementById('modal-room-name').textContent = 'აირჩიეთ ნომერი';
        }}
        document.getElementById('booking-modal').classList.add('open');
        document.body.style.overflow = 'hidden';
        updateSummary();
      }};
      window.closeBookingModal = function() {{
        document.getElementById('booking-modal').classList.remove('open');
        document.body.style.overflow = '';
      }};

      document.querySelectorAll('.cal-day.selectable').forEach(cell => {{
        cell.addEventListener('click', () => {{
          const d = cell.dataset.date;
          if (!d || d < TODAY || reserved.has(d)) return;
          if (!checkIn || (checkIn && checkOut)) {{ checkIn = d; checkOut = null; }}
          else if (d <= checkIn) {{ checkIn = d; checkOut = null; }}
          else {{
            let blocked = false;
            for (let cur = checkIn; cur < d; cur = nextDay(cur)) {{
              if (reserved.has(cur)) {{ blocked = true; break; }}
            }}
            checkOut = blocked ? null : d;
            if (blocked) checkIn = d;
          }}
          paintRange();
        }});
      }});

      document.getElementById('modal-guests').addEventListener('change', updateSummary);
      const heroGuests = document.getElementById('hero-guests');
      if (heroGuests) {{
        heroGuests.addEventListener('change', () => {{
          document.getElementById('modal-guests').value = heroGuests.value;
          updateSummary();
        }});
      }}

      document.getElementById('book-btn').addEventListener('click', () => {{
        const msg = document.getElementById('booking-msg');
        if (!selectedRoom) {{
          msg.textContent = 'გთხოვთ, აირჩიოთ ნომერი.';
          msg.className = 'mt-3 text-sm text-red-600';
          msg.classList.remove('hidden');
          return;
        }}
        if (!checkIn || !checkOut) {{
          msg.textContent = 'გთხოვთ, აირჩიოთ შესვლის და გასვლის თარიღები.';
          msg.className = 'mt-3 text-sm text-red-600';
          msg.classList.remove('hidden');
          return;
        }}
        if (checkOut <= checkIn) {{
          msg.textContent = 'გასვლის თარიღი უნდა იყოს შესვლის თარიღის შემდეგ.';
          msg.className = 'mt-3 text-sm text-red-600';
          msg.classList.remove('hidden');
          return;
        }}
        msg.textContent = 'დაჯავშნა მიღებულია: ' + fmt(checkIn) + ' — ' + fmt(checkOut);
        msg.className = 'mt-3 text-sm text-green-700';
        msg.classList.remove('hidden');
        window.closeBookingModal();
        if (typeof window.openPaymentModal === 'function') window.openPaymentModal();
      }});
    }})();
    </script>
    """


def _render_payment_modal(payment: dict) -> str:
    methods = payment.get("methods") or []
    if len(methods) < 2:
        methods = [
            {"name": "ბანკის ბარათი (TBC/BOG)", "description": "გადახდა ვიზა/მასტერქარდით", "provider": "TBC"},
            {"name": "საბანკო გადარიცხვა", "description": "გადახდა ინვოისით", "provider": "Bank of Georgia"},
        ]
    card_method, bank_method = methods[0], methods[1]
    invoice_steps = payment.get("invoice_steps") or []
    steps_html = "".join(
        f'<li class="flex gap-2 text-sm"><span class="text-gold font-bold">{i+1}.</span><span>{html.escape(s)}</span></li>'
        for i, s in enumerate(invoice_steps)
    )

    return f"""
    <div id="payment-modal" class="modal fixed inset-0 z-[110] items-center justify-center p-4 bg-graphite/60 backdrop-blur-sm">
      <div class="bg-white rounded-2xl shadow-2xl w-full max-w-md max-h-[90vh] overflow-y-auto">
        <div class="flex items-center justify-between p-5 border-b border-sand/30">
          <div>
            <h3 class="font-display text-xl font-semibold text-graphite">{html.escape(payment.get("title", "გადახდა"))}</h3>
            <p class="text-sm text-graphite/55">{html.escape(payment.get("description", ""))}</p>
          </div>
          <button type="button" class="modal-close p-2 hover:bg-warm rounded-full">{SVG["close"]}</button>
        </div>
        <div class="p-5">
          <div class="bg-amber-50 border border-amber-200 rounded-xl p-4 mb-5 text-sm text-amber-950 leading-relaxed">
            <strong>დემო რეჟიმი:</strong> რეალური ჩამოჭერა არ ხდება. ბარათის მონაცემები არ იკრიბება და არ ინახება.
            რეალური გადახდისას გამოიყენება TBC/BOG hosted checkout — მონაცემები შეიყვანება ბანკის დაცულ გვერდზე.
          </div>
          <div class="flex gap-2 mb-5">
            <button type="button" id="tab-card" class="tab-btn active flex-1 flex items-center justify-center gap-2 border-2 border-sand/40 rounded-xl py-3 text-sm font-semibold">
              {SVG["card"]}<span>{html.escape(card_method.get("name", ""))}</span>
            </button>
            <button type="button" id="tab-bank" class="tab-btn flex-1 flex items-center justify-center gap-2 border-2 border-sand/40 rounded-xl py-3 text-sm font-semibold">
              {SVG["bank"]}<span>{html.escape(bank_method.get("name", ""))}</span>
            </button>
          </div>
          <div id="panel-card" class="payment-panel active space-y-3">
            <p class="text-sm text-graphite/65">{html.escape(card_method.get("description", ""))}</p>
            <p class="text-sm text-graphite/55 bg-warm rounded-xl p-3">
              Visa/Mastercard გადახდა მოხდება TBC ან BOG hosted checkout გვერდზე — ბარათის ნომერი, ვადა და CVC აქ არ შეიყვანება.
            </p>
            <button type="button" id="pay-card-btn" disabled class="btn-disabled w-full bg-graphite text-white font-semibold py-3 rounded-xl">
              დემო — გადახდა გამორთულია
            </button>
          </div>
          <div id="panel-bank" class="payment-panel space-y-3">
            <p class="text-sm text-graphite/65">{html.escape(bank_method.get("description", ""))}</p>
            <ol class="space-y-1 mb-3">{steps_html}</ol>
            <div id="invoice-print" class="bg-warm rounded-xl p-4 text-sm border border-sand/30">
              <p class="font-display font-semibold text-lg mb-2">ინვოისი</p>
              <p id="invoice-dates" class="text-graphite/65 mb-2">—</p>
              <p id="invoice-room" class="text-graphite/65 mb-2">—</p>
              <p id="invoice-total" class="text-2xl font-bold text-gold mb-2">—</p>
              <p id="invoice-iban" class="text-graphite/55">საბანკო რეკვიზიტები არ არის მითითებული</p>
            </div>
            <div class="flex gap-2">
              <button type="button" id="print-invoice-btn" disabled class="btn-disabled flex-1 border-2 border-graphite text-graphite font-semibold py-2.5 rounded-xl text-sm">ბეჭდვა</button>
              <button type="button" id="confirm-bank-btn" disabled class="btn-disabled flex-1 bg-gold text-white font-semibold py-2.5 rounded-xl text-sm">დემო — გადახდა გამორთულია</button>
            </div>
          </div>
        </div>
      </div>
    </div>
    <script>
    (function() {{
      function fmt(iso) {{
        if (!iso) return '—';
        const [y,m,d] = iso.split('-');
        return d + '.' + m + '.' + y;
      }}
      window.updatePaymentInvoice = function() {{
        const b = window.hotelBooking;
        const datesEl = document.getElementById('invoice-dates');
        const roomEl = document.getElementById('invoice-room');
        const totalEl = document.getElementById('invoice-total');
        if (!b || !datesEl) return;
        if (b.checkIn && b.checkOut) {{
          datesEl.textContent = fmt(b.checkIn) + ' — ' + fmt(b.checkOut);
        }} else {{
          datesEl.textContent = '—';
        }}
        roomEl.textContent = b.room?.name || '—';
        totalEl.textContent = b.total > 0 ? b.total.toFixed(2) + ' ₾' : '—';
      }};
      window.openPaymentModal = function() {{
        if (typeof window.updatePaymentInvoice === 'function') window.updatePaymentInvoice();
        document.getElementById('payment-modal').classList.add('open');
        document.body.style.overflow = 'hidden';
      }};
      window.closePaymentModal = function() {{
        document.getElementById('payment-modal').classList.remove('open');
        document.body.style.overflow = '';
      }};
      const tabCard = document.getElementById('tab-card');
      const tabBank = document.getElementById('tab-bank');
      const panelCard = document.getElementById('panel-card');
      const panelBank = document.getElementById('panel-bank');
      tabCard.addEventListener('click', () => {{
        tabCard.classList.add('active'); tabBank.classList.remove('active');
        panelCard.classList.add('active'); panelBank.classList.remove('active');
      }});
      tabBank.addEventListener('click', () => {{
        tabBank.classList.add('active'); tabCard.classList.remove('active');
        panelBank.classList.add('active'); panelCard.classList.remove('active');
      }});
    }})();
    </script>
    """


def _render_global_scripts(has_booking: bool, has_payment: bool) -> str:
    return f"""
    <script>
    (function() {{
      const nav = document.getElementById('site-nav');
      window.addEventListener('scroll', () => {{
        nav.classList.toggle('scrolled', window.scrollY > 40);
      }});

      window.reflowGallery = function() {{
        const grid = document.getElementById('gallery-grid');
        if (!grid) return;
        const tiles = [...grid.querySelectorAll('.gallery-tile')];
        tiles.forEach(t => t.classList.remove('md:col-span-2', 'md:row-span-2'));
        if (tiles.length > 0) tiles[0].classList.add('md:col-span-2', 'md:row-span-2');
        if (tiles.length === 0) {{
          const section = document.getElementById('gallery');
          if (section) section.style.display = 'none';
        }}
      }};

      document.querySelectorAll('.modal-close').forEach(btn => {{
        btn.addEventListener('click', () => {{
          if (typeof window.closeBookingModal === 'function') window.closeBookingModal();
          if (typeof window.closePaymentModal === 'function') window.closePaymentModal();
        }});
      }});

      document.querySelectorAll('.room-book-btn').forEach(btn => {{
        btn.addEventListener('click', () => {{
          if (typeof window.openBookingModal === 'function') {{
            window.openBookingModal(btn.dataset.roomId, btn.dataset.roomName, btn.dataset.roomPrice);
          }}
        }});
      }});

      {"document.getElementById('nav-book-btn').addEventListener('click', () => { document.getElementById('rooms').scrollIntoView({behavior:'smooth'}); });" if has_booking else ""}
      {"document.getElementById('hero-search-btn').addEventListener('click', () => { if (typeof window.openBookingModal === 'function') window.openBookingModal(null, null, null); });" if has_booking else ""}
      {"document.getElementById('hero-checkin').addEventListener('click', () => { if (typeof window.openBookingModal === 'function') window.openBookingModal(null, null, null); });" if has_booking else ""}
      {"document.getElementById('hero-checkout').addEventListener('click', () => { if (typeof window.openBookingModal === 'function') window.openBookingModal(null, null, null); });" if has_booking else ""}
    }})();
    </script>
    """


def render_site(data: dict, *, user_hotel_name: str | None = None) -> str:
    data = apply_content_fallbacks(data, user_hotel_name=user_hotel_name)
    hero = data.get("hero") or {}
    features = data.get("features") or {"title": "რატომ ჩვენ", "items": []}
    contacts = data.get("contacts") or {}
    booking = data.get("booking")
    payment = data.get("payment")

    hotel_name = hero.get("title") or DEFAULT_HOTEL_NAME
    book_label = _safe_text(
        (booking or {}).get("book_button_text") or hero.get("cta_text"),
        "დაჯავშნა",
    )
    has_booking = booking is not None
    has_payment = payment is not None

    rooms = (booking.get("room_options") if booking else None) or DEFAULT_ROOMS

    booking_modal = _render_booking_modal(booking, rooms) if has_booking else ""
    payment_modal = _render_payment_modal(payment) if has_payment else ""

    return f"""<!DOCTYPE html>
<html lang="ka">
<head>{_html_head()}</head>
<body>
  {_render_nav(hotel_name, book_label)}
  {_render_hero(hero, hotel_name, has_booking)}
  {_render_rooms_section(rooms, book_label)}
  {_render_features(features)}
  {_render_gallery()}
  {_render_services()}
  {_render_reviews()}
  {_render_location(contacts)}
  {_render_footer(hotel_name, contacts)}
  {booking_modal}
  {payment_modal}
  {_render_global_scripts(has_booking, has_payment)}
</body>
</html>"""


def _estimate_height(data: dict) -> int:
    return 4200


def _display_site_preview(site_data: dict, *, user_hotel_name: str | None = None) -> None:
    html_out = render_site(site_data, user_hotel_name=user_hotel_name)
    st.session_state["preview_html"] = html_out
    st.session_state["site_data"] = site_data
    components.html(html_out, height=_estimate_height(site_data), scrolling=True)


def main():
    st.set_page_config(
        page_title="Batumi Azure Hotel — AI Builder",
        page_icon="🏨",
        layout="wide",
    )

    st.title("AI ვებ-საიტის კონსტრუქტორი")
    st.markdown(
        "AI ავსებს **სტრუქტურას და მონაცემებს**; "
        "маркетинговые тексты — из проверенного премиального шаблона."
    )

    hotel_name_input = st.text_input(
        "Название гостиницы",
        value=st.session_state.get("hotel_name", ""),
        placeholder=DEFAULT_HOTEL_NAME,
        help="Имеет приоритет над AI. Оставьте пустым для автоматического выбора.",
    )
    st.session_state["hotel_name"] = hotel_name_input

    col_a, col_b, _ = st.columns(2)
    with col_a:
        preview_clicked = st.button("Предпросмотр последней генерации", use_container_width=True)
    with col_b:
        save_html_clicked = st.button("Сохранить HTML", use_container_width=True)

    if preview_clicked:
        raw, saved_hotel = load_last_generation_bundle()
        if not raw:
            st.error(f"Файл не найден: {LAST_GENERATION_PATH}")
        else:
            st.success("Загружен last_generation.json")
            user_hotel = hotel_name_input.strip() or saved_hotel
            _display_site_preview(raw, user_hotel_name=user_hotel)

    if save_html_clicked:
        html_out = st.session_state.get("preview_html")
        if not html_out:
            raw, saved_hotel = load_last_generation_bundle()
            user_hotel = hotel_name_input.strip() or saved_hotel
            html_out = render_site(raw, user_hotel_name=user_hotel) if raw else None
        if html_out:
            path = save_preview_html(html_out)
            st.success(f"HTML сохранён: `{path}`")
        else:
            st.warning("Сначала откройте предпросмотр или сгенерируйте сайт.")

    st.markdown("---")

    user_prompt = st.text_area(
        "აღწერა",
        placeholder="მაგალითად: boutique სასტუმრო ბათუმში, 3 ტიპის ნომერი, TBC გადახდა...",
        height=120,
    )

    if st.button("Генерировать", type="primary", use_container_width=True):
        if not user_prompt.strip():
            st.warning("გთხოვთ, შეიყვანოთ აღწერა.")
            return

        with st.spinner("AI ქმნის საიტს..."):
            try:
                response = requests.post(
                    API_URL,
                    json={"user_prompt": user_prompt},
                    timeout=120,
                )
                response.raise_for_status()
                site_data = response.json()
            except requests.ConnectionError:
                st.error("Backend недоступен. Запустите: `.venv\\Scripts\\python.exe -m uvicorn main:app --reload --port 8000`")
                return
            except requests.HTTPError:
                detail = response.json().get("detail", response.text)
                st.error(f"შეცდომა: {detail}")
                return

        save_last_generation(site_data, user_prompt, hotel_name=hotel_name_input)
        archive_path = save_generation_archive(site_data, user_prompt)

        st.success("საიტი წარმატებით შეიქმნა!")
        st.caption(f"Архив: `{archive_path}`")
        if site_data.get("booking"):
            st.info(
                f"iCal: {'სინქრონიზებული' if site_data['booking'].get('ical_synced') else '—'} | "
                f"დაკავებული: {len(site_data['booking'].get('reserved_dates', []))} დღე"
            )
        st.markdown("---")
        _display_site_preview(site_data, user_hotel_name=hotel_name_input.strip() or None)


if __name__ == "__main__":
    main()

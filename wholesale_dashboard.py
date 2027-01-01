"""
f&r store — All-in-One Wholesale Hunter Dashboard v3 (Streamlit + Telethon + Pillow)
دمج كامل في ملف واحد:
1. سحب تزايدي سريع من تلغرام (Incremental Scan) + تحميل الصور بالتوازي
2. تطبيع تلقائي للأسعار الجزائرية (185 ألف -> 1,850 دج | 1900 دج -> 1,900 دج)
3. كاشف أرخص مورّد تلقائي عبر مقارنة الصور المتشابهة (Perceptual dHash بـ Pillow)
4. تنبيهات هبوط الأسعار (Price Drops) محفوظة في price_history.json
5. وسم موسمي تلقائي (شتاء / رمضان 2027) + فلتر نيش المطبخ والمنزل + إخفاء الرقمي
6. أزرار فحص المنافسين بضغطة واحدة (Ouedkniss + Meta Ad Library DZ + Google)
7. زر حذف للمنتجات بضغطة واحدة مع قائمة تجاهل deleted_ids.json حتى لا يعود عند السحب القادم
8. المفضلة (Shortlist) للعلمة + تصدير Grids ZIP + حاسبة ربح COD
"""

import asyncio
import base64
import csv
import importlib.util
import io
import json
import math
import os
import re
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

import streamlit as st

try:
    import pandas as pd
except ImportError:
    pd = None

try:
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

try:
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    from telethon.errors import (
        FloodWaitError,
        UsernameInvalidError,
        UsernameNotOccupiedError,
    )
    HAS_TELETHON = True
except ImportError:
    HAS_TELETHON = False

# ---------------------------------------------------------
# 1. إعدادات الصفحة والهوية البصرية (أبيض، رمادي، أزرق فقط)
# ---------------------------------------------------------
st.set_page_config(
    page_title="f&r store — لوحة البحث السحابية v4.2",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.15rem;
            padding-bottom: 2rem;
        }
        [data-testid="stAppViewContainer"], .stSidebar {
            direction: rtl;
        }
        .fr-header {
            background: linear-gradient(135deg, #0f172a 0%, #1d4ed8 100%);
            color: #ffffff;
            padding: 1.1rem 1.4rem;
            border-radius: 14px;
            margin-bottom: 0.9rem;
            border: 1px solid #334155;
        }
        .fr-header h1 {
            margin: 0;
            font-size: 1.45rem;
            font-weight: 800;
            color: #ffffff;
        }
        .fr-header p {
            margin: 0.3rem 0 0 0;
            font-size: 0.9rem;
            color: #e2e8f0;
        }
        .fr-price {
            display: inline-block;
            background: #2563eb;
            color: #ffffff;
            font-weight: 700;
            padding: 0.16rem 0.56rem;
            border-radius: 999px;
            font-size: 0.84rem;
            margin: 0.15rem 0 0.25rem 0;
        }
        .fr-price-raw {
            display: inline-block;
            background: rgba(100, 116, 139, 0.2);
            border: 1px solid rgba(148, 163, 184, 0.4);
            padding: 0.1rem 0.44rem;
            border-radius: 999px;
            font-size: 0.75rem;
            margin-right: 0.25rem;
        }
        .fr-meta {
            font-size: 0.76rem;
            opacity: 0.8;
            margin-top: 0.2rem;
            margin-bottom: 0.2rem;
        }
        .fr-badge {
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            padding: 0.1rem 0.45rem;
            border-radius: 6px;
            margin: 0.12rem 0.18rem 0.12rem 0;
            color: #ffffff;
        }
        .fr-b-best { background: #0284c7; }
        .fr-b-cheaper { background: #334155; border: 1px solid #60a5fa; color: #dbeafe; }
        .fr-b-drop { background: #1d4ed8; }
        .fr-b-winter { background: #0369a1; }
        .fr-b-ramadan { background: #1e40af; }
        .fr-b-fav { background: #2563eb; }
        .fr-spy-row {
            font-size: 0.76rem;
            margin: 0.25rem 0 0.35rem 0;
            line-height: 1.6;
        }
        .fr-spy-row a {
            color: #60a5fa;
            text-decoration: none;
            margin-left: 0.55rem;
            font-weight: 600;
        }
        .fr-spy-row a:hover {
            text-decoration: underline;
        }
        div[data-testid="stMetric"] {
            border: 1px solid rgba(148, 163, 184, 0.35);
            border-radius: 12px;
            padding: 0.65rem 0.85rem;
        }
        .stImage img {
            max-height: 175px;
            object-fit: cover;
            border-radius: 10px;
        }
        .fr-b-offer { background: #fff7ed; color: #c2410c; border: 1px solid #fed7aa; }
        .fr-b-prob { background: #eff6ff; color: #1d4ed8; border: 1px solid #bfdbfe; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------
# 2. المسارات والثوابت
# ---------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
SCRAPER_FILE = BASE_DIR / "telegram_wholesale_scraper.py"
DEFAULT_CSV = BASE_DIR / "wholesale_products.csv"
DEFAULT_IMAGES_DIR = BASE_DIR / "product_images"
DEFAULT_GRIDS_DIR = BASE_DIR / "contact_sheets"
CHANNELS_FILE = BASE_DIR / "channels.json"
FAVORITES_FILE = BASE_DIR / "favorites.json"
DELETED_FILE = BASE_DIR / "deleted_ids.json"
PRICE_HISTORY_FILE = BASE_DIR / "price_history.json"
NAMES_FILE = BASE_DIR / "product_names.json"
AI_CLASS_FILE = BASE_DIR / "ai_classifications.json"
GEMINI_KEY_FILE = BASE_DIR / "gemini_key.txt"
DEFAULT_SESSION = "wholesale_reader_session"

PRICE_PATTERN = re.compile(
    r"(\d[\d\s.,]*\s*(?:دج|د\.ج|دينار|DA|DZD|الف|ألف|آلاف|مليون|k|K))",
    re.IGNORECASE,
)

KITCHEN_HOME_KEYWORDS = [
    "مطبخ", "قطاعة", "ممسحة", "طنجرة", "مقلاة", "منظم", "حمام", "رف", "رفوف",
    "توابل", "بهارات", "خبز", "ميكروويف", "دفاية", "مدفأة", "مدفاة", "قلاية",
    "طحانة", "مطحنة", "خلاط", "فشار", "مكواة", "غسيل", "سلة", "قفازات", "مقص",
    "تنظيف", "بخار", "صينية", "قالب", "غلاية", "ابريق", "إبريق", "مصفاة", "مفرمة",
    "حرارة", "شواية", "عصارة", "ميزان", "تخزين", "مصباح", "ثلاجة",
    "cuisine", "marmite", "friteuse", "mandoline", "moulin", "balai", "serpilli",
    "étag", "etag", "bouilloire", "moule", "café", "cafe", "épice", "epice",
    "vapeur", "hachoir", "rape", "micro-onde", "microonde", "chauffage", "heater",
    "popcorn", "douche", "rangement", "nettoy", "blender", "mixeur", "grille",
    "filtre", "ciseaux", "spatule", "boite", "boîte", "panier", "presse",
]

WINTER_KEYWORDS = [
    "دفاية", "مدفأة", "مدفاة", "سخان", "تسخين", "غلاية", "طنجرة", "بخار",
    "حرارة", "شتاء", "شاي", "قهوة", "شوربة", "ماء ساخن",
    "heater", "chauffage", "bouilloire", "marmite", "thermos", "soupe", "vapeur",
]

RAMADAN_KEYWORDS = [
    "رمضان", "فانوس", "هلال", "نجوم", "توابل", "بهارات", "خبز", "قطاعة",
    "ماندولين", "مفرمة", "طحانة", "مطحنة", "قالب", "حامل توابل", "فشار",
    "عصارة", "مقلاة", "قلاية", "سلة خبز", "تقديم", "صينية",
    "ramadan", "épice", "epice", "mandoline", "moulin", "hachoir", "moule",
    "friteuse", "popcorn", "pain", "boite à pain", "plateau",
]

NOISE_KEYWORDS = [
    "gemini", "capcut", "cupcut", "chatgpt", "tiktok ads", "agency account",
    "wordpress", "canva pro", "netflix", "spotify", "iptv", "اشتراك", "حساب",
    "كورس", "دورة", "ورشة", "بث مباشر", "قالب", "مونتاج", "تفعيل",
]

NOISE_CHANNELS_DEFAULT = {"dzirigros"}

STOPWORDS = {
    "متراطيش", "لافار", "منتج", "السعر", "أسعار", "مغرية", "لأصحاب", "الكميات",
    "الكبيرة", "السفير", "للجملة", "العلمة", "جملة", "تجزئة", "متوفر", "توصيل",
    "ولاية", "دج", "الف", "ألف", "الجملة", "السعر", "avec", "pour", "sans",
    "une", "des", "les", "est", "dans", "sur", "prix", "da", "dzd",
}

# ---------------------------------------------------------
# 3. دوال التخزين المساعدة (القنوات، المفضلة، المحذوفات، تاريخ الأسعار)
# ---------------------------------------------------------
def _load_json_list(path: Path) -> list:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_json_list(path: Path, data: list) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_json_dict(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _get_secret(key: str, default: str = "") -> str:
    """يقرأ المفاتيح من Streamlit Cloud Secrets أو من متغيرات البيئة."""
    try:
        if key in st.secrets:
            val = str(st.secrets[key]).strip()
            if val:
                return val
    except Exception:
        pass
    return (os.getenv(key) or default).strip()


def _save_json_dict(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_scraper_defaults() -> dict:
    defaults = {
        "api_id": int(_get_secret("TG_API_ID", "0") or 0),
        "api_hash": _get_secret("TG_API_HASH", ""),
        "string_session": _get_secret("TG_STRING_SESSION", ""),
        "channels": [
            c.strip().lstrip("@")
            for c in _get_secret("TG_CHANNELS", "safirgroseleulma,ayoubkhabab").replace("\n", ",").split(",")
            if c.strip()
        ] or ["safirgroseleulma", "ayoubkhabab"],
        "limit": 60,
        "csv_path": str(DEFAULT_CSV),
        "images_dir": str(DEFAULT_IMAGES_DIR),
        "session_name": DEFAULT_SESSION,
    }
    if not SCRAPER_FILE.exists():
        return defaults
    try:
        spec = importlib.util.spec_from_file_location("scraper_cfg", str(SCRAPER_FILE))
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            api_id = getattr(mod, "API_ID", 0)
            api_hash = getattr(mod, "API_HASH", "")
            if api_id and str(api_id) != "0":
                defaults["api_id"] = int(api_id)
            if api_hash and "PUT_YOUR_API_HASH" not in str(api_hash):
                defaults["api_hash"] = str(api_hash)
            channels = getattr(mod, "CHANNELS", None)
            if isinstance(channels, list) and channels:
                defaults["channels"] = [str(c).strip().lstrip("@") for c in channels if c]
            csv_name = getattr(mod, "OUTPUT_CSV", "wholesale_products.csv")
            img_name = getattr(mod, "IMAGES_DIR", "product_images")
            defaults["csv_path"] = str(BASE_DIR / csv_name)
            defaults["images_dir"] = str(BASE_DIR / img_name)
            defaults["session_name"] = str(getattr(mod, "SESSION_NAME", DEFAULT_SESSION))
    except Exception:
        pass
    return defaults


def item_key(item: dict) -> str:
    return f"{item.get('channel', '').strip().lower()}_{item.get('message_id', '').strip()}"


def get_product_title(item: dict, names_map: dict) -> str:
    saved = (names_map.get(item_key(item)) or "").strip()
    if saved:
        return saved
    # بديل فوري نظيف من أول سطر مفيد في نص المنشور حتى لا يظهر اسم المنتج فارغاً أبداً
    txt = str(item.get("text") or "").strip()
    if not txt:
        return "منتج (بدون نص)"
    for line in txt.splitlines():
        clean = re.sub(r"https?://\S+|t\.me/\S+|@\w+", "", line)
        clean = re.sub(r"\b0[567]\d{8}\b|\+213\d+", "", clean)
        clean = re.sub(r"[^\w\s\u0600-\u06FF\-/×x.]", " ", clean)
        clean = re.sub(r"\s+", " ", clean).strip(" .:-_|")
        if len(clean) >= 3:
            return clean[:58]
    return "منتج (بدون نص)"


_NOISE_HINTS = (
    "نتفليكس", "netflix", "iptv", "اشتراك", "حسابات", "كورس", "دورة تدريبية",
    "تشكيل", "فرصة عمل", "توظيف", "نبحث عن", "ساعات العمل", "أوقات العمل",
    "انضم لقناتنا", "رابط القناة", "شحن شدات", "ببجي", "pubg", "فري فاير",
    "كراء", "سيارة للبيع", "شقة للبيع", "مبروك", "رمضان كريم", "عيد مبارك",
    "جمعة مباركة", "إعلان هام", "اعلان هام", "تنبيه هام", "السلام عليكم متابعينا",
)

def is_obvious_noise(item: dict) -> bool:
    """فلتر فوري مجاني (0 AI) لطرد المنشورات الفارغة أو الواضح أنها ليست تجارة إلكترونية."""
    txt = str(item.get("text") or "").strip()
    has_img = bool(str(item.get("image_file") or "").strip())
    if not txt and not has_img:
        return True
    low = txt.lower()
    if any(k in low for k in _NOISE_HINTS) and int(item.get("price_dzd") or 0) == 0:
        return True
    # منشور فيه رابط تليغرام أو رقم هاتف فقط بلا وصف منتج حقيقي
    stripped = re.sub(r"https?://\S+|t\.me/\S+|@\w+|\+?\d[\d\s\-]{7,}", "", txt)
    stripped = re.sub(r"[^\w\u0600-\u06FF]", "", stripped)
    if not has_img and len(stripped) < 6:
        return True
    return False


def classify_posts_batch_gemini(
    items: list[dict],
    api_key: str,
    model: str = "gemini-2.5-flash",
) -> dict[str, dict]:
    """يصنّف 15–20 منشور مع بعض في طلب Gemini واحد لتوفير الوقت والحصة المجانية.
    يرجع قاموس: key -> {kind: PRODUCT|OFFER|OTHER|NOISE, name: str, problem_solver: bool}
    """
    if not api_key or not items:
        return {}
    lines = []
    valid_keys = []
    for it in items:
        k = item_key(it)
        valid_keys.append(k)
        price_str = f"{it['price_dzd']} دج" if it.get("price_dzd", 0) > 0 else "غير مذكور"
        txt = (it.get("text") or "").replace("\n", " ")[:220]
        img_flag = "نعم" if it.get("image_file") else "لا"
        lines.append(f'[{k}] السعر: {price_str} | صورة: {img_flag} | النص: {txt}')

    joined_lines = "\n".join(lines)
    prompt = f"""أنت محلل تجارة إلكترونية في الجزائر لمتجر بيت ومطبخ (f&r store).
صنّف كل منشور من منشورات قنوات الجملة التالية إلى واحد من 4 أنواع:
- "PRODUCT": منتج مادي حقيقي في نيش البيت أو المطبخ أو التنظيم أو الأدوات المنزلية.
- "OFFER": عرض ترويجي / تخفيض / تصفية / باك على منتج بيت ومطبخ.
- "OTHER": منتج مادي حقيقي لكن خارج نيش البيت والمطبخ (ملابس، كوسميتيك، هواتف، ألعاب...).
- "NOISE": ليس منتجاً للتجارة الإلكترونية (إعلان قناة، تنبيه، خبر، خدمة، كراء، اشتراك، أوقات عمل...).
ولكل منتج أو عرض أعطِ اسماً عربياً قصيراً واضحاً (2 إلى 5 كلمات) في حقل name، وحدد problem_solver (true/false) إذا كان يحل مشكلاً يومياً ومناسباً لفيديو إعلاني قصير.
أجب بصيغة JSON فقط بهذا الشكل:
{{"items": [{{"key": "...", "kind": "PRODUCT", "name": "...", "problem_solver": true}}]}}

المنشورات:
{joined_lines}"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        raw = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        parsed = json.loads(raw)
        out: dict[str, dict] = {}
        allowed = {"PRODUCT", "OFFER", "OTHER", "NOISE"}
        for entry in parsed.get("items", []):
            k = str(entry.get("key") or "").strip()
            if k not in valid_keys:
                continue
            kind = str(entry.get("kind") or "PRODUCT").upper().strip()
            if kind not in allowed:
                kind = "PRODUCT"
            out[k] = {
                "kind": kind,
                "name": str(entry.get("name") or "").strip()[:70],
                "problem_solver": bool(entry.get("problem_solver", False)),
            }
        return out
    except Exception:
        return {}


def run_batch_ai_classification(
    items: list[dict],
    api_key: str,
    names_map: dict,
    class_map: dict,
    batch_size: int = 20,
    max_items: int = 120,
    progress_bar=None,
    status_box=None,
) -> tuple[int, int]:
    """يفحص المنشورات غير المصنّفة بالدفعات ويحفظ التصنيف والاسم تلقائياً."""
    targets = [it for it in items if item_key(it) not in class_map and not is_obvious_noise(it)][:max_items]
    if not targets:
        return 0, 0
    total_batches = max(1, math.ceil(len(targets) / batch_size))
    classified = 0
    named = 0
    for b_idx in range(total_batches):
        chunk = targets[b_idx * batch_size : (b_idx + 1) * batch_size]
        if status_box is not None:
            status_box.info(f"🧠 دفعة {b_idx + 1}/{total_batches} ({len(chunk)} منشور)...")
        res = classify_posts_batch_gemini(chunk, api_key)
        for k, info in res.items():
            class_map[k] = info
            classified += 1
            nm = info.get("name", "").strip()
            if nm and not (names_map.get(k) or "").strip():
                names_map[k] = nm
                named += 1
        if progress_bar is not None:
            progress_bar.progress(int((b_idx + 1) / total_batches * 100))
    _save_json_dict(AI_CLASS_FILE, class_map)
    _save_json_dict(NAMES_FILE, names_map)
    return classified, named

def load_gemini_key() -> str:
    env_k = _get_secret("GEMINI_API_KEY", "")
    if env_k:
        return env_k
    if GEMINI_KEY_FILE.exists():
        try:
            return GEMINI_KEY_FILE.read_text(encoding="utf-8").strip()
        except Exception:
            pass
    return ""


def save_gemini_key(key: str) -> None:
    try:
        GEMINI_KEY_FILE.write_text((key or "").strip(), encoding="utf-8")
    except Exception:
        pass


def needs_auto_name(text: str) -> bool:
    """يرجع True إذا كان المنشور بدون اسم حقيقي (فارغ أو قصير جداً أو سعر فقط)."""
    cleaned = re.sub(r"[\d\s.,|✅🔥📦⭐⚡❤️👌🏃🔊🤏🎖]+", " ", text or "")
    cleaned = re.sub(r"\b(?:الف|ألف|آلاف|دج|دينار|سعر|السعر|متوفر|توصيل|لتر|da|dzd)\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = " ".join(cleaned.split())
    return len(cleaned) < 10


def auto_name_image_gemini(img_path: Path, api_key: str, model: str = "gemini-2.5-flash") -> str:
    """يرسل صورة المنتج لـ Gemini Vision (مجاني من AI Studio) ويرجع اسم عربي قصير (3-6 كلمات)."""
    if not api_key or not img_path or not img_path.is_file():
        return ""
    try:
        raw_bytes = img_path.read_bytes()
        # ضغط خفيف قبل الإرسال إذا Pillow متوفرة لتسريع العملية وتوفير التوكنز
        mime = "image/jpeg"
        if HAS_PIL:
            with Image.open(io.BytesIO(raw_bytes)) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((512, 512), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=75)
                raw_bytes = buf.getvalue()
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key.strip())}"
        payload = {
            "contents": [
                {
                    "parts": [
                        {
                            "text": (
                                "سمّ هذا المنتج الظاهر في الصورة باسم عربي تجاري واضح ومختصر "
                                "(من 3 إلى 6 كلمات فقط، بدون سعر وبدون مقدمات أو علامات ترقيم). "
                                "مثال: ميني طنجرة كهربائية بسلة تبخير"
                            )
                        },
                        {"inline_data": {"mime_type": mime, "data": b64}},
                    ]
                }
            ],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 40},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        name = "".join(p.get("text", "") for p in parts).strip()
        name = re.sub(r"[\r\n\x22\x27`]+", " ", name).strip(" .:-")
        return name[:80]
    except Exception:
        return ""



def extract_prices(text: str) -> str:
    matches = PRICE_PATTERN.findall(text or "")
    cleaned = []
    for m in matches:
        token = " ".join(m.split())
        if token and token not in cleaned:
            cleaned.append(token)
    return " | ".join(cleaned)


def parse_price_dzd(price_str: str, full_text: str = "") -> int:
    raw = (price_str or "").strip()
    if not raw:
        return 0
    first = raw.split("|")[0].strip()
    low = first.lower()
    text_low = (full_text or "").lower()

    num_match = re.search(r"(\d[\d\s.,]*)", first)
    if not num_match:
        return 0
    num_txt = num_match.group(1).replace(" ", "")
    if re.match(r"^\d{1,3}(,\d{3})+$", num_txt):
        num_txt = num_txt.replace(",", "")
    elif "," in num_txt and "." not in num_txt:
        parts = num_txt.split(",")
        num_txt = num_txt.replace(",", "") if len(parts[-1]) == 3 else num_txt.replace(",", ".")

    try:
        val = float(num_txt)
    except ValueError:
        return 0
    if val <= 0:
        return 0

    is_million = "مليون" in low
    is_alf = any(w in low for w in ("ألف", "الف", "آلاف", "k"))
    is_dinar = any(w in low for w in ("دج", "د.ج", "دينار", "da", "dzd"))

    if is_million:
        dzd = int(round(val * 10000))
    elif is_alf:
        dzd = int(round(val * 10))
    elif is_dinar:
        dzd = int(round(val))
    else:
        if val < 1000 and (
            re.search(rf"\b{int(val)}\s*(?:ألف|الف|آلاف|k)\b", text_low)
            or ("الف" in text_low or "ألف" in text_low)
        ):
            dzd = int(round(val * 10))
        elif val < 400 and "دج" not in text_low and "da" not in text_low:
            dzd = int(round(val * 10))
        else:
            dzd = int(round(val))

    return dzd if 50 <= dzd <= 500000 else 0


def is_kitchen_home(item: dict, extra_title: str = "") -> bool:
    txt = ((extra_title or "") + " " + (item.get("text") or "")).lower()
    return any(k in txt for k in KITCHEN_HOME_KEYWORDS)


def get_season_tags(item: dict, extra_title: str = "") -> list[str]:
    txt = ((extra_title or "") + " " + (item.get("text") or "")).lower()
    tags = []
    if any(k in txt for k in WINTER_KEYWORDS):
        tags.append("شتاء")
    if any(k in txt for k in RAMADAN_KEYWORDS):
        tags.append("رمضان")
    return tags


def is_noise(item: dict) -> bool:
    ch = (item.get("channel") or "").strip().lower()
    if ch in NOISE_CHANNELS_DEFAULT:
        return True
    txt = (item.get("text") or "").lower()
    return any(k in txt for k in NOISE_KEYWORDS)


def clean_search_keyword(text: str) -> str:
    """يستخرج عبارة بحث نظيفة (2 إلى 4 كلمات) لفحص المنافسين في واد كنيس وميتا."""
    cleaned = re.sub(r"[^\w\s\u0600-\u06FF-]", " ", text or "")
    words = []
    for w in cleaned.split():
        wl = w.lower()
        if len(wl) <= 2 or wl.isdigit() or wl in STOPWORDS:
            continue
        words.append(w)
        if len(words) >= 4:
            break
    return " ".join(words).strip()


def resolve_image_path(item: dict, images_dir: str) -> Path | None:
    raw = (item.get("image_file") or "").strip().replace("\\", "/")
    if raw:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = BASE_DIR / raw
        if candidate.is_file():
            return candidate
        alt = Path(images_dir) / Path(raw).name
        if alt.is_file():
            return alt

    ch = (item.get("channel") or "").strip()
    mid = (item.get("message_id") or "").strip()
    if ch and mid:
        img_folder = Path(images_dir)
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            p = img_folder / f"{ch}_{mid}{ext}"
            if p.is_file():
                return p
    return None


# ---------------------------------------------------------
# 4. مقارنة الصور المتشابهة (Perceptual dHash) لكشف أرخص مورّد
# ---------------------------------------------------------
def compute_dhash(img_path: Path) -> int | None:
    """يحسب بصمة بصرية 64-bit للصورة (dHash) باستخدام Pillow فقط."""
    if not HAS_PIL:
        return None
    try:
        with Image.open(img_path) as im:
            im = ImageOps.exif_transpose(im).convert("L").resize((9, 8), Image.Resampling.BILINEAR)
            pixels = list(im.getdata())
        bits = 0
        for row in range(8):
            offset = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
        return bits
    except Exception:
        return None


def hamming_distance(h1: int, h2: int) -> int:
    return (h1 ^ h2).bit_count()


@st.cache_data(show_spinner=False, ttl=300)
def build_image_hashes_cached(items_sig: tuple[tuple[str, str], ...]) -> dict[str, int]:
    """يحسب ويخزّن البصمات البصرية في الذاكرة لتسريع الفلترة."""
    hashes: dict[str, int] = {}
    for ik, p_str in items_sig:
        h = compute_dhash(Path(p_str))
        if h is not None:
            hashes[ik] = h
    return hashes


def find_price_arbitrage(rows: list[dict], images_dir: str, max_dist: int = 10) -> dict[str, dict]:
    """
    يربط المنتجات المتشابهة بصرياً عبر القنوات المختلفة ويحدد:
    - cheapest_key, cheapest_channel, cheapest_price, diff, group_size
    """
    if not HAS_PIL:
        return {}

    sig_list = []
    meta_by_key: dict[str, dict] = {}
    for r in rows:
        p = resolve_image_path(r, images_dir)
        if p is not None and r["price_dzd"] > 0:
            ik = item_key(r)
            sig_list.append((ik, str(p)))
            meta_by_key[ik] = r

    if len(sig_list) < 2:
        return {}

    hashes = build_image_hashes_cached(tuple(sig_list))
    keys = list(hashes.keys())
    # Union-Find لتجميع الصور المتشابهة
    parent = {k: k for k in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(len(keys)):
        k1 = keys[i]
        h1 = hashes[k1]
        for j in range(i + 1, len(keys)):
            k2 = keys[j]
            if hamming_distance(h1, hashes[k2]) <= max_dist:
                # نتأكد أنها ليست من نفس المنشور
                if meta_by_key[k1]["channel"].lower() != meta_by_key[k2]["channel"].lower():
                    union(k1, k2)

    groups: dict[str, list[str]] = {}
    for k in keys:
        root = find(k)
        groups.setdefault(root, []).append(k)

    arbitrage: dict[str, dict] = {}
    for gkeys in groups.values():
        if len(gkeys) < 2:
            continue
        sorted_g = sorted(gkeys, key=lambda k: meta_by_key[k]["price_dzd"])
        best_k = sorted_g[0]
        best_item = meta_by_key[best_k]
        channels_in_g = len({meta_by_key[k]["channel"].lower() for k in gkeys})
        if channels_in_g < 2:
            continue
        for k in gkeys:
            cur_price = meta_by_key[k]["price_dzd"]
            diff = cur_price - best_item["price_dzd"]
            arbitrage[k] = {
                "is_cheapest": diff <= 0,
                "best_channel": best_item["channel"],
                "best_price": best_item["price_dzd"],
                "best_url": best_item["post_url"],
                "diff": diff,
                "channels_count": channels_in_g,
            }
    return arbitrage


# ---------------------------------------------------------
# 5. قراءة / حفظ / حذف CSV وتتبع هبوط الأسعار
# ---------------------------------------------------------
def load_products_csv(csv_path: str) -> list[dict]:
    p = Path(csv_path)
    if not p.exists():
        return []
    rows = []
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            views_raw = (row.get("views") or "0").strip()
            try:
                views_int = int(views_raw)
            except ValueError:
                views_int = 0
            text = (row.get("text") or "").strip()
            det_prices = (row.get("detected_prices") or "").strip()
            dzd = parse_price_dzd(det_prices, text)
            rows.append(
                {
                    "channel": (row.get("channel") or "").strip().lstrip("@"),
                    "message_id": (row.get("message_id") or "").strip(),
                    "date": (row.get("date") or "").strip(),
                    "views": views_int,
                    "detected_prices": det_prices,
                    "price_dzd": dzd,
                    "image_file": (row.get("image_file") or "").strip(),
                    "text": text,
                    "post_url": (row.get("post_url") or "").strip(),
                }
            )
    return rows


def save_rows_csv(rows: list[dict], csv_path: str) -> None:
    fieldnames = [
        "channel",
        "message_id",
        "date",
        "views",
        "detected_prices",
        "price_dzd",
        "image_file",
        "text",
        "post_url",
    ]
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})


def delete_product(item: dict, rows: list[dict], csv_path: str, images_dir: str, delete_img_file: bool = False) -> None:
    """يحذف المنتج بضغطة واحدة من CSV ويدخله في قائمة التجاهل deleted_ids.json."""
    ik = item_key(item)
    remaining = [r for r in rows if item_key(r) != ik]
    save_rows_csv(remaining, csv_path)

    deleted_set = set(_load_json_list(DELETED_FILE))
    deleted_set.add(ik)
    _save_json_list(DELETED_FILE, sorted(deleted_set))

    if ik in st.session_state.favorites:
        st.session_state.favorites.discard(ik)
        _save_json_list(FAVORITES_FILE, sorted(st.session_state.favorites))

    if delete_img_file:
        img_p = resolve_image_path(item, images_dir)
        if img_p and img_p.is_file():
            try:
                img_p.unlink()
            except Exception:
                pass


def get_last_seen_ids(rows: list[dict]) -> dict[str, int]:
    last_ids: dict[str, int] = {}
    for r in rows:
        ch = r["channel"].lower()
        try:
            mid = int(r["message_id"])
        except ValueError:
            continue
        if mid > last_ids.get(ch, 0):
            last_ids[ch] = mid
    return last_ids


def merge_and_save_rows(existing: list[dict], new_rows: list[dict], csv_path: str) -> tuple[list[dict], int]:
    """يدمج الجديد مع القديم ويتجاهل المحذوفات ويكتشف هبوط الأسعار."""
    deleted_set = set(_load_json_list(DELETED_FILE))
    history = _load_json_dict(PRICE_HISTORY_FILE)
    drops_found = 0

    by_key: dict[str, dict] = {}
    for r in existing:
        ik = item_key(r)
        if ik in deleted_set:
            continue
        by_key[ik] = r
        if r["price_dzd"] > 0 and ik not in history:
            history[ik] = {"prev": r["price_dzd"], "cur": r["price_dzd"], "drop": 0}

    for r in new_rows:
        ik = item_key(r)
        if ik in deleted_set:
            continue
        new_p = r["price_dzd"]
        if new_p > 0:
            old_entry = history.get(ik)
            if old_entry and old_entry.get("cur", 0) > new_p:
                drop_val = old_entry["cur"] - new_p
                history[ik] = {"prev": old_entry["cur"], "cur": new_p, "drop": drop_val}
                drops_found += 1
            elif not old_entry:
                history[ik] = {"prev": new_p, "cur": new_p, "drop": 0}
        by_key[ik] = r

    _save_json_dict(PRICE_HISTORY_FILE, history)

    merged = list(by_key.values())
    merged.sort(key=lambda x: x.get("date", ""), reverse=True)
    save_rows_csv(merged, csv_path)
    return merged, drops_found


# ---------------------------------------------------------
# 6. سحب تلغرام السريع (Incremental Scan + Parallel Images)
# ---------------------------------------------------------
def _get_image_media_and_ext(msg) -> tuple[object | None, str]:
    if getattr(msg, "photo", None):
        return msg.photo, ".jpg"
    doc = getattr(msg, "document", None)
    mime = (getattr(doc, "mime_type", "") or "").lower()
    if mime.startswith("image/"):
        ext = ".jpg"
        if "png" in mime:
            ext = ".png"
        elif "webp" in mime:
            ext = ".webp"
        return doc, ext
    return None, ".jpg"


async def _download_one_image(client, media, dest_path: Path, semaphore: asyncio.Semaphore, stats: dict) -> None:
    if dest_path.exists() and dest_path.stat().st_size > 0:
        return
    async with semaphore:
        try:
            await client.download_media(media, file=str(dest_path))
            stats["downloaded"] += 1
        except FloodWaitError as e:
            await asyncio.sleep(min(e.seconds, 15))
        except Exception:
            stats["failed"] += 1


async def _scrape_async(
    api_id: int,
    api_hash: str,
    session_name: str,
    string_session: str,
    channels: list[str],
    limit: int,
    images_dir: str,
    download_images: bool,
    incremental: bool,
    concurrency: int,
    last_seen_ids: dict[str, int],
    progress_bar,
    status_box,
) -> tuple[list[dict], list[str], dict]:
    img_dir_path = Path(images_dir)
    img_dir_path.mkdir(parents=True, exist_ok=True)
    session_path = str(BASE_DIR / session_name)
    deleted_set = set(_load_json_list(DELETED_FILE))

    results: list[dict] = []
    warnings: list[str] = []
    download_jobs = []
    stats = {"downloaded": 0, "failed": 0, "skipped_deleted": 0}

    target_session = StringSession(string_session.strip()) if string_session.strip() else session_path
    client = TelegramClient(target_session, api_id, api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError(
                "جلسة تلغرام غير مفعّلة أو منتهية. شغّل qr_login.py مرة واحدة بالـ QR Code ثم ضع TG_STRING_SESSION في Secrets."
            )

        total = max(len(channels), 1)
        for idx, ch in enumerate(channels, start=1):
            clean_ch = ch.strip().lstrip("@")
            status_box.info(f"({idx}/{total}) جاري فحص قناة **@{clean_ch}** ...")
            try:
                entity = await client.get_entity(clean_ch)
                min_id = last_seen_ids.get(clean_ch.lower(), 0) if incremental else 0

                async for msg in client.iter_messages(entity, limit=limit, min_id=min_id):
                    ik = f"{clean_ch.lower()}_{msg.id}"
                    if ik in deleted_set:
                        stats["skipped_deleted"] += 1
                        continue
                    text = (msg.message or "").strip()
                    media, ext = _get_image_media_and_ext(msg)
                    if not text and media is None:
                        continue

                    img_rel = ""
                    if media is not None:
                        img_name = f"{clean_ch}_{msg.id}{ext}"
                        img_path = img_dir_path / img_name
                        img_rel = f"{img_dir_path.name}/{img_name}"
                        if download_images and not img_path.exists():
                            download_jobs.append((media, img_path))

                    det_prices = extract_prices(text)
                    results.append(
                        {
                            "channel": clean_ch,
                            "message_id": str(msg.id),
                            "date": msg.date.strftime("%Y-%m-%d %H:%M") if msg.date else "",
                            "views": int(msg.views or 0),
                            "detected_prices": det_prices,
                            "price_dzd": parse_price_dzd(det_prices, text),
                            "image_file": img_rel,
                            "text": text,
                            "post_url": f"https://t.me/{clean_ch}/{msg.id}",
                        }
                    )
            except (UsernameInvalidError, UsernameNotOccupiedError):
                warnings.append(f"القناة @{clean_ch} غير موجودة أو المعرّف خاطئ.")
            except FloodWaitError as e:
                warnings.append(f"تيليجرام طلب انتظار {e.seconds} ثانية عند @{clean_ch}.")
            except Exception as e:
                warnings.append(f"تعذر قراءة @{clean_ch}: {e}")
            progress_bar.progress(int(idx / total * 70))

        if download_images and download_jobs:
            status_box.info(
                f"جاري تحميل {len(download_jobs)} صورة جديدة بالتوازي ({concurrency} متزامنة)..."
            )
            sem = asyncio.Semaphore(max(1, concurrency))
            await asyncio.gather(*[_download_one_image(client, m, p, sem, stats) for m, p in download_jobs])

        progress_bar.progress(100)
    finally:
        await client.disconnect()
    return results, warnings, stats


async def _fetch_my_tg_channels_async(
    api_id: int,
    api_hash: str,
    session_name: str,
    string_session: str,
) -> list[dict]:
    session_path = str(BASE_DIR / session_name)
    target_session = StringSession(string_session.strip()) if string_session.strip() else session_path
    client = TelegramClient(target_session, api_id, api_hash)
    await client.connect()
    found: list[dict] = []
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("جلسة تلغرام غير مفعّلة. تأكد من TG_STRING_SESSION في Secrets.")
        async for dialog in client.iter_dialogs():
            if dialog.is_channel:
                username = (getattr(dialog.entity, "username", None) or "").strip()
                if username:
                    found.append({"username": username, "title": (dialog.name or username).strip()})
    finally:
        await client.disconnect()
    seen = set()
    unique = []
    for item in found:
        low = item["username"].lower()
        if low not in seen:
            seen.add(low)
            unique.append(item)
    return sorted(unique, key=lambda x: x["title"].lower())


def fetch_my_tg_channels(**kwargs) -> list[dict]:
    return asyncio.run(_fetch_my_tg_channels_async(**kwargs))


def run_scrape(**kwargs):
    return asyncio.run(_scrape_async(**kwargs))


# ---------------------------------------------------------
# 7. توليد الصور المجمّعة (Contact Sheets / Grids) + ZIP
# ---------------------------------------------------------
def _get_font(size: int):
    for name in ("arial.ttf", "consola.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()



# ---------------------------------------------------------
# 6B. v4: تسمية تلقائية بالـ AI + بطاقات بديلة للصور الناقصة + Excel (.xlsx)
# ---------------------------------------------------------
try:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.drawing.image import Image as XLImage
    HAS_OPENPYXL = True
except Exception:
    HAS_OPENPYXL = False


def auto_name_text_gemini(text: str, api_key: str, model: str = "gemini-2.5-flash") -> str:
    """توليد اسم عربي قصير من نص المنشور إذا لم توجد صورة."""
    if not api_key or not text.strip():
        return ""
    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        prompt = (
            "أعطني اسماً عربياً قصيراً ومباشراً (من 2 إلى 5 كلمات فقط، بدون سعر وبدون إيموجي وبدون علامات) "
            f"للمنتج الموصوف في منشور الجملة التالي:\n{text[:400]}"
        )
        r = requests.post(
            url,
            params={"key": api_key},
            json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 40}},
            timeout=15,
        )
        if not r.ok:
            return ""
        name = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        return name.replace("\n", " ").strip(" .,-:;")[:60]
    except Exception:
        return ""



AI_REVIEWS_FILE = BASE_DIR / "ai_reviews.json"


def load_ai_reviews() -> dict:
    return _load_json_dict(AI_REVIEWS_FILE)


def save_ai_reviews(reviews: dict):
    _save_json_dict(AI_REVIEWS_FILE, reviews)


def evaluate_product_ai(
    item: dict,
    title: str,
    img_path: Path | None,
    api_key: str,
    model: str = "gemini-2.5-flash",
    avg_ship_dzd: int = 750,
    retour_dzd: int = 0,
) -> dict | None:
    """تقييم المنتج بالذكاء الاصطناعي لسوق الجزائر (نيش البيت والمطبخ فقط — COD)."""
    if not api_key:
        return None
    buy = int(item.get("price_dzd") or 0)
    prompt = f"""أنت خبير تجارة إلكترونية (COD) في الجزائر، تعمل لمتجر f&r store المتخصص حصراً في: **الأدوات المنزلية، التنظيم، والمطبخ**.
بيانات المنتج من قناة جملة في العلمة:
- الاسم: {title}
- النص الأصلي: {str(item.get('text', ''))[:350]}
- سعر الجملة: {buy} دج
- تكلفة التوصيل المتوسطة من سطيف: {avg_ship_dzd} دج
- تكلفة الروتور الفعلية: {retour_dzd} دج (0 دج)

مهمتك:
1. حدد هل المنتج داخل نيش البيت/المطبخ/التنظيم فعلاً (وليس إكسسوارات هاتف، ملابس، أحذية، تجميل، ألعاب أطفال، إلخ).
2. قيّم مدى صلاحيته للبيع بإعلانات فيسبوك في الجزائر من 1 إلى 10 (حل مشكلة، قيمة مدركة عالية، سهل الشحن، غير مبالغ في سعره، موسمي شتاء/رمضان إن وُجد).
3. كن صادقاً وصارماً — إذا ظهر في الصورة أو النص أنه غير كهربائي لا تقل كهربائي.
4. أعد JSON فقط بهذا الشكل الدقيق:
{{
  "in_niche": true,
  "score": 8,
  "verdict": "test",
  "suggested_sell": 4500,
  "reason": "سبب مختصر وواضح من جملة واحدة",
  "risk": "أهم مخاطرة أو نقطة حذر من جملة واحدة",
  "hook": "جملة افتتاحية قصيرة بالدارجة الجزائرية للفيديو الإعلاني"
}}
حيث verdict تكون واحدة فقط من: "test" (ممتاز للتيست) أو "maybe" (متوسط) أو "skip" (تفاداه)."""

    parts = [{"text": prompt}]
    if img_path is not None and img_path.exists():
        try:
            raw = img_path.read_bytes()
            if raw:
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                parts.append({"inlineData": {"mimeType": mime, "data": base64.b64encode(raw).decode("utf-8")}})
        except Exception:
            pass

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        r = requests.post(
            url,
            params={"key": api_key},
            json={
                "contents": [{"parts": parts}],
                "generationConfig": {"temperature": 0.25, "maxOutputTokens": 320, "responseMimeType": "application/json"},
            },
            timeout=25,
        )
        if not r.ok:
            return None
        raw_txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        data = json.loads(raw_txt)
        score = max(1, min(10, int(data.get("score", 5))))
        sell = int(data.get("suggested_sell") or 0)
        in_niche = bool(data.get("in_niche", False))
        verdict = str(data.get("verdict") or "skip").strip().lower()
        if verdict not in ("test", "maybe", "skip"):
            verdict = "test" if (in_niche and score >= 7) else ("maybe" if in_niche and score >= 5 else "skip")
        if not in_niche:
            verdict = "skip"
        max_cpa = 0
        if buy > 0 and sell > 0:
            delivered, shipped = 49, 70
            profit_before_ads = delivered * sell - delivered * buy - delivered * avg_ship_dzd - (shipped - delivered) * retour_dzd - shipped * 50
            max_cpa = int(round(profit_before_ads / 100))
        return {
            "in_niche": in_niche,
            "score": score,
            "verdict": verdict,
            "suggested_sell": sell,
            "max_cpa": max_cpa,
            "reason": str(data.get("reason") or "")[:180],
            "risk": str(data.get("risk") or "")[:160],
            "hook": str(data.get("hook") or "")[:180],
        }
    except Exception:
        return None


def generate_placeholder_card(item: dict, title: str, out_dir: Path) -> Path | None:
    """توليد بطاقة نظيفة (أبيض/رمادي/أزرق) للمنتجات التي بدون صورة أصلية — مع وسم واضح."""
    if not HAS_PIL:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_ch = re.sub(r"[^a-zA-Z0-9_\-]", "", str(item.get("channel") or "ch"))[:18]
    mid = str(item.get("message_id") or "0")
    out_path = out_dir / f"placeholder_{safe_ch}_{mid}.jpg"

    w, h = 420, 420
    im = Image.new("RGB", (w, h), (248, 250, 252))
    draw = ImageDraw.Draw(im)
    # Outer frame
    draw.rounded_rectangle([12, 12, w - 12, h - 12], radius=18, fill=(255, 255, 255), outline=(203, 213, 225), width=2)
    # Top royal blue bar
    draw.rectangle([12, 12, w - 12, 68], fill=(29, 78, 216))
    f_hdr = _get_font(18)
    f_big = _get_font(22)
    f_sm = _get_font(15)

    draw.text((28, 28), "f&r  |  NO PHOTO CARD", fill=(255, 255, 255), font=f_hdr)
    # Subtle ID + channel
    draw.text((28, 92), f"Channel: {item.get('channel', '')[:24]}", fill=(100, 116, 139), font=f_sm)
    draw.text((28, 116), f"Post ID: #{mid}", fill=(100, 116, 139), font=f_sm)

    # Clean wrapped ASCII/Latin fallback or short text label
    display_title = (title or item.get("text") or "Wholesale Item").replace("\n", " ").strip()[:65]
    # Note: PIL default fonts may not shape Arabic RTL perfectly, so include price & safe hint prominently
    dzd = int(item.get("price_dzd") or 0)
    price_txt = f"{dzd:,} DA" if dzd > 0 else (str(item.get("detected_prices") or "NO PRICE")[:18])
    draw.rounded_rectangle([28, 165, w - 28, 250], radius=12, fill=(239, 246, 255), outline=(191, 219, 254), width=2)
    draw.text((46, 194), price_txt, fill=(29, 78, 216), font=f_big)

    draw.text((28, 285), "Title (see Excel/UI):", fill=(71, 85, 105), font=f_sm)
    draw.text((28, 312), display_title[:36], fill=(15, 23, 42), font=f_sm)
    if len(display_title) > 36:
        draw.text((28, 336), display_title[36:70], fill=(15, 23, 42), font=f_sm)

    draw.text((28, 372), "Auto-generated card (no original photo)", fill=(148, 163, 184), font=_get_font(12))
    im.save(out_path, "JPEG", quality=84, optimize=True)
    return out_path


def build_excel_workbook(
    items: list[dict],
    favorites_set: set[str],
    names_map: dict[str, str],
    images_dir: str,
    placeholders_dir: Path,
    include_thumbs: bool = True,
    max_thumbs: int = 250,
    include_placeholders: bool = True,
    avg_shipping_dzd: int = 750,
    retour_dzd: int = 0,
) -> bytes:
    """يبني ملف Excel احترافي (.xlsx) من 3 أوراق: المنتجات + المفضلة + ملخص القنوات."""
    if not HAS_OPENPYXL:
        return b""

    wb = openpyxl.Workbook()
    hdr_fill = PatternFill("solid", fgColor="1E3A8A")
    hdr_font = Font(color="FFFFFF", bold=True, size=11)
    zebra_fill = PatternFill("solid", fgColor="F8FAFC")
    ok_fill = PatternFill("solid", fgColor="DCFCE7")
    link_font = Font(color="1D4ED8", underline="single")
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    right_align = Alignment(horizontal="right", vertical="center", wrap_text=True)

    def _populate_items_sheet(ws, sheet_items):
        ws.views.sheetView[0].rightToLeft = True
        headers = [
            "الصورة", "اسم المنتج", "القناة", "التاريخ", "المشاهدات",
            "سعر الجملة (دج)", "سعر بيع مقترح (دج)", "ربح صافي تقديري (دج)",
            "حالة الصورة", "السعر الأصلي", "رابط تيليغرام", "النص"
        ]
        ws.append(headers)
        for c_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=c_idx)
            cell.fill = hdr_fill
            cell.font = hdr_font
            cell.alignment = center_align
        ws.row_dimensions[1].height = 28
        ws.freeze_panes = "A2"

        widths = [13, 30, 18, 13, 11, 15, 16, 17, 15, 16, 20, 42]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w

        thumbs_added = 0
        for idx, it in enumerate(sheet_items, start=2):
            title = get_product_title(it, names_map)
            buy = int(it.get("price_dzd") or 0)
            suggested = max(int(round((buy * 2.1) / 100) * 100), 3500) if buy > 0 else 0
            # Estimated profit before ads using official Depart: SETIF retour (0 DA default)
            est_profit = (suggested - buy - avg_shipping_dzd - retour_dzd) if buy > 0 else 0

            img_path = resolve_image_path(it, images_dir)
            img_status = "صورة أصلية"
            if img_path is None:
                if include_placeholders:
                    img_path = generate_placeholder_card(it, title, placeholders_dir)
                    img_status = "بطاقة تلقائية"
                else:
                    img_status = "بدون صورة"

            row_vals = [
                "",
                title,
                it.get("channel", ""),
                str(it.get("date", ""))[:10],
                int(it.get("views") or 0),
                buy if buy > 0 else "",
                suggested if suggested > 0 else "",
                est_profit if buy > 0 else "",
                img_status,
                it.get("detected_prices", ""),
                "فتح المنشور" if it.get("post_url") else "",
                str(it.get("text", ""))[:300],
            ]
            ws.append(row_vals)
            if idx % 2 == 0:
                for c_idx in range(1, len(headers) + 1):
                    ws.cell(row=idx, column=c_idx).fill = zebra_fill
            if est_profit >= 1500:
                ws.cell(row=idx, column=8).fill = ok_fill

            for c_idx in range(1, len(headers) + 1):
                ws.cell(row=idx, column=c_idx).alignment = right_align if c_idx in (2, 12) else center_align

            if it.get("post_url"):
                lc = ws.cell(row=idx, column=11)
                lc.hyperlink = it["post_url"]
                lc.font = link_font

            if include_thumbs and HAS_PIL and img_path is not None and thumbs_added < max_thumbs:
                try:
                    tbuf = io.BytesIO()
                    with Image.open(img_path) as pim:
                        pim = ImageOps.exif_transpose(pim).convert("RGB")
                        pim.thumbnail((68, 68), Image.Resampling.LANCZOS)
                        pim.save(tbuf, format="PNG")
                    tbuf.seek(0)
                    xl_img = XLImage(tbuf)
                    xl_img.width, xl_img.height = 64, 64
                    ws.add_image(xl_img, f"A{idx}")
                    ws.row_dimensions[idx].height = 54
                    thumbs_added += 1
                except Exception:
                    ws.row_dimensions[idx].height = 24
            else:
                ws.row_dimensions[idx].height = 24

        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(sheet_items) + 1)}"

    ws1 = wb.active
    ws1.title = "المنتجات"
    _populate_items_sheet(ws1, items)

    ws2 = wb.create_sheet("المفضلة")
    fav_items = [it for it in items if item_key(it) in favorites_set]
    _populate_items_sheet(ws2, fav_items)

    ws3 = wb.create_sheet("ملخص القنوات")
    ws3.views.sheetView[0].rightToLeft = True
    ch_headers = ["القناة", "عدد المنشورات", "المسعّرة", "أدنى سعر (دج)", "متوسط السعر (دج)", "مجموع المشاهدات"]
    ws3.append(ch_headers)
    for c_idx in range(1, len(ch_headers) + 1):
        c = ws3.cell(row=1, column=c_idx)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = center_align
    ws3.freeze_panes = "A2"
    stats = {}
    for it in items:
        ch = it.get("channel") or "unknown"
        st = stats.setdefault(ch, {"total": 0, "prices": [], "views": 0})
        st["total"] += 1
        st["views"] += int(it.get("views") or 0)
        if int(it.get("price_dzd") or 0) > 0:
            st["prices"].append(int(it["price_dzd"]))
    for ch, st in sorted(stats.items(), key=lambda x: x[1]["total"], reverse=True):
        ps = st["prices"]
        ws3.append([ch, st["total"], len(ps), min(ps) if ps else "", int(sum(ps) / len(ps)) if ps else "", st["views"]])
    for i, w in enumerate([24, 15, 13, 15, 17, 17], 1):
        ws3.column_dimensions[get_column_letter(i)].width = w
    ws3.auto_filter.ref = f"A1:F{max(1, len(stats) + 1)}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_contact_sheets(
    items: list[dict],
    images_dir: str,
    out_dir: Path,
    cols: int = 5,
    rows: int = 6,
    jpeg_quality: int = 78,
    include_placeholders: bool = False,
    names_map: dict[str, str] | None = None,
) -> tuple[list[Path], bytes, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("grid_*.jpg"):
        old.unlink()

    valid = []
    skipped = 0
    for it in items:
        p = resolve_image_path(it, images_dir)
        if p is None:
            if include_placeholders:
                title = get_product_title(it, names_map or {})
                p = generate_placeholder_card(it, title, out_dir / "placeholders")
            if p is None:
                skipped += 1
                continue
        dzd = it.get("price_dzd", 0)
        price_txt = f"{dzd:,} DA" if dzd > 0 else (it.get("detected_prices") or "NO PRICE")
        valid.append({"path": p, "label": f"{it['channel'][:14]}_{it['message_id']}", "price": price_txt[:18]})

    if not valid:
        return [], b"", skipped

    thumb_w, thumb_h = 220, 220
    label_h = 44
    pad = 10
    per_sheet = cols * rows
    total_sheets = math.ceil(len(valid) / per_sheet)
    cell_w, cell_h = thumb_w + pad, thumb_h + label_h + pad
    canvas_w, canvas_h = cols * cell_w + pad, rows * cell_h + pad

    font_label, font_price = _get_font(13), _get_font(14)
    out_files: list[Path] = []
    zip_buf = io.BytesIO()

    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for sheet_idx in range(total_sheets):
            chunk = valid[sheet_idx * per_sheet : (sheet_idx + 1) * per_sheet]
            sheet = Image.new("RGB", (canvas_w, canvas_h), (241, 245, 249))
            draw = ImageDraw.Draw(sheet)

            for i, it in enumerate(chunk):
                r, c = i // cols, i % cols
                x, y = pad + c * cell_w, pad + r * cell_h
                draw.rounded_rectangle(
                    [x, y, x + thumb_w, y + thumb_h + label_h],
                    radius=8,
                    fill=(255, 255, 255),
                    outline=(203, 213, 225),
                    width=1,
                )
                try:
                    with Image.open(it["path"]) as im:
                        im = ImageOps.exif_transpose(im).convert("RGB")
                        im.thumbnail((thumb_w - 8, thumb_h - 8), Image.Resampling.LANCZOS)
                        sheet.paste(im, (x + (thumb_w - im.width) // 2, y + (thumb_h - im.height) // 2))
                except Exception:
                    draw.text((x + 12, y + thumb_h // 2), "IMG ERR", fill=(180, 0, 0), font=font_label)

                draw.rectangle([x + 1, y + thumb_h, x + thumb_w - 1, y + thumb_h + 22], fill=(37, 99, 235))
                draw.text((x + 8, y + thumb_h + 3), it["price"], fill=(255, 255, 255), font=font_price)
                draw.text((x + 8, y + thumb_h + 25), it["label"], fill=(30, 41, 59), font=font_label)

            out_file = out_dir / f"grid_{sheet_idx + 1:02d}.jpg"
            sheet.save(out_file, "JPEG", quality=jpeg_quality, optimize=True)
            out_files.append(out_file)
            zf.write(out_file, arcname=f"contact_sheets/{out_file.name}")

    return out_files, zip_buf.getvalue(), skipped


# ---------------------------------------------------------
# 8. تهيئة الحالة (Session State)
# ---------------------------------------------------------
defaults = load_scraper_defaults()
if "channels" not in st.session_state:
    saved_ch = _load_json_list(CHANNELS_FILE)
    st.session_state.channels = [str(c).strip().lstrip("@") for c in saved_ch if c] or list(defaults["channels"])
if "favorites" not in st.session_state:
    st.session_state.favorites = set(str(x) for x in _load_json_list(FAVORITES_FILE))
if "cod_cost" not in st.session_state:
    st.session_state.cod_cost = 1850
if "last_grids" not in st.session_state:
    st.session_state.last_grids = []
if "last_grids_zip" not in st.session_state:
    st.session_state.last_grids_zip = b""
if "gallery_page" not in st.session_state:
    st.session_state.gallery_page = 1

# ---------------------------------------------------------
# 8B. قفل كلمة السر (يعمل تلقائياً عند ضبط APP_PASSWORD في Streamlit Secrets)
_app_pw = _get_secret("APP_PASSWORD", "")
if _app_pw and not st.session_state.get("auth_ok", False):
    st.markdown("## 🔒 تسجيل الدخول — لوحة البحث f&r store")
    entered_pw = st.text_input("كلمة السر", type="password", placeholder="أدخل APP_PASSWORD")
    if st.button("دخول", type="primary"):
        if entered_pw == _app_pw:
            st.session_state["auth_ok"] = True
            st.rerun()
        else:
            st.error("كلمة السر غير صحيحة.")
    st.stop()

# 9. الشريط الجانبي: API + القنوات + السحب + إدارة المحذوفات
# ---------------------------------------------------------
with st.sidebar:
    st.markdown("### ⚙️ إعدادات السحب والتطبيق")

    with st.expander("🔑 بيانات تلغرام API", expanded=(defaults["api_id"] == 0)):
        api_id_val = st.number_input("API ID", min_value=0, value=int(defaults["api_id"]), step=1)
        api_hash_val = st.text_input("API HASH", value=defaults["api_hash"], type="password")
        session_val = st.text_input("اسم ملف الجلسة", value=defaults["session_name"])
        images_dir_val = st.text_input("مجلد الصور", value=defaults["images_dir"])
        csv_path_val = st.text_input("ملف البيانات CSV", value=defaults["csv_path"])
        gemini_key_val = st.text_input(
            "مفتاح Gemini API (مجاني للتسمية التلقائية)",
            value=load_gemini_key(),
            type="password",
            key="gemini_key_input",
            help="احصل عليه مجاناً من aistudio.google.com/apikey",
        )
        if gemini_key_val and gemini_key_val.strip() != load_gemini_key():
            save_gemini_key(gemini_key_val.strip())

    st.markdown("### 📢 قنوات تلغرام")
    if st.button("📥 اجلب قنواتي من تلغرام", use_container_width=True):
        if not HAS_TELETHON:
            st.error("مكتبة telethon غير مثبتة.")
        elif not api_id_val or not api_hash_val:
            st.error("أدخل API ID و API HASH أولاً.")
        else:
            with st.spinner("جاري قراءة قنواتك من حساب تلغرام..."):
                try:
                    fetched = fetch_my_tg_channels(
                        api_id=int(api_id_val),
                        api_hash=api_hash_val.strip(),
                        session_name=session_val.strip() or DEFAULT_SESSION,
                        string_session=defaults.get("string_session", ""),
                    )
                    st.session_state["tg_dialog_channels"] = fetched
                    if not fetched:
                        st.warning("ما تلقيت حتى قناة عامة (@username) في حسابك.")
                    else:
                        st.success(f"تم جلب {len(fetched)} قناة من حسابك!")
                except Exception as e:
                    st.error(f"تعذر جلب القنوات: {e}")

    tg_found = st.session_state.get("tg_dialog_channels") or []
    if tg_found:
        labels = [f"{c['title']} (@{c['username']})" for c in tg_found]
        map_user = {f"{c['title']} (@{c['username']})": c["username"] for c in tg_found}
        picked_labels = st.multiselect("اختر القنوات لإضافتها:", labels, default=[])
        if st.button("✅ أضف القنوات المختارة", use_container_width=True):
            added_n = 0
            existing_low = {c.lower() for c in st.session_state.channels}
            for lbl in picked_labels:
                u = map_user[lbl]
                if u.lower() not in existing_low:
                    st.session_state.channels.append(u)
                    existing_low.add(u.lower())
                    added_n += 1
            if added_n:
                _save_json_list(CHANNELS_FILE, st.session_state.channels)
                st.success(f"تمت إضافة {added_n} قناة!")
                st.rerun()

    if st.session_state.channels:
        with st.expander("💾 حفظ القنوات دائماً في Secrets", expanded=False):
            st.caption("انسخ هاد السطر وحطّو في Streamlit Secrets باش ما تعاودش تضيفهم أبداً:")
            st.code(f'TG_CHANNELS = "{",".join(st.session_state.channels)}"', language="toml")
    new_ch = st.text_input("أضف قناة", placeholder="@username")
    c_add1, c_add2 = st.columns(2)
    if c_add1.button("➕ إضافة", use_container_width=True):
        clean = new_ch.strip().lstrip("@")
        if clean and clean.lower() not in [c.lower() for c in st.session_state.channels]:
            st.session_state.channels.append(clean)
            _save_json_list(CHANNELS_FILE, st.session_state.channels)
            st.success(f"تمت إضافة @{clean}")
            st.rerun()
        elif clean:
            st.warning("موجودة بالفعل.")
    if c_add2.button("🧹 مسح الكل", use_container_width=True):
        st.session_state.channels = []
        _save_json_list(CHANNELS_FILE, [])
        st.rerun()

    st.caption(f"عدد القنوات: **{len(st.session_state.channels)}**")
    if st.session_state.channels:
        rem_ch = st.selectbox("حذف قناة", ["— اختر —"] + st.session_state.channels)
        if rem_ch != "— اختر —" and st.button("🗑️ حذف القناة", use_container_width=True):
            st.session_state.channels = [c for c in st.session_state.channels if c != rem_ch]
            _save_json_list(CHANNELS_FILE, st.session_state.channels)
            st.rerun()

    st.markdown("### 🚀 تشغيل السحب")
    scrape_limit = st.slider("حد المنشورات لكل قناة", 10, 200, int(defaults["limit"]), step=10)
    incremental_opt = st.toggle("سحب الجديد فقط (Incremental)", value=True)
    dl_images_opt = st.toggle("تحميل الصور الجديدة", value=True)
    concurrency_opt = st.slider("سرعة تحميل الصور", 1, 10, 5)
    auto_name_opt = st.toggle("✨ تسمية المنتجات الجديدة تلقائياً عند السحب", value=True)
    auto_name_limit = st.number_input("أقصى عدد صور للتسمية في المرة", min_value=5, max_value=200, value=30, step=5)

    if st.button("🚀 اسحب الآن", type="primary", use_container_width=True):
        if not HAS_TELETHON:
            st.error("مكتبة telethon غير مثبتة. شغل: `py -m pip install telethon`")
        elif not api_id_val or not api_hash_val:
            st.error("أدخل API ID و API HASH أولاً.")
        elif not st.session_state.channels:
            st.error("أضف قناة واحدة على الأقل.")
        else:
            existing_rows = load_products_csv(csv_path_val)
            last_ids = get_last_seen_ids(existing_rows)
            pbar = st.progress(0)
            sbox = st.empty()
            try:
                new_rows, warns, stats = run_scrape(
                    api_id=int(api_id_val),
                    api_hash=api_hash_val.strip(),
                    session_name=session_val.strip() or DEFAULT_SESSION,
                    string_session=defaults.get("string_session", ""),
                    channels=st.session_state.channels,
                    limit=scrape_limit,
                    images_dir=images_dir_val.strip(),
                    download_images=dl_images_opt,
                    incremental=incremental_opt,
                    concurrency=concurrency_opt,
                    last_seen_ids=last_ids,
                    progress_bar=pbar,
                    status_box=sbox,
                )
                merged, drops_found = merge_and_save_rows(existing_rows, new_rows, csv_path_val)
                named_now = 0
                if auto_name_opt and gemini_key_val.strip():
                    cur_names = _load_json_dict(NAMES_FILE)
                    to_name = [
                        r for r in new_rows
                        if item_key(r) not in cur_names
                        and needs_auto_name(r.get("text", ""))
                        and resolve_image_path(r, images_dir_val.strip()) is not None
                    ][:int(auto_name_limit)]
                    if to_name:
                        sbox.info(f"✨ جاري تسمية {len(to_name)} منتج بدون نص تلقائياً بالذكاء الاصطناعي...")
                        for r_idx, r_item in enumerate(to_name, start=1):
                            p_img = resolve_image_path(r_item, images_dir_val.strip())
                            if p_img:
                                ai_n = auto_name_image_gemini(p_img, gemini_key_val.strip())
                                if ai_n:
                                    cur_names[item_key(r_item)] = ai_n
                                    named_now += 1
                            pbar.progress(int(r_idx / len(to_name) * 100))
                        _save_json_dict(NAMES_FILE, cur_names)
                st.cache_data.clear()
                sbox.success(
                    f"اكتمل! جديد: **{len(new_rows)}** | صور: **{stats['downloaded']}** | تخفيضات: **{drops_found}** | الكلي: **{len(merged)}**"
                )
                for w in warns[:5]:
                    st.warning(w)
                st.rerun()
            except Exception as e:
                sbox.error(f"حدث خطأ: {e}")

    if st.button("🤖 سمّي المنتجات بلا اسم الآن", use_container_width=True):
        if not gemini_key_val.strip():
            st.error("أدخل مفتاح Gemini API أولاً في قسم البيانات أعلاه.")
        else:
            cur_rows = load_products_csv(csv_path_val)
            cur_names = _load_json_dict(NAMES_FILE)
            targets = [
                r for r in cur_rows
                if not is_noise(r)
                and item_key(r) not in cur_names
                and needs_auto_name(r.get("text", ""))
                and resolve_image_path(r, images_dir_val.strip()) is not None
            ][:int(auto_name_limit)]
            if not targets:
                st.info("كل المنتجات عندها أسماء جاهزة!")
            else:
                bp = st.progress(0)
                bs = st.empty()
                done = 0
                for idx_t, r_t in enumerate(targets, start=1):
                    bs.info(f"({idx_t}/{len(targets)}) جاري تسمية @{r_t['channel']}/{r_t['message_id']} ...")
                    img_p = resolve_image_path(r_t, images_dir_val.strip())
                    if img_p:
                        n_txt = auto_name_image_gemini(img_p, gemini_key_val.strip())
                        if n_txt:
                            cur_names[item_key(r_t)] = n_txt
                            done += 1
                    bp.progress(int(idx_t / len(targets) * 100))
                _save_json_dict(NAMES_FILE, cur_names)
                bs.success(f"تمت تسمية {done} منتج وحفظها في product_names.json!")
                st.rerun()

    st.markdown("### 🗑️ خيارات الحذف")
    delete_img_also = st.checkbox("حذف ملف الصورة من الجهاز أيضاً", value=False)
    del_count = len(_load_json_list(DELETED_FILE))
    if del_count > 0:
        st.caption(f"منتجات محذوفة ومخفية: **{del_count}**")
        if st.button("↩️ مسح قائمة التجاهل", use_container_width=True):
            _save_json_list(DELETED_FILE, [])
            st.toast("تم تفريغ قائمة التجاهل — يمكنك إعادة سحب المنتجات القديمة الآن.")
            st.rerun()

    with st.expander("🧹 مسح كل النتائج والبدء من جديد", expanded=False):
        st.caption("يمسح المنشورات، الصور، تصنيفات وتقييمات الـ AI، ويحافظ على **قنواتك الـ 26** ومفاتيح API وكلمة السر.")
        confirm_wipe = st.checkbox("نعم، أريد مسح كل النتائج الحالية", value=False, key="confirm_wipe_all")
        if st.button("🗑️ مسح الكل الآن", disabled=not confirm_wipe, use_container_width=True):
            import shutil
            for fpath in [
                Path(csv_path_val),
                NAMES_FILE,
                AI_CLASS_FILE,
                AI_REVIEWS_FILE,
                PRICE_HISTORY_FILE,
                DELETED_FILE,
            ]:
                try:
                    if fpath.exists():
                        fpath.unlink()
                except Exception:
                    pass
            try:
                img_dir_p = Path(images_dir_val)
                if img_dir_p.exists():
                    shutil.rmtree(img_dir_p, ignore_errors=True)
                    img_dir_p.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            for sk in ("last_excel_bytes", "gallery_page"):
                st.session_state.pop(sk, None)
            st.cache_data.clear()
            st.success("تم مسح كل النتائج بنجاح — يمكنك البدء بسحب جديد!")
            st.rerun()

# ---------------------------------------------------------
# 10. تحميل البيانات + تحليل أرخص مورّد + الهيدر
# ---------------------------------------------------------
rows = load_products_csv(csv_path_val)
price_history = _load_json_dict(PRICE_HISTORY_FILE)
names_map = _load_json_dict(NAMES_FILE)
ai_class_map = _load_json_dict(AI_CLASS_FILE)

total_posts = len(rows)
unique_channels = sorted({r["channel"] for r in rows if r["channel"]})
with_images = sum(1 for r in rows if resolve_image_path(r, images_dir_val) is not None)
with_prices = sum(1 for r in rows if r["price_dzd"] > 0)
fav_count = sum(1 for r in rows if item_key(r) in st.session_state.favorites)
drop_count = sum(1 for r in rows if price_history.get(item_key(r), {}).get("drop", 0) > 0)

st.markdown(
    """
    <div class="fr-header">
        <h1>f&r store — لوحة تصفية منتجات الجملة v4.3 📦</h1>
        <p>سحب تلغرام • كاشف أرخص مورّد بالصور • تنبيه هبوط الأسعار • وسم شتاء/رمضان • فحص المنافسين • حذف بضغطة • Grids ZIP • COD</p>
    </div>
    """,
    unsafe_allow_html=True,
)

m1, m2, m3, m4, m5, m6 = st.columns(6)
m1.metric("المنشورات", total_posts)
m2.metric("القنوات", len(unique_channels))
m3.metric("بصور", with_images)
m4.metric("بسعر مطبّع", with_prices)
m5.metric("تخفيضات 🔥", drop_count)
m6.metric("المفضلة ⭐", fav_count)

# ---------------------------------------------------------
# 11. شريط البحث والفلترة المتقدم
# ---------------------------------------------------------
with st.container(border=True):
    f1, f2, f3, f4, f5 = st.columns([2.0, 1.15, 1.15, 1.0, 1.2])
    search_q = f1.text_input("🔎 ابحث بالاسم أو القناة", placeholder="طنجرة، دفاية، mandoline، توابل...")
    sel_channel = f2.selectbox("القناة", ["الكل"] + unique_channels)
    sort_by = f3.selectbox("الترتيب", ["الأحدث أولاً", "الأقل سعراً (دج)", "الأعلى سعراً (دج)", "الأكثر مشاهدة"])
    season_filter = f4.selectbox("الموسم", ["الكل", "شتاء", "رمضان"])
    price_range = f5.slider("السعر (دج)", 0, 20000, (0, 20000), step=100)

    t1, t2, t3, t4, t5, t6 = st.columns(6)
    only_images = t1.checkbox("بصورة فقط", value=False)
    only_prices = t2.checkbox("بسعر فقط", value=False)
    only_problem = t3.checkbox("🎯 يحل مشكل فقط", value=False)
    hide_noise = t4.checkbox("إخفاء الضجيج تلقائياً", value=True)
    only_drops = t5.checkbox("تخفيضات 🔥", value=False)
    enable_arb = t6.checkbox("ترند العلمة (مكرر)", value=True)

    ai_bar1, ai_bar2, ai_bar3 = st.columns([2.0, 1.4, 1.2])
    kind_view = ai_bar1.selectbox(
        "عرض التصنيف",
        ["المنتجات والعروض فقط (الافتراضي)", "منتجات خارج النيش", "الكل (مع الضجيج)"],
        index=0,
    )
    unclassified_cnt = sum(1 for r in rows if item_key(r) not in ai_class_map and not is_obvious_noise(r))
    batch_lim = ai_bar2.number_input("حد الفحص السريع (دفعة 20)", 20, 400, 120, 20)
    if ai_bar3.button(f"🧠 صفّي بالـ AI ({unclassified_cnt} جديد)", type="primary", use_container_width=True):
        gk = load_gemini_key()
        if not gk:
            st.error("أضف GEMINI_API_KEY في Secrets أولاً.")
        else:
            bp_c = st.progress(0)
            bs_c = st.empty()
            c_n, n_n = run_batch_ai_classification(
                rows, gk, names_map, ai_class_map,
                batch_size=20, max_items=int(batch_lim),
                progress_bar=bp_c, status_box=bs_c,
            )
            bs_c.success(f"تم تصنيف **{c_n}** منشور وتسمية **{n_n}** منتج!")
            st.rerun()

arbitrage_map = find_price_arbitrage(rows, images_dir_val) if enable_arb else {}

# خيار تصفية فرص أرخص مورّد فقط
arb_only = False
if arbitrage_map:
    arb_only = st.checkbox(f"عرض المنتجات المتكررة عبر أكثر من قناة فقط ({len(arbitrage_map)} منشور)", value=False)

q_low = search_q.strip().lower()
p_min, p_max = price_range
filtered: list[dict] = []
for r in rows:
    ik = item_key(r)
    if sel_channel != "الكل" and r["channel"] != sel_channel:
        continue
    c_info = ai_class_map.get(ik, {})
    c_kind = c_info.get("kind", "")
    if hide_noise and (is_noise(r) or is_obvious_noise(r)):
        continue
    if kind_view == "المنتجات والعروض فقط (الافتراضي)":
        if c_kind in ("NOISE", "OTHER"):
            continue
    elif kind_view == "منتجات خارج النيش":
        if c_kind != "OTHER":
            continue
    if only_problem and not c_info.get("problem_solver", False):
        continue
    r_title = get_product_title(r, names_map)
    if season_filter != "الكل" and season_filter not in get_season_tags(r, r_title):
        continue
    if only_drops and price_history.get(ik, {}).get("drop", 0) <= 0:
        continue
    if arb_only and ik not in arbitrage_map:
        continue
    if only_images and resolve_image_path(r, images_dir_val) is None:
        continue
    if only_prices and r["price_dzd"] <= 0:
        continue
    if (p_min > 0 or p_max < 20000) and not (p_min <= r["price_dzd"] <= p_max):
        continue
    if q_low and q_low not in r_title.lower() and q_low not in r["text"].lower() and q_low not in r["channel"].lower():
        continue
    filtered.append(r)

if sort_by == "الأقل سعراً (دج)":
    filtered.sort(key=lambda x: (x["price_dzd"] == 0, x["price_dzd"]))
elif sort_by == "الأعلى سعراً (دج)":
    filtered.sort(key=lambda x: x["price_dzd"], reverse=True)
elif sort_by == "الأكثر مشاهدة":
    filtered.sort(key=lambda x: x["views"], reverse=True)
else:
    filtered.sort(key=lambda x: x.get("date", ""), reverse=True)

# ---------------------------------------------------------
# 12. التبويبات الرئيسية
# ---------------------------------------------------------
ai_reviews = load_ai_reviews()
ai_winners_count = sum(1 for v in ai_reviews.values() if v.get("in_niche") and v.get("verdict") == "test")
tab_winners, tab_gallery, tab_favs, tab_grids, tab_table, tab_cod = st.tabs(
    [
        f"🏆 المرشّحين للتيست ({ai_winners_count})",
        "🖼️ معرض المنتجات",
        f"⭐ المفضلة ({fav_count})",
        "🗂️ تصدير Grids (ZIP)",
        "📋 جدول البيانات",
        "💰 حاسبة ربح COD",
    ]
)

# ---------- التبويب 0: 🏆 المرشّحين للتيست (فلترة وتقييم AI تلقائي) ----------
with tab_winners:
    st.subheader("🏆 المنتجات اللي تستاهل تخدمها (مفلترة تلقائياً بالـ AI)")
    st.caption("يختار فقط منتجات البيت والمطبخ والموسمية بهامش ربح مليح (محسوبة على Depart: SETIF و Retour = 0 دج).")

    wc1, wc2, wc3 = st.columns([2, 1, 1])
    ai_batch_limit = wc2.number_input("أقصى عدد فحص/دفعة", 5, 100, 20, 5, key="ai_eval_batch")
    only_priced_ai = wc3.checkbox("المسعّرة فقط", value=True, key="ai_only_priced")

    if wc1.button("🧠 افحص وفلتر المنتجات الجديدة بالـ AI الآن", type="primary", use_container_width=True):
        gkey = load_gemini_key()
        if not gkey:
            st.error("حط مفتاح GEMINI_API_KEY المجاني في الشريط الجانبي أولاً (من aistudio.google.com).")
        else:
            candidates = [
                r for r in rows
                if item_key(r) not in ai_reviews
                and not is_noise(r)
                and (not only_priced_ai or r["price_dzd"] > 0)
            ][:int(ai_batch_limit)]
            if not candidates:
                st.success("ما كاين حتى منتج جديد غير مفحوص! كلش ديجا متقيّم في `ai_reviews.json`.")
            else:
                prog = st.progress(0, text=f"جاري دراسة السوق وتقييم {len(candidates)} منتج...")
                done = 0
                found_winners = 0
                for idx, it in enumerate(candidates, 1):
                    ik = item_key(it)
                    title = get_product_title(it, names_map)
                    ip = resolve_image_path(it, images_dir_val)
                    rev = evaluate_product_ai(it, title, ip, gkey, avg_ship_dzd=750, retour_dzd=0)
                    if rev:
                        ai_reviews[ik] = rev
                        done += 1
                        if rev.get("in_niche") and rev.get("verdict") == "test":
                            found_winners += 1
                    prog.progress(idx / len(candidates), text=f"تم تقييم {idx}/{len(candidates)}...")
                save_ai_reviews(ai_reviews)
                st.success(f"تم فحص **{done}** منتج ولقينا **{found_winners}** منتج ممتاز للتيست!")
                st.rerun()

    filter_verdict = st.radio(
        "عرض القائمة:",
        ["🏆 تستاهل تيست فقط (test)", "⚠️ متوسطة (maybe)", "❌ مرفوضة / برا النيش (skip)"],
        horizontal=True,
    )
    want_v = "test" if "test" in filter_verdict else ("maybe" if "maybe" in filter_verdict else "skip")

    matched_items = []
    for r in rows:
        rev = ai_reviews.get(item_key(r))
        if rev and rev.get("verdict") == want_v:
            matched_items.append((rev.get("score", 0), r, rev))
    matched_items.sort(key=lambda x: x[0], reverse=True)

    if not matched_items:
        st.info("ما كاين حتى منتج في هاذي القائمة حالياً — اضغط زر الفحص الفوق باش يفرزهم الـ AI.")
    else:
        for score, item, rev in matched_items:
            ik = item_key(item)
            with st.container(border=True):
                c_img, c_info = st.columns([1, 3])
                ip = resolve_image_path(item, images_dir_val)
                if ip is not None:
                    c_img.image(str(ip), use_container_width=True)
                else:
                    c_img.info("بدون صورة أصلية")
                badge = "✅ يستاهل تيست" if rev["verdict"] == "test" else ("⚠️ متوسط" if rev["verdict"] == "maybe" else "❌ تفاداه")
                c_info.markdown(f"### {get_product_title(item, names_map)}  `{badge} • {score}/10`")
                c_info.markdown(
                    f"**الجملة:** {item['price_dzd']:,} دج &nbsp;|&nbsp; "
                    f"**البيع المقترح:** {rev.get('suggested_sell', 0):,} دج &nbsp;|&nbsp; "
                    f"**Max CPA (`Retour=0`):** **{rev.get('max_cpa', 0):,} دج**"
                )
                c_info.markdown(f"**الرأي:** {rev.get('reason', '')}")
                if rev.get("risk"):
                    c_info.markdown(f"**انتبه:** {rev.get('risk', '')}")
                if rev.get("hook"):
                    c_info.code(rev["hook"], language=None)
                b1, b2, b3 = c_info.columns(3)
                if item.get("post_url"):
                    b1.link_button("فتح في تيليغرام", item["post_url"], use_container_width=True)
                if b2.button("⭐ مفضّلة" if ik not in st.session_state.favorites else "موجود في المفضلة ✓", key=f"ai_fav_{ik}", use_container_width=True):
                    st.session_state.favorites.add(ik)
                    _save_json_list(FAVORITES_FILE, sorted(st.session_state.favorites))
                    st.rerun()
                if b3.button("إعادة تقييم ↻", key=f"ai_re_{ik}", use_container_width=True):
                    ai_reviews.pop(ik, None)
                    save_ai_reviews(ai_reviews)
                    st.rerun()


# ---------- التبويب 1: المعرض ----------
with tab_gallery:
    if not rows:
        st.info("مازال ما كاين حتى بيانات. اضغط **🚀 اسحب الآن** من القائمة الجانبية.")
    elif not filtered:
        st.warning("ما تلقينا حتى منتج يطابق الفلاتر الحالية.")
    else:
        pc1, pc2, pc3 = st.columns([1.2, 1.2, 1.6])
        per_page = pc1.selectbox("منتجات في الصفحة", [12, 24, 36, 60], index=1)
        total_pages = max(1, math.ceil(len(filtered) / per_page))
        if st.session_state.gallery_page > total_pages:
            st.session_state.gallery_page = 1
        page = pc2.number_input("رقم الصفحة", min_value=1, max_value=total_pages, value=st.session_state.gallery_page, step=1)
        st.session_state.gallery_page = int(page)
        pc3.caption(f"عرض الصفحة **{page} / {total_pages}** — المطابقة: **{len(filtered)}**")

        start = (page - 1) * per_page
        page_items = filtered[start : start + per_page]

        cols = st.columns(4)
        for idx, item in enumerate(page_items):
            ik = item_key(item)
            is_fav = ik in st.session_state.favorites
            ai_title = get_product_title(item, names_map)
            c_info = ai_class_map.get(ik, {})
            drop_val = price_history.get(ik, {}).get("drop", 0)
            arb = arbitrage_map.get(ik)

            with cols[idx % 4]:
                with st.container(border=True):
                    img_path = resolve_image_path(item, images_dir_val)
                    if img_path is not None:
                        st.image(str(img_path), use_container_width=True)
                    else:
                        st.caption("بدون صورة")

                    badges_html = ""
                    if c_info.get("kind") == "OFFER":
                        badges_html += '<span class="fr-badge fr-b-offer">عرض 🔥</span>'
                    if c_info.get("problem_solver"):
                        badges_html += '<span class="fr-badge fr-b-prob">يحل مشكل 🎯</span>'
                    if is_fav:
                        badges_html += '<span class="fr-badge fr-b-fav">⭐</span>'
                    if drop_val > 0:
                        badges_html += f'<span class="fr-badge fr-b-drop">-{drop_val:,}</span>'
                    if arb and arb["is_cheapest"]:
                        badges_html += f'<span class="fr-badge fr-b-best">أرخص ({arb["channels_count"]} ق)</span>'
                    if badges_html:
                        st.markdown(badges_html, unsafe_allow_html=True)

                    st.markdown(f"**{ai_title}**")
                    if item["price_dzd"] > 0:
                        st.markdown(f'<span class="fr-price">{item["price_dzd"]:,} دج</span>', unsafe_allow_html=True)
                    elif item["detected_prices"]:
                        st.markdown(f'<span class="fr-price">{item["detected_prices"]}</span>', unsafe_allow_html=True)
                    else:
                        st.caption("السعر غير مذكور")

                    with st.expander("📄 الوصف"):
                        st.caption(f"@{item['channel']} • {item['date']} • 👁 {item['views']}")
                        if item["text"]:
                            st.write(item["text"])
                        else:
                            st.caption("بدون وصف نصي.")
                        new_t = st.text_input("تعديل الاسم", value=ai_title, key=f"t_in_{ik}_{idx}", placeholder="اكتب اسم المنتج...")
                        if st.button("حفظ الاسم", key=f"t_sv_{ik}_{idx}", use_container_width=True):
                            names_map[ik] = new_t.strip()
                            _save_json_dict(NAMES_FILE, names_map)
                            st.toast("تم حفظ الاسم!")
                            st.rerun()

                    # روابط فحص المنافسين السريعة
                    spy_q = clean_search_keyword(ai_title if ai_title else item["text"])
                    if spy_q:
                        enc = urllib.parse.quote(spy_q)
                        ok_url = f"https://www.ouedkniss.com/s/1?keywords={enc}"
                        meta_url = f"https://www.facebook.com/ads/library/?active_status=active&ad_type=all&country=DZ&q={enc}"
                        g_url = f"https://www.google.com/search?tbm=isch&q={enc}+prix+algerie"
                        st.markdown(
                            f'<div class="fr-spy-row">🔍 فحص: '
                            f'<a href="{ok_url}" target="_blank">Ouedkniss</a>'
                            f'<a href="{meta_url}" target="_blank">Meta Ads</a>'
                            f'<a href="{g_url}" target="_blank">Google</a>'
                            f'</div>',
                            unsafe_allow_html=True,
                        )

                    # صف الأزرار (تلغرام | حساب | مفضلة | حذف بضغطة واحدة)
                    b1, b2, b3, b4 = st.columns([1.1, 1.0, 0.85, 0.85])
                    if item["post_url"]:
                        b1.link_button("تلغرام", item["post_url"], use_container_width=True)
                    if item["price_dzd"] > 0:
                        if b2.button("حساب", key=f"calc_{ik}_{idx}", use_container_width=True):
                            st.session_state.cod_cost = int(item["price_dzd"])
                            st.toast(f"تم نقل {item['price_dzd']:,} دج إلى حاسبة COD!")
                    if b3.button("إلغاء" if is_fav else "⭐", key=f"fav_{ik}_{idx}", use_container_width=True):
                        if is_fav:
                            st.session_state.favorites.discard(ik)
                        else:
                            st.session_state.favorites.add(ik)
                        _save_json_list(FAVORITES_FILE, sorted(st.session_state.favorites))
                        st.rerun()
                    if b4.button("🗑️", key=f"del_{ik}_{idx}", help="حذف هذا المنتج نهائياً", use_container_width=True):
                        delete_product(item, rows, csv_path_val, images_dir_val, delete_img_file=delete_img_also)
                        st.cache_data.clear()
                        st.toast(f"تم حذف المنتج @{item['channel']}/{item['message_id']}")
                        st.rerun()

# ---------- التبويب 2: المفضلة ----------
        # ترقيم الصفحات في الأسفل لسهولة التنقّل بدون الرجوع للأعلى
        st.divider()
        bp1, bp2, bp3 = st.columns([1.2, 1.6, 1.2])
        if bp1.button("◀ السابق", disabled=(page <= 1), key="gal_prev_bot", use_container_width=True):
            st.session_state.gallery_page = page - 1
            st.rerun()
        bp2.markdown(
            f"<div style='text-align:center;padding-top:6px;font-weight:600;'>صفحة {page} من {total_pages} ({len(filtered)} منتج)</div>",
            unsafe_allow_html=True,
        )
        if bp3.button("التالي ▶", disabled=(page >= total_pages), key="gal_next_bot", use_container_width=True):
            st.session_state.gallery_page = page + 1
            st.rerun()

with tab_favs:
    fav_items = [r for r in rows if item_key(r) in st.session_state.favorites]
    if not fav_items:
        st.info("اضغط ⭐ على أي منتج في المعرض باش تضيفو لقائمة مشتريات العلمة.")
    else:
        st.success(f"عندك **{len(fav_items)}** منتج محفوظ في المفضلة.")
        fav_csv_buf = io.StringIO()
        writer = csv.DictWriter(
            fav_csv_buf,
            fieldnames=["channel", "message_id", "price_dzd", "detected_prices", "image_file", "text", "post_url"],
        )
        writer.writeheader()
        for r in fav_items:
            writer.writerow({k: r.get(k, "") for k in writer.fieldnames})
        st.download_button(
            "⬇️ تحميل قائمة المفضلة CSV (للعلمة)",
            data=fav_csv_buf.getvalue().encode("utf-8-sig"),
            file_name="fr_store_favorites.csv",
            mime="text/csv",
        )
        fcols = st.columns(3)
        for idx, item in enumerate(fav_items):
            ik = item_key(item)
            with fcols[idx % 3]:
                with st.container(border=True):
                    img_path = resolve_image_path(item, images_dir_val)
                    if img_path:
                        st.image(str(img_path), use_container_width=True)
                    st.markdown(f"**@{item['channel']}** — `{item['price_dzd']:,} دج`")
                    st.caption(item["text"][:100])
                    bc1, bc2, bc3 = st.columns(3)
                    if item["post_url"]:
                        bc1.link_button("تلغرام", item["post_url"], use_container_width=True)
                    if bc2.button("إزالة ⭐", key=f"remfav_{ik}", use_container_width=True):
                        st.session_state.favorites.discard(ik)
                        _save_json_list(FAVORITES_FILE, sorted(st.session_state.favorites))
                        st.rerun()
                    if bc3.button("🗑️ حذف", key=f"delfav_{ik}", use_container_width=True):
                        delete_product(item, rows, csv_path_val, images_dir_val, delete_img_file=delete_img_also)
                        st.cache_data.clear()
                        st.rerun()

# ---------- التبويب 3: Grids ZIP ----------
with tab_grids:
    st.subheader("🗂️ توليد صور مجمّعة خفيفة (Contact Sheets) جاهزة للرفع والتحليل")
    if not HAS_PIL:
        st.error("مكتبة Pillow غير مثبتة. شغل: `py -m pip install pillow`")
    else:
        g1, g2, g3, g4 = st.columns(4)
        grid_source = g1.selectbox(
            "مصدر الصور",
            ["النتائج المفلترة حالياً", "المسعّرة فقط (من كل البيانات)", "المفضلة فقط ⭐", "مطبخ ومنزل مسعّرة فقط"],
        )
        grid_cols = g2.selectbox("الأعمدة", [4, 5, 6], index=1)
        grid_rows = g3.selectbox("الصفوف", [4, 5, 6], index=2)
        grid_quality = g4.slider("جودة الضغط JPG", 55, 92, 78)
        include_ph_grid = st.checkbox("ولّد بطاقات نظيفة للمنتجات اللي بدون صورة (لا تتجاهلها)", value=True)

        if st.button("✨ أنشئ الصور المجمّعة + ملف ZIP", type="primary"):
            if grid_source == "النتائج المفلترة حالياً":
                src_items = filtered
            elif grid_source == "المسعّرة فقط (من كل البيانات)":
                src_items = [r for r in rows if r["price_dzd"] > 0 and not is_noise(r)]
            elif grid_source == "المفضلة فقط ⭐":
                src_items = [r for r in rows if item_key(r) in st.session_state.favorites]
            else:
                src_items = [r for r in rows if r["price_dzd"] > 0 and is_kitchen_home(r) and not is_noise(r)]

            with st.spinner("جاري ضغط الصور وبناء الشبكات..."):
                files, zbytes, skipped = generate_contact_sheets(
                    items=src_items,
                    images_dir=images_dir_val,
                    out_dir=DEFAULT_GRIDS_DIR,
                    cols=int(grid_cols),
                    rows=int(grid_rows),
                    jpeg_quality=int(grid_quality),
                    include_placeholders=include_ph_grid,
                    names_map=names_map,
                )
            if not files:
                st.warning("ما لقينا حتى صورة مطابقة للمصدر المختار.")
            else:
                st.session_state.last_grids = [str(p) for p in files]
                st.session_state.last_grids_zip = zbytes
                st.success(
                    f"تم إنشاء **{len(files)}** صورة مجمّعة في `contact_sheets/` "
                    f"(تجاهلنا {skipped} بدون صورة) — حجم ZIP: **{len(zbytes) / (1024 * 1024):.2f} MB**"
                )

        if st.session_state.last_grids_zip:
            st.download_button(
                "⬇️ تحميل contact_sheets.zip",
                data=st.session_state.last_grids_zip,
                file_name="contact_sheets.zip",
                mime="application/zip",
                type="primary",
            )
            st.caption("معاينة سريعة لأول 3 شبكات:")
            prev_cols = st.columns(3)
            for i, p_str in enumerate(st.session_state.last_grids[:3]):
                if Path(p_str).exists():
                    prev_cols[i].image(p_str, caption=Path(p_str).name, use_container_width=True)

# ---------- التبويب 4: جدول البيانات + Excel + تسمية AI ----------
with tab_table:
    if not filtered:
        st.info("لا توجد بيانات لعرضها في الجدول.")
    else:
        st.markdown("### 🤖 التسمية التلقائية وتصدير Excel الاحترافي")
        ex1, ex2, ex3 = st.columns(3)
        inc_thumbs_xl = ex1.checkbox("تضمين صور مصغّرة داخل Excel", value=True)
        inc_ph_xl = ex2.checkbox("بطاقة تلقائية للمنتجات بلا صورة", value=True)
        max_name_batch = ex3.number_input("أقصى عدد للتسمية بالـ AI دفعة واحدة", 5, 200, 30, 5)

        act1, act2, act3 = st.columns(3)
        if act1.button("✨ سمّي المنتجات اللي بلا اسم بالـ AI", use_container_width=True):
            gkey = load_gemini_key()
            if not gkey:
                st.error("أدخل مفتاح GEMINI_API_KEY في الشريط الجانبي أولاً (مجاني من aistudio.google.com).")
            else:
                unnamed = [r for r in filtered if needs_auto_name(get_product_title(r, names_map))][:int(max_name_batch)]
                if not unnamed:
                    st.success("كل المنتجات المعروضة عندها أسماء جاهزة!")
                else:
                    prog = st.progress(0, text=f"جاري تسمية {len(unnamed)} منتج بالـ AI...")
                    named_count = 0
                    for idx, it in enumerate(unnamed, 1):
                        ip = resolve_image_path(it, images_dir_val)
                        new_name = ""
                        if ip is not None:
                            new_name = auto_name_image_gemini(ip, gkey)
                        elif it.get("text"):
                            new_name = auto_name_text_gemini(it.get("text", ""), gkey)
                        if new_name:
                            names_map[item_key(it)] = new_name
                            named_count += 1
                        prog.progress(idx / len(unnamed), text=f"تم فحص {idx}/{len(unnamed)}...")
                    _save_json_dict(NAMES_FILE, names_map)
                    st.success(f"تمت تسمية **{named_count}** منتج وحفظها في `product_names.json`!")
                    st.rerun()

        if act2.button("📊 أنشئ ملف Excel منظم (.xlsx)", type="primary", use_container_width=True):
            if not HAS_OPENPYXL:
                st.error("مكتبة openpyxl غير مثبتة. شغل: `py -m pip install openpyxl`")
            else:
                with st.spinner("جاري بناء جدول Excel بـ 3 أوراق (المنتجات + المفضلة + ملخص القنوات)..."):
                    xl_bytes = build_excel_workbook(
                        items=filtered,
                        favorites_set=st.session_state.favorites,
                        names_map=names_map,
                        images_dir=images_dir_val,
                        placeholders_dir=DEFAULT_GRIDS_DIR / "placeholders",
                        include_thumbs=inc_thumbs_xl,
                        include_placeholders=inc_ph_xl,
                        avg_shipping_dzd=750,
                        retour_dzd=0,
                    )
                st.session_state["last_excel_bytes"] = xl_bytes
                st.success(f"ملف Excel جاهز! ({len(xl_bytes)/1024:.0f} KB)")

        csv_path_obj = Path(csv_path_val)
        if csv_path_obj.exists():
            act3.download_button(
                label="⬇️ تحميل CSV خام",
                data=csv_path_obj.read_bytes(),
                file_name="wholesale_products.csv",
                mime="text/csv",
                use_container_width=True,
            )
        if st.session_state.get("last_excel_bytes"):
            st.download_button(
                label="⬇️ تحميل wholesale_products.xlsx (3 أوراق + صور)",
                data=st.session_state["last_excel_bytes"],
                file_name="wholesale_products.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
        with st.expander("📋 برومبت جاهز لإرسال الجدول للـ AI وتحليل السوق الجزائرية", expanded=False):
            st.code(
                "هذا جدول منتجات جملة مصفّاة من قنوات تلغرام (الجزائر / العلمة). "
                "حلّل السوق الجزائرية وحدّد أفضل 5 منتجات تصلح للتجارة الإلكترونية والدفع عند الاستلام (COD) "
                "في مجال البيت والمطبخ: قيّم كل منتج من 10، اقترح سعر البيع المناسب، احسب صافي الربح مع "
                "متوسط توصيل 750 دج و Retour = 0 دج، واذكر المخاطر وأقوى فكرة إعلان بالدارجة لكل منتج.",
                language="text",
            )
        if pd is not None:
            _kind_ar = {"PRODUCT": "منتج", "OFFER": "عرض 🔥", "OTHER": "خارج النيش", "NOISE": "ضجيج"}
            df = pd.DataFrame([
                {
                    "product_name": get_product_title(r, names_map),
                    "price_dzd": r["price_dzd"],
                    "kind_ar": _kind_ar.get(ai_class_map.get(item_key(r), {}).get("kind", ""), "غير مصنّف"),
                    "problem_solver": "🎯 نعم" if ai_class_map.get(item_key(r), {}).get("problem_solver") else "—",
                    "channel": r["channel"],
                    "views": r["views"],
                    "date": r["date"],
                    "image_file": r["image_file"],
                    "post_url": r["post_url"],
                }
                for r in filtered
            ])
            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "product_name": "اسم المنتج",
                    "price_dzd": st.column_config.NumberColumn("السعر (دج)", format="%d دج"),
                    "kind_ar": "النوع",
                    "problem_solver": "يحل مشكل",
                    "channel": "القناة",
                    "views": st.column_config.NumberColumn("المشاهدات"),
                    "date": "التاريخ",
                    "image_file": "الصورة",
                    "post_url": st.column_config.LinkColumn("الرابط"),
                },
            )

# ---------- التبويب 5: حاسبة COD ----------
with tab_cod:
    st.subheader("💰 حاسبة ربح الدفع عند الاستلام (COD) — لكل 100 ليد")
    pc_btn1, pc_btn2, pc_btn3 = st.columns(3)
    if pc_btn1.button("سيناريو محافظ (60% × 65%)", use_container_width=True):
        st.session_state.cod_conf = 60
        st.session_state.cod_deliv = 65
    if pc_btn2.button("سيناريو عادي (70% × 70%)", use_container_width=True):
        st.session_state.cod_conf = 70
        st.session_state.cod_deliv = 70
    if pc_btn3.button("سيناريو قوي (75% × 75%)", use_container_width=True):
        st.session_state.cod_conf = 75
        st.session_state.cod_deliv = 75

    c1, c2, c3 = st.columns(3)
    buy_cost = c1.number_input("سعر الشراء بالجملة (دج)", min_value=0, value=int(st.session_state.cod_cost), step=50)
    sell_price = c2.number_input("سعر البيع المقترح (دج)", min_value=0, value=max(int(buy_cost * 2.1), 3400), step=100)
    cpa_test = c3.number_input("تكلفة الإعلان لليد CPA (دج)", min_value=0, value=450, step=25)

    c4, c5, c6, c7 = st.columns(4)
    conf_rate = c4.slider("نسبة التأكيد (%)", 30, 95, int(st.session_state.get("cod_conf", 70)))
    deliv_rate = c5.slider("نسبة التوصيل (%)", 30, 95, int(st.session_state.get("cod_deliv", 70)))
    ship_cost = c6.number_input("سعر التوصيل (دج)", min_value=0, value=600, step=50)
    ret_cost = c7.number_input("سعر الروتور (دج)", min_value=0, value=0, step=50)
    pack_cost = st.number_input("تغليف للطلبية المشحونة (دج)", min_value=0, value=50, step=10)

    leads = 100
    shipped = leads * (conf_rate / 100)
    delivered = shipped * (deliv_rate / 100)
    returned = shipped - delivered
    profit_before_ads = delivered * sell_price - delivered * buy_cost - delivered * ship_cost - returned * ret_cost - shipped * pack_cost
    max_cpa = profit_before_ads / leads
    net_profit = profit_before_ads - leads * cpa_test
    profit_per_deliv = profit_before_ads / delivered if delivered > 0 else 0

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("الطلبيات الواصلة / 100 ليد", f"{delivered:.0f}", delta=f"{returned:.0f} روتور", delta_color="inverse")
    r2.metric("أقصى CPA للتعادل", f"{max_cpa:,.0f} دج")
    r3.metric("صافي الربح / 100 ليد", f"{net_profit:+,.0f} دج")
    r4.metric("الربح قبل الإعلان / طلبية", f"{profit_per_deliv:,.0f} دج")

    if net_profit > 15000:
        st.success(f"هامش ممتاز للتيست! تقدر تصرف حتى **{max_cpa:,.0f} دج** لليد قبل ما توصل لنقطة التعادل.")
    elif net_profit > 0:
        st.warning("هامش مقبول لكن حساس لتكلفة الإعلان — راقب الـ CPA وتأكد من سعر المنافسين في السوق.")
    else:
        st.error("خسارة في هذا السيناريو! ارفع سعر البيع، قلل سعر الجملة، أو بيعه كـ Bundle.")
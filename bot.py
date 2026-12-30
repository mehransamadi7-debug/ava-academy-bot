import html
import json
import logging
import os
import random
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)


class TelegramTokenRedactionFilter(logging.Filter):
    """Keep Telegram Bot API tokens out of runtime logs, including exceptions."""

    _token_pattern = re.compile(r"(?i)(/bot)\d+:[A-Za-z0-9_-]+")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            exception_text = (
                logging.Formatter().formatException(record.exc_info)
                if record.exc_info else ""
            )
            combined = f"{message}\n{exception_text}" if exception_text else message
            redacted = self._token_pattern.sub(r"\1[REDACTED]", combined)
            if redacted != combined:
                record.msg = redacted
                record.args = ()
                record.exc_info = None
            return True
        except Exception:
            # Logging must continue even if an unusual record cannot be formatted.
            return True


token_redaction_filter = TelegramTokenRedactionFilter()
for log_handler in logging.getLogger().handlers:
    log_handler.addFilter(token_redaction_filter)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

LANGUAGES = {
    "en": "انگلیسی 🇬🇧",
    "de": "آلمانی 🇩🇪",
    "fr": "فرانسه 🇫🇷",
    "it": "ایتالیایی 🇮🇹",
}

# آزمون کوتاه سنجش نوشتاری است؛ نتیجه برای مکالمه/شنیدار یا CEFR رسمی ادعا نمی‌شود.
QUESTIONS = {
    "en": [
        {"q": "1. My name ___ Sara.", "options": ["am", "is", "are", "be"], "answer": 1},
        {"q": "2. They ___ in Tehran.", "options": ["live", "lives", "lived", "living"], "answer": 0},
        {"q": "3. ___ you like tea?", "options": ["Do", "Does", "Are", "Is"], "answer": 0},
        {"q": "4. Last weekend, we ___ our grandparents.", "options": ["visit", "visited", "visiting", "visits"], "answer": 1},
        {"q": "5. She has worked here ___ 2020.", "options": ["for", "since", "from", "during"], "answer": 1},
        {"q": "6. If it ___ tomorrow, we'll stay home.", "options": ["rains", "rained", "will rain", "would rain"], "answer": 0},
        {"q": "7. I wish I ___ more time to travel.", "options": ["have", "had", "will have", "would have"], "answer": 1},
        {"q": "8. By the time we arrived, the film ___.", "options": ["starts", "has started", "had started", "started"], "answer": 2},
        {"q": "9. If they had booked earlier, they ___ a better price.", "options": ["will get", "would get", "would have got", "got"], "answer": 2},
        {"q": "10. No sooner ___ the meeting begun than the lights went out.", "options": ["has", "had", "did", "was"], "answer": 1},
        {"q": "11. Had I known about the traffic, I ___ earlier.", "options": ["would leave", "would have left", "left", "will leave"], "answer": 1},
        {"q": "12. The report, ___ was published last week, has been widely criticized.", "options": ["who", "which", "where", "what"], "answer": 1},
    ],
    "de": [
        {"q": "1. Ich ___ Studentin.", "options": ["bin", "bist", "ist", "sind"], "answer": 0},
        {"q": "2. Wir ___ in Berlin.", "options": ["wohnen", "wohnt", "wohne", "wohnst"], "answer": 0},
        {"q": "3. ___ du heute Abend Zeit?", "options": ["Hast", "Haben", "Hat", "Hatte"], "answer": 0},
        {"q": "4. Letzte Woche ___ er seine Großeltern besucht.", "options": ["hat", "ist", "haben", "war"], "answer": 0},
        {"q": "5. Ich warte ___ den Bus.", "options": ["auf", "für", "an", "mit"], "answer": 0},
        {"q": "6. Wenn ich reich ___, würde ich um die Welt reisen.", "options": ["wäre", "bin", "war", "sei"], "answer": 0},
        {"q": "7. Sie sagte, sie ___ später kommen.", "options": ["werde", "wird", "werden", "würde"], "answer": 0},
        {"q": "8. Nachdem er die E-Mail ___, rief er mich an.", "options": ["gelesen hatte", "hat gelesen", "liest", "gelesen hat"], "answer": 0},
        {"q": "9. Obwohl die Aufgabe schwierig ___, löste sie sie schnell.", "options": ["war", "ist", "wäre", "sei"], "answer": 0},
        {"q": "10. Hätte ich das früher gewusst, ___ ich dir Bescheid gesagt.", "options": ["hätte", "würde", "hatte", "werde"], "answer": 0},
        {"q": "11. Wenn er pünktlich gekommen wäre, ___ wir den Zug erreicht.", "options": ["würden", "hätten", "hatten", "werden"], "answer": 1},
        {"q": "12. Der Bericht muss bis Freitag ___.", "options": ["einreichen", "eingereicht werden", "eingereicht sein", "eingereicht"], "answer": 1},
    ],
    "fr": [
        {"q": "1. Je ___ Camille.", "options": ["m'appelle", "appelle", "me appelle", "s'appelle"], "answer": 0},
        {"q": "2. Nous ___ français.", "options": ["parlons", "parlez", "parlent", "parle"], "answer": 0},
        {"q": "3. Tu ___ un frère ?", "options": ["as", "a", "ai", "avons"], "answer": 0},
        {"q": "4. Hier, ils ___ au musée.", "options": ["sont allés", "ont allé", "sont allé", "allaient"], "answer": 0},
        {"q": "5. Elle habite ici ___ 2020.", "options": ["pendant", "depuis", "pour", "dans"], "answer": 1},
        {"q": "6. Si j'avais le choix, je ___ à l'étranger.", "options": ["voyagerais", "voyagerai", "voyage", "aurais voyagé"], "answer": 0},
        {"q": "7. Il faut que nous ___ à l'heure.", "options": ["soyons", "sommes", "serons", "étions"], "answer": 0},
        {"q": "8. Quand elle est arrivée, ses amis ___ déjà partis.", "options": ["étaient", "ont été", "étaient été", "avaient"], "answer": 0},
        {"q": "9. Bien qu'il ___ beaucoup, il a échoué.", "options": ["ait étudié", "a étudié", "avait étudié", "étudie"], "answer": 0},
        {"q": "10. Non seulement elle a terminé le projet, ___ elle a aussi formé l'équipe.", "options": ["mais", "et", "que", "donc"], "answer": 0},
        {"q": "11. Si j'avais su, je ne ___ pas venu.", "options": ["aurais", "serais", "serai", "étais"], "answer": 1},
        {"q": "12. Le rapport doit être ___ avant vendredi.", "options": ["remettre", "remis", "remettait", "rendre"], "answer": 1},
    ],
    "it": [
        {"q": "1. Mi ___ Luca.", "options": ["chiamo", "chiama", "chiamano", "chiamate"], "answer": 0},
        {"q": "2. Noi ___ in Italia.", "options": ["viviamo", "vive", "vivono", "vivete"], "answer": 0},
        {"q": "3. Tu ___ un caffè?", "options": ["vuoi", "vuole", "voglio", "vogliamo"], "answer": 0},
        {"q": "4. Ieri loro ___ al mare.", "options": ["sono andati", "hanno andato", "è andato", "andavano"], "answer": 0},
        {"q": "5. Studio italiano ___ sei mesi.", "options": ["da", "per", "dal", "fa"], "answer": 0},
        {"q": "6. Se avessi una settimana libera, ___ in Sicilia.", "options": ["andrei", "andrò", "andavo", "vado"], "answer": 0},
        {"q": "7. Credo che loro ___ già partiti.", "options": ["siano", "sono", "erano", "essere"], "answer": 0},
        {"q": "8. Quando siamo arrivati, loro ___ già il negozio.", "options": ["avevano chiuso", "hanno chiuso", "chiudevano", "chiusero"], "answer": 0},
        {"q": "9. Benché ___ molto stanco, ha continuato a lavorare.", "options": ["fosse", "era", "è", "sarà"], "answer": 0},
        {"q": "10. Se me l'___ detto prima, avrei potuto aiutarti.", "options": ["avessi", "avrei", "hai", "avevi"], "answer": 0},
        {"q": "11. Se avessi saputo la verità, non ___ venuto.", "options": ["avrei", "ero", "sarei", "sarò"], "answer": 2},
        {"q": "12. Il rapporto deve essere ___.", "options": ["consegnare", "consegnato", "consegnava", "consegna"], "answer": 1},
    ],
}

# جلوگیری از الگوی قابل‌حدسِ محل گزینهٔ درست؛ پاسخ و گزینه‌ها با هم جابه‌جا می‌شوند.
_secure_random = random.SystemRandom()
for _language_questions in QUESTIONS.values():
    for _question in _language_questions:
        _correct_option = _question["options"][_question["answer"]]
        _secure_random.shuffle(_question["options"])
        _question["answer"] = _question["options"].index(_correct_option)

GOALS = {
    "study": "تحصیل یا مهاجرت",
    "exam": "آمادگی آزمون بین‌المللی",
    "work": "کار و مکالمهٔ حرفه‌ای",
    "general": "مکالمهٔ روزمره و سفر",
    "child": "یادگیری برای کودک یا نوجوان",
    "unsure": "هنوز مطمئن نیستم؛ راهنمایی می‌خواهم",
}
EXAMS = {
    "en": {"ielts": "IELTS", "toefl": "TOEFL", "other": "سایر / هنوز انتخاب نکرده‌ام"},
    "de": {"goethe": "Goethe", "telc": "telc", "testdaf": "TestDaF", "osd": "ÖSD", "other": "سایر / هنوز انتخاب نکرده‌ام"},
    "fr": {"delf": "DELF", "tef": "TEF", "other": "سایر / هنوز انتخاب نکرده‌ام"},
    "it": {"cils": "CILS", "celi": "CELI", "other": "سایر / هنوز انتخاب نکرده‌ام"},
}
LEARNERS = {
    "self_adult": "برای خودم — بزرگسال",
    "self_student": "برای خودم — دانش‌آموز/دانشجو",
    "child": "برای فرزندم",
    "unsure": "هنوز مشخص نیست",
}
AGE_GROUPS = {
    "age_6_9": "۶ تا ۹ سال",
    "age_10_13": "۱۰ تا ۱۳ سال",
    "age_14_17": "۱۴ تا ۱۷ سال",
    "age_adult": "۱۸ سال به بالا",
}
FORMATS = {
    "online_private": "آنلاین خصوصی",
    "online_group": "آنلاین گروهی",
    "onsite_private": "حضوری خصوصی",
    "onsite_group": "حضوری گروهی",
    "flexible": "فرقی ندارد / راهنمایی می‌خواهم",
}
START_TIMES = {
    "now": "همین ماه",
    "soon": "۱ تا ۳ ماه آینده",
    "later": "۳ تا ۶ ماه آینده",
    "exploring": "فعلاً فقط در حال بررسی هستم",
}
LEAD_STATUS_LABELS = {
    "new": "جدید؛ در انتظار پیگیری",
    "contacted": "تماس برقرار شد",
    "qualified": "واجد شرایط",
    "unreachable": "پاسخ نداد",
    "unqualified": "نامرتبط یا نامناسب",
    "enrolled": "ثبت‌نام شد",
}
LANGUAGE_OPTIONS = [
    [InlineKeyboardButton("🇬🇧 انگلیسی", callback_data="lang:en"),
     InlineKeyboardButton("🇩🇪 آلمانی", callback_data="lang:de")],
    [InlineKeyboardButton("🇫🇷 فرانسه", callback_data="lang:fr"),
     InlineKeyboardButton("🇮🇹 ایتالیایی", callback_data="lang:it")],
]

user_sessions: dict[int, dict[str, Any]] = {}


def db_path() -> str:
    return os.getenv("LEADS_DB_PATH", "leads.db").strip() or "leads.db"


def connect_db() -> sqlite3.Connection:
    path = db_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 20000")
    return conn


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_database() -> None:
    with connect_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS funnel_sessions (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                state TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                data_json TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS funnel_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event TEXT NOT NULL,
                source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                details_json TEXT NOT NULL DEFAULT '{}'
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lead_code TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                telegram_user_id INTEGER NOT NULL,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                phone TEXT NOT NULL,
                contact_verified INTEGER NOT NULL,
                language_key TEXT NOT NULL,
                language_name TEXT NOT NULL,
                score INTEGER NOT NULL,
                total_questions INTEGER NOT NULL,
                estimated_level TEXT NOT NULL,
                goal_key TEXT NOT NULL,
                goal TEXT NOT NULL,
                exam TEXT,
                learner TEXT NOT NULL,
                age_group TEXT,
                study_format TEXT NOT NULL,
                start_time TEXT NOT NULL,
                city TEXT,
                source TEXT NOT NULL,
                quality_score INTEGER NOT NULL,
                quality_label TEXT NOT NULL,
                notified_at TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_created ON funnel_events(created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_source ON funnel_events(source)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_created ON leads(created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_leads_source ON leads(source)")
        lead_columns = {row["name"] for row in conn.execute("PRAGMA table_info(leads)").fetchall()}
        if "followup_status" not in lead_columns:
            conn.execute("ALTER TABLE leads ADD COLUMN followup_status TEXT NOT NULL DEFAULT 'new'")
        if "status_updated_at" not in lead_columns:
            conn.execute("ALTER TABLE leads ADD COLUMN status_updated_at TEXT")


def load_session(user_id: int) -> dict[str, Any] | None:
    if user_id in user_sessions:
        return user_sessions[user_id]
    try:
        with connect_db() as conn:
            row = conn.execute(
                "SELECT data_json FROM funnel_sessions WHERE user_id = ?", (user_id,)
            ).fetchone()
        if row:
            session = json.loads(row["data_json"])
            user_sessions[user_id] = session
            return session
    except Exception:
        logger.exception("Could not load funnel session")
    return None


def persist_session(user_id: int, chat_id: int, session: dict[str, Any]) -> None:
    user_sessions[user_id] = session
    now = utc_now()
    try:
        with connect_db() as conn:
            conn.execute("""
                INSERT INTO funnel_sessions(user_id, chat_id, state, source, created_at, updated_at, data_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    chat_id=excluded.chat_id,
                    state=excluded.state,
                    source=excluded.source,
                    updated_at=excluded.updated_at,
                    data_json=excluded.data_json
            """, (
                user_id, chat_id, session.get("state", ""),
                session.get("source", "organic"), session.get("started_at", now),
                now, json.dumps(session, ensure_ascii=False),
            ))
    except Exception:
        logger.exception("Could not persist funnel session")


def track(user_id: int, event: str, session: dict[str, Any], details: dict[str, Any] | None = None) -> None:
    try:
        with connect_db() as conn:
            conn.execute(
                "INSERT INTO funnel_events(user_id, event, source, created_at, details_json) VALUES (?, ?, ?, ?, ?)",
                (user_id, event, session.get("source", "organic"), utc_now(),
                 json.dumps(details or {}, ensure_ascii=False)),
            )
    except Exception:
        logger.exception("Could not persist funnel event %s", event)


def level_info(score: int, total: int) -> tuple[str, str]:
    ratio = score / max(total, 1)
    if ratio <= 0.25:
        return "مقدماتی", "برای شروع، تمرکز روی واژگان پایه و جمله‌سازی روزمره پیشنهاد می‌شود."
    if ratio <= 0.50:
        return "پایه", "ساختارهای روزمره را تا حدی می‌شناسید؛ تمرین پیوسته و مکالمهٔ هدایت‌شده کمک می‌کند."
    if ratio <= 0.75:
        return "متوسط", "پایهٔ خوبی دارید؛ روانی مکالمه و دقت در ساختارهای پیچیده‌تر را تقویت کنید."
    return "متوسط رو به پیشرفته", "عملکرد نوشتاری خوبی نشان دادید؛ ارزیابی گفتاری و شنیداری برای انتخاب کلاس مناسب لازم است."


def lead_quality(session: dict[str, Any], contact_verified: bool = True) -> tuple[int, str]:
    # امتیاز، اولویت تماس است و تخمین احتمال خرید نیست؛ بعداً با دادهٔ واقعی فروش تنظیم شود.
    goal_points = {"study": 30, "exam": 30, "work": 25, "child": 25, "general": 18, "unsure": 8}
    time_points = {"now": 20, "soon": 16, "later": 8, "exploring": 0}
    exam_points = 10 if session.get("goal_key") == "exam" and session.get("exam_key") not in (None, "other") else 0
    contact_points = 30 if contact_verified else 20
    score = min(100, goal_points.get(session.get("goal_key"), 8)
                + time_points.get(session.get("start_time_key"), 0)
                + exam_points + contact_points)
    if score >= 70 and contact_verified:
        return score, "اولویت بالا 🔥"
    if score >= 45:
        return score, "اولویت متوسط 🟠"
    return score, "پیگیری پرورشی 🟡"


def report_text(first_name: str, language: str, score: int, total: int, goal: str) -> str:
    level, recommendation = level_info(score, total)
    percentage = round(100 * score / max(total, 1))
    return (
        "📋 <b>نتیجهٔ ارزیابی اولیهٔ آکادمی زبان آوا</b>\n"
        "═══════════════════\n"
        f"👤 زبان‌آموز: {html.escape(first_name)}\n"
        f"🌐 زبان: {html.escape(language)}\n"
        f"🎯 هدف: {html.escape(goal)}\n\n"
        f"📊 نمرهٔ آزمون: <b>{score} از {total}</b> ({percentage}٪ پاسخ درست)\n"
        f"🧭 برداشت اولیه: <b>{level}</b>\n"
        f"💡 {recommendation}\n\n"
        "این آزمون کوتاه، واژگان و ساختارهای نوشتاری را می‌سنجد و تعیین سطح رسمی CEFR یا سنجش کامل مکالمه و شنیدار نیست. "
        "مشاور آوا می‌تواند برای انتخاب کلاس مناسب، ارزیابی کامل‌تری هماهنگ کند."
    )


def keyboard(items: dict[str, str], prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=f"{prefix}{key}")]
        for key, label in items.items()
    ])


async def send_next_step(chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE) -> None:
    session = load_session(user_id)
    if not session:
        return
    state = session.get("state")
    if state == "choosing_language":
        await context.bot.send_message(
            chat_id, "برای کدام زبان دنبال کلاس یا پیشرفت هستید؟",
            reply_markup=InlineKeyboardMarkup(LANGUAGE_OPTIONS),
        )
    elif state == "quiz":
        await send_question(chat_id, user_id, context)
    elif state == "awaiting_goal":
        await context.bot.send_message(chat_id, "🎯 <b>هدف اصلی‌تان چیست؟</b>",
                                       reply_markup=keyboard(GOALS, "goal:"), parse_mode="HTML")
    elif state == "awaiting_exam":
        await context.bot.send_message(chat_id, "کدام آزمون مدنظرتان است؟",
                                       reply_markup=keyboard(EXAMS[session["language"]], "exam:"))
    elif state == "awaiting_learner":
        await context.bot.send_message(chat_id, "این مسیر برای چه کسی است؟",
                                       reply_markup=keyboard(LEARNERS, "learner:"))
    elif state == "awaiting_age":
        await context.bot.send_message(chat_id, "سن زبان‌آموز در کدام بازه است؟",
                                       reply_markup=keyboard(AGE_GROUPS, "age:"))
    elif state == "awaiting_format":
        await context.bot.send_message(chat_id, "کدام شیوهٔ کلاس برایتان مناسب‌تر است؟",
                                       reply_markup=keyboard(FORMATS, "format:"))
    elif state == "awaiting_start_time":
        await context.bot.send_message(chat_id, "احتمالاً چه زمانی می‌خواهید شروع کنید؟",
                                       reply_markup=keyboard(START_TIMES, "time:"))
    elif state == "awaiting_city":
        await context.bot.send_message(chat_id, "برای کلاس حضوری، شهر محل برگزاری را بنویسید. (اگر مایل نیستید «رد کردن» را بفرستید.)")
    elif state == "awaiting_contact":
        await show_result_and_contact(chat_id, user_id, context)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, message = update.effective_user, update.message
    if not user or not message:
        return
    raw_source = context.args[0] if context.args else "organic"
    source = re.sub(r"[^A-Za-z0-9_-]", "", raw_source)[:64] or "organic"
    existing = load_session(user.id)
    if existing and existing.get("state") not in ("completed", "declined", "abandoned") and not context.args:
        await message.reply_text(
            "یک مسیر نیمه‌کاره پیدا کردم. از همان‌جا ادامه می‌دهید یا از نو شروع می‌کنید؟",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("ادامه", callback_data="flow:resume"),
                InlineKeyboardButton("شروع از اول", callback_data="flow:restart"),
            ]]),
        )
        return

    session = {
        "state": "choosing_language",
        "score": 0,
        "question_index": 0,
        "answers": [],
        "source": source,
        "started_at": utc_now(),
        "first_name": user.first_name,
    }
    persist_session(user.id, message.chat_id, session)
    track(user.id, "start", session, {"start_parameter": source})
    await message.reply_text(
        f"سلام {html.escape(user.first_name)} عزیز 👋 به آکادمی زبان آوا خوش آمدی.\n\n"
        "یک آزمون کوتاه بده، نتیجه‌ات را ببین و مسیر مناسب یادگیری را پیدا کن. بعد از آزمون فقط هدفت را می‌پرسیم؛ اگر دنبال آمادگی آزمون باشی، نام آزمون را هم انتخاب می‌کنی.\n\n"
        "نتیجه را بدون شماره هم می‌بینی. شماره فقط وقتی برای آوا فرستاده می‌شود که خودت درخواست تماس بدهی. با /forget می‌توانی داده‌هایت را پاک کنی.\n\n"
        "⏱ حدود ۲ تا ۳ دقیقه",
        reply_markup=InlineKeyboardMarkup(LANGUAGE_OPTIONS),
        parse_mode="HTML",
    )


async def resume_or_restart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    if query.data == "flow:restart":
        previous = load_session(user_id) or {}
        user_sessions.pop(user_id, None)
        session = {
            "state": "choosing_language", "score": 0, "question_index": 0,
            "answers": [], "source": previous.get("source", "organic"), "started_at": utc_now(),
            "first_name": query.from_user.first_name,
        }
        persist_session(user_id, query.message.chat_id, session)
        track(user_id, "restart", session)
        await query.answer()
        await query.edit_message_text("از نو شروع شد. زبانی را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(LANGUAGE_OPTIONS))
        return
    await query.answer()
    session = load_session(user_id)
    if not session:
        await query.edit_message_text("نشست پیدا نشد؛ لطفاً /start را بزنید.")
        return
    await query.edit_message_text("ادامه می‌دهیم 👇")
    await send_next_step(query.message.chat_id, user_id, context)


async def language_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    lang = query.data.split(":", 1)[1]
    if not session or lang not in QUESTIONS or session.get("state") != "choosing_language":
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(language=lang, total_questions=len(QUESTIONS[lang]), state="quiz",
                   question_index=0, score=0, answers=[])
    persist_session(user_id, query.message.chat_id, session)
    track(user_id, "language_selected", session, {"language": lang})
    await query.answer()
    await query.edit_message_text(
        f"زبان انتخابی: <b>{LANGUAGES[lang]}</b>\nآزمون {len(QUESTIONS[lang])} سؤالی شروع شد. گزینهٔ درست را انتخاب کن.",
        parse_mode="HTML",
    )
    await send_question(query.message.chat_id, user_id, context)


async def send_question(chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE):
    session = load_session(user_id)
    if not session or session.get("state") != "quiz":
        return
    questions = QUESTIONS[session["language"]]
    index = session["question_index"]
    if index >= len(questions):
        return
    question = questions[index]
    buttons = [[InlineKeyboardButton(option, callback_data=f"ans:{index}:{option_index}")]
               for option_index, option in enumerate(question["options"])]
    sent = await context.bot.send_message(
        chat_id, f"❓ <b>{index + 1}/{len(questions)}</b>\n\n{html.escape(question['q'])}",
        reply_markup=InlineKeyboardMarkup(buttons), parse_mode="HTML",
    )
    session["current_msg_id"] = sent.message_id
    persist_session(user_id, chat_id, session)


async def answer_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    if not session or session.get("state") != "quiz":
        await query.answer("آزمون فعالی پیدا نشد. /start را بزنید.", show_alert=True)
        return
    try:
        _, raw_question, raw_option = query.data.split(":")
        index, option_index = int(raw_question), int(raw_option)
    except (ValueError, AttributeError):
        await query.answer("پاسخ نامعتبر است.", show_alert=True)
        return
    questions = QUESTIONS.get(session.get("language"), [])
    if (not query.message or index != session.get("question_index")
            or query.message.message_id != session.get("current_msg_id")
            or index >= len(questions) or option_index not in range(len(questions[index]["options"]))):
        await query.answer("این سؤال قبلاً پاسخ داده شده یا منقضی شده است.", show_alert=True)
        return
    correct = option_index == questions[index]["answer"]
    session["score"] += int(correct)
    session.setdefault("answers", []).append({"question": index, "correct": correct})
    track(user_id, "question_answered", session, {"question": index + 1, "correct": correct})
    session["question_index"] = index + 1
    persist_session(user_id, query.message.chat_id, session)
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    if session["question_index"] < len(questions):
        await send_question(query.message.chat_id, user_id, context)
        return
    session["state"] = "awaiting_goal"
    persist_session(user_id, query.message.chat_id, session)
    track(user_id, "quiz_completed", session, {"score": session["score"], "total": len(questions)})
    await context.bot.send_message(
        query.message.chat_id,
        "✅ آزمون تمام شد. حالا با چند انتخاب کوتاه پیشنهاد را به هدفت نزدیک می‌کنیم.\n\n🎯 <b>هدف اصلی‌ات چیست؟</b>",
        reply_markup=keyboard(GOALS, "goal:"), parse_mode="HTML",
    )


async def goal_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    goal_key = query.data.split(":", 1)[1]
    if not session or session.get("state") != "awaiting_goal" or goal_key not in GOALS:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(goal_key=goal_key, goal=GOALS[goal_key])
    if goal_key == "exam":
        session["state"] = "awaiting_exam"
        next_items = EXAMS[session.get("language", "en")]
        question_text, prefix, items = "کدام آزمون مدنظرتان است؟", "exam:", next_items
    else:
        session["exam"] = ""
        session["state"] = "awaiting_contact"
    persist_session(user_id, query.message.chat_id, session)
    track(user_id, "goal_selected", session, {"goal": goal_key})
    if goal_key != "exam":
        track(user_id, "intent_completed", session, {"goal": goal_key})
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    if goal_key == "exam":
        await context.bot.send_message(query.message.chat_id, question_text, reply_markup=keyboard(items, prefix))
    else:
        await show_result_and_contact(query.message.chat_id, user_id, context)


async def exam_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    exam_key = query.data.split(":", 1)[1]
    exams = EXAMS.get(session.get("language", "") if session else "", {})
    if not session or session.get("state") != "awaiting_exam" or exam_key not in exams:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(exam_key=exam_key, exam=exams[exam_key], state="awaiting_contact")
    persist_session(user_id, query.message.chat_id, session)
    track(user_id, "intent_completed", session, {"goal": "exam", "exam": exam_key})
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    await show_result_and_contact(query.message.chat_id, user_id, context)


async def learner_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    key = query.data.split(":", 1)[1]
    if not session or session.get("state") != "awaiting_learner" or key not in LEARNERS:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(learner_key=key, learner=LEARNERS[key])
    if key == "child":
        session["state"] = "awaiting_age"
    else:
        session["age_group"] = ""
        session["state"] = "awaiting_format"
    persist_session(user_id, query.message.chat_id, session)
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    if session["state"] == "awaiting_age":
        await context.bot.send_message(query.message.chat_id, "سن زبان‌آموز در کدام بازه است؟", reply_markup=keyboard(AGE_GROUPS, "age:"))
    else:
        await context.bot.send_message(query.message.chat_id, "کدام شیوهٔ کلاس برایتان مناسب‌تر است؟", reply_markup=keyboard(FORMATS, "format:"))


async def age_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    key = query.data.split(":", 1)[1]
    if not session or session.get("state") != "awaiting_age" or key not in AGE_GROUPS:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(age_group=AGE_GROUPS[key], state="awaiting_format")
    persist_session(user_id, query.message.chat_id, session)
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    await context.bot.send_message(query.message.chat_id, "کدام شیوهٔ کلاس برایتان مناسب‌تر است؟", reply_markup=keyboard(FORMATS, "format:"))


async def format_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    key = query.data.split(":", 1)[1]
    if not session or session.get("state") != "awaiting_format" or key not in FORMATS:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(format_key=key, study_format=FORMATS[key], state="awaiting_start_time")
    persist_session(user_id, query.message.chat_id, session)
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    await context.bot.send_message(query.message.chat_id, "احتمالاً چه زمانی می‌خواهید شروع کنید؟", reply_markup=keyboard(START_TIMES, "time:"))


async def time_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    session = load_session(user_id)
    key = query.data.split(":", 1)[1]
    if not session or session.get("state") != "awaiting_start_time" or key not in START_TIMES:
        await query.answer("این انتخاب در نشست فعلی معتبر نیست.", show_alert=True)
        return
    session.update(start_time_key=key, start_time=START_TIMES[key])
    if session.get("format_key", "").startswith("onsite"):
        session["state"] = "awaiting_city"
    else:
        session["city"] = ""
        session["state"] = "awaiting_contact"
    persist_session(user_id, query.message.chat_id, session)
    track(user_id, "intent_completed", session, {"goal": session.get("goal_key"), "time": key})
    await query.answer()
    await query.edit_message_reply_markup(reply_markup=None)
    if session["state"] == "awaiting_city":
        await context.bot.send_message(query.message.chat_id, "برای کلاس حضوری، شهر محل برگزاری را بنویسید. (برای رد کردن، «رد کردن» را بفرستید.)")
    else:
        await show_result_and_contact(query.message.chat_id, user_id, context)


async def show_result_and_contact(chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE):
    session = load_session(user_id)
    if not session:
        return
    language_key = session.get("language", "en")
    total = session.get("total_questions", len(QUESTIONS.get(language_key, [])))
    level, _ = level_info(session.get("score", 0), total)
    session.setdefault("learner_key", "unsure")
    session.setdefault("learner", "هنوز مشخص نشده")
    session.setdefault("format_key", "flexible")
    session.setdefault("study_format", "هنوز مشخص نشده")
    session.setdefault("start_time_key", "exploring")
    session.setdefault("start_time", "هنوز مشخص نشده")
    session.setdefault("city", "")
    await context.bot.send_message(
        chat_id,
        report_text(session.get("first_name", "دوست آوا"), LANGUAGES.get(language_key, "نامشخص"), session.get("score", 0),
                    total, session.get("goal", "نامشخص")),
        parse_mode="HTML",
    )
    session["state"] = "awaiting_contact"
    persist_session(user_id, chat_id, session)
    track(user_id, "result_shown", session, {"level_estimate": level})
    contact_keyboard = ReplyKeyboardMarkup(
        [
            [KeyboardButton("📞 درخواست تماس مشاور آوا", request_contact=True)],
            [KeyboardButton("فعلاً تماس نمی‌خواهم")],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
    await context.bot.send_message(
        chat_id,
        "می‌خواهی بر اساس همین نتیجه، دربارهٔ کلاس مناسب و هزینه‌ها راهنمایی بگیری؟\n\n"
        "برای درخواست تماس مشاور آوا، دکمهٔ زیر را بزن و شمارهٔ خودت را ارسال کن. این کار اختیاری است و شماره بدون درخواست خودت فرستاده نمی‌شود.",
        reply_markup=contact_keyboard,
    )
    track(user_id, "contact_prompt_shown", session, {"goal": session.get("goal_key")})


def insert_lead(user: Any, phone: str, session: dict[str, Any], contact_verified: bool) -> tuple[dict[str, Any] | None, bool]:
    total = session.get("total_questions", 12)
    estimate, _ = level_info(session.get("score", 0), total)
    quality_score, quality_label = lead_quality(session, contact_verified)
    lead_code = f"AVA-{datetime.now(timezone.utc).strftime('%y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    try:
        with connect_db() as conn:
            repeat = conn.execute(
                "SELECT 1 FROM leads WHERE telegram_user_id = ? AND phone = ? LIMIT 1",
                (user.id, phone),
            ).fetchone() is not None
            cur = conn.execute("""
                INSERT INTO leads(
                    lead_code, created_at, telegram_user_id, username, first_name, last_name,
                    phone, contact_verified, language_key, language_name, score, total_questions,
                    estimated_level, goal_key, goal, exam, learner, age_group, study_format, start_time, city,
                    source, quality_score, quality_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                lead_code, utc_now(), user.id, user.username, user.first_name, user.last_name,
                phone, int(contact_verified), session.get("language", ""),
                LANGUAGES.get(session.get("language", ""), "نامشخص"), session.get("score", 0),
                total, estimate, session.get("goal_key", ""), session.get("goal", ""),
                session.get("exam", ""), session.get("learner", ""), session.get("age_group", ""),
                session.get("study_format", ""), session.get("start_time", ""),
                session.get("city", ""), session.get("source", "organic"),
                quality_score, quality_label,
            ))
            lead_id = cur.lastrowid
        return {
            "id": lead_id, "code": lead_code, "quality_score": quality_score,
            "quality_label": quality_label, "repeat": repeat, "phone": phone,
            "estimate": estimate, "total": total,
        }, repeat
    except Exception:
        logger.exception("Could not save lead")
        return None, False


def lead_status_keyboard(lead_code: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📞 تماس برقرار شد", callback_data=f"lead_status:{lead_code}:contacted"),
            InlineKeyboardButton("✅ واجد شرایط", callback_data=f"lead_status:{lead_code}:qualified"),
        ],
        [
            InlineKeyboardButton("⏳ پاسخ نداد", callback_data=f"lead_status:{lead_code}:unreachable"),
            InlineKeyboardButton("🚫 نامرتبط/نامناسب", callback_data=f"lead_status:{lead_code}:unqualified"),
        ],
        [InlineKeyboardButton("🎓 ثبت‌نام شد", callback_data=f"lead_status:{lead_code}:enrolled")],
    ])


async def notify_admin(bot: Any, user: Any, session: dict[str, Any], lead: dict[str, Any] | None, contact_verified: bool) -> bool:
    admin_chat_id = os.getenv("ADMIN_CHAT_ID", "").strip()
    if not admin_chat_id or not lead:
        logger.error("Lead is saved but admin notification cannot be sent; check ADMIN_CHAT_ID")
        return False
    try:
        chat_id = int(admin_chat_id)
        lead = dict(lead)
        lead["username"] = f"@{user.username}" if user.username else "ندارد"
        lead["name"] = f"{user.first_name} {user.last_name or ''}".strip()
        lead["telegram_id"] = user.id
        lead["phone_status"] = "تأییدشده با تلگرام" if contact_verified else "مالکیت شماره قابل تأیید نبود"
        lead["language"] = LANGUAGES.get(session.get("language", ""), "نامشخص")
        lead["score"] = session.get("score", 0)
        lead["goal"] = session.get("goal", "")
        lead["exam"] = session.get("exam", "")
        lead["learner"] = session.get("learner", "")
        lead["study_format"] = session.get("study_format", "")
        lead["start_time"] = session.get("start_time", "")
        lead["city"] = session.get("city", "")
        lead["source"] = session.get("source", "organic")
        duplicate = "⚠️ شمارهٔ تکراری در لیدهای قبلی" if lead["repeat"] else "لید جدید"
        text = (
            f"🔥 <b>{duplicate} — لید آوا</b>\n"
            f"🧾 کد: <code>{html.escape(lead['code'])}</code>\n"
            f"⭐ اولویت تماس: <b>{html.escape(lead['quality_label'])}</b> ({lead['quality_score']}/100)\n"
            f"👤 {html.escape(lead['name'])} | @{html.escape(lead['username']) if lead['username'] != 'ندارد' else 'ندارد'}\n"
            f"🆔 <code>{lead['telegram_id']}</code>\n"
            f"📞 <code>{html.escape(lead['phone'])}</code> — {html.escape(lead['phone_status'])}\n"
            f"🌐 {html.escape(lead['language'])} | آزمون: {lead['score']}/{lead['total']} | برآورد: {html.escape(lead['estimate'])}\n"
            f"🎯 {html.escape(lead['goal'])}"
            f"{' — ' + html.escape(lead['exam']) if lead['exam'] else ''}\n"
            f"👥 {html.escape(lead['learner'])} | {html.escape(session.get('age_group', '—'))}\n"
            f"🏫 {html.escape(lead['study_format'])} | ⏱ {html.escape(lead['start_time'])}\n"
            f"📍 {html.escape(lead['city'] or '—')} | 📣 {html.escape(lead['source'])}\n"
            "<i>امتیاز، راهنمای ترتیب پیگیری است و باید با نتیجهٔ تماس واقعی سنجیده شود.</i>"
        )
        await bot.send_message(
            chat_id=chat_id,
            text=text,
            parse_mode="HTML",
            reply_markup=lead_status_keyboard(lead["code"]),
        )
        with connect_db() as conn:
            conn.execute("UPDATE leads SET notified_at = ? WHERE id = ?", (utc_now(), lead["id"]))
        return True
    except Exception:
        logger.exception("Lead notification failed; the saved lead remains in SQLite")
        return False


async def lead_status_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query:
        return
    if not admin_chat_allowed(update):
        await query.answer("این کنترل فقط برای ادمین فعال است.", show_alert=True)
        return
    try:
        _, lead_code, status = query.data.split(":", 2)
    except (AttributeError, ValueError):
        await query.answer("درخواست نامعتبر است.", show_alert=True)
        return
    if status not in LEAD_STATUS_LABELS:
        await query.answer("وضعیت نامعتبر است.", show_alert=True)
        return
    try:
        with connect_db() as conn:
            row = conn.execute("SELECT id FROM leads WHERE lead_code = ?", (lead_code,)).fetchone()
            if not row:
                await query.answer("لید پیدا نشد؛ گزارش دیتابیس را بررسی کنید.", show_alert=True)
                return
            conn.execute(
                "UPDATE leads SET followup_status = ?, status_updated_at = ? WHERE id = ?",
                (status, utc_now(), row["id"]),
            )
        await query.answer(f"وضعیت ثبت شد: {LEAD_STATUS_LABELS[status]}")
    except Exception:
        logger.exception("Could not update lead follow-up status")
        await query.answer("ثبت وضعیت انجام نشد؛ دوباره تلاش کنید.", show_alert=True)


async def contact_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, message = update.effective_user, update.message
    if not user or not message or not message.contact:
        return
    session = load_session(user.id)
    if not session or session.get("state") != "awaiting_contact":
        await message.reply_text("برای شروع، /start را بزنید.", reply_markup=ReplyKeyboardRemove())
        return
    contact = message.contact
    owner_id = getattr(contact, "user_id", None)
    if owner_id not in (None, user.id):
        await message.reply_text("لطفاً شمارهٔ خودتان را با دکمهٔ ربات ارسال کنید.", reply_markup=ReplyKeyboardRemove())
        return
    phone = str(getattr(contact, "phone_number", "")).strip()
    if not phone:
        await message.reply_text("شماره دریافت نشد؛ دوباره تلاش کنید.")
        return
    verified = owner_id == user.id
    track(user.id, "contact_submitted", session, {"verified": verified})
    lead, _ = insert_lead(user, phone, session, verified)
    session["state"] = "completed"
    persist_session(user.id, message.chat_id, session)
    track(
        user.id,
        "lead_captured" if lead else "contact_submission_failed",
        session,
        {"lead_code": lead["code"] if lead else None},
    )
    if lead:
        await message.reply_text(
            "ممنون! درخواست تماس ثبت شد. مشاور آوا برای هماهنگی دربارهٔ مسیر آموزشی با شما تماس می‌گیرد.",
            reply_markup=ReplyKeyboardRemove(),
        )
        await notify_admin(context.bot, user, session, lead, verified)
    else:
        await message.reply_text(
            "به‌دلیل یک خطای فنی، درخواست تماس در این لحظه ذخیره نشد. لطفاً کمی بعد دوباره /start را بزن و مسیر را کامل کن.",
            reply_markup=ReplyKeyboardRemove(),
        )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, message = update.effective_user, update.message
    if not user or not message:
        return
    session = load_session(user.id)
    if session and session.get("state") == "awaiting_contact":
        if message.text and message.text.strip().casefold() in {"فعلاً تماس نمی‌خواهم", "نه", "رد کردن", "skip"}:
            session["state"] = "declined"
            persist_session(user.id, message.chat_id, session)
            track(user.id, "contact_declined", session)
            await message.reply_text("باشه؛ نتیجهٔ آزمون برایت می‌ماند. هر وقت خواستی دوباره /start را بزن.", reply_markup=ReplyKeyboardRemove())
            return
    if session and session.get("state") == "awaiting_city":
        city = (message.text or "").strip()
        if city.casefold() not in {"رد کردن", "skip", "نمی‌دانم"}:
            session["city"] = city[:60]
        else:
            session["city"] = ""
        session["state"] = "awaiting_contact"
        persist_session(user.id, message.chat_id, session)
        await show_result_and_contact(message.chat_id, user.id, context)
        return
    if not session:
        await message.reply_text("برای شروع مسیر رایگان آوا /start را بزنید.")
    elif session.get("state") == "quiz":
        await message.reply_text("برای ثبت پاسخ، یکی از گزینه‌های زیر سؤال را لمس کنید.")
    elif session.get("state") == "awaiting_contact":
        await message.reply_text("اگر تماس مشاور را می‌خواهید، دکمهٔ ارسال شماره را بزنید؛ در غیر این صورت «فعلاً تماس نمی‌خواهم» را انتخاب کنید.")
    else:
        await message.reply_text("لطفاً یکی از گزینه‌های نمایش‌داده‌شده را انتخاب کنید یا /start را بزنید.")


async def stop(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, message = update.effective_user, update.message
    if not user or not message:
        return
    session = load_session(user.id)
    if session:
        session["state"] = "abandoned"
        persist_session(user.id, message.chat_id, session)
        track(user.id, "stopped", session)
    user_sessions.pop(user.id, None)
    await message.reply_text("باشه، آزمون متوقف شد. هر زمان خواستی با /start ادامه بده.", reply_markup=ReplyKeyboardRemove())


async def forget(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user, message = update.effective_user, update.message
    if not user or not message:
        return
    try:
        with connect_db() as conn:
            conn.execute("DELETE FROM leads WHERE telegram_user_id = ?", (user.id,))
            conn.execute("DELETE FROM funnel_events WHERE user_id = ?", (user.id,))
            conn.execute("DELETE FROM funnel_sessions WHERE user_id = ?", (user.id,))
        user_sessions.pop(user.id, None)
        await message.reply_text("اطلاعات و سابقهٔ این ربات پاک شد.", reply_markup=ReplyKeyboardRemove())
    except Exception:
        logger.exception("Could not delete user data")
        await message.reply_text("پاک‌کردن اطلاعات انجام نشد؛ لطفاً بعداً دوباره تلاش کنید.")


def admin_chat_allowed(update: Update) -> bool:
    expected = os.getenv("ADMIN_CHAT_ID", "").strip()
    try:
        return bool(expected) and update.effective_chat is not None and update.effective_chat.id == int(expected)
    except ValueError:
        return False


async def report_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not admin_chat_allowed(update):
        if update.message:
            await update.message.reply_text("این گزارش فقط در گفت‌وگوی ادمین قابل‌استفاده است.")
        return
    args = list(context.args or [])
    try:
        days = max(1, min(90, int(args[0]))) if args else 7
    except ValueError:
        days = 7
    spend_ton = None
    if len(args) > 1:
        try:
            spend_ton = max(0.0, float(args[1]))
        except ValueError:
            spend_ton = None
    source_filter = re.sub(r"[^A-Za-z0-9_-]", "", args[2])[:64] if len(args) > 2 else ""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    where_sql = "created_at >= ?"
    query_params: list[Any] = [since]
    if source_filter:
        where_sql += " AND source = ?"
        query_params.append(source_filter)
    try:
        with connect_db() as conn:
            event_rows = conn.execute(
                f"SELECT event, COUNT(DISTINCT user_id) AS n FROM funnel_events WHERE {where_sql} GROUP BY event",
                query_params,
            ).fetchall()
            source_rows = conn.execute(
                f"""SELECT source,
                   COUNT(DISTINCT CASE WHEN event='start' THEN user_id END) AS starts,
                   COUNT(DISTINCT CASE WHEN event='quiz_completed' THEN user_id END) AS quizzes,
                   COUNT(DISTINCT CASE WHEN event='contact_prompt_shown' OR event='result_shown' THEN user_id END) AS prompts,
                   COUNT(DISTINCT CASE WHEN event='lead_captured' THEN user_id END) AS leads,
                   COUNT(DISTINCT CASE WHEN event='contact_declined' THEN user_id END) AS declines
                   FROM funnel_events WHERE {where_sql} GROUP BY source ORDER BY starts DESC LIMIT 10""",
                query_params,
            ).fetchall()
            status_rows = conn.execute(
                f"SELECT followup_status, COUNT(*) AS n FROM leads WHERE {where_sql} GROUP BY followup_status",
                query_params,
            ).fetchall()
        counts = {row["event"]: row["n"] for row in event_rows}
        status_counts = {row["followup_status"] or "new": row["n"] for row in status_rows}
        lead_records = sum(status_counts.values())
        qualified = status_counts.get("qualified", 0)
        enrolled = status_counts.get("enrolled", 0)
        qualified_for_cpl = qualified + enrolled
        starts = counts.get("start", 0)
        quizzes = counts.get("quiz_completed", 0)
        intent = counts.get("intent_completed", 0)
        prompts = max(counts.get("contact_prompt_shown", 0), counts.get("result_shown", 0))
        contact_submitted = counts.get("contact_submitted", 0)
        leads = counts.get("lead_captured", 0)
        declines = counts.get("contact_declined", 0)
        failures = counts.get("contact_submission_failed", 0)
        no_action = max(0, prompts - leads - declines)
        conversion = round(100 * leads / starts, 1) if starts else 0
        quiz_rate = round(100 * quizzes / starts, 1) if starts else 0
        prompt_rate = round(100 * prompts / quizzes, 1) if quizzes else 0
        contact_rate = round(100 * leads / prompts, 1) if prompts else 0
        lines = [
            f"📈 <b>قیف ربات آوا — {days} روز اخیر</b>{' — ' + html.escape(source_filter) if source_filter else ''}",
            f"شروع: <b>{starts}</b>",
            f"تکمیل آزمون: <b>{quizzes}</b> ({quiz_rate}% از شروع‌ها)",
            f"تکمیل انتخاب هدف/آزمون: <b>{intent}</b>",
            f"نمایش نتیجه و درخواست تماس: <b>{prompts}</b> ({prompt_rate}% از تکمیل آزمون)",
            f"ارسال شماره: <b>{contact_submitted}</b> | ثبت موفق لید: <b>{leads}</b> ({contact_rate}% از نمایش درخواست)",
            f"رد صریح تماس: <b>{declines}</b> | بدون اقدام پس از درخواست: <b>{no_action}</b>",
            f"خطای ثبت شماره: <b>{failures}</b>",
            "",
            "<b>نتیجهٔ پیگیری لیدهای ثبت‌شده</b>",
            f"تماس برقرار شد: <b>{status_counts.get('contacted', 0)}</b> | واجد شرایط: <b>{qualified}</b> | ثبت‌نام: <b>{enrolled}</b>",
            f"پاسخ نداد: <b>{status_counts.get('unreachable', 0)}</b> | نامرتبط/نامناسب: <b>{status_counts.get('unqualified', 0)}</b> | هنوز بررسی‌نشده: <b>{status_counts.get('new', 0)}</b>",
        ]
        if spend_ton is not None:
            lines.append(f"خرج واردشده از Ads: <b>{spend_ton:.2f} TON</b>")
            lines.append(
                f"هزینهٔ هر شماره: <b>{spend_ton / lead_records:.2f} TON</b>" if lead_records
                else "هزینهٔ هر شماره: هنوز لید ثبت نشده"
            )
            lines.append(
                f"هزینهٔ هر لید واجد شرایط یا ثبت‌نام‌شده: <b>{spend_ton / qualified_for_cpl:.2f} TON</b>" if qualified_for_cpl
                else "هزینهٔ هر لید واجد شرایط: هنوز داده‌ای ثبت نشده"
            )
        lines.extend([f"تبدیل شروع به لید: <b>{conversion}%</b>", "", "<b>تفکیک منبع تبلیغ</b>"])
        for row in source_rows:
            rate = round(100 * row["leads"] / row["starts"], 1) if row["starts"] else 0
            lines.append(f"• <code>{html.escape(row['source'])}</code>: {row['starts']} شروع، {row['quizzes']} آزمون، {row['prompts']} درخواست تماس، {row['leads']} لید ({rate}٪)")
        if not source_filter:
            lines.append("اگر منبع فقط organic است، لینک تبلیغ پارامتر start کمپین ندارد. برای هر آگهی از تگ جداگانه استفاده کنید.")
        lines.append("وضعیت واقعی هر لید را از دکمه‌های پیام ادمین ثبت کنید تا هزینهٔ لید واجد شرایط محاسبه شود.")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    except Exception:
        logger.exception("Could not create admin report")
        await update.message.reply_text("گزارش در دسترس نیست؛ لاگ سرویس را بررسی کنید.")


async def retry_pending_leads(application: Application):
    admin_chat_id = os.getenv("ADMIN_CHAT_ID", "").strip()
    if not admin_chat_id:
        return
    # Saved leads remain durable even when a Telegram notification fails. A later restart retries.
    try:
        with connect_db() as conn:
            pending = conn.execute(
                "SELECT * FROM leads WHERE notified_at IS NULL ORDER BY id DESC LIMIT 25"
            ).fetchall()
        for row in pending:
            r = dict(row)
            text = (
                f"🔥 <b>لید ذخیره‌شده برای پیگیری</b>\n"
                f"🧾 کد: <code>{html.escape(r['lead_code'])}</code> | ⭐ {html.escape(r['quality_label'])} ({r['quality_score']}/100)\n"
                f"👤 {html.escape((r['first_name'] or '') + ' ' + (r['last_name'] or ''))} | @{html.escape(r['username'] or 'ندارد')}\n"
                f"🆔 <code>{r['telegram_user_id']}</code> | 📞 <code>{html.escape(r['phone'])}</code>\n"
                f"🌐 {html.escape(r['language_name'])} | {r['score']}/{r['total_questions']} — {html.escape(r['estimated_level'])}\n"
                f"🎯 {html.escape(r['goal'])}{' — ' + html.escape(r['exam']) if r['exam'] else ''}\n"
                f"👥 {html.escape(r['learner'])} | {html.escape(r['age_group'] or '—')} | 🏫 {html.escape(r['study_format'])}\n"
                f"⏱ {html.escape(r['start_time'])} | 📍 {html.escape(r['city'] or '—')} | 📣 {html.escape(r['source'])}"
            )
            await application.bot.send_message(
                chat_id=int(admin_chat_id),
                text=text,
                parse_mode="HTML",
                reply_markup=lead_status_keyboard(r.get("lead_code", "")),
            )
            with connect_db() as conn:
                conn.execute("UPDATE leads SET notified_at = ? WHERE id = ?", (utc_now(), r["id"]))
    except Exception:
        logger.exception("Pending lead notification retry failed")


async def post_init(application: Application):
    init_database()
    # Option positions are randomized at process startup. Invalidate any old quiz
    # keyboard so a click from before a restart cannot be graded against a new order.
    with connect_db() as conn:
        rows = conn.execute(
            "SELECT user_id, data_json FROM funnel_sessions WHERE state = 'quiz'"
        ).fetchall()
        for row in rows:
            try:
                session = json.loads(row["data_json"])
                session.pop("current_msg_id", None)
                conn.execute(
                    "UPDATE funnel_sessions SET data_json = ?, updated_at = ? WHERE user_id = ?",
                    (json.dumps(session, ensure_ascii=False), utc_now(), row["user_id"]),
                )
            except (TypeError, ValueError, json.JSONDecodeError):
                logger.exception("Could not invalidate a stale quiz keyboard")
    await retry_pending_leads(application)


def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("متغیر BOT_TOKEN یافت نشد!")
    app = Application.builder().token(token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stop", stop))
    app.add_handler(CommandHandler("forget", forget))
    app.add_handler(CommandHandler("report", report_command))
    app.add_handler(CallbackQueryHandler(resume_or_restart, pattern=r"^flow:"))
    app.add_handler(CallbackQueryHandler(language_handler, pattern=r"^lang:"))
    app.add_handler(CallbackQueryHandler(answer_handler, pattern=r"^ans:"))
    app.add_handler(CallbackQueryHandler(goal_handler, pattern=r"^goal:"))
    app.add_handler(CallbackQueryHandler(exam_handler, pattern=r"^exam:"))
    app.add_handler(CallbackQueryHandler(learner_handler, pattern=r"^learner:"))
    app.add_handler(CallbackQueryHandler(age_handler, pattern=r"^age:"))
    app.add_handler(CallbackQueryHandler(format_handler, pattern=r"^format:"))
    app.add_handler(CallbackQueryHandler(time_handler, pattern=r"^time:"))
    app.add_handler(CallbackQueryHandler(lead_status_handler, pattern=r"^lead_status:"))
    app.add_handler(MessageHandler(filters.CONTACT, contact_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    logger.info("Ava language lead funnel is running")
    app.run_polling()


if __name__ == "__main__":
    main()



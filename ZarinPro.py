import logging
import re
import json
import html
from datetime import datetime
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    MessageHandler,
    filters,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

# ==========================================================
# تنظیمات اصلی
# ==========================================================

APP_NAME = "ZarinPro"

# فقط اگر خواستی توکن را داخل کد بگذاری، همین یک خط را پر کن.
# اگر خالی بماند، موقع اجرا در CMD از تو توکن می‌پرسد.
TOKEN = "8794622910:AAEfPQby9sJ5unz-8kBVKI-nOItHLDB-8hc"

ADMINS = [
    8492129114,
    235734321,
    1894625278,
]

MASTER_ADMIN = 8492129114

BASE_DIR = Path(__file__).resolve().parent
TICKETS_FILE = BASE_DIR / "tickets.json"


# ==========================================================
# ابزارهای کمکی
# ==========================================================

def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def h(value):
    return html.escape(str(value or ""))


def short_text(text, length=80):
    text = (text or "").replace("\n", " ").strip()
    if len(text) <= length:
        return text
    return text[:length] + "..."


def clean_token(token):
    token = str(token or "").strip()
    token = token.replace(" ", "")
    token = token.replace("\n", "")
    token = token.replace("\r", "")
    return token


def is_valid_token(token):
    token = clean_token(token)

    if not token:
        return False

    if ":" not in token:
        return False

    bot_id, secret = token.split(":", 1)

    if not bot_id.isdigit():
        return False

    if len(secret) < 20:
        return False

    return True


def get_bot_token():
    token = clean_token(TOKEN)

    if is_valid_token(token):
        return token

    print("==================================================")
    print("توکن ربات داخل کد وارد نشده یا ناقص است.")
    print("توکن کامل باید این شکلی باشد:")
    print('8794622910:AAEfPQby9sJ5unz-8kBVKI-nOItHLDB-8hc')
    print("توکن را از BotFather کپی کن و اینجا Paste کن.")
    print("==================================================")

    token = clean_token(input("BOT TOKEN 8794622910:AAEfPQby9sJ5unz-8kBVKI-nOItHLDB-8hc: "))

    if not is_valid_token(token):
        print("❌ توکن وارد شده درست نیست.")
        print("توکن باید کامل باشد و علامت : داشته باشد.")
        raise SystemExit

    return token


# ==========================================================
# مدیریت تیکت‌ها
# ==========================================================

class TicketManager:
    def __init__(self):
        self.tickets = {}
        self.admin_stats = {}
        self.last_id = 999
        self.load_tickets()

    def load_tickets(self):
        if not TICKETS_FILE.exists():
            self.save_tickets()
            return

        try:
            with open(TICKETS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.tickets = data.get("tickets", {})
            self.admin_stats = data.get("admin_stats", {})
            self.last_id = int(data.get("last_id", 999))

            max_id = 999
            for tid in self.tickets.keys():
                match = re.match(r"^T(\d+)$", tid)
                if match:
                    max_id = max(max_id, int(match.group(1)))

            self.last_id = max(self.last_id, max_id)

        except Exception as e:
            logging.exception("خطا در خواندن فایل tickets.json: %s", e)
            self.tickets = {}
            self.admin_stats = {}
            self.last_id = 999
            self.save_tickets()

    def save_tickets(self):
        data = {
            "last_id": self.last_id,
            "tickets": self.tickets,
            "admin_stats": self.admin_stats,
        }

        temp_file = TICKETS_FILE.with_suffix(".tmp")

        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            temp_file.replace(TICKETS_FILE)

        except Exception as e:
            logging.exception("خطا در ذخیره tickets.json: %s", e)

    def create_ticket(self, user_id, username, full_name, message, message_id):
        self.last_id += 1
        ticket_id = f"T{self.last_id}"

        self.tickets[ticket_id] = {
            "user_id": int(user_id),
            "username": username or "ندارد",
            "full_name": full_name or "بدون نام",
            "message": message,
            "message_id": message_id,
            "admin_id": None,
            "status": "waiting",
            "answer": None,
            "created_at": now_text(),
            "answered_at": None,
            "closed_at": None,
        }

        self.save_tickets()
        return ticket_id

    def get_ticket(self, ticket_id):
        return self.tickets.get(ticket_id)

    def get_waiting_tickets(self):
        return {
            k: v
            for k, v in self.tickets.items()
            if v.get("status") == "waiting"
        }

    def get_admin_tickets(self, admin_id):
        return {
            k: v
            for k, v in self.tickets.items()
            if v.get("admin_id") == admin_id and v.get("status") == "answering"
        }

    def assign_ticket(self, ticket_id, admin_id):
        ticket = self.get_ticket(ticket_id)

        if not ticket:
            return False

        if ticket.get("status") != "waiting":
            return False

        ticket["admin_id"] = int(admin_id)
        ticket["status"] = "answering"
        self.save_tickets()
        return True

    def answer_ticket(self, ticket_id, answer, admin_id):
        ticket = self.get_ticket(ticket_id)

        if not ticket:
            return False

        if ticket.get("admin_id") != admin_id:
            return False

        if ticket.get("status") != "answering":
            return False

        ticket["answer"] = answer
        ticket["status"] = "answered"
        ticket["answered_at"] = now_text()

        admin_id_str = str(admin_id)

        if admin_id_str not in self.admin_stats:
            self.admin_stats[admin_id_str] = {
                "answered": 0,
                "last_answer": None,
            }

        self.admin_stats[admin_id_str]["answered"] += 1
        self.admin_stats[admin_id_str]["last_answer"] = now_text()

        self.save_tickets()
        return True

    def close_ticket(self, ticket_id, admin_id):
        ticket = self.get_ticket(ticket_id)

        if not ticket:
            return False

        if ticket.get("status") == "answered":
            return False

        ticket["status"] = "answered"
        ticket["admin_id"] = int(admin_id)
        ticket["answer"] = "بسته شده توسط ادمین"
        ticket["answered_at"] = now_text()
        ticket["closed_at"] = now_text()

        self.save_tickets()
        return True

    def free_ticket(self, ticket_id, admin_id):
        ticket = self.get_ticket(ticket_id)

        if not ticket:
            return False

        if ticket.get("status") != "answering":
            return False

        if ticket.get("admin_id") != admin_id:
            return False

        ticket["status"] = "waiting"
        ticket["admin_id"] = None

        self.save_tickets()
        return True

    def get_admin_stats(self, admin_id):
        return self.admin_stats.get(
            str(admin_id),
            {
                "answered": 0,
                "last_answer": None,
            },
        )

    def get_all_admin_stats(self):
        return {
            admin_id: self.get_admin_stats(admin_id)
            for admin_id in ADMINS
        }


ticket_manager = TicketManager()


# ==========================================================
# فیلتر کلمات نامناسب
# ==========================================================

BAD_WORDS = [
    "فحش",
    "کلمه_ممنوع",
    "بی ادبی",
    "بی‌ادبی",
    "fuck",
    "shit",
    "bitch",


    "بد", "زشت", "رکیک", "کلمه_ممنوع", "فحش", "بی‌ادبی", "کوفت", "گه", "خر", 
    "مادر سگ", "پدرسگ", "بي همه چيز", "بي همه چيزا", "گوه خورا", 
    "ريدم تو برنامه تون", "ريدم به برنامتون", "ريدم به برنامهت", 
    "مادر قهوها", "مادر قهوه", "مادرجنده ها", "مادرجنده", 
    "جنده ها", "جنده", "کونيا", "کوني", "کون", 
    "جاکشا", "جاکش", "کسکشا", "کسکش",
    
    # ===== کلمات قبلی =====
    # 1. کلمات پایه
    "کص", "کوس", "کیر", "گوه", "گوز", "شاش", "منی", "آب منی", "تخم", "تخمک", 
    "خایه", "کپل", "پشت", "ناف", "سوراخ", "ممه", "پستان", "کس", "کونی", 
    "کونده", "کصده", "کوسده", "کصلیس", "کوسلیس",
    
    # 2. نسبت‌دار (به خانواده)
    "کص ننه", "کیر ننه", "کیر بابا", "کص مادر", "کس مادر", "کوس مادر", 
    "گوه مادر", "کیر مادر", "کص خواهر", "کیر خواهر", "کص خاله", "کیر خاله", 
    "کص عمه", "کیر عمه", "کص زن", "کیر زن", "کص ناموس", "کیر ناموس", 
    "گوه بابا", "گوه ننه", "کون ننه", "کون بابا", "کص پدر", "کیر پدر", 
    "کس پدر", "کوس پدر", "گه بابا", "گه ننه",
    
    # 3. توهین‌آمیز به افراد
    "جندره", "جاکشی", "فاحشه", "تن‌فروش", "بدکاره", "هرزه", "هرزگی", "لاشی", 
    "لش", "ولگرد", "آواره", "گدا", "ولگد", "اراذل", "اوباش", "شرور", 
    "خلافکار", "بزهکار", "تبهکار", "مفت‌خور", "انگل", "خون‌آشام", "دلال", 
    "محتکر", "کلاهبردار", "دروغگو", "قصاب", "خائن", "نامرد", "بی‌ناموس", 
    "بی‌غیرت", "بی‌شرف", "بی‌عفت", "بی‌حیا", "بی‌ادب", "بی‌تربیت", "بی‌فرهنگ",
    
    # 4. حیوانی
    "سگ", "سگ‌صفت", "سگ‌زاده", "مادرسگ", "خواهرسگ", "برادرسگ", 
    "خرصفت", "الاغ", "الاغ‌صفت", "گاو", "گاوی", "گاوصفت", "خوک", "خوکی", 
    "خوک‌صفت", "میمون", "میمون‌صفت", "بوزینه", "مگس", "موش", "موش‌صفت", 
    "مار", "مارمولک", "سوسک", "کرم", "کرم‌صفت", "حشره", "پلنگ", "کفتار", 
    "شغال", "روباه", "گرگ", "خرس", "فیل", "پشه", "کنه",
    
    # 5. ترکیبی مهم
    "کصخل", "کوسخل", "کصکش", "کوسکش", "کونکش", "گوه‌خور", "گوه‌خوری", 
    "گوه‌مال", "کص‌مال", "کوس‌مال", "کون‌مال", "جنده‌زاده", "جاکش‌زاده", 
    "حرومزاده", "حرامزاده", "بچه‌حروم", "بچه‌حرام", "بچه‌جنده", "بچه‌فاحشه", 
    "ننه‌جنده", "پدرجنده", "مادرجنده", "باباسگ", "ننه‌سگ", "کص‌گشاد", 
    "کوس‌گشاد", "کون‌گشاد", "کص‌گنده", "کوس‌گنده", "کون‌گنده", "کص‌پهن", 
    "کوس‌پهن", "کون‌پهن",
    
    # 6. فیزیکی و بهداشتی
    "چرک", "چرکین", "کثیف", "کثافت", "کثافت‌کاری", "چرک‌کاری", "گندیده", 
    "متعفن", "بدبو", "بوگندو", "عوعو", "پیخال", "خلط", "بلغم", "خون", 
    "چرک و خون", "کثافت‌خور", "چرک‌خور", "گه‌خور", "گوه‌خور", "جیفه", 
    "لاشه", "مردار", "نجس", "پلید", "ناپاک", "آلوده",
    
    # 7. روانی و شخصیتی
    "احمق", "خرفت", "کودن", "نادان", "بی‌سواد", "بی‌هوش", "بی‌عقل", 
    "بی‌مغز", "بی‌شعور", "کم‌عقل", "کم‌هوش", "گنگ", "کر", "کور", "لال", 
    "فلج", "چلاق", "شل", "لق", "کله‌پوک", "کله‌خر", "کله‌گنده", "کله‌کچل", 
    "مغزخراب", "مغزپوک", "اعصاب‌خراب", "روانی", "مجنون", "دیوانه", "جنون", 
    "اختلال", "عقب‌مانده", "کم‌توان", "ناقص", "معیوب",
    
    # 8. جنسی
    "کون‌ده", "کون‌داده", "کص‌داده", "کوس‌داده", "جنده‌صفتی", "هرزه‌صفتی", 
    "فاحشه‌صفتی", "بی‌عفتی", "بی‌حیایی", "بی‌شرمی", "بیشرم", "بی‌غیرتی", 
    "ناموسی", "بی‌ناموسی", "روسپی", "روسپیزاده", "تن‌فروشی", "خودفروشی", 
    "جاکشی", "جاکش‌بازی", "کونی‌بازی", "کص‌بازی", "کوس‌بازی", "کون‌بازی",
    
    # 9. محاوره‌ای
    "چاقال", "پدرسوخته", "مادرسوخته", "آب‌کیر", "کیری", "کصی", "کوسی", 
    "گهی", "گوهی", "گوزی", "شاشی", "کونکی", "کپلی", "تخمی", "خایه‌ای", 
    "ممه‌ای", "پستانی", "گه‌دون", "گوه‌دون", "کس‌دون", "کون‌دون", "کص‌دون",
    
    # 10. سنگین (بسیار رکیک)
    "کیر تو کص", "کیر تو کون", "کیر تو ننه", "کیر تو مادر", "کیر تو خواهر", 
    "کیر تو خاله", "کیر تو عمه", "کیر تو زن", "کص ننه‌ات", "کیر ننه‌ات", 
    "گوه مادرت", "گوه ننت", "کص مادرت", "کس مادرت", "کیر مادرت", 
    "کون مادرت", "کص خواهرت", "کیر خواهرت", "کص زنت", "کیر زنت",
    
    # 11. اینترنتی و انگلیسی
    "فاک", "فاک‌یو", "مادر فاکر", "مادر فاکینگ", "سان آف بچ", "بچ", 
    "اس هول", "دیک", "پوسی", "پوس", "کانتی", "کانت", "کان", "فاگ", 
    "فاگت", "ناد", "کاک", "کاک‌ساکر", "نیگا", "نیگر",
    "fuck", "shit", "bitch", "bastard", "whore", "slut", "piss", "cunt", 
    "dick", "cock", "pussy", "asshole", "motherfucker", "son of bitch", 
    "fucker", "bullshit",
    
    # ===== کلمات جدید (تکرار برای اطمینان) =====
    "مادر قهوها", "مادر قهوه", "مادرجنده ها", "کسکشا", "کسکش",

    
]


def normalize_text(text):
    text = text or ""
    text = text.lower()
    text = text.replace("ي", "ی").replace("ك", "ک")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"(.)\1{2,}", r"\1", text)
    text = re.sub(r"[.,!?@#$%^&*()\[\]{}:;\"'`~،؛؟]", "", text)
    return text


def contains_bad_word(text):
    normalized = normalize_text(text)
    compact = normalized.replace(" ", "")

    for word in BAD_WORDS:
        word_norm = normalize_text(word)
        word_compact = word_norm.replace(" ", "")

        if not word_norm:
            continue

        if word_norm in normalized:
            return True

        if word_compact and word_compact in compact:
            return True

    return False


# ==========================================================
# دکمه‌ها
# ==========================================================

def get_ticket_keyboard(ticket_id):
    keyboard = [
        [
            InlineKeyboardButton(
                "✅ انتخاب این تیکت",
                callback_data=f"assign_{ticket_id}",
            )
        ],
        [
            InlineKeyboardButton(
                "❌ بستن تیکت",
                callback_data=f"close_{ticket_id}",
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


def get_admin_ticket_keyboard(ticket_id):
    keyboard = [
        [
            InlineKeyboardButton(
                "📝 پاسخ به این تیکت",
                callback_data=f"answer_{ticket_id}",
            )
        ],
        [
            InlineKeyboardButton(
                "🔓 آزاد کردن تیکت",
                callback_data=f"free_{ticket_id}",
            )
        ],
    ]
    return InlineKeyboardMarkup(keyboard)


# ==========================================================
# متن‌های آماده
# ==========================================================

def username_text(username):
    if not username or username == "ندارد":
        return "ندارد"
    return f"@{h(username)}"


def build_ticket_text(ticket_id, ticket):
    return (
        f"📩 <b>تیکت جدید #{h(ticket_id)} - {h(APP_NAME)}</b>\n\n"
        f"👤 <b>نام:</b> {h(ticket.get('full_name'))}\n"
        f"🔗 <b>یوزرنیم:</b> {username_text(ticket.get('username'))}\n"
        f"🆔 <b>آیدی:</b> <code>{h(ticket.get('user_id'))}</code>\n"
        f"🕐 <b>زمان:</b> {h(ticket.get('created_at'))}\n\n"
        f"📝 <b>متن پیام:</b>\n"
        f"{h(ticket.get('message'))}\n\n"
        f"🔄 <b>وضعیت:</b> در انتظار پاسخ"
    )


def build_assigned_ticket_text(ticket_id, ticket):
    return (
        f"✅ <b>تیکت #{h(ticket_id)} به شما اختصاص یافت.</b>\n\n"
        f"👤 <b>کاربر:</b> {h(ticket.get('full_name'))}\n"
        f"🔗 <b>یوزرنیم:</b> {username_text(ticket.get('username'))}\n"
        f"🆔 <b>آیدی:</b> <code>{h(ticket.get('user_id'))}</code>\n\n"
        f"📝 <b>پیام کاربر:</b>\n"
        f"{h(ticket.get('message'))}\n\n"
        f"🔹 برای پاسخ، روی دکمه زیر کلیک کنید."
    )


# ==========================================================
# پیام کاربر عادی
# ==========================================================

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    user = message.from_user
    text = message.text or ""

    if user.id in ADMINS:
        return

    if not text.strip():
        await message.reply_text("❌ لطفاً پیام خود را به صورت متن ارسال کنید.")
        return

    if contains_bad_word(text):
        try:
            await message.delete()
        except Exception:
            pass

        await message.reply_text(
            "🚫 <b>پیام شما حاوی محتوای نامناسب است و ارسال نشد.</b>\n\n"
            "لطفاً از کلمات محترمانه استفاده کنید.",
            parse_mode=ParseMode.HTML,
        )
        return

    ticket_id = ticket_manager.create_ticket(
        user_id=user.id,
        username=user.username or "ندارد",
        full_name=user.full_name or "بدون نام",
        message=text,
        message_id=message.message_id,
    )

    ticket = ticket_manager.get_ticket(ticket_id)

    for admin_id in ADMINS:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=build_ticket_text(ticket_id, ticket),
                parse_mode=ParseMode.HTML,
                reply_markup=get_ticket_keyboard(ticket_id),
            )
            logging.info("تیکت %s به ادمین %s ارسال شد.", ticket_id, admin_id)

        except Exception as e:
            logging.exception(
                "ارسال تیکت %s به ادمین %s ناموفق بود: %s",
                ticket_id,
                admin_id,
                e,
            )

    await message.reply_text(
        f"✅ <b>پیام شما با موفقیت در {h(APP_NAME)} ثبت شد.</b>\n\n"
        f"📌 شماره تیکت: <code>{h(ticket_id)}</code>\n"
        "⏳ به زودی توسط تیم پشتیبانی پاسخ داده می‌شود.",
        parse_mode=ParseMode.HTML,
    )


# ==========================================================
# کلیک دکمه‌ها
# ==========================================================

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    data = query.data or ""

    logging.info("کلیک شد: %s توسط %s", data, user_id)

    if user_id not in ADMINS:
        await query.edit_message_text("❌ شما دسترسی ادمین ندارید.")
        return

    if data.startswith("assign_"):
        ticket_id = data.replace("assign_", "", 1)
        ticket = ticket_manager.get_ticket(ticket_id)

        if not ticket:
            await query.edit_message_text("❌ این تیکت وجود ندارد.")
            return

        if ticket.get("status") != "waiting":
            await query.edit_message_text(
                f"❌ این تیکت قبلاً انتخاب یا بسته شده است.\n"
                f"وضعیت فعلی: {h(ticket.get('status'))}",
                parse_mode=ParseMode.HTML,
            )
            return

        ok = ticket_manager.assign_ticket(ticket_id, user_id)

        if not ok:
            await query.edit_message_text("❌ خطا در اختصاص تیکت.")
            return

        await query.edit_message_text(
            build_assigned_ticket_text(ticket_id, ticket),
            parse_mode=ParseMode.HTML,
            reply_markup=get_admin_ticket_keyboard(ticket_id),
        )

        for admin_id in ADMINS:
            if admin_id == user_id:
                continue

            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"🔔 <b>تیکت #{h(ticket_id)} توسط "
                        f"{h(query.from_user.full_name)} انتخاب شد.</b>"
                    ),
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

    elif data.startswith("answer_"):
        ticket_id = data.replace("answer_", "", 1)
        ticket = ticket_manager.get_ticket(ticket_id)

        if not ticket:
            await query.edit_message_text("❌ این تیکت وجود ندارد.")
            return

        if ticket.get("admin_id") != user_id:
            await query.edit_message_text("❌ این تیکت به شما اختصاص ندارد.")
            return

        if ticket.get("status") != "answering":
            await query.edit_message_text("❌ این تیکت در حالت پاسخگویی نیست.")
            return

        context.user_data["answering_ticket"] = ticket_id

        await query.edit_message_text(
            f"📝 <b>در حال پاسخ به تیکت #{h(ticket_id)} - {h(APP_NAME)}</b>\n\n"
            f"👤 <b>کاربر:</b> {h(ticket.get('full_name'))}\n"
            f"🆔 <b>آیدی:</b> <code>{h(ticket.get('user_id'))}</code>\n\n"
            f"📝 <b>پیام کاربر:</b>\n"
            f"{h(ticket.get('message'))}\n\n"
            "✏️ پاسخ خود را به صورت پیام متنی ارسال کنید.\n"
            "برای لغو، دستور /cancel را بزنید.",
            parse_mode=ParseMode.HTML,
        )

    elif data.startswith("free_"):
        ticket_id = data.replace("free_", "", 1)
        ticket = ticket_manager.get_ticket(ticket_id)

        if not ticket:
            await query.edit_message_text("❌ این تیکت وجود ندارد.")
            return

        if ticket.get("admin_id") != user_id:
            await query.edit_message_text("❌ این تیکت به شما اختصاص ندارد.")
            return

        ok = ticket_manager.free_ticket(ticket_id, user_id)

        if not ok:
            await query.edit_message_text("❌ خطا در آزاد کردن تیکت.")
            return

        context.user_data.pop("answering_ticket", None)

        await query.edit_message_text(
            f"🔓 <b>تیکت #{h(ticket_id)} آزاد شد.</b>\n"
            "✅ سایر ادمین‌ها می‌توانند آن را انتخاب کنند.",
            parse_mode=ParseMode.HTML,
        )

        for admin_id in ADMINS:
            if admin_id == user_id:
                continue

            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=(
                        f"🔔 <b>تیکت #{h(ticket_id)} توسط "
                        f"{h(query.from_user.full_name)} آزاد شد.</b>"
                    ),
                    parse_mode=ParseMode.HTML,
                    reply_markup=get_ticket_keyboard(ticket_id),
                )
            except Exception:
                pass

    elif data.startswith("close_"):
        ticket_id = data.replace("close_", "", 1)
        ticket = ticket_manager.get_ticket(ticket_id)

        if not ticket:
            await query.edit_message_text("❌ این تیکت وجود ندارد.")
            return

        if ticket.get("status") == "answered":
            await query.edit_message_text(
                f"✅ تیکت #{h(ticket_id)} قبلاً بسته شده است.",
                parse_mode=ParseMode.HTML,
            )
            return

        ok = ticket_manager.close_ticket(ticket_id, user_id)

        if not ok:
            await query.edit_message_text("❌ خطا در بستن تیکت.")
            return

        await query.edit_message_text(
            f"🔒 <b>تیکت #{h(ticket_id)} بسته شد.</b>\n"
            f"👤 توسط: {h(query.from_user.full_name)}",
            parse_mode=ParseMode.HTML,
        )

        try:
            await context.bot.send_message(
                chat_id=ticket["user_id"],
                text=(
                    f"🔒 <b>تیکت #{h(ticket_id)} توسط تیم پشتیبانی بسته شد.</b>\n\n"
                    "✅ اگر سوال دیگری دارید، دوباره پیام دهید."
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass

    else:
        await query.edit_message_text("❌ دستور دکمه نامعتبر است.")


# ==========================================================
# پاسخ ادمین
# ==========================================================

async def admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.message
    user = message.from_user
    text = message.text or ""

    if user.id not in ADMINS:
        return

    if "answering_ticket" not in context.user_data:
        await message.reply_text(
            "❌ شما در حال پاسخ به هیچ تیکتی نیستید.\n"
            "برای مشاهده تیکت‌ها دستور /admin را بزنید."
        )
        return

    ticket_id = context.user_data["answering_ticket"]
    ticket = ticket_manager.get_ticket(ticket_id)

    if not ticket:
        context.user_data.pop("answering_ticket", None)
        await message.reply_text("❌ تیکت مورد نظر وجود ندارد.")
        return

    if ticket.get("admin_id") != user.id:
        context.user_data.pop("answering_ticket", None)
        await message.reply_text("❌ این تیکت به شما اختصاص ندارد.")
        return

    if ticket.get("status") != "answering":
        context.user_data.pop("answering_ticket", None)
        await message.reply_text("❌ این تیکت دیگر در حالت پاسخگویی نیست.")
        return

    ok = ticket_manager.answer_ticket(ticket_id, text, user.id)

    if not ok:
        await message.reply_text("❌ خطا در ثبت پاسخ.")
        return

    try:
        await context.bot.send_message(
            chat_id=ticket["user_id"],
            text=(
                f"📩 <b>پاسخ به تیکت #{h(ticket_id)} - {h(APP_NAME)}</b>\n\n"
                f"🖋️ <b>از طرف:</b> {h(user.full_name)}\n\n"
                f"📝 <b>پاسخ:</b>\n"
                f"{h(text)}\n\n"
                "✅ اگر سوال دیگری دارید، دوباره پیام دهید."
            ),
            parse_mode=ParseMode.HTML,
        )

        await message.reply_text(
            f"✅ <b>پاسخ شما به تیکت #{h(ticket_id)} ارسال شد.</b>",
            parse_mode=ParseMode.HTML,
        )

    except Exception as e:
        await message.reply_text(f"⚠️ ارسال پاسخ به کاربر امکان‌پذیر نیست:\n{e}")

    context.user_data.pop("answering_ticket", None)

    for admin_id in ADMINS:
        if admin_id == user.id:
            continue

        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=(
                    f"✅ <b>تیکت #{h(ticket_id)} توسط "
                    f"{h(user.full_name)} پاسخ داده شد.</b>"
                ),
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass


# ==========================================================
# دستورات
# ==========================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id in ADMINS:
        await update.message.reply_text(
            f"🌟 <b>پنل مدیریت {h(APP_NAME)}</b>\n\n"
            "🔹 /admin - مشاهده تیکت‌ها\n"
            "🔹 /stats - آمار ادمین‌ها\n"
            "🔹 /status - وضعیت تیکت‌ها\n"
            "🔹 /cancel - لغو پاسخگویی",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text(
            f"🌟 <b>به ربات پشتیبانی {h(APP_NAME)} خوش آمدید!</b>\n\n"
            "📝 پیام خود را ارسال کنید.\n"
            "✅ پیام شما به تیم پشتیبانی منتقل می‌شود.\n\n"
            "🕐 تیم پشتیبانی به زودی پاسخ شما را می‌دهند.",
            parse_mode=ParseMode.HTML,
        )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id not in ADMINS:
        await update.message.reply_text("❌ شما دسترسی ادمین ندارید.")
        return

    waiting = ticket_manager.get_waiting_tickets()
    my_tickets = ticket_manager.get_admin_tickets(user.id)

    text = f"📋 <b>پنل مدیریت - {h(APP_NAME)}</b>\n\n"

    if waiting:
        text += "🟡 <b>تیکت‌های در انتظار:</b>\n"
        for tid, t in list(waiting.items())[:10]:
            text += (
                f"• <code>{h(tid)}</code> - "
                f"{h(t.get('full_name'))} - "
                f"{h(short_text(t.get('message')))}\n"
            )
    else:
        text += "✅ هیچ تیکت در انتظاری نیست.\n"

    text += f"\n🔵 <b>تیکت‌های شما ({len(my_tickets)}):</b>\n"

    if my_tickets:
        for tid, t in my_tickets.items():
            text += (
                f"• <code>{h(tid)}</code> - "
                f"{h(t.get('full_name'))} - "
                f"{h(short_text(t.get('message')))}\n"
            )
    else:
        text += "❌ هیچ تیکتی به شما اختصاص ندارد.\n"

    text += f"\n📊 <b>کل تیکت‌ها:</b> {len(ticket_manager.tickets)}"

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )

    if waiting:
        for tid, t in list(waiting.items())[:5]:
            try:
                await update.message.reply_text(
                    build_ticket_text(tid, t),
                    parse_mode=ParseMode.HTML,
                    reply_markup=get_ticket_keyboard(tid),
                )
            except Exception:
                pass

    if my_tickets:
        for tid, t in list(my_tickets.items())[:5]:
            try:
                await update.message.reply_text(
                    build_assigned_ticket_text(tid, t),
                    parse_mode=ParseMode.HTML,
                    reply_markup=get_admin_ticket_keyboard(tid),
                )
            except Exception:
                pass


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id != MASTER_ADMIN:
        await update.message.reply_text("❌ فقط مدیر اصلی دسترسی به آمار دارد.")
        return

    all_stats = ticket_manager.get_all_admin_stats()

    sorted_stats = sorted(
        all_stats.items(),
        key=lambda x: x[1].get("answered", 0),
        reverse=True,
    )

    text = f"📊 <b>آمار پاسخ‌دهی ادمین‌ها - {h(APP_NAME)}</b>\n\n"

    for rank, (admin_id, stats) in enumerate(sorted_stats, 1):
        answered = stats.get("answered", 0)
        last = stats.get("last_answer") or "ندارد"

        text += f"🏅 <b>رتبه {rank}</b>\n"
        text += f"👤 ادمین: <code>{h(admin_id)}</code>\n"
        text += f"📝 تعداد پاسخ: {h(answered)}\n"
        text += f"🕐 آخرین پاسخ: {h(last)}\n"
        text += "──────────────\n"

    total = sum(s.get("answered", 0) for s in all_stats.values())
    text += f"\n📊 <b>کل پاسخ‌ها:</b> {h(total)}"

    await update.message.reply_text(
        text,
        parse_mode=ParseMode.HTML,
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id not in ADMINS:
        return

    total = len(ticket_manager.tickets)
    waiting = len(ticket_manager.get_waiting_tickets())
    answered = sum(
        1
        for t in ticket_manager.tickets.values()
        if t.get("status") == "answered"
    )
    answering = sum(
        1
        for t in ticket_manager.tickets.values()
        if t.get("status") == "answering"
    )

    await update.message.reply_text(
        f"📊 <b>وضعیت تیکت‌ها - {h(APP_NAME)}</b>\n\n"
        f"📌 کل: {h(total)}\n"
        f"🟡 در انتظار: {h(waiting)}\n"
        f"🔵 در حال پاسخ: {h(answering)}\n"
        f"✅ پاسخ داده / بسته شده: {h(answered)}",
        parse_mode=ParseMode.HTML,
    )


async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.message.from_user

    if user.id not in ADMINS:
        return

    if "answering_ticket" in context.user_data:
        ticket_id = context.user_data.pop("answering_ticket")
        await update.message.reply_text(
            f"✅ پاسخ به تیکت {ticket_id} لغو شد."
        )
    else:
        await update.message.reply_text(
            "❌ در حال پاسخ به هیچ تیکتی نیستید."
        )


# ==========================================================
# خطاها
# ==========================================================

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logging.exception("خطای ربات: %s", context.error)


# ==========================================================
# اجرا
# ==========================================================

def main():
    bot_token = get_bot_token()

    logging.basicConfig(
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        level=logging.INFO,
    )

    print("==================================================")
    print("FILE:", __file__)
    print("TOKEN LEN:", len(bot_token))
    print("TOKEN HAS COLON:", ":" in bot_token)
    print("==================================================")

    app = Application.builder().token(bot_token).build()

    admin_filter = filters.User(user_id=ADMINS)

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(CommandHandler("cancel", cancel_command))

    app.add_handler(CallbackQueryHandler(button_callback))

    # اول پیام ادمین‌ها
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & admin_filter,
            admin_reply,
        )
    )

    # بعد پیام کاربران عادی
    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND & ~admin_filter,
            handle_user_message,
        )
    )

    app.add_error_handler(error_handler)

    print(f"✅ ربات {APP_NAME} روشن شد...")
    print(f"👥 ادمین‌ها: {ADMINS}")
    print(f"👑 مدیر اصلی: {MASTER_ADMIN}")
    print("📌 برای تست، به ربات پیام بدهید.")
    print("برای خاموش کردن ربات Ctrl + C را بزن.")

    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()

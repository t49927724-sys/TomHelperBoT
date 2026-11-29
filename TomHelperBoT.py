import html
import json
import os
import threading
import time
from flask import Flask
import telebot
from telebot.types import ChatPermissions, InlineKeyboardMarkup, InlineKeyboardButton

BOT_NAME = "TomHelperBoT"
BOT_TOKEN = os.environ.get("BOT_TOKEN", "9126786606:AAFSpEojiYwDDWHFKexVMKu4pTWp5HIDac0")

ADMIN_IDS_STR = os.environ.get("ADMIN_IDS", "8635066797")
ADMIN_IDS = set(int(x.strip()) for x in ADMIN_IDS_STR.split(",") if x.strip().isdigit())

SCAMMER_IDS_STR = os.environ.get("SCAMMER_IDS", "")
SCAMMER_IDS = set(int(x.strip()) for x in SCAMMER_IDS_STR.split(",") if x.strip().isdigit())

WELCOME_PHOTO_URL = os.environ.get("WELCOME_PHOTO_URL", "").strip()

USERS_FILE = "users.json"
CONFIG_FILE = "bot_config.json"
FILE_LOCK = threading.Lock()

EMOJI_KEYS = ["diamond", "crown", "lock", "unlock", "alert", "check"]
DEFAULT_FALLBACKS = {
    "diamond": "💎",
    "crown": "👑",
    "lock": "🔒",
    "unlock": "🔓",
    "alert": "🚨",
    "check": "✦",
}

bot = telebot.TeleBot(BOT_TOKEN)
app = Flask(__name__)

# --- UptimeRobot Web Server ---
@app.route('/')
def home():
    return f"{BOT_NAME} is alive and running!"

def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)

# --- Config & Emoji Storage Helpers ---
def load_emoji_config():
    with FILE_LOCK:
        if not os.path.exists(CONFIG_FILE):
            return {}
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                emojis = data.get("emojis", {})
                return {k: str(v) for k, v in emojis.items() if k in EMOJI_KEYS and v}
        except Exception:
            return {}

def save_emoji_id(slot: str, emoji_id: str):
    with FILE_LOCK:
        data = {}
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = {}
        emojis = data.get("emojis", {})
        emojis[slot] = str(emoji_id)
        data["emojis"] = emojis
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

def get_emoji_id(slot: str) -> str:
    emojis = load_emoji_config()
    if slot in emojis and emojis[slot]:
        return emojis[slot]
    return os.environ.get(f"EMOJI_{slot.upper()}_ID", "").strip()

def c_emoji(slot: str) -> str:
    fallback = DEFAULT_FALLBACKS.get(slot, "✦")
    safe_fallback = html.escape(fallback)
    emoji_id = get_emoji_id(slot)
    if emoji_id:
        return f'<tg-emoji emoji-id="{html.escape(emoji_id)}">{safe_fallback}</tg-emoji>'
    return safe_fallback

def esc(text) -> str:
    return html.escape(str(text))

# --- User Storage Helpers ---
def load_users():
    with FILE_LOCK:
        if not os.path.exists(USERS_FILE):
            return set()
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(int(uid) for uid in data if str(uid).isdigit())
        except Exception:
            return set()

def save_user(user_id):
    with FILE_LOCK:
        users = set()
        if os.path.exists(USERS_FILE):
            try:
                with open(USERS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    users = set(int(uid) for uid in data if str(uid).isdigit())
            except Exception:
                users = set()
        if user_id not in users:
            users.add(user_id)
            with open(USERS_FILE, "w", encoding="utf-8") as f:
                json.dump(sorted(users), f)
        return users

# --- General Helpers ---
def is_admin(user_id):
    return user_id in ADMIN_IDS

def format_user_name(user):
    if user.username:
        return f"@{user.username}"
    if user.first_name and user.last_name:
        return f"{user.first_name} {user.last_name}"
    return user.first_name or str(user.id)

def build_admin_panel():
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("👥 Users", callback_data="admin_users"),
        InlineKeyboardButton("🚨 Scammer List", callback_data="admin_scamlist"),
    )
    markup.add(
        InlineKeyboardButton("✨ Emoji Guide", callback_data="admin_help_emoji"),
        InlineKeyboardButton("🔒/🔓 Shop Toggle", callback_data="admin_help_shop"),
    )
    return markup

# --- Start & Admin Panel ---
@bot.message_handler(commands=['start'])
def send_welcome(message):
    save_user(message.from_user.id)

    gem = c_emoji("diamond")
    crown = c_emoji("crown")
    check = c_emoji("check")

    if is_admin(message.from_user.id):
        admin_text = (
            f"{gem} <b>{esc(BOT_NAME)}</b> {crown}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>ADMIN CONTROL PANEL</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"{check} <code>close</code> / <code>/close</code> — ဆိုင်ပိတ်ပါပြီ\n"
            f"{check} <code>open</code> / <code>/open</code> — ဆိုင်ဖွင့်ပါပြီ\n"
            f"{check} <code>/broadcast &lt;text&gt;</code> — အားလုံးသို့စာပို့ရန်\n"
            f"{check} <code>/users</code> — User အရေအတွက်ကြည့်ရန်\n"
            f"{check} <code>/addscam &lt;id&gt;</code> — Scammer ထည့်ရန်\n"
            f"{check} <code>/delscam &lt;id&gt;</code> — Scammer ဖျက်ရန်\n"
            f"{check} <code>/scamlist</code> — Scammer စာရင်းကြည့်ရန်\n"
            f"{check} <code>/setemoji &lt;name&gt; &lt;emoji&gt;</code> — Emoji သတ်မှတ်ရန်\n"
            f"{check} <code>/emojis</code> — Emoji ID များကြည့်ရန်\n"
            f"{check} <code>/id</code> — ID စစ်ရန်\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>"
        )
        bot.reply_to(message, admin_text, parse_mode="HTML", reply_markup=build_admin_panel())
        return

    user_name = esc(format_user_name(message.from_user))
    user_text = (
        f"{gem} <b>WELCOME TO {esc(BOT_NAME)}</b> {gem}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"မင်္ဂလာပါ <b>{user_name}</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"<b>AVAILABLE FEATURES</b>\n"
        f"{check} Scammer List ဝင်သူ ဝင်လာပါက သတိပေးခြင်း\n"
        f"{check} ဆိုင်ဖွင့် / ဆိုင်ပိတ် အခြေအနေ အသိပေးခြင်း\n"
        f"{check} <code>/id</code> (သို့) <code>id</code> ရိုက်၍ ID ကြည့်ရှုနိုင်ခြင်း\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"<i>အကူအညီလိုအပ်ပါက Admin ထံ ဆက်သွယ်နိုင်ပါသည်။</i>"
    )

    if WELCOME_PHOTO_URL:
        try:
            bot.send_photo(
                message.chat.id,
                WELCOME_PHOTO_URL,
                caption=user_text,
                parse_mode="HTML"
            )
            return
        except Exception:
            pass

    bot.send_message(message.chat.id, user_text, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data.startswith("admin_"))
def handle_admin_callbacks(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Admin သာ အသုံးပြုနိုင်ပါသည်။", show_alert=True)
        return

    check = c_emoji("check")
    alert = c_emoji("alert")

    if call.data == "admin_users":
        users = load_users()
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>TOTAL USERS</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"{check} <code>/start</code> ဖူးသူ : <b>{len(users)}</b> ဦး\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
            parse_mode="HTML"
        )

    elif call.data == "admin_scamlist":
        bot.answer_callback_query(call.id)
        if not SCAMMER_IDS:
            bot.send_message(call.message.chat.id, f"{check} Scammer list ထဲတွင် ID မရှိသေးပါ။", parse_mode="HTML")
        else:
            formatted_ids = "\n".join(f"{check} <code>{uid}</code>" for uid in sorted(SCAMMER_IDS))
            bot.send_message(
                call.message.chat.id,
                f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"{alert} <b>SCAMMER LIST ({len(SCAMMER_IDS)})</b>\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
                f"{formatted_ids}\n"
                f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
                parse_mode="HTML"
            )

    elif call.data == "admin_help_emoji":
        bot.answer_callback_query(call.id)
        keys_str = ", ".join(f"<code>{k}</code>" for k in EMOJI_KEYS)
        bot.send_message(
            call.message.chat.id,
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>SET EMOJI GUIDE</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"{check} <code>/setemoji lock 🔒</code> (Custom emoji ပို့ပါ)\n"
            f"{check} Names: {keys_str}\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
            parse_mode="HTML"
        )

    elif call.data == "admin_help_shop":
        bot.answer_callback_query(call.id)
        bot.send_message(
            call.message.chat.id,
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"<b>SHOP TOGGLE GUIDE</b>\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
            f"{check} <code>close</code> / <code>/close</code> — ဆိုင်ပိတ်ပါပြီ\n"
            f"{check} <code>open</code> / <code>/open</code> — ဆိုင်ဖွင့်ပါပြီ\n"
            f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
            parse_mode="HTML"
        )

# --- Set Custom Emoji Directly in Chat ---
@bot.message_handler(commands=['setemoji'])
def set_custom_emoji(message):
    if not is_admin(message.from_user.id):
        return

    parts = message.text.split()
    check = c_emoji("check")

    if len(parts) < 2 or parts[1].lower() not in EMOJI_KEYS:
        keys_str = ", ".join(f"<code>{k}</code>" for k in EMOJI_KEYS)
        bot.reply_to(
            message,
            f"{check} အသုံးပြုပုံ: <code>/setemoji lock [custom_emoji]</code>\n"
            f"ရွေးချယ်နိုင်သော name များ: {keys_str}",
            parse_mode="HTML"
        )
        return

    slot = parts[1].lower()
    custom_ids = []

    if message.entities:
        for ent in message.entities:
            if getattr(ent, "type", None) == "custom_emoji" and getattr(ent, "custom_emoji_id", None):
                custom_ids.append(ent.custom_emoji_id)

    if not custom_ids and message.reply_to_message and message.reply_to_message.entities:
        for ent in message.reply_to_message.entities:
            if getattr(ent, "type", None) == "custom_emoji" and getattr(ent, "custom_emoji_id", None):
                custom_ids.append(ent.custom_emoji_id)

    if not custom_ids:
        bot.reply_to(
            message,
            f"{check} Custom (Premium) Emoji တစ်ခုကို <code>/setemoji {slot}</code> နောက်မှာ ထည့်ပို့ပေးပါ။",
            parse_mode="HTML"
        )
        return

    chosen_id = custom_ids[0]
    save_emoji_id(slot, chosen_id)
    preview = c_emoji(slot)
    bot.reply_to(
        message,
        f"{check} <b>{esc(slot)}</b> အတွက် Custom Emoji သတ်မှတ်ပြီးပါပြီ -> {preview} (<code>{esc(chosen_id)}</code>)",
        parse_mode="HTML"
    )

@bot.message_handler(commands=['emojis'])
def show_emojis(message):
    if not is_admin(message.from_user.id):
        return
    lines = []
    for k in EMOJI_KEYS:
        eid = get_emoji_id(k) or "Default"
        lines.append(f"{c_emoji(k)} <code>{k}</code> : <code>{esc(eid)}</code>")
    bot.reply_to(message, "\n".join(lines), parse_mode="HTML")

# --- ID Command ---
@bot.message_handler(commands=['id'])
@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() == "id")
def show_id(message):
    check = c_emoji("check")
    bot.reply_to(
        message,
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"<b>ID INFORMATION</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"{check} <b>User ID:</b> <code>{message.from_user.id}</code>\n"
        f"{check} <b>Chat ID:</b> <code>{message.chat.id}</code>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
        parse_mode="HTML"
    )

# --- Broadcast Commands ---
@bot.message_handler(commands=['users'])
def show_users_count(message):
    if not is_admin(message.from_user.id):
        return
    users = load_users()
    check = c_emoji("check")
    bot.reply_to(
        message,
        f"{check} <code>/start</code> ဖူးသူ စုစုပေါင်း: <b>{len(users)}</b> ဦး",
        parse_mode="HTML"
    )

@bot.message_handler(commands=['broadcast'])
def broadcast_message(message):
    if not is_admin(message.from_user.id):
        return

    users = load_users()
    check = c_emoji("check")

    if not users:
        bot.reply_to(message, f"{check} စာပို့ရန် User ID စာရင်း မရှိသေးပါ။", parse_mode="HTML")
        return

    parts = message.text.split(maxsplit=1)
    has_text = len(parts) >= 2 and parts[1].strip()
    reply_msg = message.reply_to_message

    if not has_text and not reply_msg:
        bot.reply_to(
            message,
            f"{check} စာသားကို <code>/broadcast</code> နောက်တွင် ထည့်ပါ သို့မဟုတ် မက်ဆေ့ချ်ကို Reply လုပ်၍ <code>/broadcast</code> ရိုက်ပါ။",
            parse_mode="HTML"
        )
        return

    status_msg = bot.reply_to(message, f"{check} User <b>{len(users)}</b> ဦးဆီ ပို့နေပါသည်...", parse_mode="HTML")

    sent_count = 0
    failed_count = 0
    broadcast_text = parts[1].strip() if has_text else None

    for uid in users:
        try:
            if broadcast_text:
                bot.send_message(uid, broadcast_text)
            elif reply_msg:
                bot.copy_message(uid, reply_msg.chat.id, reply_msg.message_id)
            sent_count += 1
            time.sleep(0.05)
        except Exception:
            failed_count += 1

    bot.edit_message_text(
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"<b>BROADCAST COMPLETED</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"{check} ပို့ပြီးသူ : <b>{sent_count}</b> ဦး\n"
        f"{check} မရောက်သူ : <b>{failed_count}</b> ဦး\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
        chat_id=message.chat.id,
        message_id=status_msg.message_id,
        parse_mode="HTML"
    )

# --- Scammer Management Commands ---
@bot.message_handler(commands=['addscam'])
def add_scammer(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    alert = c_emoji("alert")
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, f"{alert} အသုံးပြုပုံ: <code>/addscam 123456789</code>", parse_mode="HTML")
        return
    scam_id = int(parts[1].strip())
    SCAMMER_IDS.add(scam_id)
    bot.reply_to(message, f"{alert} ID <code>{scam_id}</code> ကို Scammer list ထဲ ထည့်ပြီးပါပြီ။", parse_mode="HTML")

@bot.message_handler(commands=['delscam'])
def del_scammer(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    check = c_emoji("check")
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, f"{check} အသုံးပြုပုံ: <code>/delscam 123456789</code>", parse_mode="HTML")
        return
    scam_id = int(parts[1].strip())
    if scam_id in SCAMMER_IDS:
        SCAMMER_IDS.remove(scam_id)
        bot.reply_to(message, f"{check} ID <code>{scam_id}</code> ကို Scammer list ထဲမှ ဖယ်ရှားပြီးပါပြီ။", parse_mode="HTML")
    else:
        bot.reply_to(message, f"{check} ID <code>{scam_id}</code> သည် Scammer list ထဲတွင် မရှိပါ။", parse_mode="HTML")

@bot.message_handler(commands=['scamlist'])
def list_scammers(message):
    if not is_admin(message.from_user.id):
        return
    check = c_emoji("check")
    alert = c_emoji("alert")
    if not SCAMMER_IDS:
        bot.reply_to(message, f"{check} Scammer list ထဲတွင် ID မရှိသေးပါ။", parse_mode="HTML")
        return
    formatted_ids = "\n".join(f"{check} <code>{uid}</code>" for uid in sorted(SCAMMER_IDS))
    bot.reply_to(
        message,
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"{alert} <b>SCAMMER LIST ({len(SCAMMER_IDS)})</b>\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>\n"
        f"{formatted_ids}\n"
        f"<code>━━━━━━━━━━━━━━━━━━━━━━</code>",
        parse_mode="HTML"
    )

# --- New Member Scammer Alert ---
@bot.message_handler(content_types=['new_chat_members'])
def check_new_members(message):
    alert = c_emoji("alert")
    for member in message.new_chat_members:
        if member.id in SCAMMER_IDS:
            user_name = esc(format_user_name(member))
            bot.send_message(
                message.chat.id,
                f"{alert} ယခုဝင်လာသော <b>{user_name}</b> သည် scammer list ထဲတွင်ရှိနေပါသည်",
                parse_mode="HTML"
            )

# --- Close / Open Shop in Group ---
@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() in ["close", "/close"])
def close_shop(message):
    if message.chat.type == "private" or not is_admin(message.from_user.id):
        return
    lock_icon = c_emoji("lock")
    try:
        permissions = ChatPermissions(can_send_messages=False)
        bot.set_chat_permissions(message.chat.id, permissions)
        bot.send_message(message.chat.id, f"{lock_icon} <b>ဆိုင်ပိတ်ပါပြီ။</b>", parse_mode="HTML")
    except Exception as e:
        bot.send_message(message.chat.id, f"⚠️ ပိတ်လို့မရပါ: {esc(e)}", parse_mode="HTML")

@bot.message_handler(func=lambda m: m.text and m.text.strip().lower() in ["open", "/open"])
def open_shop(message):
    if message.chat.type == "private" or not is_admin(message.from_user.id):
        return
    unlock_icon = c_emoji("unlock")
    try:
        permissions = ChatPermissions(
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True
        )
        bot.set_chat_permissions(message.chat.id, permissions)
        bot.send_message(
            message.chat.id,
            f"{unlock_icon} <b>ဆိုင်ဖွင့်ပါပြီ။</b> စိန်ဈေးကို Pin မှာကြည့်နိုင်ပါတယ်။",
            parse_mode="HTML"
        )
    except Exception as e:
        bot.send_message(message.chat.id, f"⚠️ ဖွင့်လို့မရပါ: {esc(e)}", parse_mode="HTML")

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print(f"Starting {BOT_NAME}...")
    bot.infinity_polling(skip_pending=True)

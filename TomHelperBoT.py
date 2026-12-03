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

REDEEM_TARGET_ID = int(os.environ.get("REDEEM_TARGET_ID", "8457417940"))
MAX_REDEEM_ITEMS = 50
DEFAULT_REDEEM_TEXT = os.environ.get(
    "REDEEM_REPLY_TEXT",
    "Redeem code is not available right now.",
).strip()

WELCOME_PHOTO_URL = os.environ.get("WELCOME_PHOTO_URL", "").strip()

USERS_FILE = "users.json"
SCAMMERS_FILE = "scammers.json"
CONFIG_FILE = "bot_config.json"
STATE_LOCK = threading.Lock()

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
app = Flask(__name__)


# --- Keep-Alive Web Server (Render + UptimeRobot) ---
@app.route("/")
def home():
    return f"{BOT_NAME} is online."


def run_web():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, use_reloader=False)


# --- JSON Storage Helpers ---
def read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_path, path)


def load_users():
    with STATE_LOCK:
        raw = read_json(USERS_FILE, [])
        return set(int(uid) for uid in raw if str(uid).isdigit())


def save_user(user_id):
    with STATE_LOCK:
        raw = read_json(USERS_FILE, [])
        users = set(int(uid) for uid in raw if str(uid).isdigit())
        if user_id not in users:
            users.add(user_id)
            write_json(USERS_FILE, sorted(users))
        return users


def get_all_scammers():
    with STATE_LOCK:
        raw = read_json(SCAMMERS_FILE, [])
        persisted = set(int(uid) for uid in raw if str(uid).isdigit())
        return SCAMMER_IDS | persisted


def add_scammer_id(scam_id: int):
    with STATE_LOCK:
        raw = read_json(SCAMMERS_FILE, [])
        persisted = set(int(uid) for uid in raw if str(uid).isdigit())
        persisted.add(scam_id)
        write_json(SCAMMERS_FILE, sorted(persisted))
        SCAMMER_IDS.add(scam_id)


def remove_scammer_id(scam_id: int) -> bool:
    with STATE_LOCK:
        raw = read_json(SCAMMERS_FILE, [])
        persisted = set(int(uid) for uid in raw if str(uid).isdigit())
        existed = (scam_id in persisted) or (scam_id in SCAMMER_IDS)
        persisted.discard(scam_id)
        SCAMMER_IDS.discard(scam_id)
        write_json(SCAMMERS_FILE, sorted(persisted))
        return existed


def load_redeem_list() -> list[str]:
    with STATE_LOCK:
        cfg = read_json(CONFIG_FILE, {})
        items = cfg.get("redeem_items")
        if isinstance(items, list):
            cleaned = [str(x).strip() for x in items if isinstance(x, str) and x.strip()]
            return cleaned[:MAX_REDEEM_ITEMS]
        legacy = cfg.get("redeem_text")
        if isinstance(legacy, str) and legacy.strip():
            return [legacy.strip()]
        return [DEFAULT_REDEEM_TEXT] if DEFAULT_REDEEM_TEXT else []


def save_redeem_list(items: list[str]):
    with STATE_LOCK:
        cfg = read_json(CONFIG_FILE, {})
        cfg["redeem_items"] = items[:MAX_REDEEM_ITEMS]
        if "redeem_text" in cfg:
            del cfg["redeem_text"]
        if items:
            cfg["redeem_index"] = int(cfg.get("redeem_index", 0)) % len(cfg["redeem_items"])
        else:
            cfg["redeem_index"] = 0
        write_json(CONFIG_FILE, cfg)


def get_next_redeem_text() -> str:
    with STATE_LOCK:
        cfg = read_json(CONFIG_FILE, {})
        items = cfg.get("redeem_items")
        if isinstance(items, list):
            cleaned = [str(x).strip() for x in items if isinstance(x, str) and x.strip()][:MAX_REDEEM_ITEMS]
        else:
            legacy = cfg.get("redeem_text")
            cleaned = [legacy.strip()] if isinstance(legacy, str) and legacy.strip() else []

        if not cleaned:
            return DEFAULT_REDEEM_TEXT

        idx = int(cfg.get("redeem_index", 0)) % len(cleaned)
        chosen = cleaned[idx]
        cfg["redeem_items"] = cleaned
        cfg["redeem_index"] = (idx + 1) % len(cleaned)
        write_json(CONFIG_FILE, cfg)
        return chosen


def extract_text_from_cmd(message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) >= 2 and parts[1].strip():
        return parts[1].strip()
    if message.reply_to_message:
        r_text = (message.reply_to_message.text or message.reply_to_message.caption or "").strip()
        if r_text:
            return r_text
    return None


def esc(val) -> str:
    return html.escape(str(val))


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS


def format_user_handle_or_name(user) -> str:
    if user.username:
        return f"@{user.username}"
    full_name = " ".join(part for part in [user.first_name, user.last_name] if part)
    return full_name or str(user.id)


def render_box(title: str, rows: list[tuple[str, str]]) -> str:
    width = 36
    line = "-" * width
    formatted_rows = []
    for key, val in rows:
        left = f"{key:<12}"
        formatted_rows.append(f"{left} : {val}")
    body = "\n".join(formatted_rows)
    return f"<pre>+{line}+\n| {title:<{width - 2}} |\n+{line}+\n{body}\n+{line}+</pre>"


def build_admin_panel() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("Users", callback_data="adm_users"),
        InlineKeyboardButton("Scammers", callback_data="adm_scammers"),
    )
    kb.add(
        InlineKeyboardButton("Redeem", callback_data="adm_redeem"),
        InlineKeyboardButton("Shop", callback_data="adm_shop"),
    )
    return kb


# --- Start & Admin Panel ---
@bot.message_handler(commands=["start"])
def handle_start(message):
    save_user(message.from_user.id)

    if is_admin(message.from_user.id):
        panel_box = render_box(
            f"{BOT_NAME} ADMIN",
            [
                ("close", "ဆိုင်ပိတ်ပါပြီ"),
                ("open", "ဆိုင်ဖွင့်ပါပြီ"),
                ("/broadcast", "Send to all users"),
                ("/users", "User count"),
                ("/addscam", "Add scammer ID"),
                ("/delscam", "Remove scammer ID"),
                ("/scamlist", "List scammer IDs"),
                ("/addredeem", "Add redeem text"),
                ("/redeemlist", "List redeem texts"),
                ("/delredeem", "Delete redeem #"),
                ("/id", "Show User/Chat ID"),
            ],
        )
        bot.reply_to(
            message,
            f"<b>{esc(BOT_NAME)}</b> // ADMIN PANEL\n{panel_box}",
            reply_markup=build_admin_panel(),
        )
        return

    user_label = esc(format_user_handle_or_name(message.from_user))
    user_box = render_box(
        "FEATURES",
        [
            ("Scammer", "Alert on join"),
            ("Shop", "Open / Close notice"),
            ("/id", "Check your ID"),
        ],
    )
    caption = (
        f"<b>{esc(BOT_NAME)}</b>\n"
        f"Welcome, <b>{user_label}</b>.\n"
        f"{user_box}"
    )

    if WELCOME_PHOTO_URL:
        try:
            bot.send_photo(message.chat.id, WELCOME_PHOTO_URL, caption=caption)
            return
        except Exception:
            pass

    bot.send_message(message.chat.id, caption)


@bot.callback_query_handler(func=lambda call: call.data.startswith("adm_"))
def handle_admin_callbacks(call):
    if not is_admin(call.from_user.id):
        bot.answer_callback_query(call.id, "Admin only.", show_alert=True)
        return

    bot.answer_callback_query(call.id)

    if call.data == "adm_users":
        total = len(load_users())
        bot.send_message(call.message.chat.id, render_box("USERS", [("Total", str(total))]))

    elif call.data == "adm_scammers":
        scammers = sorted(get_all_scammers())
        if not scammers:
            bot.send_message(call.message.chat.id, "<pre>Scammer list is empty.</pre>")
            return
        rows = [(f"#{i + 1}", str(uid)) for i, uid in enumerate(scammers)]
        bot.send_message(call.message.chat.id, render_box("SCAMMER LIST", rows))

    elif call.data == "adm_redeem":
        items = load_redeem_list()
        bot.send_message(
            call.message.chat.id,
            render_box(
                "REDEEM INFO",
                [
                    ("Target ID", str(REDEEM_TARGET_ID)),
                    ("Saved", f"{len(items)}/{MAX_REDEEM_ITEMS}"),
                    ("/addredeem", "Add text"),
                    ("/redeemlist", "Show all"),
                    ("/delredeem", "Delete by #"),
                ],
            ),
        )

    elif call.data == "adm_shop":
        bot.send_message(
            call.message.chat.id,
            render_box(
                "SHOP COMMANDS",
                [
                    ("close", "ဆိုင်ပိတ်ပါပြီ"),
                    ("open", "ဆိုင်ဖွင့်ပါပြီ"),
                ],
            ),
        )


# --- ID Lookup ---
@bot.message_handler(commands=["id"])
@bot.message_handler(func=lambda m: bool(m.text and m.text.strip().lower() == "id"))
def handle_id(message):
    box = render_box(
        "ID INFO",
        [
            ("User ID", str(message.from_user.id)),
            ("Chat ID", str(message.chat.id)),
        ],
    )
    bot.reply_to(message, box)


# --- Redeem List & Reply Management ---
@bot.message_handler(commands=["addredeem", "setredeem"])
def handle_addredeem(message):
    if not is_admin(message.from_user.id):
        return

    text_val = extract_text_from_cmd(message)
    if not text_val:
        bot.reply_to(
            message,
            "<pre>Usage:\n/addredeem &lt;text&gt;\nor reply to a message with /addredeem</pre>",
        )
        return

    items = load_redeem_list()
    if len(items) >= MAX_REDEEM_ITEMS:
        bot.reply_to(
            message,
            render_box("REDEEM FULL", [("Max Limit", str(MAX_REDEEM_ITEMS)), ("Action", "Delete one first")]),
        )
        return

    items.append(text_val)
    save_redeem_list(items)
    bot.reply_to(
        message,
        render_box(
            "REDEEM ADDED",
            [
                ("Index", f"#{len(items)}"),
                ("Total", f"{len(items)}/{MAX_REDEEM_ITEMS}"),
            ],
        ),
    )


@bot.message_handler(commands=["redeemlist", "getredeem"])
def handle_redeemlist(message):
    if not is_admin(message.from_user.id):
        return

    items = load_redeem_list()
    if not items:
        bot.reply_to(message, "<pre>Redeem list is empty.</pre>")
        return

    lines = [f"<b>#{i + 1}</b> : {esc(txt)}" for i, txt in enumerate(items)]
    bot.reply_to(
        message,
        f"<pre>Target ID : {REDEEM_TARGET_ID} | Count : {len(items)}/{MAX_REDEEM_ITEMS}</pre>\n"
        + "\n".join(lines),
    )


@bot.message_handler(commands=["delredeem"])
def handle_delredeem(message):
    if not is_admin(message.from_user.id):
        return

    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<pre>Usage: /delredeem &lt;number&gt;\nExample: /delredeem 1</pre>")
        return

    idx_one_based = int(parts[1].strip())
    items = load_redeem_list()
    if idx_one_based < 1 or idx_one_based > len(items):
        bot.reply_to(message, f"<pre>Invalid number: {idx_one_based}</pre>")
        return

    removed = items.pop(idx_one_based - 1)
    save_redeem_list(items)
    bot.reply_to(
        message,
        f"<pre>Deleted #{idx_one_based}</pre>\n{esc(removed)}",
    )


@bot.message_handler(commands=["clearredeem"])
def handle_clearredeem(message):
    if not is_admin(message.from_user.id):
        return
    save_redeem_list([])
    bot.reply_to(message, "<pre>All redeem texts cleared.</pre>")


@bot.message_handler(
    func=lambda m: bool(
        m.chat
        and m.chat.type in ("group", "supergroup")
        and m.from_user
        and m.from_user.id == REDEEM_TARGET_ID
        and m.content_type == "text"
        and not (m.text or "").startswith("/")
    ),
    content_types=["text"],
)
def handle_target_user_redeem_reply(message):
    redeem_text = get_next_redeem_text()
    if not redeem_text:
        return
    try:
        bot.send_message(
            message.chat.id,
            esc(redeem_text),
            reply_to_message_id=message.message_id,
        )
    except Exception as exc:
        print(f"[Redeem Reply Error] {exc}")


# --- Broadcast ---
@bot.message_handler(commands=["users"])
def handle_users(message):
    if not is_admin(message.from_user.id):
        return
    total = len(load_users())
    bot.reply_to(message, render_box("USERS", [("Total", str(total))]))


@bot.message_handler(commands=["broadcast"])
def handle_broadcast(message):
    if not is_admin(message.from_user.id):
        return

    users = sorted(load_users())
    if not users:
        bot.reply_to(message, "<pre>No users found.</pre>")
        return

    parts = (message.text or "").split(maxsplit=1)
    text_payload = parts[1].strip() if len(parts) >= 2 and parts[1].strip() else None
    reply_msg = message.reply_to_message

    if not text_payload and not reply_msg:
        bot.reply_to(
            message,
            "<pre>Usage:\n/broadcast &lt;message&gt;\nor reply to a message with /broadcast</pre>",
        )
        return

    status = bot.reply_to(
        message,
        render_box("BROADCAST", [("Target", f"{len(users)} users"), ("Status", "Sending...")]),
    )

    sent = 0
    failed = 0
    for uid in users:
        try:
            if text_payload:
                bot.send_message(uid, text_payload)
            else:
                bot.copy_message(uid, reply_msg.chat.id, reply_msg.message_id)
            sent += 1
            time.sleep(0.05)
        except Exception:
            failed += 1

    try:
        bot.edit_message_text(
            render_box("BROADCAST DONE", [("Sent", str(sent)), ("Failed", str(failed))]),
            chat_id=message.chat.id,
            message_id=status.message_id,
        )
    except Exception:
        pass


# --- Scammer List ---
@bot.message_handler(commands=["addscam"])
def handle_addscam(message):
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<pre>Usage: /addscam &lt;user_id&gt;</pre>")
        return
    scam_id = int(parts[1].strip())
    add_scammer_id(scam_id)
    bot.reply_to(message, f"<pre>Added scammer ID: {scam_id}</pre>")


@bot.message_handler(commands=["delscam"])
def handle_delscam(message):
    if not is_admin(message.from_user.id):
        return
    parts = (message.text or "").split()
    if len(parts) < 2 or not parts[1].strip().isdigit():
        bot.reply_to(message, "<pre>Usage: /delscam &lt;user_id&gt;</pre>")
        return
    scam_id = int(parts[1].strip())
    if remove_scammer_id(scam_id):
        bot.reply_to(message, f"<pre>Removed scammer ID: {scam_id}</pre>")
    else:
        bot.reply_to(message, f"<pre>ID not found: {scam_id}</pre>")


@bot.message_handler(commands=["scamlist"])
def handle_scamlist(message):
    if not is_admin(message.from_user.id):
        return
    scammers = sorted(get_all_scammers())
    if not scammers:
        bot.reply_to(message, "<pre>Scammer list is empty.</pre>")
        return
    rows = [(f"#{i + 1}", str(uid)) for i, uid in enumerate(scammers)]
    bot.reply_to(message, render_box("SCAMMER LIST", rows))


def alert_if_scammer(chat_id: int, user):
    scammers = get_all_scammers()
    if user and user.id in scammers:
        label = esc(format_user_handle_or_name(user))
        try:
            bot.send_message(
                chat_id,
                f"ယခုဝင်လာသော <b>{label}</b> သည် scammer list ထဲတွင်ရှိနေပါသည်",
            )
        except Exception as exc:
            print(f"[Scammer Alert Error] {exc}")


@bot.message_handler(content_types=["new_chat_members"])
def handle_new_members(message):
    for member in message.new_chat_members or []:
        alert_if_scammer(message.chat.id, member)


@bot.chat_member_handler()
def handle_chat_member_update(update):
    old_status = getattr(update.old_chat_member, "status", None)
    new_status = getattr(update.new_chat_member, "status", None)
    joined_user = getattr(update.new_chat_member, "user", None)

    if old_status in ("left", "kicked") and new_status in ("member", "restricted"):
        alert_if_scammer(update.chat.id, joined_user)


@bot.chat_join_request_handler()
def handle_join_request(join_req):
    alert_if_scammer(join_req.chat.id, join_req.from_user)


# --- Shop Open / Close in Group ---
@bot.message_handler(func=lambda m: bool(m.text and m.text.strip().lower() in ["close", "/close"]))
def handle_close_shop(message):
    if message.chat.type == "private" or not is_admin(message.from_user.id):
        return
    try:
        bot.set_chat_permissions(message.chat.id, ChatPermissions(can_send_messages=False))
        bot.send_message(message.chat.id, "<b>ဆိုင်ပိတ်ပါပြီ</b>")
    except Exception as exc:
        bot.send_message(message.chat.id, f"<pre>Close failed: {esc(exc)}</pre>")


@bot.message_handler(func=lambda m: bool(m.text and m.text.strip().lower() in ["open", "/open"]))
def handle_open_shop(message):
    if message.chat.type == "private" or not is_admin(message.from_user.id):
        return
    try:
        perms = ChatPermissions(
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
        )
        bot.set_chat_permissions(message.chat.id, perms)
        bot.send_message(message.chat.id, "<b>ဆိုင်ဖွင့်ပါပြီ</b>")
    except Exception as exc:
        bot.send_message(message.chat.id, f"<pre>Open failed: {esc(exc)}</pre>")


# --- Resilient Polling Loop ---
def start_polling_resilient():
    while True:
        try:
            bot.infinity_polling(
                skip_pending=True,
                timeout=30,
                long_polling_timeout=25,
                allowed_updates=["message", "callback_query", "chat_member", "chat_join_request"],
            )
        except Exception as exc:
            print(f"[Polling Error] {exc} - retrying in 5s...")
            time.sleep(5)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print(f"Starting {BOT_NAME}...")
    start_polling_resilient()

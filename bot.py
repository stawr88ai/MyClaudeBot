"""Telegram bridge for a Claude Code session.

  python bot.py run                              # polling: incoming messages -> inbox.jsonl
  python bot.py read [--wait SEC]                # print unread messages (and mark them read)
  python bot.py send "text" [--md] [--reply ID] [--suggest CMD]...  # text "-" reads it from stdin
  python bot.py file PATH [--caption T] [--reply ID]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import telebot
from telebot.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardRemove, ReplyParameters
from telebot.util import smart_split

DIR = Path(__file__).resolve().parent
INBOX = DIR / "inbox.jsonl"
OFFSET = DIR / ".read_offset"
DOWNLOADS = DIR / "downloads"


def load_env(path):
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


def read_new():
    data = INBOX.read_text() if INBOX.exists() else ""
    lines = data.splitlines()
    if data and not data.endswith("\n"):
        lines = lines[:-1]  # line still being written by `run`
    seen = int(OFFSET.read_text()) if OFFSET.exists() else 0
    OFFSET.write_text(str(len(lines)))
    return [json.loads(l) for l in lines[seen:]]


def reply_params(msg_id):
    return ReplyParameters(msg_id, allow_sending_without_reply=True) if msg_id else None


def run(bot, chat_id):
    DOWNLOADS.mkdir(exist_ok=True)
    username = bot.get_me().username

    @bot.message_handler(content_types=["text", "document", "photo"])
    def on_message(m):
        # trust boundary: only the owner's chat reaches the session
        if str(m.chat.id) != chat_id:
            bot.reply_to(m, f"Нет доступа. Ваш chat_id: {m.chat.id} — впишите его в CHAT_ID в .env и перезапустите бота.")
            return
        rec = {"id": m.message_id, "date": m.date, "text": strip_mention(m.text or m.caption or "", username)}
        doc = m.document or (m.photo[-1] if m.photo else None)
        if doc:
            name = getattr(doc, "file_name", None) or f"{doc.file_unique_id}.jpg"
            path = DOWNLOADS / f"{m.message_id}_{Path(name).name}"
            path.write_bytes(bot.download_file(bot.get_file(doc.file_id).file_path))
            rec["file"] = str(path)
        with INBOX.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print("received", rec, flush=True)

    print("bot is polling...", flush=True)
    bot.infinity_polling(skip_pending=False)


def keyboard(suggest):
    """Suggested next commands as inline buttons: a tap puts "@bot text" into the input field to edit and send."""
    if not suggest:
        return ReplyKeyboardRemove()  # clears reply keyboards left by the older one-tap buttons
    kb = InlineKeyboardMarkup()
    for text in suggest:
        kb.row(InlineKeyboardButton(text, switch_inline_query_current_chat=text[:256]))  # Telegram's limit
    return kb


def strip_mention(text, username):
    """Drops the "@bot " that an inline suggestion button puts in front of the text."""
    prefix = f"@{username} "
    return text[len(prefix):] if username and text.startswith(prefix) else text


def send_text(bot, chat_id, text, md, reply, suggest=()):
    parts = smart_split(text, 4096)
    for i, part in enumerate(parts):
        markup = keyboard(suggest) if i == len(parts) - 1 else None
        try:
            bot.send_message(chat_id, part, parse_mode="Markdown" if md else None,
                             reply_parameters=reply_params(reply), reply_markup=markup)
        except telebot.apihelper.ApiTelegramException as e:
            if not (md and "can't parse" in str(e)):
                raise
            # bad markdown -> plain text
            bot.send_message(chat_id, part, reply_parameters=reply_params(reply), reply_markup=markup)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    r = sub.add_parser("read")
    r.add_argument("--wait", type=float, default=0, help="seconds to wait for a new message")
    s = sub.add_parser("send")
    s.add_argument("text")
    s.add_argument("--md", action="store_true")
    s.add_argument("--reply", type=int)
    s.add_argument("--suggest", action="append", default=[], help="suggested next command button (repeatable)")
    f = sub.add_parser("file")
    f.add_argument("path")
    f.add_argument("--caption")
    f.add_argument("--reply", type=int)
    a = p.parse_args()

    if a.cmd == "read":
        deadline = time.time() + a.wait
        msgs = read_new()
        while not msgs and time.time() < deadline:
            time.sleep(1)
            msgs = read_new()
        for m in msgs:
            print(f"[{m['id']}] {m['text']}" + (f"  (file: {m['file']})" if "file" in m else ""))
        if not msgs:
            print("(нет новых сообщений)")
        return

    env = load_env(DIR / ".env")
    token, chat_id = env.get("TELEGRAM_BOT_TOKEN"), env.get("CHAT_ID", "")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN не задан в .env")
    bot = telebot.TeleBot(token)
    if a.cmd == "run":
        return run(bot, chat_id)
    if not chat_id:
        sys.exit("CHAT_ID не задан в .env: запустите `run` и напишите боту, он пришлёт ваш chat_id")
    if a.cmd == "send":
        send_text(bot, chat_id, sys.stdin.read() if a.text == "-" else a.text, a.md, a.reply, a.suggest)
    else:
        with open(a.path, "rb") as fh:
            bot.send_document(chat_id, fh, caption=a.caption, reply_parameters=reply_params(a.reply))


if __name__ == "__main__":
    main()

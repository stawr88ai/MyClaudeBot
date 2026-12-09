import json
import tempfile
from pathlib import Path

import bot

tmp = Path(tempfile.mkdtemp())
bot.INBOX, bot.OFFSET = tmp / "inbox.jsonl", tmp / "offset"

env = tmp / ".env"
env.write_text('# c\nTELEGRAM_BOT_TOKEN="123:abc"\nCHAT_ID=42\n')
assert bot.load_env(env) == {"TELEGRAM_BOT_TOKEN": "123:abc", "CHAT_ID": "42"}

assert bot.read_new() == []
bot.INBOX.write_text(json.dumps({"id": 1, "text": "a"}) + "\n" + '{"id": 2, "te')  # 2nd line half-written
assert [m["id"] for m in bot.read_new()] == [1]
with bot.INBOX.open("a") as f:
    f.write('xt": "b"}\n')
assert [m["id"] for m in bot.read_new()] == [2]
assert bot.read_new() == []
kb = json.loads(bot.keyboard(["commit", "run tests"]).to_json())
assert [[b["switch_inline_query_current_chat"] for b in row] for row in kb["inline_keyboard"]] == [["commit"], ["run tests"]]
assert bot.strip_mention("@MyBot commit", "MyBot") == "commit"
assert bot.strip_mention("commit @MyBot ", "MyBot") == "commit @MyBot "
assert json.loads(bot.keyboard([]).to_json()) == {"remove_keyboard": True}
print("ok")

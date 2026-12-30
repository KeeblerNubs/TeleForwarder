"""Telegram folder forwarder.

Double-click this file (Python 3.9 or newer) and leave the window open.
Sign-ins and settings stay on this computer, in the folder .telegram-forwarder
in your home folder. Anyone who copies that folder can read your Telegram:
do not share it.
"""
import asyncio, getpass, json, re, sqlite3, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

CONFIG = json.loads("{}")  # filled in by the control page
HOME = Path.home() / ".telegram-forwarder"
TELEGRAM_SERVICE = 777000  # Telegram's own login codes: never forwarded
PAUSE = 1.5  # seconds between batches, to stay polite to Telegram

try:
    import telethon  # noqa: F401
except ImportError:
    print("First run: installing the Telegram library (Telethon)...")
    if subprocess.call([sys.executable, "-m", "pip", "install", "--user", "telethon>=1.40,<2"]):
        input("Could not install Telethon. Check your internet connection. Press Enter to close.")
        sys.exit(1)
    import importlib, site
    if site.getusersitepackages() not in sys.path:
        sys.path.append(site.getusersitepackages())
    importlib.invalidate_caches()

from telethon import TelegramClient, errors, events
from telethon.tl import types
from telethon.tl.functions import channels, messages


def log(text):
    line = f"{datetime.now():%H:%M:%S}  {text}"
    print(line.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"), flush=True)


# ---------- storage ----------

def open_db(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table if not exists inbox(hub text, folder text, chat integer, primary key(hub, folder));
        create table if not exists queue(id integer primary key, key text unique, account text, chat integer,
            msg integer, hub text, folder text, silent integer, done integer default 0, at real);
    """)
    db.execute("delete from queue where done=1 and at<?", (time.time() - 30 * 86400,))
    db.commit()
    return db


def is_channel_id(chat):
    return chat < -1000000000000


def enqueue(db, account, chat, msg, rule):
    """Save a message before forwarding it, so a crash or restart loses nothing.
    Channel and supergroup messages have one id for everybody, so two accounts in
    the same chat produce one copy. Private chats are numbered per account."""
    who = "" if is_channel_id(chat) else account
    key = f"{who}|{chat}|{msg}|{rule['hub']}|{rule['folder'].lower()}"
    cur = db.execute(
        "insert or ignore into queue(key,account,chat,msg,hub,folder,silent,at) values(?,?,?,?,?,?,?,?)",
        (key, account, chat, msg, rule["hub"], rule["folder"], int(rule.get("silent", False)), time.time()))
    db.commit()
    return cur.rowcount == 1


def next_batch(db, account):
    """The oldest waiting message plus the ones that follow it from the same chat.
    Sending them together keeps photo albums in one piece."""
    rows = db.execute("select id,chat,msg,hub,folder,silent from queue where account=? and done=0 "
                      "order by id limit 100", (account,)).fetchall()
    batch = []
    for row in rows:
        if batch and (row[1], *row[3:]) != (batch[0][1], *batch[0][3:]):
            break
        batch.append(row)
    return batch


# ---------- rules ----------

def kind_of(chat):
    if isinstance(chat, types.User):
        return "bots" if chat.bot else "private"
    if isinstance(chat, types.Channel) and chat.broadcast:
        return "channels"
    return "groups"


def names_of(chat, chat_id):
    names = {str(chat_id)}
    for value in (getattr(chat, "title", None), getattr(chat, "username", None)):
        if value:
            names.add(value.lower())
    for extra in getattr(chat, "usernames", None) or []:
        names.add(extra.username.lower())
    full = " ".join(filter(None, (getattr(chat, "first_name", None), getattr(chat, "last_name", None))))
    if full:
        names.add(full.lower())
    return names


def matches(rule, account, kind, names, text, outgoing):
    clean = lambda items: {re.sub(r"^(https?://)?t\.me/|^@", "", i.strip().lower()) for i in items if i.strip()}
    if account not in rule["from"] or kind not in rule["kinds"]:
        return False
    if outgoing and not rule.get("mine"):
        return False
    only, skip = clean(rule.get("only", [])), clean(rule.get("skip", []))
    if (only and not only & names) or skip & names:
        return False
    words = [w.strip().lower() for w in rule.get("words", []) if w.strip()]
    return not words or any(w in (text or "").lower() for w in words)


# ---------- folders ----------

def folder_title(f):
    title = getattr(f, "title", "")
    return (title if isinstance(title, str) else title.text).strip()


async def put_in_folder(client, name, peer):
    result = await client(messages.GetDialogFiltersRequest())
    folders = [f for f in getattr(result, "filters", result) if hasattr(f, "include_peers")]
    found = next((f for f in folders if folder_title(f).lower() == name.lower()), None)
    if found:
        if any(getattr(p, "channel_id", None) == peer.channel_id for p in [*found.pinned_peers, *found.include_peers]):
            return
        found.include_peers.append(peer)
    else:
        used = {f.id for f in folders}
        found = types.DialogFilter(
            id=next(i for i in range(2, 256) if i not in used),
            title=types.TextWithEntities(name, []), pinned_peers=[], include_peers=[peer], exclude_peers=[])
    await client(messages.UpdateDialogFilterRequest(id=found.id, filter=found))


async def reachable(client, chat):
    try:
        entity = await client.get_entity(types.PeerChannel(chat))
        return entity if isinstance(entity, types.Channel) and not entity.left else None
    except (ValueError, errors.ChannelPrivateError, errors.ChannelInvalidError):
        return None


async def ensure_inbox(db, clients, hub, folder, senders):
    """A Telegram folder is only a view of chats, so messages need a chat inside it.
    This makes one private group per folder and lets the other accounts post there."""
    owner = clients[hub]
    row = db.execute("select chat from inbox where hub=? and folder=?", (hub, folder.lower())).fetchone()
    entity = await reachable(owner, row[0]) if row else None
    if not entity:
        made = await owner(channels.CreateChannelRequest(
            title=f"{folder} inbox", about="Messages collected by your folder forwarder.", megagroup=True))
        entity = made.chats[0]
        db.execute("insert or replace into inbox values(?,?,?)", (hub, folder.lower(), entity.id))
        db.commit()
    await put_in_folder(owner, folder, await owner.get_input_entity(entity))
    for account in senders:
        if account == hub or await reachable(clients[account], entity.id):
            continue
        invite = await owner(messages.ExportChatInviteRequest(
            peer=entity, usage_limit=1, expire_date=datetime.now(timezone.utc) + timedelta(hours=1)))
        try:
            await clients[account](messages.ImportChatInviteRequest(invite.link.rsplit("/", 1)[-1].lstrip("+")))
        except errors.UserAlreadyParticipantError:
            await clients[account].get_dialogs()
    return entity.id


# ---------- forwarding ----------

async def send(client, inbox, batch, name):
    """Returns once every message in the batch is forwarded or known to be impossible."""
    source, ids = batch[0][1], sorted(row[2] for row in batch)
    while True:
        try:
            await client.forward_messages(types.PeerChannel(inbox), ids, from_peer=source, silent=bool(batch[0][5]))
            log(f"{name}: forwarded {len(ids)} to {batch[0][4]}")
            return
        except errors.FloodWaitError as e:
            log(f"{name}: Telegram asked for a pause of {e.seconds} s. Nothing is lost, waiting.")
            await asyncio.sleep(e.seconds + 1)
        except errors.SlowModeWaitError as e:
            await asyncio.sleep(e.seconds + 1)
        except errors.ChatForwardsRestrictedError:
            log(f"{name}: skipped {len(ids)}, that chat does not allow forwarding")
            return
        except (ConnectionError, asyncio.TimeoutError, errors.ServerError):
            await asyncio.sleep(10)
        except errors.PeerFloodError:
            log(f"{name}: Telegram has limited this account. Message @SpamBot to see why. Trying again in an hour.")
            await asyncio.sleep(3600)
        except (errors.RPCError, ValueError) as e:
            if len(batch) > 1:  # one bad message must not block the rest
                for row in batch:
                    await send(client, inbox, [row], name)
            else:
                log(f"{name}: skipped one message ({e})")
            return


async def worker(db, client, account, inboxes, name):
    while True:
        if not next_batch(db, account):
            await asyncio.sleep(1)
            continue
        await asyncio.sleep(PAUSE)  # lets the rest of an album arrive
        batch = next_batch(db, account)
        inbox = inboxes.get((batch[0][3], batch[0][4].lower()))
        if inbox:
            await send(client, inbox, batch, name)
        db.executemany("update queue set done=1 where id=?", [(row[0],) for row in batch])
        db.commit()


def listen(db, client, account, people, rules, inboxes, ready):
    """Attached before connecting, so messages missed while the program was closed
    are held until setup is done rather than lost."""
    async def on_message(event):
        await ready.wait()
        chat_id = event.chat_id
        if chat_id in (None, people[account].id, TELEGRAM_SERVICE):
            return
        if is_channel_id(chat_id) and -chat_id - 1000000000000 in inboxes.values():
            return  # never forward the forwarder's own groups
        chat = await event.get_chat()
        kind, names = kind_of(chat), names_of(chat, chat_id)
        for rule in rules:
            if matches(rule, account, kind, names, event.raw_text, event.out):
                enqueue(db, account, chat_id, event.id, rule)
    client.add_event_handler(on_message, events.NewMessage())


# ---------- start ----------

def ask_setup():
    """Two plain questions in place of a settings file."""
    print("\nQuick setup\n")
    while True:
        count = input("How many Telegram accounts do you want to forward from? ").strip()
        if count.isdigit() and 1 <= int(count) <= 50:
            break
        print("Type a number, like 3.")
    while True:
        folder = input("Name of the folder to collect messages in (Enter for 'All inbox'): ").strip() or "All inbox"
        if len(folder) <= 12:
            break
        print("Telegram allows 12 characters at most. Try a shorter name.")
    ids = [f"a{n}" for n in range(1, int(count) + 1)]
    print("\nThe folder will be in Account 1, so sign in first to the account you read on.")
    return {
        "accounts": [{"id": a, "name": f"Account {a[1:]}"} for a in ids],
        "rules": [{"on": True, "from": ids, "kinds": ["private", "groups", "channels", "bots"], "hub": "a1",
                   "folder": folder, "only": [], "skip": [], "words": [], "mine": False, "silent": False}]}


def load_config(change=False):
    path = HOME / "config.json"
    if path.exists() and not change:
        return json.loads(path.read_text(encoding="utf-8"))
    HOME.mkdir(mode=0o700, exist_ok=True)
    config = ask_setup()
    path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return config


def api_keys():
    path = HOME / "api.json"
    if path.exists():
        return json.loads(path.read_text())
    print("\nTelegram needs an app key. Open https://my.telegram.org, sign in,")
    print("choose 'API development tools', create an app and copy the two values.\n")
    while True:
        api_id = input("App api_id (a number): ").strip()
        api_hash = input("App api_hash: ").strip()
        if api_id.isdigit() and re.fullmatch(r"[0-9a-fA-F]{32}", api_hash):
            break
        print("Those do not look right. The id is a number and the hash has 32 characters.\n")
    keys = {"id": int(api_id), "hash": api_hash}
    path.write_text(json.dumps(keys))
    return keys


async def main():
    rules = [r for r in CONFIG.get("rules", []) if r.get("on", True)]
    names = {a["id"]: a["name"] for a in CONFIG.get("accounts", [])}
    needed = [a for a in names if any(a in r["from"] or a == r["hub"] for r in rules)]
    if not needed:
        log("No active rules found. Run the setup again, or download this file again from the control page.")
        return
    HOME.mkdir(mode=0o700, exist_ok=True)
    keys, db = api_keys(), open_db(HOME / "forwarder.db")
    clients, people, inboxes, ready = {}, {}, {}, asyncio.Event()
    for account in needed:
        client = TelegramClient(str(HOME / re.sub(r"\W", "", account)), keys["id"], keys["hash"],
                                connection_retries=None, catch_up=True, flood_sleep_threshold=20)
        listen(db, client, account, people, rules, inboxes, ready)
        label = names[account]
        await client.connect()
        if not await client.is_user_authorized():
            print(f"\nSign in to the account you named '{label}'.")
            await client.start(phone=lambda: input("Phone number with country code: "),
                               password=lambda: getpass.getpass("Two-step password (hidden as you type): "))
        me = await client.get_me()
        twin = next((names[a] for a, p in people.items() if p.id == me.id), None)
        if twin:
            await client.log_out()
            log(f"'{label}' and '{twin}' are the same Telegram account. Start again and sign in to a different one.")
            return
        clients[account], people[account] = client, me
        log(f"{label}: signed in as {me.first_name}")
    for hub, folder in dict.fromkeys((r["hub"], r["folder"]) for r in rules):
        senders = dict.fromkeys(a for r in rules if (r["hub"], r["folder"].lower()) == (hub, folder.lower()) for a in r["from"])
        inboxes[hub, folder.lower()] = await ensure_inbox(db, clients, hub, folder, senders)
        log(f"Folder '{folder}' is ready in {names[hub]}")
    jobs = []
    for account, client in clients.items():
        jobs.append(asyncio.create_task(worker(db, client, account, inboxes, names[account])))
        jobs.append(asyncio.create_task(client.run_until_disconnected()))
    ready.set()
    log("Running. New messages are forwarded while this window is open. Press Ctrl+C to stop.")
    await asyncio.gather(*jobs)


if __name__ == "__main__":
    try:
        CONFIG = CONFIG or load_config("--setup" in sys.argv)
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)
    except Exception as e:
        print(f"\nSomething went wrong: {type(e).__name__}: {e}")
    input("Press Enter to close.")

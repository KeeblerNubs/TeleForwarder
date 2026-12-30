# Telegram folder forwarder

Forwards new messages from any number of your own Telegram accounts into the Telegram folders you choose.

Telegram folders only group chats and can't receive messages. For each folder, the program creates a private group called "(folder) inbox", puts it in the folder and forwards into it. Your other sending accounts join that group.

## Start (Windows)

1. Install [Python](https://www.python.org/downloads/) and tick "Add python.exe to PATH".
2. Get a Telegram app key: sign in at <https://my.telegram.org>, choose "API development tools" and create an app. One key covers all your accounts.
3. Double-click **START.bat** and answer the questions. It asks how many accounts you have and what to call the folder, then signs you in to each one.

Leave the window open while you want messages forwarded. Next time, just double-click **START.bat**. To add accounts or change the folder, close it and double-click **CHANGE SETUP.bat**.

On Mac or Linux, run `python3 telegram_forwarder.py`, and add `--setup` to change the setup.

## Optional: control page

Use this only if you want several folders or filters. `index.html` lets you edit accounts and rules in a browser, then downloads a copy of the program with your rules inside. Browsers block it when opened directly from disk, so serve it:

```
python -m http.server
```

Then open <http://localhost:8000>. It also works on a static host such as GitHub Pages or Cloudflare Pages. Rules are kept in your browser. The page never asks for phone numbers, codes or keys.

## Limits

- It can't forward secret chats, chats that block forwarding, or messages from before the first run.
- Telegram's own login-code messages are never forwarded.
- Edits and deletions are not copied over.
- Telegram can slow down or restrict accounts that forward a lot. Start with a few quiet chats.

## Privacy

Sign-ins and the app key are stored in `.telegram-forwarder` in your home folder, outside this repository. Anyone with that folder can read your Telegram, so never share or commit it. Don't commit a program downloaded from the control page either, since it contains your account and chat names. To disconnect an account, open Telegram, Settings, Devices.

## Tests

```
python tests/test_forwarder.py
```

The tests use a stand-in for Telegram, so they need no account.

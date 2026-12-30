# Telegram folder forwarder

Forwards new messages from any number of your own Telegram accounts into the Telegram folders you choose.

Telegram folders only group chats and can't receive messages. For each folder, the program creates a private group called "(folder) inbox", puts it in the folder and forwards into it. Your other sending accounts join that group.

## Set up

You need Python 3.9 or newer, and a Telegram app key: sign in at <https://my.telegram.org>, choose "API development tools" and create an app. One key covers all your accounts.

```
pip install -r requirements.txt
```

Copy `config.example.json` to `config.json`, edit it, then run:

```
python telegram_forwarder.py
```

The first run asks for the app key, then a phone number and login code for each account. Forwarding runs while the window is open.

## Control page

`index.html` lets you edit accounts and rules in a browser, then downloads a copy of the program with your rules inside. Browsers block it when opened directly from disk, so serve it:

```
python -m http.server
```

Then open <http://localhost:8000>. It also works on a static host such as GitHub Pages or Cloudflare Pages. Rules are kept in your browser. The page never asks for phone numbers, codes or keys.

## Rules

| Setting | Meaning |
| --- | --- |
| `from` | Ids of the accounts to forward from |
| `kinds` | Any of `private`, `groups`, `channels`, `bots` |
| `hub` | Id of the account that holds the folder |
| `folder` | Folder name, up to 12 characters. Created if missing |
| `only`, `skip` | Chat names or @usernames to include or leave out |
| `words` | Forward only messages containing one of these |
| `mine` | Also forward messages you send |
| `silent` | Forward without a notification sound |
| `on` | Set to `false` to pause the rule |

Keep an account's `id` the same after signing in, because its sign-in is stored under that id.

## Limits

- It can't forward secret chats, chats that block forwarding, or messages from before the first run.
- Telegram's own login-code messages are never forwarded.
- Edits and deletions are not copied over.
- Telegram can slow down or restrict accounts that forward a lot. Start with a few quiet chats.

## Privacy

Sign-ins and the app key are stored in `.telegram-forwarder` in your home folder, outside this repository. Anyone with that folder can read your Telegram, so never share or commit it. Don't commit `config.json` or a program downloaded from the control page either, since both contain your account and chat names. To disconnect an account, open Telegram, Settings, Devices.

## Tests

```
python tests/test_forwarder.py
```

The tests use a stand-in for Telegram, so they need no account.

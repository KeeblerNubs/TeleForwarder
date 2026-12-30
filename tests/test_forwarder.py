"""Runs the forwarder against a stand-in Telegram client: python tests/test_forwarder.py"""
import asyncio, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import telegram_forwarder as E
from telethon import errors
from telethon.tl import types, functions
E.PAUSE = 0
R = dict(**{"from": ["a", "b"]}, kinds=["private", "groups"], hub="a", folder="Work", only=[], skip=["@spam"], words=[], mine=False)
m = E.matches
assert m(R, "a", "groups", {"team"}, "hi", False)
assert not m(R, "a", "channels", {"x"}, "hi", False)
assert not m(R, "a", "groups", {"spam"}, "hi", False)
assert not m(R, "a", "groups", {"t"}, "hi", True)
assert not m(R, "c", "groups", {"t"}, "hi", False)
assert m({**R, "only": ["https://t.me/Team"]}, "a", "groups", {"team"}, "", False)
assert not m({**R, "words": ["invoice"]}, "a", "groups", {"t"}, None, False)
db = E.open_db(tempfile.mktemp())
C = -1000000000555
assert E.enqueue(db, "a", C, 1, R) and not E.enqueue(db, "b", C, 1, R)       # shared chat: one copy
assert E.enqueue(db, "a", 77, 1, R) and E.enqueue(db, "b", 77, 1, R)         # DMs: per account
E.enqueue(db, "a", 77, 2, R)
assert [r[2] for r in E.next_batch(db, "a")] == [1]
class Client:
    def __init__(s, fail=()): s.sent=[]; s.fail=list(fail); s.calls=[]; s.filters=[]; s.member=False
    async def forward_messages(s, to, ids, from_peer, silent):
        if s.fail:
            f=s.fail.pop(0)
            if f: raise f
        s.sent.append((from_peer, ids))
    async def get_entity(s, p):
        if not s.member: raise ValueError
        return types.Channel(id=p.channel_id,title="x",photo=None,date=None,megagroup=True)
    async def get_input_entity(s, e): return types.InputPeerChannel(e.id, 9)
    async def __call__(s, r):
        s.calls.append(type(r).__name__); bytes(r) if 'Update' in type(r).__name__ else None
        n=type(r).__name__
        if n=="CreateChannelRequest":
            s.member=True
            return type("U",(),{"chats":[types.Channel(id=42,title="x",photo=None,date=None)]})
        if n=="GetDialogFiltersRequest": return types.messages.DialogFilters([types.DialogFilterDefault(), *s.filters])
        if n=="UpdateDialogFilterRequest":
            s.filters=[f for f in s.filters if f.id!=r.id]+[r.filter]
        if n=="ExportChatInviteRequest": return type("I",(),{"link":"https://t.me/+AbC-_"})
        if n=="ImportChatInviteRequest": assert r.hash=="AbC-_"; s.member=True
async def go():
    a, b = Client(), Client()
    for _ in range(2):
        assert await E.ensure_inbox(db, {"a": a, "b": b}, "a", "Work", ["a", "b"]) == 42
    assert a.calls.count("CreateChannelRequest")==1 and a.calls.count("UpdateDialogFilterRequest")==1 and b.calls==["ImportChatInviteRequest"]
    assert E.folder_title(a.filters[0])=="Work" and a.filters[0].id==2
    t = asyncio.create_task(E.worker(db, a, "a", {("a","work"):42}, "A")); await asyncio.sleep(.3); t.cancel()
    assert a.sent==[(C,[1]),(77,[1,2])], a.sent
    row=lambda i:(i,77,i,"a","Work",0)
    x=Client([errors.FloodWaitError(None,0)]); await E.send(x,42,[row(1)],"A"); assert x.sent==[(77,[1])]
    x=Client([errors.ChatForwardsRestrictedError(None)]); await E.send(x,42,[row(1)],"A"); assert not x.sent
    x=Client([errors.MessageIdInvalidError(None),None,errors.MessageIdInvalidError(None)]); await E.send(x,42,[row(1),row(2),row(3)],"A"); assert x.sent==[(77,[1]),(77,[3])]
    got=[]
    class L:
        def add_event_handler(s,f,e): s.f=f
    c=L(); d=E.open_db(tempfile.mktemp()); E.listen(d,c,"a",{"a":types.User(id=5)},[R],{("a","work"):42},(lambda e:(e.set(),e)[1])(asyncio.Event()))
    def ev(cid,chat):
        class Ev: chat_id=cid; id=3; raw_text="x"; out=False
        async def g(self): return chat
        Ev.get_chat=g; return Ev()
    u=types.User(id=8,first_name="Al")
    for e in (ev(777000,u),ev(5,u),ev(-1000000000042,u),ev(8,u)): await c.f(e)
    assert d.execute("select chat from queue").fetchall()==[(8,)]
def test_forwarding():
    asyncio.run(go())


if __name__ == "__main__":
    test_forwarding()
    print("ok")

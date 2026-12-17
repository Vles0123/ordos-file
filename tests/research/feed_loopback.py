"""Run the example push client twice against a fresh, disposable local application."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile

import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


async def check(work: Path):
    for name in list(os.environ):
        if name.startswith(("NEXUS_","OPENAI_","FEISHU_","OLLAMA_")):
            os.environ.pop(name,None)
    os.environ.update(NEXUS_MAIL_MODE="local",NEXUS_AI_ENABLED="0",NEXUS_DEMO="1",
                      NEXUS_DATA_DIR=str(work),NEXUS_ALLOWED_HOSTS="127.0.0.1",
                      NEXUS_RESOURCE_FEED_SECRET=secrets.token_hex(32))
    from server.main import create_app
    from server.store import transaction, verify_audit
    app = create_app(work)
    cfg = app.state.cfg
    assert cfg.data==work and cfg.demo and not cfg.ai_enabled and cfg.mail_mode=="local"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        sock.listen()
        port = sock.getsockname()[1]
        srv = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port,log_level="error",
                                            access_log=False,proxy_headers=False))
        task = asyncio.create_task(srv.serve(sockets=[sock]))
        try:
            for _ in range(400):
                if srv.started or task.done():
                    break
                await asyncio.sleep(.05)
            assert srv.started and not task.done()

            def run(script, *args):
                path = ROOT/"connectors"/"resources"
                result = subprocess.run(
                    [sys.executable,"-I","-B",str(path/script),str(path/"example.json"),*args],
                    cwd=work,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=20,text=True)
                assert result.returncode==0, result.stderr
                return result.stdout

            for args,expected in [
                    ([],"未发送"),(["--send","--port",str(port)],"新增 2 条"),
                    (["--send","--port",str(port)],"跳过相同内容 2 条")]:
                message = await asyncio.to_thread(run,"push.py",*args)
                assert expected in message and os.environ["NEXUS_RESOURCE_FEED_SECRET"] not in message
                print(message.strip())
            with transaction(cfg.db,write=False) as db:
                entries=list(db.execute("SELECT * FROM resources WHERE source LIKE '本机接入%'"))
                assert len(entries)==2 and all(e["visibility"]=="managers" for e in entries)
                assert db.execute("SELECT count(*) FROM sessions").fetchone()[0]==0
                assert verify_audit(db)["ok"]
                assert db.execute("SELECT count(*) FROM audit WHERE action='本机接入机会资料'").fetchone()[0]==2
            print("PASS · private signed ingestion on loopback with no browser session")
        finally:
            srv.should_exit=True
            await asyncio.wait_for(task,timeout=12)


if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="nexus-feed-") as temp:
        asyncio.run(check(Path(temp).resolve()))

import os
import sys
import tempfile
import threading
from datetime import timedelta

import uvicorn

port = int(sys.argv[1])
os.environ |= {
    "OPENAI_API_KEY": "sk-test-key-that-must-never-leak",
    "OPENAI_BASE_URL": f"http://127.0.0.1:{port + 1}/v1",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL")
    or f"sqlite:///{tempfile.mkdtemp(prefix='groundplan-')}/test.db",
    "LANGFUSE_PUBLIC_KEY": "",
    "DAILY_LIMIT_USD": os.environ.get("DAILY_LIMIT_USD", "1000"),
}
from sqlalchemy.orm import Session

from groundplan import db, people

if "--empty" not in sys.argv:
    people.save("tester", "four random words here")
    with Session(db.engine) as session:
        session.add(db.Login(token=people._digest("tester"), person_id=1, until=db.now() + timedelta(days=1)))
        session.commit()
fake = uvicorn.Server(uvicorn.Config("tests.fake_openai:app", port=port + 1, log_level="warning"))
threading.Thread(target=fake.run, daemon=True).start()
print(f"Open http://127.0.0.1:{port} and sign in as tester, with the password: four random words here", flush=True)
uvicorn.run("groundplan.app:app", port=port, log_level="warning")

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

if __name__=="__main__":
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    from obra.api import crear_app
    uvicorn.run(crear_app(),host="127.0.0.1",port=int(os.getenv("TESTIGO_PUERTO","8765")),ws="none",access_log=False)

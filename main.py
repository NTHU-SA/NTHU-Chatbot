import os
import sys
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

SRC_DIR = str(Path(__file__).resolve().parent / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)
    pythonpath = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = f"{SRC_DIR}{os.pathsep}{pythonpath}" if pythonpath else SRC_DIR

from chatbot.log import logger  # noqa: E402

load_dotenv()

if __name__ == "__main__":
    if os.getenv("DEV_MODE") == "True":
        logger.info("🚀 Running in Development mode")
        os.environ["LOGURU_LEVEL"] = "DEBUG"
        uvicorn.run(
            "chatbot.app:create_app",
            factory=True,
            host="0.0.0.0",
            port=int(os.getenv("PORT") or 5000),
            log_config=None,
            log_level=None,
            reload=True,  # reload the server every time code changes
            proxy_headers=True,
            forwarded_allow_ips="*",
        )
    else:
        logger.info("🚀 Running in Production mode")
        os.environ["LOGURU_LEVEL"] = "ERROR"
        uvicorn.run(
            "chatbot.app:create_app",
            factory=True,
            host="0.0.0.0",
            port=int(os.getenv("PORT") or 5000),
            log_config=None,
            log_level=None,
            proxy_headers=True,  # Cloud Run 前端代理的 X-Forwarded-* 標頭
            forwarded_allow_ips="*",
        )

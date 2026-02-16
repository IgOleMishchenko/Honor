"""
Main entry point for AAMA (Atomic Accreditation Monitor Assistant)
"""

import uvicorn
from .api.main import app
from .config.settings import settings

if __name__ == "__main__":
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower()
    )
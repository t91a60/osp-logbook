"""WSGI entrypoint for Gunicorn.

Importing ``app`` must stay side-effect free, so the application is built here,
once per worker process, instead of at module import time.
"""

from app import create_app

app = create_app()

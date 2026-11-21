import os

workers = int(os.environ.get("GUNICORN_WORKERS", 2))
worker_class = os.environ.get("GUNICORN_WORKER_CLASS", "gthread")
threads = max(1, int(os.environ.get("GUNICORN_THREADS", 2))) if worker_class == "gthread" else 1
timeout = int(os.environ.get("GUNICORN_TIMEOUT", 60))
bind = f"0.0.0.0:{os.environ.get('PORT', '5000')}"
keepalive = 5
max_requests = int(os.environ.get("GUNICORN_MAX_REQUESTS", 1000))
max_requests_jitter = int(os.environ.get("GUNICORN_MAX_REQUESTS_JITTER", 100))
preload_app = False
accesslog = "-"
errorlog = "-"
loglevel = "info"

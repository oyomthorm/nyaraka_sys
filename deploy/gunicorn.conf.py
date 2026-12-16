import multiprocessing
import os

bind = "0.0.0.0:5000"
workers = int(os.environ.get("NYARAKA_WORKERS", "4"))
threads = int(os.environ.get("NYARAKA_THREADS", "2"))
timeout = 60
graceful_timeout = 30
keepalive = 5
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("NYARAKA_LOG_LEVEL", "info")
preload_app = False

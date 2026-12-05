"""Worker de RQ. Solo hace falta si VAYL_QUEUE=rq."""

from __future__ import annotations

import logging

from app.log import setup
from app.settings import redis_url

log = logging.getLogger("vayl.worker")


def main() -> None:
    setup()
    url = redis_url()
    if not url:
        raise SystemExit("El worker necesita REDIS_URL.")
    from redis import Redis
    from rq import Queue, Worker

    conn = Redis.from_url(url)
    log.info("worker escuchando la cola vayl")
    Worker([Queue("vayl", connection=conn)], connection=conn).work(with_scheduler=False)


if __name__ == "__main__":
    main()

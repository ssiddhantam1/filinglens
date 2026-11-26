# Ingestion runs as a FastAPI background task tracked in a jobs table

We do not use Celery or Redis. With one user and free-tier rate limits, a queue and broker add services to run without adding throughput. The jobs table holds status so the UI can follow progress. Revisit if ingestion must survive process restarts unattended or run on more than one machine.

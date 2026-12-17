from apscheduler.schedulers.background import BackgroundScheduler

_scheduler = BackgroundScheduler(timezone="UTC")


def start():
    _scheduler.start()


def schedule_at(job_id, run_at, fn, *args):
    _scheduler.add_job(fn, "date", run_date=run_at, args=list(args),
                       id=job_id, replace_existing=True)


def cancel(job_id):
    try:
        _scheduler.remove_job(job_id)
    except Exception:  # noqa: BLE001
        pass

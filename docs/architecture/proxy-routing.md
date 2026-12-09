# Download routing and paid proxy accounting (`cloud/proxy_ledger.py`)

> **Status: the link (YouTube/URL) download feature is removed.** This page used
> to document yt-dlp client selection, cookie handling, static → per-GB proxy
> order, PO tokens and `DOWNLOAD_SKIP_STATICS`. Those modules and behaviours are
> gone (`yt_clients.py`, `quality_probe.py`, the download planner). What is left
> is the **accounting side**, kept so historical rows stay meaningful and so a
> future ingest path can reuse the budget:

- `cloud/proxy_ledger.py` still records `proxy_usage` rows and enforces
  `PAID_PROXY_DAILY_MB` (default 500 MB/UTC day) for anything that does send
  paid-proxy bytes. `record_download(job_id, route, source_url)` is called at job
  end with `source_url=None` (there is no download source any more).
- `cloud/metering.pop_paid_probe_events()` remains as an empty list + drain:
  the URL duration probe that used to append to it is gone; `app.py` still
  drains after the file ffprobe so the API shape is unchanged.
- Do not keep `PROXY_URL` in a local `.env`: any local traffic that hits it
  would bill the per-GB proxy.

## Ledger and alerts

If a future ingest path emits `PROXY_ROUTE=<json>` (winner label, paid bytes,
free-attempt errors), `app.py` persists it as a `proxy_usage` row at job end and
alerts when the paid proxy carried bytes (`cloud/alerts.py`, one message per
5 min). The table, not an in-memory counter or the rotating container log, is
what answers "what did this day cost".

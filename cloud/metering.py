"""Minute metering: quota reservation, commit and release — atomic and restart-safe.

Accounting model (all serialized by a per-user ``SELECT ... FOR UPDATE`` lock):

* A subscription grants ``minutes_per_period`` for the window
  ``[current_period_start, current_period_end)``. Usage against the plan is the
  sum of ledger rows tagged with the current ``period_end`` and status
  reserved|committed. Rows from previous periods carry a different ``period_end``
  and stop counting automatically → renewal needs no cron.
* Top-ups form a FIFO pool (``minutes_total - minutes_consumed``) that persists
  across periods and survives cancellation.
* A reservation consumes IMMEDIATELY (not at commit): plan first, then top-ups
  FIFO. Because the whole split happens while holding the user lock, concurrent
  reservations can never oversell. ``commit`` just flips the row to committed;
  ``release`` refunds the exact top-up allocation recorded on the row.

Probing input duration (ffprobe on the local file) lives here too.
"""
import asyncio
import json
import math
import os
from urllib.parse import urlparse
import random
import subprocess
from datetime import datetime, timezone, timedelta
from decimal import Decimal

from sqlalchemy import select, update, func, and_

from . import config, database
from .models import User, Subscription, CreditTopup, UsageLedger, FirstVideoGrant


SWEEP_INTERVAL_SECONDS = 15 * 60
STUCK_RESERVATION_HOURS = 3


class QuotaExceeded(Exception):
    def __init__(self, remaining: float, required: float):
        self.remaining = remaining
        self.required = required
        super().__init__(f"Quota exceeded: need {required} min, {remaining} remaining")


def _now():
    return datetime.now(timezone.utc)


def _D(x) -> Decimal:
    return Decimal(str(x))


# --------------------------------------------------------------------------- #
# Duration probing
# --------------------------------------------------------------------------- #
def probe_file_minutes(path: str) -> float:
    """Return the media duration in minutes via ffprobe. Raises on failure."""
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        stderr=subprocess.STDOUT,
    )
    seconds = float(out.decode().strip())
    return seconds / 60.0


# Errors on a free (static) route that a different IP could fix. Only these
# justify spending the per-GB proxy on the same URL; a private, removed or
# members-only video fails the same on every IP, and a live stream has no
# duration anywhere. Before this list every one of those went to the paid
# proxy twice (both extractors), ~1.7 MB a time — the "1.76 MB, 2 requests"
# rows that filled the DataImpulse panel on 31-aug-2026.
# Paid-probe events queued for app.py's proxy ledger. The URL duration probe
# that used to append them is gone (link download feature removed), so this
# list stays empty; the drain API remains for proxy_ledger compatibility.
_paid_probe_events: list = []


def pop_paid_probe_events() -> list:
    out, _paid_probe_events[:] = _paid_probe_events, []
    return out


async def _subscription_row(session, user_id):
    """The user's subscription row whatever its status (None if never subscribed).

    Distinct from ``_active_subscription``: a row in a state that grants no
    minutes (past_due, incomplete, ...) still has to be visible to the UI, or a
    customer whose card failed silently reads as a plain free account with no
    way to fix it. Entitlement decisions must use ``_active_subscription``.
    """
    return (await session.execute(
        select(Subscription).where(Subscription.user_id == user_id)
    )).scalar_one_or_none()


def _entitles(row) -> bool:
    """True if this subscription row grants plan minutes right now."""
    return bool(row and row.status in ("active", "trialing")
                and row.current_period_end > _now())


async def _active_subscription(session, user_id):
    row = await _subscription_row(session, user_id)
    return row if _entitles(row) else None


def free_plan_eligible(user) -> bool:
    """True if this ``User`` row qualifies for the free monthly allowance.

    Google accounts always qualify. Email (magic-link) accounts qualify too,
    as long as the address isn't a disposable/temp-mail domain — sign-up already
    blocks those (cloud/email_policy), and this is the defense-in-depth check so
    an old disposable account can't slip through. FREE_PLAN_MINUTES = 0 disables
    the free plan entirely.
    """
    if user is None or config.FREE_PLAN_MINUTES <= 0:
        return False
    # Denied accounts (re-registered after an erasure, temp-mail MX): no free
    # minutes whatever the sign-in method. getattr: test doubles and rows
    # loaded before the column existed.
    if getattr(user, "free_plan_denied", None):
        return False
    if user.google_sub:
        return True
    # Email account: eligible unless the domain is disposable.
    from . import email_policy
    return not email_policy.is_disposable(user.email or "")


def free_period_end(now: datetime | None = None) -> datetime:
    """First instant of the next UTC calendar month.

    Free-plan ledger rows are tagged with this synthetic ``period_end`` so the
    existing period accounting resets them monthly with no cron, exactly like
    Stripe periods. A real subscription's ``current_period_end`` is anchored to
    the checkout instant, so it can only collide with this value if it lands on
    a month start to the second — accepted as negligible.
    """
    now = now or _now()
    if now.month == 12:
        return datetime(now.year + 1, 1, 1, tzinfo=timezone.utc)
    return datetime(now.year, now.month + 1, 1, tzinfo=timezone.utc)


async def is_free_user(session, user_id) -> bool:
    """User currently on the free tier (no active/trialing sub).

    Used by the retention sweeps: an account whose free minutes were withdrawn
    (``free_plan_denied``) still keeps its library on the free 7-day expiry,
    not forever.
    """
    if await _active_subscription(session, user_id):
        return False
    user = await session.get(User, user_id)
    if user is not None and getattr(user, "free_plan_denied", None):
        return True
    return free_plan_eligible(user)


async def _plan_used_this_period(session, user_id, period_end) -> Decimal:
    total = (await session.execute(
        select(func.coalesce(func.sum(UsageLedger.minutes_from_plan), 0)).where(and_(
            UsageLedger.user_id == user_id,
            UsageLedger.period_end == period_end,
            UsageLedger.status.in_(("reserved", "committed")),
        ))
    )).scalar_one()
    return _D(total)


async def has_processed_before(user_id) -> bool:
    """True once the account has any live (reserved/committed) process job.

    Released reservations (a job that failed or never started) don't count, so
    a first video that errors out keeps the first-video grant for the retry.
    """
    async with database.session() as session:
        row = (await session.execute(
            select(UsageLedger.id).where(and_(
                UsageLedger.user_id == user_id,
                UsageLedger.job_type == "process",
                UsageLedger.status.in_(("reserved", "committed")),
            )).limit(1)
        )).first()
    return row is not None


def ip_fingerprint(ip) -> str:
    """HMAC of a client IP (keyed on the app secret), or "" when unknown."""
    import hashlib
    import hmac
    if not ip or ip == "unknown":
        return ""
    key = (config.settings.jwt_secret or "openshorts").encode()
    return hmac.new(key, f"ip:{ip}".encode(), hashlib.sha256).hexdigest()


async def ip_had_first_video(ip_hash: str) -> bool:
    """True when this network already got a live first-video grant inside
    ``FIRST_VIDEO_IP_WINDOW_DAYS``."""
    if not ip_hash:
        return False
    since = _now() - timedelta(days=config.FIRST_VIDEO_IP_WINDOW_DAYS)
    async with database.session() as session:
        row = (await session.execute(
            select(FirstVideoGrant.id)
            .join(UsageLedger, UsageLedger.job_id == FirstVideoGrant.job_id)
            .where(and_(
                FirstVideoGrant.ip_hash == ip_hash,
                FirstVideoGrant.created_at >= since,
                UsageLedger.status.in_(("reserved", "committed")),
            )).limit(1)
        )).first()
    return row is not None


async def record_first_video(ip_hash: str, job_id: str):
    """Remember a first-video grant for this network; prune expired rows."""
    if not ip_hash:
        return
    from sqlalchemy import delete
    since = _now() - timedelta(days=config.FIRST_VIDEO_IP_WINDOW_DAYS)
    async with database.session() as session:
        async with session.begin():
            await session.execute(delete(FirstVideoGrant).where(FirstVideoGrant.created_at < since))
            session.add(FirstVideoGrant(ip_hash=ip_hash, job_id=job_id))


async def _topups_fifo(session, user_id):
    return list((await session.execute(
        select(CreditTopup).where(CreditTopup.user_id == user_id)
        .order_by(CreditTopup.created_at.asc())
    )).scalars())


async def _balance(session, user_id, user=None):
    """Return a dict of the user's current minute balance (read-only).

    ``user`` may be a pre-fetched ``User`` row to save a lookup; it is only
    consulted on the subscription-less path (free-plan eligibility).
    """
    sub_row = await _subscription_row(session, user_id)
    sub = sub_row if _entitles(sub_row) else None
    if sub:
        plan_name = sub.plan
        plan_allowance = _D(sub.minutes_per_period)
        # During the trial, cap the allowance so a cancel-before-charge account
        # can't burn a whole plan's worth of managed minutes. Kept for
        # grandfathered 'trialing' subscriptions.
        if sub.status == "trialing":
            plan_allowance = min(plan_allowance, _D(config.TRIAL_MINUTE_CAP))
        period_end = sub.current_period_end
        plan_used = await _plan_used_this_period(session, user_id, period_end)
    else:
        if user is None:
            user = await session.get(User, user_id)
        if free_plan_eligible(user):
            plan_name = "free"
            plan_allowance = _D(config.FREE_PLAN_MINUTES)
            period_end = free_period_end()
            plan_used = await _plan_used_this_period(session, user_id, period_end)
        else:
            plan_name = None
            plan_allowance = _D(0)
            period_end = None
            plan_used = _D(0)
    plan_remaining = max(_D(0), plan_allowance - plan_used)

    topups = await _topups_fifo(session, user_id)
    topup_remaining = sum((_D(t.minutes_total) - _D(t.minutes_consumed) for t in topups), _D(0))

    return {
        "plan": plan_name,
        "plan_allowance": float(plan_allowance),
        "plan_used": float(plan_used),
        "plan_remaining": float(plan_remaining),
        "topup_remaining": float(topup_remaining),
        "remaining": float(plan_remaining + topup_remaining),
        "period_end": period_end,
        "_sub": sub,
        "_sub_row": sub_row,
        "_plan_remaining_d": plan_remaining,
        "_topups": topups,
    }


async def get_balance(user_id) -> dict:
    """Public read-only balance for /api/me."""
    async with database.session() as session:
        b = await _balance(session, user_id)
    return {k: v for k, v in b.items() if not k.startswith("_")}


def has_topup_credit_sync(remaining: float) -> bool:
    return remaining > 0


# --------------------------------------------------------------------------- #
# Reserve / commit / release
# --------------------------------------------------------------------------- #
async def reserve_minutes(user_id, minutes: float, job_id: str, job_type: str = "process"):
    """Atomically reserve ``minutes``. Returns the ledger row id.

    Raises ``QuotaExceeded`` if the user lacks the minutes. Consumes plan first,
    then top-ups FIFO, all under the per-user lock.
    """
    minutes = _D(minutes)
    async with database.session() as session:
        async with session.begin():
            # Serialize all of this user's reservations. Selecting the full row
            # (same lock semantics) lets _balance skip a second User lookup.
            locked_user = (await session.execute(
                select(User).where(User.id == user_id).with_for_update()
            )).scalar_one_or_none()
            b = await _balance(session, user_id, user=locked_user)
            plan_remaining = b["_plan_remaining_d"]
            remaining_total = _D(b["remaining"])
            if minutes > remaining_total:
                raise QuotaExceeded(remaining=float(remaining_total), required=float(minutes))

            from_plan = min(minutes, plan_remaining)
            from_topup = minutes - from_plan

            allocations = []
            need = from_topup
            if need > 0:
                for t in b["_topups"]:
                    if need <= 0:
                        break
                    avail = _D(t.minutes_total) - _D(t.minutes_consumed)
                    if avail <= 0:
                        continue
                    take = min(avail, need)
                    t.minutes_consumed = _D(t.minutes_consumed) + take
                    allocations.append({"topup_id": str(t.id), "minutes": float(take)})
                    need -= take

            row = UsageLedger(
                user_id=user_id,
                job_id=job_id,
                job_type=job_type,
                minutes=minutes,
                minutes_from_plan=from_plan,
                minutes_from_topup=from_topup,
                topup_allocations=allocations or None,
                status="reserved",
                period_end=b["period_end"],
            )
            session.add(row)
            await session.flush()
            return str(row.id)


async def commit_reservation(ledger_id: str):
    """Flip a reservation to committed. Consumption already happened at reserve."""
    async with database.session() as session:
        async with session.begin():
            row = await session.get(UsageLedger, ledger_id)
            if row and row.status == "reserved":
                row.status = "committed"


async def release_reservation(ledger_id: str):
    """Release a reservation and refund its exact top-up allocation."""
    async with database.session() as session:
        async with session.begin():
            row = await session.get(UsageLedger, ledger_id)
            if not row or row.status != "reserved":
                return
            await session.execute(
                select(User.id).where(User.id == row.user_id).with_for_update()
            )
            for alloc in (row.topup_allocations or []):
                t = await session.get(CreditTopup, alloc["topup_id"])
                if t is not None:
                    t.minutes_consumed = max(_D(0), _D(t.minutes_consumed) - _D(alloc["minutes"]))
            row.status = "released"


async def release_orphaned_reservations(keep_ids=None):
    """At startup, release every still-``reserved`` row.

    Jobs live only in memory, so a restart loses all in-flight jobs; their
    reservations must be refunded or they would leak quota forever.

    ``keep_ids`` are reservations for jobs being *resumed* after the restart —
    those keep running and will settle themselves, so they must not be refunded.
    """
    keep = {str(k) for k in (keep_ids or ())}
    async with database.session() as session:
        ids = list((await session.execute(
            select(UsageLedger.id).where(UsageLedger.status == "reserved")
        )).scalars())
    released = 0
    for lid in ids:
        if str(lid) in keep:
            continue
        await release_reservation(str(lid))
        released += 1
    if released:
        print(f"☁️  Released {released} orphaned reservation(s) at startup.")


async def _sweep_once():
    cutoff = _now() - timedelta(hours=STUCK_RESERVATION_HOURS)
    async with database.session() as session:
        ids = list((await session.execute(
            select(UsageLedger.id).where(and_(
                UsageLedger.status == "reserved",
                UsageLedger.created_at < cutoff,
            ))
        )).scalars())
    for lid in ids:
        await release_reservation(str(lid))
    if ids:
        print(f"☁️  Swept {len(ids)} stuck reservation(s).")


async def _sweeper_loop():
    while True:
        try:
            await asyncio.sleep(SWEEP_INTERVAL_SECONDS)
            await _sweep_once()
        except asyncio.CancelledError:
            break
        except Exception as e:  # never let the sweeper die
            print(f"⚠️  Metering sweeper error: {e}")


def start_sweeper():
    asyncio.create_task(_sweeper_loop())

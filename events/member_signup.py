"""Server-side policy for public registrations to internal events."""
import hashlib
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Profile
from .models import EventSignup, SignupAttemptWindow

DENIED_MESSAGE = "Sorry, nur für Froburger."
MEMBER_ROLES = {"FUX", "BURSCH", "SENIOR", "CONSENIOR", "FUXMAJOR", "AKTUAR", "QUAESTOR", "ALTFROBURGER"}
BLOCK_SECONDS = (30, 60, 120, 300, 600, 1800, 3600, 7200, 21600, 43200, 86400)
FAILURE_THRESHOLD = 5
NETWORK_FAILURE_THRESHOLD = 20
ATTEMPT_LIMIT = 120


def is_internal(event):
    return event.is_internal or event.status == "INTERN"


def resolve_member(vulgo):
    if not isinstance(vulgo, str) or not vulgo.strip() or len(vulgo) > 80:
        return None
    normalized = EventSignup.normalize_vulgo(vulgo)
    # Use the same Unicode/whitespace normalization as signups, independently
    # of database collation. Ambiguous vulgos must never select an arbitrary user.
    matches = [pk for pk, value in Profile.objects.values_list("pk", "vulgo")
               if EventSignup.normalize_vulgo(value) == normalized]
    if len(matches) != 1:
        return None
    member = Profile.objects.select_related("user").get(pk=matches[0])
    if (not member.user.is_active or member.death_date or member.exit_year
            or member.exit_semester or not member.roles.filter(code__in=MEMBER_ROLES).exists()):
        return None
    return member


def window_keys(client_key, vulgo=""):
    """Returns (network_key, visitor_key); neither contains a raw IP or name.

    Two windows keep one person's typos from locking out a whole shared
    network (e.g. the WLAN at a Stamm): the visitor window is bound to the
    network *and* the attempted vulgo and blocks after FAILURE_THRESHOLD
    failures; the network window counts every failure and blocks everyone
    behind that address only after NETWORK_FAILURE_THRESHOLD failures, which
    still stops an attacker who rotates through vulgos.
    """
    name = EventSignup.normalize_vulgo(vulgo)[:80] if isinstance(vulgo, str) else ""
    network = hashlib.sha256(client_key.encode()).hexdigest()
    visitor = hashlib.sha256(f"{client_key}\n{name}".encode()).hexdigest()
    return network, visitor


def _expire_penalty(window, now):
    if window.penalty_reset_at and window.penalty_reset_at <= now:
        window.failed_attempts = 0
        window.penalty_level = 0
        window.blocked_until = None
        window.penalty_reset_at = None


def attempt_allowed(client_key, vulgo=""):
    """Database-backed, shared between workers; count failures and successes.

    Both windows span events and operations, so switching slugs does not reset
    a limit. Windows are always locked in the order network, visitor.
    """
    network_key, visitor_key = window_keys(client_key, vulgo)
    now = timezone.now()
    with transaction.atomic():
        SignupAttemptWindow.objects.get_or_create(key=network_key, defaults={"expires_at": now})
        network = SignupAttemptWindow.objects.select_for_update().get(key=network_key)
        # The visitor window is only created by a failure, never by a mere request.
        visitor = SignupAttemptWindow.objects.select_for_update().filter(key=visitor_key).first()
        for window in (network, visitor):
            if window and window.blocked_until and window.blocked_until > now:
                # Requests during a lock neither query members nor extend the lock.
                return False
        _expire_penalty(network, now)
        if visitor:
            _expire_penalty(visitor, now)
            visitor.save()
        if network.expires_at <= now:
            network.attempts = 0
            network.expires_at = now + timedelta(minutes=10)
        if network.attempts >= ATTEMPT_LIMIT:
            return False
        network.attempts += 1
        network.save()
    SignupAttemptWindow.objects.filter(expires_at__lt=now - timedelta(days=1)).filter(
        Q(penalty_reset_at__isnull=True) | Q(penalty_reset_at__lte=now)
    ).delete()
    return True


def attempt_status(client_key, vulgo=""):
    """Returns (attempts_remaining, blocked_until) for the visitor's own windows.

    Only describes the caller's own counters, which advance identically for
    every kind of denial, so it reveals nothing about members or signups.
    """
    now = timezone.now()
    keys = window_keys(client_key, vulgo)
    windows = {window.key: window for window in SignupAttemptWindow.objects.filter(key__in=keys)}
    remaining = FAILURE_THRESHOLD
    blocked_until = None
    for key, threshold in zip(keys, (NETWORK_FAILURE_THRESHOLD, FAILURE_THRESHOLD)):
        window = windows.get(key)
        failed = 0
        if window:
            if window.blocked_until and window.blocked_until > now:
                blocked_until = max(blocked_until or window.blocked_until, window.blocked_until)
            if not (window.penalty_reset_at and window.penalty_reset_at <= now):
                failed = window.failed_attempts
        remaining = min(remaining, threshold - failed)
    return (0 if blocked_until else max(0, remaining)), blocked_until


def record_failure(client_key, vulgo=""):
    """Count every denial of a request that passed attempt_allowed.

    A valid attempt does not erase history; reset after 24 hours without
    failures, measured from the end of the last block when one was imposed.
    """
    now = timezone.now()
    thresholds = zip(window_keys(client_key, vulgo), (NETWORK_FAILURE_THRESHOLD, FAILURE_THRESHOLD))
    with transaction.atomic():
        for key, threshold in thresholds:
            SignupAttemptWindow.objects.get_or_create(key=key, defaults={"expires_at": now})
            window = SignupAttemptWindow.objects.select_for_update().get(key=key)
            if window.blocked_until and window.blocked_until > now:
                continue
            _expire_penalty(window, now)
            window.failed_attempts += 1
            window.penalty_reset_at = now + timedelta(days=1)
            if window.failed_attempts >= threshold:
                duration = BLOCK_SECONDS[min(window.penalty_level, len(BLOCK_SECONDS) - 1)]
                window.blocked_until = now + timedelta(seconds=duration)
                window.penalty_level = min(window.penalty_level + 1, len(BLOCK_SECONDS))
                window.failed_attempts = 0
                window.penalty_reset_at = window.blocked_until + timedelta(days=1)
            window.save()

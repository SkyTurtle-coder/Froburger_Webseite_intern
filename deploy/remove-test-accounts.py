"""Run with Django shell, only against the five explicitly named profiles."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.deletion import Collector, ProtectedError
from accounts.models import Profile

EXPECTED = {
    1: ("AV Admin", ""),
    25: ("security test", "admin"),
    24: ("security test", "member_bursch"),
    26: ("security test", "disabled"),
    165: ("Testprofil Manuel", ""),
}


def normalize(value):
    return " ".join(value.split()).casefold()


with transaction.atomic():
    profiles = list(Profile.objects.select_for_update().filter(pk__in=EXPECTED))
    for profile in profiles:
        name, vulgo = EXPECTED[profile.pk]
        if (normalize(profile.full_name), normalize(profile.vulgo)) != (normalize(name), normalize(vulgo)):
            raise RuntimeError(f"Profil {profile.pk}: Name oder Vulgo stimmt nicht. Nichts geloescht.")
    if not Profile.objects.filter(roles__code="ADMIN", user__is_active=True,
                                  death_date__isnull=True).exclude(pk__in=EXPECTED).exists():
        raise RuntimeError("Kein anderer aktiver Administrator vorhanden. Nichts geloescht.")
    users = get_user_model().objects.filter(pk__in=[p.user_id for p in profiles])
    collector = Collector(using="default")
    try:
        collector.collect(users)
    except ProtectedError as error:
        counts = {}
        for obj in error.protected_objects:
            label = obj._meta.label
            counts[label] = counts.get(label, 0) + 1
        raise RuntimeError(f"Geschuetzte Verknuepfungen: {counts}. Nichts geloescht; zuerst fachlich zuordnen.") from None
    # Never cascade into shared content, including future models.
    allowed = {"auth.User", "accounts.Profile", "accounts.Profile_roles",
               "auth.User_groups", "auth.User_user_permissions", "admin.LogEntry",
               "accounts.CalendarSubscription", "forum.CommentLike"}
    labels = {model._meta.label for model in collector.data}
    labels.update(query.model._meta.label for query in collector.fast_deletes)
    if labels - allowed:
        raise RuntimeError(f"Unerwartete Folgeloeschung: {sorted(labels - allowed)}. Nichts geloescht.")
    deleted, details = users.delete()
    assert not Profile.objects.filter(pk__in=EXPECTED).exists()
    print("Geloeschte Profil-IDs:", [p.pk for p in profiles])
    print("Geloeschte Datensaetze:", details)
    print("Bereinigung abgeschlossen.")

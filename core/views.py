from calendar import isleap
from datetime import date, timedelta

from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.models import Profile
from documents.models import Document
from events.models import Event


def dashboard_birthdays(today):
    profiles = Profile.objects.filter(
        user__is_active=True, birth_date__lte=today, death_date__isnull=True,
    ).only("first_name", "last_name", "vulgo", "birth_date", "death_date", "exit_year", "exit_semester")
    celebrations = []
    end = today + timedelta(days=30)
    for profile in profiles:
        if not profile.is_active_member:
            continue
        month, day = profile.birth_date.month, profile.birth_date.day
        year = today.year + ((month, day) < (today.month, today.day))
        if (month, day) == (2, 29) and not isleap(year):
            day = 28
        birthday = date(year, month, day)
        if birthday <= end:
            celebrations.append((birthday, profile.vulgo or profile.full_name, profile.pk))
    celebrations.sort(key=lambda birthday: (birthday[0], birthday[1].casefold(), birthday[2]))
    return (
        [entry for entry in celebrations if entry[0] == today],
        [entry for entry in celebrations if entry[0] > today][:5],
    )


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        profile = self.request.user.profile
        now = timezone.now()
        birthday_timezone = timezone.get_default_timezone()
        today = timezone.localdate(now, birthday_timezone)
        context["birthday_date"] = today
        context["birthday_timezone"] = str(birthday_timezone)
        context["birthdays_today"], context["upcoming_birthdays"] = dashboard_birthdays(today)
        document_queryset = Document.objects.select_related("folder", "uploaded_by").order_by("-uploaded_at", "title")
        if not profile.can_access_sensitive_documents():
            document_queryset = document_queryset.filter(visibility="GENERAL")

        context["next_events"] = Event.objects.filter(end__gte=now).order_by("start", "title")[:5]
        context["recent_documents"] = document_queryset[:5]
        context["profile_obj"] = profile
        context["profile_completion"] = profile.editable_profile_completion
        context["profile_roles"] = [role.display_label for role in profile.roles.all()]
        context["show_birth_date"] = True
        context["admin_metrics"] = []
        if profile.can_manage_roles():
            context["admin_metrics"] = [
                {"label": "Mitgliederprofile", "value": Profile.objects.count()},
                {"label": "Allgemeine Dokumente", "value": Document.objects.general().count()},
                {"label": "Öffentliche Anlässe", "value": Event.objects.filter(is_public=True).count()},
                {"label": "Kommende API-Anlässe", "value": Event.objects.filter(is_public=True, end__gte=now).count()},
                {"label": "Sensible Dokumente", "value": Document.objects.sensitive().count()},
            ]
        return context


def healthcheck_view(request):
    return JsonResponse({"status": "ok"})

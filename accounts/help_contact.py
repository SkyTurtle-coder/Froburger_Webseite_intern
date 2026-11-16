"""Public help contact: server-only recipients, bounded mail sending."""
import ipaddress
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage, get_connection
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import HelpContactLimit, Profile
from .throttling import client_ip

FORM_SALT = "help-contact-form-v1"
RECIPIENT_SALT = "help-contact-recipient-v1"
DELIVERY_ERROR = "Die Nachricht konnte momentan nicht gesendet werden. Bitte versuche es später erneut."
LIMIT_ERROR = "Bitte warte etwas, bevor du eine weitere Nachricht sendest."


def new_form_token():
    return signing.dumps(secrets.token_urlsafe(24), salt=FORM_SALT)


def contact_administrators():
    return Profile.objects.filter(
        roles__code="ADMIN", user__is_active=True, death_date__isnull=True,
    ).exclude(user__email="").select_related("user").order_by("last_name", "first_name", "vulgo").distinct()


class HelpContactForm(forms.Form):
    administrator = forms.ChoiceField(label="Administrator(en)", choices=())
    name = forms.CharField(label="Dein Name / Vulgo", max_length=100)
    email = forms.EmailField(label="Deine E-Mail-Adresse", max_length=254,
                             help_text="Für die Antwort auf deine Nachricht.")
    message = forms.CharField(label="Deine Nachricht", max_length=5000,
                              widget=forms.Textarea(attrs={"rows": 6}))
    token = forms.CharField(widget=forms.HiddenInput, max_length=300)
    website = forms.CharField(required=False, max_length=200, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.recipients = {}
        choices = [("", "Administrator(en) auswählen")]
        for profile in contact_administrators():
            try:
                validate_email(profile.user.email)
            except ValidationError:
                continue
            value = signing.Signer(salt=RECIPIENT_SALT).sign(str(profile.pk))
            label = profile.full_name
            if profile.vulgo:
                label += f" v/o {profile.vulgo}"
            self.recipients[value] = profile
            choices.append((value, label))
        self.fields["administrator"].choices = choices
        if not self.is_bound:
            self.initial["token"] = new_form_token()

    def clean_token(self):
        token = self.cleaned_data["token"]
        try:
            signing.loads(token, salt=FORM_SALT, max_age=3600)
        except signing.BadSignature:
            raise forms.ValidationError("Das Formular ist abgelaufen. Lade die Seite neu und versuche es erneut.")
        return token

    def clean_email(self):
        email = self.cleaned_data["email"]
        if "\r" in email or "\n" in email:
            raise forms.ValidationError("Bitte gib eine gültige E-Mail-Adresse ein.")
        return email

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("website"):
            raise forms.ValidationError("Die Nachricht konnte nicht verarbeitet werden.")
        return cleaned


def rate_key(value):
    return salted_hmac("help-contact-limit", value).hexdigest()


def visitor_key(request):
    try:
        address = ipaddress.ip_address(client_ip(request))
        if address.version == 6:
            return str(ipaddress.ip_network(f"{address}/64", strict=False))
        return str(address)
    except ValueError:
        return "unknown"


def consume_limits(limits):
    """All counters are locked in deterministic order; shared across workers.

    A denied operation does not consume any of its other limits.
    """
    now = timezone.now()
    with transaction.atomic():
        windows = []
        for identity, maximum, seconds in sorted(limits, key=lambda item: rate_key(item[0])):
            key = rate_key(identity)
            HelpContactLimit.objects.get_or_create(key=key, defaults={"expires_at": now})
            window = HelpContactLimit.objects.select_for_update().get(key=key)
            if window.expires_at <= now:
                window.attempts = 0
                window.expires_at = now + timedelta(seconds=seconds)
            if window.attempts >= maximum:
                return False
            windows.append(window)
        for window in windows:
            window.attempts += 1
            window.save(update_fields=["attempts", "expires_at"])
    HelpContactLimit.objects.filter(expires_at__lt=now - timedelta(days=1)).delete()
    return True


def submit_contact(request, form):
    profile = form.recipients[form.cleaned_data["administrator"]]
    # Recheck the destination on submission; never take a recipient from POST.
    profile = contact_administrators().filter(pk=profile.pk).first()
    if profile is None:
        return DELIVERY_ERROR
    token = form.cleaned_data["token"]
    if not consume_limits([
        ("send-ip:" + visitor_key(request), 3, 900),
        (f"recipient:{profile.pk}", 20, 3600),
        ("send-global", 100, 3600),
        ("token:" + token, 1, 3600),
    ]):
        return LIMIT_ERROR
    # Use the configured sender for SPF/DMARC; replies go to the visitor.
    # No automatic confirmation mail: it could be abused to mail third parties.
    body = (
        "Kontakt über die Login-Hilfe\n\n"
        f"Name / Vulgo: {form.cleaned_data['name']}\n"
        f"Antwortadresse: {form.cleaned_data['email']}\n\n"
        f"{form.cleaned_data['message']}\n"
    )
    try:
        connection = get_connection(timeout=10)
        sent = EmailMessage(
            subject="Anfrage über die Login-Hilfe",
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[profile.user.email],
            reply_to=[form.cleaned_data["email"]],
            connection=connection,
        ).send(fail_silently=False)
    except Exception:
        # SMTP errors can contain the private recipient address. Never include
        # them in the response or application logs, or release a used token.
        return DELIVERY_ERROR
    return None if sent == 1 else DELIVERY_ERROR

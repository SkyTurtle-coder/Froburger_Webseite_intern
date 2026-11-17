from django.test.runner import DiscoverRunner
from django.test import override_settings


class PortalTestRunner(DiscoverRunner):
    """Unit tests do not require a deployment manifest; asset tests opt in."""
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self.asset_settings = override_settings(STORAGES={
            "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
        })
        self.asset_settings.enable()

    def teardown_test_environment(self, **kwargs):
        self.asset_settings.disable()
        super().teardown_test_environment(**kwargs)

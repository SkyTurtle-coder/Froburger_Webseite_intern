# Static asset cache updates

Production uses Django 5.2's `STORAGES` setting and WhiteNoise's compressed
manifest storage. Every `{% static %}` reference receives a content fingerprint
when `DEBUG=False`, including login, help, password reset, forum and admin.
HTML responses require revalidation; existing private/no-store policies stay intact.

Run `Deploy-AssetCache.ps1 -Deploy` from PowerShell. The targeted installer checks
the existing source before writing, backs it up, stops the service, applies the
patch, runs `collectstatic`, validates the manifest, restarts, and checks health
and the public help page. It restores the previous code on failure. No migration.

For future deployments: update source, run `collectstatic --noinput`, then restart
the application. Do not use `--clear`: old fingerprinted files should remain
available for previously opened pages. Deploy the manifest and its assets together.
HTML caches in any future reverse proxy/CDN must honor Cache-Control or be purged
on deployment. Already open pages need a navigation/reload to receive new HTML.

The test runner uses ordinary static storage for unit tests. The separate manifest
regression test exercises the production backend, including changed content with
an unchanged timestamp. The complete project static collection is also checked
in a temporary directory before rollout.

Reference: https://docs.djangoproject.com/en/5.2/ref/contrib/staticfiles/#manifeststaticfilesstorage

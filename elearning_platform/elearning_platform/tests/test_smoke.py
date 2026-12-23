"""Smoke test: every argument-free URL must render without a server error
for each kind of user. Catches crashes like references to removed fields."""
from django.test import TestCase, override_settings
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from accounts.models import User

SKIP = {
    "logout",  # ends the session for the rest of the loop
    "force_logout_all_sessions",
}


def _named_urls(resolver=None, ns=None):
    resolver = resolver or get_resolver()
    for p in resolver.url_patterns:
        if isinstance(p, URLResolver):
            if p.app_name == "admin":
                continue
            yield from _named_urls(p, p.namespace or ns)
        elif isinstance(p, URLPattern) and p.name and not p.pattern.converters \
                and "(?P<" not in str(p.pattern):
            yield f"{ns}:{p.name}" if ns else p.name


@override_settings(DEBUG_PROPAGATE_EXCEPTIONS=False)
class SmokeTest(TestCase):
    def setUp(self):
        self.users = {
            "student": User.objects.create_user("s", password="pw"),
            "teacher": User.objects.create_user("t", password="pw", user_type="teacher"),
            "admin": User.objects.create_user(
                "a", password="pw", user_type="admin", is_staff=True, is_superuser=True
            ),
        }

    def test_pages_do_not_error(self):
        names = sorted(set(_named_urls()) - SKIP)
        self.assertTrue(names)
        failures = []
        for role, user in self.users.items():
            self.client.force_login(user)
            for name in names:
                try:
                    url = reverse(name)
                except Exception:
                    continue
                self.client.raise_request_exception = True
                try:
                    status = self.client.get(url).status_code
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{role} {url}: {type(exc).__name__}: {exc}")
                    continue
                if status >= 500:
                    failures.append(f"{role} {url}: HTTP {status}")
        self.assertEqual(failures, [], "\n" + "\n".join(failures))

"""SMTP email backend for local development.

Verifies the mail server with certifi's certificate list, so sending works
even when the machine's SSL_CERT_FILE is missing or broken (common with
python.org Python on macOS).
"""
import ssl

import certifi
from django.core.mail.backends.smtp import EmailBackend as SMTPBackend
from django.utils.functional import cached_property


class EmailBackend(SMTPBackend):
    @cached_property
    def ssl_context(self):
        context = ssl.create_default_context(cafile=certifi.where())
        if self.ssl_certfile or self.ssl_keyfile:
            context.load_cert_chain(self.ssl_certfile, self.ssl_keyfile)
        return context

"""'I'm not a robot' check for public forms (contact, newsletter).

The form shows a checkbox. Ticking it runs a little JavaScript that copies a
signed timestamp (made when the page was shown) into a hidden field. The
server accepts the form only if:

* the box is ticked,
* the signed timestamp is genuine and less than 2 hours old,
* at least MIN_SECONDS passed between showing the page and sending it.

Simple spam bots don't run JavaScript and submit instantly, so they fail.
Use together with a hidden "website" honeypot field.
"""
import time

from django.core import signing

SALT = "learningspot.human-check"
MIN_SECONDS = 3
MAX_AGE = 2 * 60 * 60

CHECKBOX = "not_a_robot"
TOKEN = "human_token"


def make_token():
    return signing.dumps(time.time(), salt=SALT)


def is_human(post):
    """True when the request passes the checkbox + token check."""
    if post.get(CHECKBOX) != "on":
        return False
    try:
        issued = float(signing.loads(post.get(TOKEN, ""), salt=SALT, max_age=MAX_AGE))
    except (signing.BadSignature, TypeError, ValueError):
        return False
    return time.time() - issued >= MIN_SECONDS

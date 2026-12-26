"""The only place that talks to Google Gemini.

Everything else calls `generate()` and handles `AssistantError`, whose
`user_message` is safe to show to people.
"""
import json
import logging

from django.conf import settings

logger = logging.getLogger(__name__)

TIMEOUT_MS = 30_000


class AssistantError(Exception):
    user_message = "Sorry, the assistant is not available right now. Please try again later."
    status = 503

    def __init__(self, user_message=None):
        if user_message:
            self.user_message = user_message
        super().__init__(self.user_message)


class NotConfigured(AssistantError):
    user_message = "The AI assistant isn't switched on yet."


class Busy(AssistantError):
    user_message = ("The assistant is very busy right now. Please wait a minute and try again. "
                    "For urgent help, call +250 796 954 367.")
    status = 429


class Blocked(AssistantError):
    user_message = "Sorry, I can't help with that. Try asking in a different way."
    status = 400


def is_configured():
    return bool(getattr(settings, "AI_ASSISTANT_ENABLED", True) and getattr(settings, "GEMINI_API_KEY", ""))


_client = None


def _ssl_context():
    """Trusted certificates for the connection to Google.

    Uses SSL_CERT_FILE / SSL_CERT_DIR when they point at a valid bundle, and
    otherwise Python's standard bundle (certifi), so a broken setting on one
    computer doesn't switch the assistant off.
    """
    import os
    import ssl

    import certifi
    cafile, capath = os.environ.get("SSL_CERT_FILE"), os.environ.get("SSL_CERT_DIR")
    if cafile or capath:
        try:
            return ssl.create_default_context(cafile=cafile, capath=capath)
        except (OSError, ssl.SSLError):
            logger.warning("SSL_CERT_FILE/SSL_CERT_DIR is not a valid certificate bundle; using certifi instead")
    return ssl.create_default_context(cafile=certifi.where())


def _get_client():
    global _client
    if _client is None:
        from google import genai
        from google.genai import types
        ctx = _ssl_context()
        _client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(
                timeout=TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=2, http_status_codes=[500, 502, 503, 504]),
                client_args={"verify": ctx},
                async_client_args={"verify": ctx, "ssl": ctx},
            ),
        )
    return _client


def generate(system, turns, *, schema=None, max_tokens=1500, temperature=0.4):
    """Ask Gemini. `turns` is [(role, text)] with role "user" or "model".

    Returns the reply text, or the parsed JSON object when `schema` is given.
    """
    if not is_configured():
        raise NotConfigured()
    from google.genai import errors, types

    contents = [types.Content(role=role, parts=[types.Part(text=text)]) for role, text in turns if text]
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        max_output_tokens=max_tokens,
    )
    if schema:
        config.response_mime_type = "application/json"
        config.response_json_schema = schema

    try:
        response = _get_client().models.generate_content(
            model=settings.GEMINI_MODEL, contents=contents, config=config)
    except errors.ClientError as exc:
        if exc.code == 429:
            logger.warning("Gemini quota reached: %s", exc.status)
            raise Busy()
        logger.error("Gemini rejected the request (%s %s)", exc.code, exc.status)
        raise AssistantError()
    except errors.APIError as exc:
        logger.warning("Gemini server error (%s %s)", exc.code, exc.status)
        raise AssistantError()
    except Exception:
        logger.exception("Could not reach Gemini")
        raise AssistantError()

    text = response.text
    if not text:
        feedback = getattr(response, "prompt_feedback", None)
        if feedback is not None and getattr(feedback, "block_reason", None):
            raise Blocked()
        logger.warning("Gemini returned an empty answer")
        raise AssistantError()
    if schema:
        try:
            return json.loads(text)
        except ValueError:
            logger.warning("Gemini returned invalid JSON")
            raise AssistantError()
    return text.strip()

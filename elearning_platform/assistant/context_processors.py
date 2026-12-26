from .gemini import is_configured


def assistant(request):
    """`ai_enabled` everywhere; `ai_public_chat` on website pages for visitors and students."""
    enabled = is_configured()
    user = getattr(request, "user", None)
    public_chat = False
    if enabled and user is not None:
        role = getattr(user, "user_type", None)
        staff = user.is_authenticated and (user.is_staff or user.is_superuser or role in ("admin", "teacher"))
        public_chat = not staff
    return {"ai_enabled": enabled, "ai_public_chat": public_chat}

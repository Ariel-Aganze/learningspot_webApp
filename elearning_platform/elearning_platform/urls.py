import re

from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from . import views
from .media_views import protected_media

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home_view, name='home'),  
    path('accounts/', include('accounts.urls')),
    path('courses/', include('courses.urls')),
    path('quizzes/', include('quizzes.urls')),
    path('events/', include('events.urls')),
    path('subscriptions/', include('subscriptions.urls')),
    path('newsletter/', include('newsletter.urls')),
    path('partners/', include('partners.urls')),
    path('news/', include('news.urls')),
    path('certificates/', include('certificates.urls')),
    path('assistant/', include('assistant.urls')),
    path('payments/', include('payments.urls')),
]

# User uploads are served through an access-controlled view (login required;
# payment proofs and student work restricted to their owner/staff).
urlpatterns += [
    re_path(
        r"^%s(?P<path>.*)$" % re.escape(settings.MEDIA_URL.lstrip("/")),
        protected_media,
        name="protected_media",
    ),
]

# Serve static files during development only
if settings.DEBUG:
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)

urlpatterns += staticfiles_urlpatterns()
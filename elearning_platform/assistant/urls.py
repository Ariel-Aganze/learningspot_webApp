from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("chat/", views.chat, name="chat"),
    path("study/", views.study, name="study"),
    path("teach/", views.teach, name="teach"),
    path("usage/", views.usage, name="usage"),
    path("tools/<slug:name>/", views.tool, name="tool"),
    path("lesson/<int:lesson_id>/", views.lesson_help, name="lesson_help"),
]

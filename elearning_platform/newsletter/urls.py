from django.urls import path

from . import views

app_name = "newsletter"

urlpatterns = [
    path("subscribe/", views.subscribe, name="subscribe"),
    path("unsubscribe/<uuid:token>/", views.unsubscribe, name="unsubscribe"),
    path("manage/", views.manage, name="manage"),
    path("manage/new/", views.compose, name="compose"),
    path("manage/export/", views.export_csv, name="export"),
    path("manage/subscribers/<int:subscriber_id>/", views.subscriber_toggle, name="subscriber_toggle"),
    path("manage/<int:newsletter_id>/", views.detail, name="detail"),
    path("manage/<int:newsletter_id>/edit/", views.compose, name="edit"),
    path("manage/<int:newsletter_id>/preview/", views.preview, name="preview"),
    path("manage/<int:newsletter_id>/test/", views.send_test_view, name="send_test"),
    path("manage/<int:newsletter_id>/send/", views.send_view, name="send"),
    path("manage/<int:newsletter_id>/delete/", views.delete_draft, name="delete"),
]

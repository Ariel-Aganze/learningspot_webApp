from django.urls import path

from . import views

app_name = "news"

urlpatterns = [
    path("", views.article_list, name="list"),
    path("manage/", views.manage, name="manage"),
    path("manage/new/", views.edit, name="add"),
    path("manage/preview/", views.preview_body, name="preview_body"),
    path("manage/<int:article_id>/", views.edit, name="edit"),
    path("manage/<int:article_id>/delete/", views.delete, name="delete"),
    path("manage/<int:article_id>/newsletter/", views.to_newsletter, name="to_newsletter"),
    path("<slug:slug>/", views.article_detail, name="detail"),
]

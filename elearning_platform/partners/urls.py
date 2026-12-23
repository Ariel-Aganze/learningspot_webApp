from django.urls import path

from . import views

app_name = "partners"

urlpatterns = [
    path("", views.partner_list, name="list"),
    path("manage/", views.manage, name="manage"),
    path("manage/new/", views.edit, name="add"),
    path("manage/<int:partner_id>/edit/", views.edit, name="edit"),
    path("manage/<int:partner_id>/toggle/", views.toggle, name="toggle"),
    path("manage/<int:partner_id>/delete/", views.delete, name="delete"),
]

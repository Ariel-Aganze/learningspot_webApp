from django.urls import path

from . import views

app_name = "certificates"

urlpatterns = [
    # Students
    path("", views.mine, name="mine"),
    path("<int:pk>/", views.view, name="view"),
    # Admins
    path("manage/", views.manage, name="manage"),
    path("manage/programs/", views.programs, name="programs"),
    path("manage/new/", views.create, name="create"),
    path("manage/sample.jpg", views.sample_image, name="sample_image"),
    path("manage/<int:pk>/", views.detail, name="detail"),
    path("manage/<int:pk>/issue/", views.issue, name="issue"),
    path("manage/<int:pk>/revoke/", views.revoke, name="revoke"),
    path("manage/<int:pk>/dismiss/", views.dismiss, name="dismiss"),
    # Both
    path("<int:pk>/preview.jpg", views.preview_image, name="preview_image"),
    path("<int:pk>/download/", views.download, name="download"),
    # Teachers and admins
    path("signature/", views.signature, name="signature"),
    path("signature/image.png", views.signature_image, name="signature_image"),
    path("signature/remove/", views.signature_delete, name="signature_delete"),
    # Public
    path("verify/", views.verify, name="verify"),
    path("verify/<str:code>/", views.verify, name="verify_code"),
]

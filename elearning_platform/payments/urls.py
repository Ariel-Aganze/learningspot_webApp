from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("course/<int:course_id>/", views.pay_course, name="pay_course"),
    path("monthly/<int:subscription_id>/", views.pay_monthly, name="pay_monthly"),
    path("callback/", views.callback, name="callback"),
    path("status/<str:tx_ref>/", views.status, name="status"),
    path("webhook/flutterwave/", views.webhook, name="webhook"),
    path("webhook/pesapal/", views.pesapal_ipn, name="pesapal_ipn"),
    path("admin/", views.admin_list, name="admin_list"),
    path("admin/<int:payment_id>/recheck/", views.admin_recheck, name="admin_recheck"),
]

from django.urls import path
from . import views

app_name = 'subscriptions'

urlpatterns = [
    # Student URLs
    path('dashboard/', views.subscription_dashboard, name='dashboard'),
    path('subscription/<int:subscription_id>/', views.subscription_detail, name='detail'),
    path('payment/<int:subscription_id>/', views.make_payment, name='make_payment'),
    path('history/', views.payment_history, name='payment_history'),
    
    # Admin URLs
    path('admin/', views.admin_dashboard, name='admin_dashboard'),
    path('admin/verification-queue/', views.payment_verification_queue, name='verification_queue'),
    path('admin/verify-payment/<int:payment_id>/', views.verify_payment, name='verify_payment'),
    path('admin/subscriptions/', views.subscription_management, name='subscription_management'),
    path('admin/subscription/<int:subscription_id>/', views.admin_subscription_detail, name='admin_subscription_detail'),
    path('admin/bulk-action/', views.bulk_subscription_action, name='bulk_subscription_action'),
    
    # New Course-Specific Settings URLs
    path('admin/settings/', views.course_settings_list, name='settings'),  # Updated main settings URL
    path('admin/settings/courses/', views.course_settings_list, name='course_settings_list'),
    path('admin/settings/course/<int:course_id>/', views.course_settings_detail, name='course_settings_detail'),
    path('admin/settings/global/', views.global_settings, name='global_settings'),
    path('admin/settings/course/<int:course_id>/reset/', views.reset_course_settings, name='reset_course_settings'),
    path('admin/settings/copy/<int:source_course_id>/<int:target_course_id>/', views.copy_settings_to_course, name='copy_settings_to_course'),
    
    # Legacy redirect (for backwards compatibility)
    path('admin/subscription-settings/', views.subscription_settings, name='subscription_settings_legacy'),

    path('receipt/<int:payment_id>/download/', views.download_payment_receipt, name='download_receipt'),
    path('receipts/', views.receipts_list, name='receipts_list'),
    path('verify-receipt/<str:receipt_number>/', views.verify_receipt, name='verify_receipt'),
    
    # AJAX endpoints
    path('ajax/check-overdue/', views.check_overdue_ajax, name='check_overdue_ajax'),
]
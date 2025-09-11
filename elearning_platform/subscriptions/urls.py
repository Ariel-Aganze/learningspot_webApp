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
    path('admin/settings/', views.subscription_settings, name='settings'),
    path('admin/bulk-action/', views.bulk_subscription_action, name='bulk_subscription_action'),
    path('admin/subscription/<int:subscription_id>/action/', views.subscription_action, name='subscription_action'),
    
    # AJAX endpoints
    path('ajax/subscription-stats/', views.subscription_stats_ajax, name='subscription_stats_ajax'),
    path('ajax/revenue-chart/', views.revenue_chart_ajax, name='revenue_chart_ajax'),
]
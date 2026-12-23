# accounts/urls.py - Your existing URLs + new organization functionality

from django.urls import path
from django.contrib.auth.views import LogoutView
from . import views

urlpatterns = [
    path('signup/', views.signup_view, name='signup'),
    path('login/', views.login_view, name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    
    # Dashboards
    path('dashboard/student/', views.student_dashboard, name='student_dashboard'),
    path('dashboard/teacher/', views.teacher_dashboard, name='teacher_dashboard'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    
    # Admin actions
    path('payment/approval/<int:payment_id>/', views.payment_approval, name='payment_approval'),
    path('assign/teacher/<int:student_id>/', views.assign_teacher, name='assign_teacher'),
    path('toggle/status/<int:user_id>/', views.toggle_user_status, name='toggle_user_status'),
    path('create/teacher/', views.create_teacher, name='create_teacher'),
    path('set/student/dates/<int:student_id>/', views.set_student_dates, name='set_student_dates'),
    path('update-payment-settings/', views.update_payment_settings, name='update_payment_settings'),
    
    # URL pattern for assigning student IDs
    path('assign/student-id/<int:student_id>/', views.assign_student_id, name='assign_student_id'),
    path('profile/update/', views.update_profile, name='update_profile'),
    path('profile/teacher/update/', views.teacher_update_profile, name='teacher_update_profile'),
    path('course-periods/<int:student_id>/', views.set_course_periods, name='set_course_periods'),
    path('forgot-password/', views.forgot_password, name='forgot_password'),
    path('password-reset/done/', views.password_reset_done, name='password_reset_done'),
    path('password-reset/<uidb64>/<token>/', views.password_reset_confirm, name='password_reset_confirm'),
    
    # Organization Management (existing + enhanced)
    path('organizations/create/', views.create_organization, name='create_organization'),
    path('organizations/<int:organization_id>/update/', views.update_organization, name='update_organization'),
    path('organizations/<int:organization_id>/set-period/', views.set_organization_period, name='set_organization_period'),
    path('organizations/<int:organization_id>/toggle-status/', views.toggle_organization_status, name='toggle_organization_status'),

    
    # NEW: Enhanced Organization Management
    path('organizations/', views.organization_list, name='organization_list'),
    path('organizations/create-with-students/', views.create_organization_with_students, name='create_organization_with_students'),
    path('organizations/<int:organization_id>/', views.organization_detail, name='organization_detail'),
    path('organizations/<int:organization_id>/programs/add/', views.add_organization_enrollment, name='add_organization_enrollment'),
    path('organizations/program-requests/<int:enrollment_id>/review/', views.review_organization_enrollment, name='review_organization_enrollment'),
    path('organizations/<int:organization_id>/manage-students/', views.update_organization_with_students, name='update_organization_with_students'),
    
    # Student management
    path('students/create/', views.create_student, name='create_student'),
    
    # Media management URLs (admin only)
    path('media-management/', views.media_management, name='media_management'),
    path('media/delete/', views.delete_media_file, name='delete_media_file'),
    path('media/bulk-delete/', views.bulk_delete_media, name='bulk_delete_media'),
    path('media/cleanup/', views.cleanup_orphaned_files, name='cleanup_orphaned_files'),
    
    # User Management URLs (admin only)
    path('user-management/', views.user_management, name='user_management'),
    path('user/create/', views.create_user, name='create_user'),
    path('user/<int:user_id>/edit/', views.edit_user, name='edit_user'),
    path('user/<int:user_id>/change-role/', views.change_user_role, name='change_user_role'),
    path('user/<int:user_id>/reset-password/', views.reset_user_password, name='reset_user_password'),
    path('user/<int:user_id>/delete/', views.delete_user, name='delete_user'),
    path('bulk-user-actions/', views.bulk_user_actions, name='bulk_user_actions'),
    
    # Session Security URLs
    path('session/heartbeat/', views.session_heartbeat, name='session_heartbeat'),
    path('session/extend/', views.extend_session, name='extend_session'),
    path('session/status/', views.session_status, name='session_status'),
    path('logout/secure/', views.secure_logout, name='secure_logout'),
    path('logout/all-sessions/', views.force_logout_all_sessions, name='force_logout_all_sessions'),
    path('admin/sessions/', views.admin_session_management, name='admin_session_management'),
]
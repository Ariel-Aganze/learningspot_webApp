from django.urls import path
from . import views

urlpatterns = [
    path('', views.course_list, name='course_list'),
    path('for-organizations/', views.organization_programs, name='organization_programs'),
    path('for-organizations/<int:course_id>/enroll/', views.organization_program_enroll, name='organization_program_enroll'),
    
    # Admin routes - these must come BEFORE the detail view pattern
    path('admin/list/', views.admin_course_list, name='admin_course_list'),
    path('admin/detail/<slug:slug>/', views.course_admin_detail, name='course_admin_detail'),
    path('create/', views.course_create, name='course_create'),
    path('update/<int:course_id>/', views.course_update, name='course_update'),
    path('level/create/<int:course_id>/', views.course_level_create, name='course_level_create'),
    path('level/update/<int:level_id>/', views.course_level_update, name='course_level_update'),
    path('toggle-status/<int:course_id>/', views.toggle_course_status, name='toggle_course_status'),

    # Self-paced courses: curriculum (admins) and lessons (students)
    path('curriculum/<int:course_id>/', views.course_curriculum, name='course_curriculum'),
    path('curriculum/<int:course_id>/students/', views.course_students, name='course_students'),
    path('curriculum/<int:course_id>/lessons/new/', views.lesson_edit, name='lesson_add'),
    path('curriculum/<int:course_id>/lessons/<int:lesson_id>/', views.lesson_edit, name='lesson_edit'),
    path('learn/<slug:slug>/', views.course_learn, name='course_learn'),
    path('learn/<slug:slug>/lesson/<int:lesson_id>/', views.lesson_view, name='lesson_view'),
    path('learn/<slug:slug>/lesson/<int:lesson_id>/complete/', views.lesson_complete, name='lesson_complete'),

    # Course materials management
    path('materials/', views.material_list, name='material_list'),
    path('materials/<int:course_id>/', views.material_list, name='material_list_by_course'),
    path('materials/create/', views.material_create, name='material_create'),
    path('materials/create/<int:course_id>/', views.material_create, name='material_create_for_course'),
    path('materials/update/<int:material_id>/', views.material_update, name='material_update'),
    path('materials/delete/<int:material_id>/', views.material_delete, name='material_delete'),
    
    # Student routes
    path('enroll/<int:course_id>/', views.course_enroll, name='course_enroll'),
    path('payment/<int:course_id>/', views.course_payment, name='course_payment'),
    path('payment/pending/<int:course_id>/', views.payment_pending, name='payment_pending'),
    
    path('dashboard/<slug:slug>/', views.student_course_dashboard, name='student_course_dashboard'),
    path('manage/<slug:slug>/', views.teacher_course_management, name='teacher_course_management'),

    # Assignment URLs - Teacher
    path('assignments/', views.assignment_list, name='assignment_list'),
    path('assignments/create/', views.assignment_create, name='assignment_create'),
    path('assignments/update/<int:assignment_id>/', views.assignment_update, name='assignment_update'),
    path('assignments/submissions/<int:assignment_id>/', views.assignment_submissions, name='assignment_submissions'),
    path('submissions/grade/<int:submission_id>/', views.grade_submission, name='grade_submission'),

    # Add these URL patterns to your existing urls.py
    path('assignments/create/', views.assignment_create, name='assignment_create'),
    path('assignments/<int:assignment_id>/questions/', views.assignment_questions, name='assignment_questions'),
    path('assignments/questions/<int:question_id>/choices/', views.assignment_question_choices, name='assignment_question_choices'),

    # Assignment URLs - Student
    path('assignments/<slug:course_slug>/', views.student_assignments, name='student_assignments'),
    path('assignment/<int:assignment_id>/', views.assignment_detail, name='assignment_detail'),
    path('submission/<int:submission_id>/', views.submission_detail, name='submission_detail'),
    path('mark-content-viewed/', views.mark_content_viewed, name='mark_content_viewed'),

    # This must come LAST because it will match anything that looks like a slug
    path('<slug:slug>/', views.course_detail, name='course_detail'),
]
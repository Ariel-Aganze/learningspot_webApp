from django.contrib.auth import get_user_model
from django.utils import timezone

from accounts.views import create_organization_student

from .models import Organization, StudentProfile, StudentCourseAssignment, CourseApproval

User = get_user_model()


def create_organization_with_students(organization_data, students_data, created_by):
    """
    Utility function to create an organization with multiple students
    
    Args:
        organization_data (dict): Organization information
        students_data (list): List of student data dictionaries
        created_by (User): User creating the organization
    
    Returns:
        tuple: (organization, created_students, errors)
    """
    errors = []
    created_students = []
    
    try:
        # Create organization
        organization = Organization.objects.create(**organization_data)
        
        # Create students
        for student_data in students_data:
            try:
                student = create_organization_student(
                    organization, student_data, created_by
                )
                created_students.append(student)
            except Exception as e:
                errors.append(f"Error creating student {student_data.get('email', 'Unknown')}: {str(e)}")
        
        # Update organization student count
        organization.number_of_students = len(created_students)
        organization.save()
        
        return organization, created_students, errors
        
    except Exception as e:
        errors.append(f"Error creating organization: {str(e)}")
        return None, [], errors


def bulk_assign_courses_to_students(organization, student_ids, course_ids, assigned_by):
    """
    Utility function to bulk assign courses to multiple students
    
    Args:
        organization (Organization): The organization
        student_ids (list): List of student IDs
        course_ids (list): List of course IDs
        assigned_by (User): User making the assignments
    
    Returns:
        dict: Results with success and error counts
    """
    results = {
        'success_count': 0,
        'error_count': 0,
        'errors': []
    }
    
    from courses.models import Course
    
    for student_id in student_ids:
        try:
            student = User.objects.get(id=student_id, user_type='student')
            
            for course_id in course_ids:
                try:
                    course = Course.objects.get(id=course_id)
                    
                    assignment, created = StudentCourseAssignment.objects.get_or_create(
                        student=student,
                        course=course,
                        defaults={
                            'organization': organization,
                            'assigned_by': assigned_by,
                            'is_active': True
                        }
                    )
                    
                    if created:
                        results['success_count'] += 1
                        
                except Course.DoesNotExist:
                    results['error_count'] += 1
                    results['errors'].append(f"Course {course_id} not found")
                    
        except User.DoesNotExist:
            results['error_count'] += 1
            results['errors'].append(f"Student {student_id} not found")
    
    return results


def get_organization_statistics(organization):
    """
    Get comprehensive statistics for an organization
    
    Args:
        organization (Organization): The organization
    
    Returns:
        dict: Statistics dictionary
    """
    students = StudentProfile.objects.filter(organization=organization)
    course_assignments = StudentCourseAssignment.objects.filter(organization=organization)
    
    stats = {
        'total_students': students.count(),
        'active_students': students.filter(is_active=True).count(),
        'inactive_students': students.filter(is_active=False).count(),
        'students_with_teachers': students.filter(user__teacher_assignments__isnull=False).distinct().count(),
        'students_without_teachers': students.filter(user__teacher_assignments__isnull=True).count(),
        'total_course_assignments': course_assignments.filter(is_active=True).count(),
        'unique_courses_assigned': course_assignments.filter(is_active=True).values('course').distinct().count(),
        'placement_test_approvals': CourseApproval.objects.filter(
            student__student_profile__organization=organization,
            course=None,
            is_placement_test_paid=True
        ).count(),
        'course_approvals': CourseApproval.objects.filter(
            student__student_profile__organization=organization,
            course__isnull=False,
            is_placement_test_paid=True
        ).count(),
    }
    
    # Add proficiency level breakdown
    proficiency_breakdown = students.values_list('proficiency_level', flat=True)
    stats['proficiency_breakdown'] = {
        'beginner': proficiency_breakdown.filter(proficiency_level='beginner').count(),
        'intermediate': proficiency_breakdown.filter(proficiency_level='intermediate').count(),
        'advanced': proficiency_breakdown.filter(proficiency_level='advanced').count(),
        'not_set': proficiency_breakdown.filter(proficiency_level__isnull=True).count(),
    }
    
    return stats


def sync_organization_student_access(organization):
    """
    Sync access permissions for all students in an organization
    
    Args:
        organization (Organization): The organization to sync
    
    Returns:
        dict: Results of the sync operation
    """
    results = {
        'updated_students': 0,
        'created_approvals': 0,
        'errors': []
    }
    
    students = StudentProfile.objects.filter(organization=organization)
    
    for student_profile in students:
        try:
            # Update student access based on the student's training period
            if student_profile.has_active_training:
                student_profile.has_free_access = True
                student_profile.save()
                results['updated_students'] += 1
                
                # Ensure placement test approval exists
                approval, created = CourseApproval.objects.get_or_create(
                    student=student_profile.user,
                    course=None,
                    defaults={
                        'is_placement_test_paid': True,
                        'payment_amount': 0.00,
                        'payment_reference': f'ORG_{organization.id}_PLACEMENT_FREE',
                        'is_organization_student': True
                    }
                )
                if created:
                    results['created_approvals'] += 1
                
                # Create course approvals for assigned courses
                course_assignments = StudentCourseAssignment.objects.filter(
                    student=student_profile.user,
                    organization=organization,
                    is_active=True
                )
                
                for assignment in course_assignments:
                    approval, created = CourseApproval.objects.get_or_create(
                        student=student_profile.user,
                        course=assignment.course,
                        defaults={
                            'is_placement_test_paid': True,
                            'payment_amount': 0.00,
                            'payment_reference': f'ORG_{organization.id}_COURSE_{assignment.course.id}_FREE',
                            'is_organization_student': True
                        }
                    )
                    if created:
                        results['created_approvals'] += 1
            else:
                # Organization subscription expired, revoke free access
                student_profile.has_free_access = False
                student_profile.save()
                results['updated_students'] += 1
                
        except Exception as e:
            results['errors'].append(f"Error syncing student {student_profile.user.email}: {str(e)}")
    
    return results


def export_organization_data(organization, format='csv'):
    """
    Export organization and student data
    
    Args:
        organization (Organization): The organization to export
        format (str): Export format ('csv', 'excel', 'json')
    
    Returns:
        HttpResponse: File download response
    """
    import csv
    import json
    from django.http import HttpResponse
    from io import StringIO
    
    students = StudentProfile.objects.filter(organization=organization).select_related(
        'user'
    ).prefetch_related('assigned_courses__course', 'user__teacher_assignments__teacher', 'user__teacher_assignments__course')
    
    if format == 'csv':
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{organization.name}_students.csv"'
        
        writer = csv.writer(response)
        writer.writerow([
            'Student ID', 'First Name', 'Last Name', 'Email', 
            'Proficiency Level', 'Assigned Teacher', 'Assigned Courses',
            'Has Free Access', 'Is Active', 'Enrollment Date'
        ])
        
        for student in students:
            assigned_courses = ', '.join([
                assignment.course.title 
                for assignment in student.assigned_courses.filter(is_active=True)
            ])
            
            writer.writerow([
                student.student_id or '',
                student.user.first_name,
                student.user.last_name,
                student.user.email,
                student.get_proficiency_level_display() or '',
                _teachers_text(student.user),
                assigned_courses,
                'Yes' if student.has_free_access else 'No',
                'Yes' if student.is_active else 'No',
                student.enrollment_date.strftime('%Y-%m-%d %H:%M:%S')
            ])
        
        return response
    
    elif format == 'json':
        students_data = []
        for student in students:
            student_data = {
                'student_id': student.student_id,
                'first_name': student.user.first_name,
                'last_name': student.user.last_name,
                'email': student.user.email,
                'proficiency_level': student.proficiency_level,
                'teachers': [
                    {'course': row.course.title if row.course else None, 'teacher': row.teacher.get_full_name()}
                    for row in student.user.teacher_assignments.all()
                ],
                'assigned_courses': [
                    {
                        'id': assignment.course.id,
                        'title': assignment.course.title,
                        'assigned_date': assignment.assigned_date.isoformat()
                    }
                    for assignment in student.assigned_courses.filter(is_active=True)
                ],
                'has_free_access': student.has_free_access,
                'is_active': student.is_active,
                'enrollment_date': student.enrollment_date.isoformat()
            }
            students_data.append(student_data)
        
        export_data = {
            'organization': {
                'id': organization.id,
                'name': organization.name,
                'contact_person': organization.contact_person,
                'contact_email': organization.contact_email,
                'is_active': organization.is_active,
                'start_date': organization.start_date.isoformat() if organization.start_date else None,
                'end_date': organization.end_date.isoformat() if organization.end_date else None,
            },
            'students': students_data,
            'export_date': timezone.now().isoformat(),
            'total_students': len(students_data)
        }
        
        response = HttpResponse(
            json.dumps(export_data, indent=2),
            content_type='application/json'
        )
        response['Content-Disposition'] = f'attachment; filename="{organization.name}_export.json"'
        return response


# accounts/signals.py - Signal handlers for organization management

from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from django.utils import timezone
from .models import Organization, StudentProfile, StudentCourseAssignment, CourseApproval


@receiver(post_save, sender=Organization)
def organization_post_save(sender, instance, created, **kwargs):
    """Handle organization creation and updates"""
    if created:
        # Send notification to admins about new organization
        from notifications.admin_notifications import organization_registration_notification
        organization_registration_notification(instance)
    else:
        # If subscription status changed, sync student access
        if 'update_fields' not in kwargs or 'start_date' in kwargs.get('update_fields', []) or 'end_date' in kwargs.get('update_fields', []):
            sync_organization_student_access(instance)


@receiver(post_save, sender=StudentProfile)
def student_profile_post_save(sender, instance, created, **kwargs):
    """Handle student profile creation and updates"""
    if created and instance.organization:
        # If student is created in an active organization, grant free access
        if instance.has_active_training:
            instance.has_free_access = True
            instance.save(update_fields=['has_free_access'])
            
            # Create placement test approval
            CourseApproval.objects.get_or_create(
                student=instance.user,
                course=None,
                defaults={
                    'is_placement_test_paid': True,
                    'payment_amount': 0.00,
                    'payment_reference': f'ORG_{instance.organization.id}_PLACEMENT_FREE',
                    'is_organization_student': True
                }
            )


@receiver(post_save, sender=StudentCourseAssignment)
def course_assignment_post_save(sender, instance, created, **kwargs):
    """Handle course assignment creation"""
    if created:
        # Create course approval for organization students
        CourseApproval.objects.get_or_create(
            student=instance.student,
            course=instance.course,
            defaults={
                'is_placement_test_paid': True,
                'approved_by': instance.assigned_by,
                'payment_amount': 0.00,
                'payment_reference': f'ORG_{instance.organization.id}_COURSE_{instance.course.id}_FREE',
                'is_organization_student': True
            }
        )
        
        # Send notification
        from notifications.admin_notifications import course_enrollment_notification
        course_enrollment_notification(instance.student, instance.course)


@receiver(pre_delete, sender=StudentProfile)
def student_profile_pre_delete(sender, instance, **kwargs):
    """Handle student profile deletion"""
    # Clean up related course assignments and approvals
    StudentCourseAssignment.objects.filter(student=instance.user).delete()
    CourseApproval.objects.filter(student=instance.user).delete()

def _teachers_text(user):
    """"Course: Teacher; ..." for exports."""
    parts = []
    for row in user.teacher_assignments.all():
        name = row.teacher.get_full_name() or row.teacher.username
        parts.append(f"{row.course.title}: {name}" if row.course else name)
    return "; ".join(parts)

"""Teacher ↔ student links, per course.

A student can have a different teacher in each course (TeacherAssignment).
Rows without a course are general links kept from before teachers were
assigned per course.
"""
from django.db.models import Q


def student_courses(student):
    """Courses the student is taking (enrolled, assigned by an organization, subscribed or scheduled)."""
    from courses.models import Course
    return Course.objects.filter(
        Q(paymentproof__user=student, paymentproof__status='approved')
        | Q(courseapproval__student=student)
        | Q(assigned_students__student=student, assigned_students__is_active=True)
        | Q(subscriptions__student=student)
        | Q(student_periods__student=student)
        | Q(teacher_assignments__student=student)
    ).distinct().order_by('title')


def teacher_for(student, course, fallback=True):
    """The student's teacher for this course.

    With fallback, a student without a teacher for the course gets their
    general (course-less) teacher, if any.
    """
    from .models import TeacherAssignment
    if student is None:
        return None
    rows = TeacherAssignment.objects.filter(student=student).select_related('teacher')
    row = rows.filter(course=course).first() if course is not None else None
    if row is None and (fallback or course is None):
        row = rows.filter(course__isnull=True).first()
    return row.teacher if row else None


def teachers_of(student):
    """[(course or None, teacher)] for the student."""
    from .models import TeacherAssignment
    return [(row.course, row.teacher) for row in
            TeacherAssignment.objects.filter(student=student).select_related('course', 'teacher')]


def students_of(teacher, course=None):
    """Users the teacher teaches (in any course, or in one course).

    For one course, students linked to the teacher without a course
    (general link) count too.
    """
    from .models import TeacherAssignment, User
    rows = TeacherAssignment.objects.filter(teacher=teacher)
    if course is not None:
        rows = rows.filter(Q(course=course) | Q(course__isnull=True))
    return User.objects.filter(id__in=rows.values('student_id'))


def teaches(teacher, student, course=None):
    """Does the teacher teach this student (in this course, or at all)?"""
    from .models import TeacherAssignment
    rows = TeacherAssignment.objects.filter(teacher=teacher, student=student)
    if course is not None:
        rows = rows.filter(Q(course=course) | Q(course__isnull=True))
    return rows.exists()


def set_teacher(student, course, teacher, assigned_by=None):
    """Assign (or with teacher=None, remove) the student's teacher for a course.

    Returns the previous teacher (or None).
    """
    from .models import TeacherAssignment
    row = TeacherAssignment.objects.filter(student=student, course=course).first()
    previous = row.teacher if row else None
    if teacher is None:
        if row:
            row.delete()
        return previous
    if row:
        if row.teacher_id != teacher.id:
            row.teacher = teacher
            row.assigned_by = assigned_by
            row.save(update_fields=['teacher', 'assigned_by', 'assigned_at'])
    else:
        TeacherAssignment.objects.create(student=student, course=course, teacher=teacher, assigned_by=assigned_by)
    return previous


def courses_taught(teacher):
    """Courses the teacher teaches: per-course links, plus the approved
    courses of students linked to them without a course."""
    from courses.models import Course
    from .models import PaymentProof, TeacherAssignment
    rows = TeacherAssignment.objects.filter(teacher=teacher)
    ids = set(rows.exclude(course__isnull=True).values_list('course_id', flat=True))
    general = rows.filter(course__isnull=True).values_list('student_id', flat=True)
    ids.update(PaymentProof.objects.filter(user_id__in=list(general), status='approved')
               .values_list('course_id', flat=True))
    return Course.objects.filter(id__in=ids).order_by('title')

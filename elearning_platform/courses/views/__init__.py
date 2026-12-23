"""courses.views package.

Re-exports every view so `from . import views` / `views.<name>` keep working.
"""
from ._common import (  # noqa: F401
    CourseApproval,
    HAS_ORGANIZATION_MODELS,
    StudentCourseAssignment,
    check_organization_student_access,
    ensure_organization_course_approval,
    get_teacher_courses,
    is_active_user,
    is_admin,
    is_student,
    is_teacher,
    is_teacher_or_admin,
)
from .catalog import (  # noqa: F401
    course_list,
    course_detail,
    course_enroll,
    course_payment,
    payment_pending,
    course_detail_by_id,
)
from .management import (  # noqa: F401
    course_create,
    course_update,
    course_level_create,
    course_level_update,
    teacher_course_management,
    course_admin_detail,
    toggle_course_status,
    admin_course_list,
)
from .student import (  # noqa: F401
    student_course_dashboard,
    mark_content_viewed,
)
from .materials import (  # noqa: F401
    material_list,
    material_create,
    material_update,
    material_delete,
)
from .assignments import (  # noqa: F401
    assignment_list,
    assignment_update,
    assignment_submissions,
    grade_submission,
    student_assignments,
    submission_detail,
    assignment_create,
    assignment_edit,
    assignment_questions,
    assignment_question_choices,
    assignment_detail,
    grade_assignment_submission,
)
from .organization_programs import (  # noqa: F401
    organization_program_enroll,
    organization_programs,
)
from .selfpaced import (  # noqa: F401
    course_curriculum,
    course_learn,
    course_students,
    lesson_complete,
    lesson_edit,
    lesson_view,
)

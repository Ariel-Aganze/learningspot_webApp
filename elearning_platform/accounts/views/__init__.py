"""accounts.views package.

Re-exports every view so `from . import views` / `views.<name>` keep working.
"""
from ._common import (  # noqa: F401
    is_admin,
    is_teacher,
    logger,
)
from .auth import (  # noqa: F401
    signup_view,
    login_view,
    forgot_password,
    password_reset_done,
    password_reset_confirm,
)
from .dashboards import (  # noqa: F401
    student_dashboard,
    teacher_dashboard,
    admin_dashboard,
    calculate_quiz_stats,
    student_organization_dashboard,
)
from .users import (  # noqa: F401
    payment_approval,
    assign_teacher,
    toggle_user_status,
    create_teacher,
    set_student_dates,
    assign_student_id,
    update_profile,
    teacher_update_profile,
    set_course_periods,
    create_student,
    user_management,
    create_user,
    edit_user,
    change_user_role,
    reset_user_password,
    delete_user,
    bulk_user_actions,
    update_payment_settings,
)
from .media import (  # noqa: F401
    media_management,
    delete_media_file,
    bulk_delete_media,
    cleanup_orphaned_files,
)
from .sessions import (  # noqa: F401
    session_heartbeat,
    extend_session,
    session_status,
    secure_logout,
    force_logout_all_sessions,
    admin_session_management,
)
from .organizations import (  # noqa: F401
    create_organization,
    update_organization,
    set_organization_period,
    create_organization_with_students,
    update_organization_with_students,
    create_organization_student,
    update_organization_student,
    organization_list,
    organization_detail,
    bulk_assign_courses,
    toggle_organization_status,
    get_student_courses_ajax,
    validate_student_email_ajax,
    check_organization_student_access,
    get_student_data_ajax,
)
from .organizations import (  # noqa: F401
    add_organization_enrollment,
    review_organization_enrollment,
)

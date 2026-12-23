"""quizzes.views package.

Re-exports every view so `from . import views` / `views.<name>` keep working.
"""
from ._common import (  # noqa: F401
    get_quiz_attempt,
    get_quiz_questions,
    handle_placement_test_notifications,
    is_admin,
    is_teacher_or_admin,
    logger,
    process_quiz_answer_form,
)
from .management import (  # noqa: F401
    quiz_list,
    create_quiz,
    edit_quiz,
    edit_quiz_questions,
    edit_question_choices,
    quiz_detail,
    delete_quiz,
    set_quiz_deadline,
    update_question_order,
)
from .analytics import (  # noqa: F401
    quiz_analytics,
    grade_submissions,
)
from .taking import (  # noqa: F401
    student_quiz_list,
    take_placement_test,
    start_quiz,
    take_quiz,
    update_timer,
    get_timer,
)
from .results import (  # noqa: F401
    quiz_results,
    quiz_review,
)

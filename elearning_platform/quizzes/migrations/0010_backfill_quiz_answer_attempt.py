from django.db import migrations


def backfill_canonical_fields(apps, schema_editor):
    """Copy legacy QuizAnswer.attempt into quiz_attempt before dropping it.

    QuizAttempt.student is already NOT NULL and was always kept in sync with
    the legacy `user` column, so only answers need backfilling. Rows that would
    collide with an existing (quiz_attempt, question/quiz_question) answer are
    stale duplicates and are left untouched (their quiz_attempt stays NULL).
    """
    QuizAnswer = apps.get_model("quizzes", "QuizAnswer")
    for answer in QuizAnswer.objects.filter(quiz_attempt__isnull=True, attempt__isnull=False).iterator():
        clash = QuizAnswer.objects.filter(quiz_attempt_id=answer.attempt_id)
        if answer.question_id and clash.filter(question_id=answer.question_id).exists():
            continue
        if answer.quiz_question_id and clash.filter(quiz_question_id=answer.quiz_question_id).exists():
            continue
        answer.quiz_attempt_id = answer.attempt_id
        answer.save(update_fields=["quiz_attempt"])



class Migration(migrations.Migration):

    dependencies = [
        ('quizzes', '0009_quiz_available_from_quiz_available_until_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_canonical_fields, migrations.RunPython.noop),
    ]

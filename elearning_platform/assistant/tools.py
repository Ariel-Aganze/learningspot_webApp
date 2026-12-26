"""Study tools for students and teaching tools for teachers.

Each tool has a form (what the person fills in), a prompt, an optional JSON
schema for structured answers, and a renderer that turns the answer into
safe HTML for the page.
"""
from dataclasses import dataclass
from typing import Callable, Optional
from urllib.parse import quote_plus

from django import forms
from django.template.loader import render_to_string

from . import prompts
from .formatting import to_html

LEVELS = [("beginner", "Beginner"), ("intermediate", "Intermediate"), ("advanced", "Advanced")]
LANGUAGES = [("English", "English"), ("French", "French"), ("Kinyarwanda", "Kinyarwanda")]
STYLES = {
    "simple": "in simpler words, as if to someone meeting the topic for the first time",
    "examples": "with several everyday examples from life in Rwanda",
    "steps": "step by step, one small idea at a time",
    "analogy": "using a comparison (analogy) with something familiar",
    "activity": "as a short classroom activity the teacher can run, with steps and timing",
}


def _textarea(rows=4, placeholder=""):
    return forms.Textarea(attrs={"rows": rows, "placeholder": placeholder})


class ExplainForm(forms.Form):
    topic = forms.CharField(max_length=2000, label="What do you want explained?",
                            widget=_textarea(3, "e.g. When do I use the present perfect?"))
    style = forms.ChoiceField(choices=[("simple", "In simpler words"), ("examples", "With everyday examples"),
                                       ("steps", "Step by step"), ("analogy", "With a comparison")])
    level = forms.ChoiceField(choices=LEVELS)
    language = forms.ChoiceField(choices=LANGUAGES, label="Answer in")


class TeacherExplainForm(ExplainForm):
    topic = forms.CharField(max_length=4000, label="Topic or concept students find hard",
                            widget=_textarea(3, "e.g. Reported speech, or paste a paragraph from your lesson"))
    style = forms.ChoiceField(choices=[("simple", "In simpler words"), ("examples", "With everyday examples"),
                                       ("steps", "Step by step"), ("analogy", "With a comparison"),
                                       ("activity", "As a classroom activity")])


class PracticeForm(forms.Form):
    topic = forms.CharField(max_length=2000, label="Topic to practise",
                            widget=_textarea(2, "e.g. Irregular verbs in the past simple"))
    level = forms.ChoiceField(choices=LEVELS)
    count = forms.IntegerField(min_value=3, max_value=10, initial=5, label="Questions")
    language = forms.ChoiceField(choices=LANGUAGES, label="Language")


class QuizForm(forms.Form):
    material = forms.CharField(max_length=8000, label="Topic, or paste the lesson text",
                               widget=_textarea(6, "Paste a reading, lesson notes, or just name the topic"))
    level = forms.ChoiceField(choices=LEVELS)
    count = forms.IntegerField(min_value=3, max_value=15, initial=8, label="Questions")
    kind = forms.ChoiceField(choices=[("multiple_choice", "Multiple choice"),
                                      ("true_false", "True / false"), ("mixed", "Mixed")], label="Type")
    language = forms.ChoiceField(choices=LANGUAGES, label="Language")


class PlanForm(forms.Form):
    course = forms.ChoiceField(label="Course")
    days = forms.IntegerField(min_value=1, max_value=7, initial=4, label="Days per week")
    minutes = forms.IntegerField(min_value=10, max_value=180, initial=30, label="Minutes per day")
    goal = forms.CharField(max_length=300, required=False, label="Your goal (optional)",
                           widget=forms.TextInput(attrs={"placeholder": "e.g. Speak confidently in job interviews"}))
    language = forms.ChoiceField(choices=LANGUAGES, label="Answer in")

    def __init__(self, *args, courses=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.courses = {str(c.id): c for c in courses}
        self.fields["course"].choices = [(str(c.id), c.title) for c in courses]


class ResourcesForm(forms.Form):
    topic = forms.CharField(max_length=1000, label="Topic",
                            widget=_textarea(2, "e.g. Writing a professional email"))
    level = forms.ChoiceField(choices=LEVELS)
    language = forms.ChoiceField(choices=LANGUAGES, label="Language")


class WriteForm(forms.Form):
    kind = forms.ChoiceField(label="What to write", choices=[
        ("course", "Course description"), ("lesson", "Lesson introduction"),
        ("assignment", "Assignment instructions"), ("announcement", "Message to students")])
    title = forms.CharField(max_length=200, label="Title")
    notes = forms.CharField(max_length=3000, required=False, label="Key points (optional)",
                            widget=_textarea(4, "What it covers, who it's for, deadlines, what to hand in…"))
    level = forms.ChoiceField(choices=LEVELS)
    language = forms.ChoiceField(choices=LANGUAGES, label="Language")


# ---------------------------------------------------------------------------
# Structured answers
# ---------------------------------------------------------------------------

QUESTIONS_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "choices": {"type": "array", "items": {"type": "string"}},
                    "answer": {"type": "integer", "description": "Index of the correct choice, starting at 0"},
                    "explanation": {"type": "string", "description": "One or two sentences on why it is right"},
                },
                "required": ["question", "choices", "answer", "explanation"],
            },
        },
    },
    "required": ["questions"],
}

RESOURCES_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["video", "exercise", "reading"]},
                    "title": {"type": "string", "description": "What to look for, as a short title"},
                    "why": {"type": "string", "description": "One sentence on how it helps"},
                    "search": {"type": "string", "description": "A good web search query to find it"},
                },
                "required": ["kind", "title", "why", "search"],
            },
        },
    },
    "required": ["items"],
}


def clean_questions(data, limit=15):
    questions = []
    for q in (data or {}).get("questions", [])[:limit]:
        choices = [str(c).strip() for c in q.get("choices", []) if str(c).strip()][:6]
        answer = q.get("answer")
        if not str(q.get("question", "")).strip() or len(choices) < 2:
            continue
        if not isinstance(answer, int) or not 0 <= answer < len(choices):
            continue
        questions.append({"question": str(q["question"]).strip(), "choices": choices, "answer": answer,
                          "options": [{"index": i, "letter": "ABCDEF"[i], "text": c} for i, c in enumerate(choices)],
                          "answer_letter": "ABCDEF"[answer], "explanation": str(q.get("explanation", "")).strip()})
    return questions


def questions_as_text(questions):
    blocks = []
    for n, q in enumerate(questions, 1):
        lines = [f"{n}. {q['question']}"]
        lines += [f"   {'ABCDEF'[i]}) {c}" for i, c in enumerate(q["choices"])]
        lines.append(f"   Answer: {q['answer_letter']}" + (f" ({q['explanation']})" if q["explanation"] else ""))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


SEARCH = {
    "video": ("https://www.youtube.com/results?search_query=", "bi-play-btn", "Video"),
    "exercise": ("https://www.google.com/search?q=", "bi-pencil-square", "Exercise"),
    "reading": ("https://www.google.com/search?q=", "bi-book", "Reading"),
}


def clean_resources(data):
    items = []
    for item in (data or {}).get("items", [])[:9]:
        kind = item.get("kind") if item.get("kind") in SEARCH else "reading"
        search = str(item.get("search") or item.get("title") or "").strip()[:150]
        if not search:
            continue
        base, icon, label = SEARCH[kind]
        items.append({"kind": kind, "icon": icon, "label": label, "title": str(item.get("title", search)).strip(),
                      "why": str(item.get("why", "")).strip(), "url": base + quote_plus(search)})
    return items


# ---------------------------------------------------------------------------
# The tools
# ---------------------------------------------------------------------------

@dataclass
class Tool:
    name: str
    title: str
    roles: tuple
    form: type
    system: str
    prompt: Callable
    render: Callable
    schema: Optional[dict] = None
    max_tokens: int = 1500


def _markdown(result, form, **_):
    return render_to_string("assistant/_answer.html", {"html": to_html(result)})


def _questions(result, form, teacher=False, **_):
    questions = clean_questions(result)
    if not questions:
        return render_to_string("assistant/_answer.html", {"html": "<p>Sorry, no questions came back. Please try again.</p>"})
    return render_to_string("assistant/_questions.html", {
        "questions": questions, "teacher": teacher, "as_text": questions_as_text(questions)})


def _resources(result, form, **_):
    return render_to_string("assistant/_resources.html", {"items": clean_resources(result)})


def _explain_prompt(form, **_):
    d = form.cleaned_data
    return (f"Explain this {STYLES[d['style']]}. Level: {d['level']}. Write in {d['language']}. "
            f"End with one short question the learner can use to check they understood.\n\n"
            f"Topic:\n{d['topic']}")


def _teacher_explain_prompt(form, **_):
    d = form.cleaned_data
    return (f"Give a teacher an alternative way to explain this to {d['level']} students, "
            f"{STYLES[d['style']]}. Write in {d['language']}. Include a quick check-for-understanding question "
            f"and one common mistake to watch for.\n\nTopic:\n{d['topic']}")


def _practice_prompt(form, **_):
    d = form.cleaned_data
    return (f"Write {d['count']} multiple-choice practice questions (4 choices each, one correct) for a "
            f"{d['level']} learner, in {d['language']}, about:\n{d['topic']}\n"
            "Vary the difficulty a little. Explanations must be short and encouraging.")


def _quiz_prompt(form, **_):
    d = form.cleaned_data
    kind = {"multiple_choice": "multiple-choice questions with 4 choices each",
            "true_false": 'true/false questions (choices exactly ["True", "False"])',
            "mixed": "a mix of multiple-choice (4 choices) and true/false questions"}[d["kind"]]
    return (f"Write {d['count']} {kind} for {d['level']} students, in {d['language']}, with exactly one "
            f"correct answer each and a one-sentence explanation. Base them on this material:\n\n{d['material']}")


def _plan_prompt(form, request=None, **_):
    from .knowledge import student_facts
    d = form.cleaned_data
    course = form.courses[d["course"]]
    goal = f" Their goal: {d['goal']}." if d.get("goal") else ""
    return (f"Make a one-week study plan for the course \"{course.title}\": {d['days']} days a week, about "
            f"{d['minutes']} minutes a day.{goal} Use the student's real progress, next lessons, assignments, "
            f"quizzes and classes below, putting anything due soon first. Give each study day a short list of "
            f"tasks with minutes, then two tips. Write in {d['language']}. Don't invent lessons or deadlines "
            f"that aren't listed; for extra practice, suggest general activities.\n\n{student_facts(request.user)}")


def _resources_prompt(form, **_):
    d = form.cleaned_data
    return (f"Suggest 6 supplementary resources for a {d['level']} learner studying: {d['topic']}. Mix videos, "
            f"exercises and readings. Describe what to look for (do not give URLs); for each, give a precise "
            f"web search query that will find good free material. Write titles and reasons in {d['language']}.")


def _write_prompt(form, **_):
    d = form.cleaned_data
    what = {"course": "an engaging course description (what students learn, who it's for, how it works) of "
                      "about 120 words, followed by 4 to 6 bullet-point learning outcomes",
            "lesson": "a short lesson introduction (about 80 words) with 3 learning objectives",
            "assignment": "clear assignment instructions: the task, numbered steps, what to hand in, and how "
                          "it will be assessed",
            "announcement": "a short, friendly message from the teacher to students"}[d["kind"]]
    notes = d.get("notes") or "(none)"
    return (f"Write {what}, for {d['level']} students, in {d['language']}.\nTitle: {d['title']}\n"
            f"Key points from the teacher:\n{notes}")


TOOLS = {t.name: t for t in [
    Tool("explain", "Explain it another way", ("student", "staff"), ExplainForm, prompts.TUTOR,
         _explain_prompt, _markdown),
    Tool("practice", "Practice questions", ("student", "staff"), PracticeForm, prompts.TUTOR,
         _practice_prompt, _questions, QUESTIONS_SCHEMA, 3000),
    Tool("plan", "My study plan", ("student",), PlanForm, prompts.TUTOR, _plan_prompt, _markdown),
    Tool("resources", "Extra videos, exercises and readings", ("student", "staff"), ResourcesForm, prompts.TUTOR,
         _resources_prompt, _resources, RESOURCES_SCHEMA),
    Tool("quiz", "Quiz questions", ("staff",), QuizForm, prompts.TEACHER, _quiz_prompt, _questions,
         QUESTIONS_SCHEMA, 4000),
    Tool("teach", "Explain it another way", ("staff",), TeacherExplainForm, prompts.TEACHER,
         _teacher_explain_prompt, _markdown),
    Tool("write", "Write a description or instructions", ("staff",), WriteForm, prompts.TEACHER,
         _write_prompt, _markdown),
]}

STUDENT_TOOLS = ["explain", "practice", "plan", "resources"]
TEACHER_TOOLS = ["quiz", "teach", "write", "resources"]


def make_form(tool, request, data=None):
    if tool.form is PlanForm:
        from .knowledge import student_course_names
        form = PlanForm(data, courses=student_course_names(request.user), prefix=tool.name)
    else:
        form = tool.form(data, prefix=tool.name)
    for field in form.fields.values():
        css = "form-select" if isinstance(field.widget, forms.Select) else "form-control"
        field.widget.attrs.setdefault("class", css)
    return form


# ---------------------------------------------------------------------------
# "Explain this lesson" on self-paced lesson pages
# ---------------------------------------------------------------------------

LESSON_MODES = {
    "simpler": "Explain the main ideas of this lesson again in simpler words, with short examples.",
    "examples": "Give 4 or 5 new, everyday examples (from life in Rwanda where it fits) that illustrate this lesson.",
    "summary": "Summarise this lesson as 5 to 7 key points to remember, then one tip to practise it.",
    "practice": "Write 5 multiple-choice questions (4 choices, one correct) to check understanding of this lesson.",
}


def lesson_prompt(lesson, mode):
    from django.utils.html import strip_tags
    body = " ".join(strip_tags(lesson.body or "").split())[:8000]
    module = lesson.module
    material = body or "(This lesson is a video/audio/document without text. Work from the titles and descriptions.)"
    return (f"{LESSON_MODES[mode]}\n\nCourse: {module.course.title}\nModule: {module.title}\n"
            f"{('Module description: ' + module.description) if module.description else ''}\n"
            f"Lesson: {lesson.title} ({lesson.get_lesson_type_display()})\n\nLesson text:\n{material}")

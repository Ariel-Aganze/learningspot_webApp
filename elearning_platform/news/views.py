from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .formatting import render_article
from .forms import ArticleForm
from .models import Article


def is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin")


admin_required = user_passes_test(is_admin)


# --- Public -------------------------------------------------------------------

def article_list(request):
    articles = Article.live().select_related("author")
    category = request.GET.get("category", "")
    search = request.GET.get("q", "").strip()
    if category in dict(Article.CATEGORY_CHOICES):
        articles = articles.filter(category=category)
    if search:
        articles = articles.filter(Q(title__icontains=search) | Q(summary__icontains=search) | Q(body__icontains=search))

    page = Paginator(articles.order_by("-is_featured", "-published_at"), 9).get_page(request.GET.get("page"))
    featured = None
    if page.number == 1 and not category and not search and page.object_list and page.object_list[0].is_featured:
        featured = page.object_list[0]
    return render(request, "news/article_list.html", {
        "page": page,
        "featured": featured,
        "category": category,
        "search": search,
        "categories": Article.CATEGORY_CHOICES,
    })


def article_detail(request, slug):
    article = get_object_or_404(Article.objects.select_related("author"), slug=slug)
    if not article.is_live:
        if not is_admin(request.user):
            raise Http404
    elif not is_admin(request.user):
        seen = request.session.setdefault("news_seen", [])
        if article.id not in seen:
            Article.objects.filter(id=article.id).update(views=F("views") + 1)
            request.session["news_seen"] = (seen + [article.id])[-200:]

    related = (Article.live().filter(category=article.category).exclude(id=article.id)[:3]
               or Article.live().exclude(id=article.id)[:3])
    return render(request, "news/article_detail.html", {
        "article": article,
        "related": related,
        "share_url": request.build_absolute_uri(article.get_absolute_url()),
        "cover_absolute": (request.build_absolute_uri(article.cover_src)
                           if article.cover_src and article.cover_src.startswith("/") else article.cover_src),
    })


# --- Admin --------------------------------------------------------------------

@login_required
@admin_required
def manage(request):
    status = request.GET.get("status", "")
    articles = Article.objects.select_related("author")
    if status in ("draft", "published"):
        articles = articles.filter(status=status)
    return render(request, "news/manage.html", {
        "articles": Paginator(articles.order_by("-updated_at"), 30).get_page(request.GET.get("page")),
        "status": status,
        "counts": {
            "published": Article.objects.filter(status="published").count(),
            "draft": Article.objects.filter(status="draft").count(),
        },
        "now": timezone.now(),
    })


@login_required
@admin_required
def edit(request, article_id=None):
    article = get_object_or_404(Article, id=article_id) if article_id else None
    form = ArticleForm(request.POST or None, request.FILES or None, instance=article)
    if request.method == "POST" and form.is_valid():
        article = form.save(commit=False)
        if not article.author_id:
            article.author = request.user
        action = request.POST.get("save_action", "draft")
        if action == "publish":
            article.status = "published"
        elif action == "unpublish":
            article.status = "draft"
        article.save()
        if action == "publish":
            when = article.published_at
            if when and when > timezone.now():
                messages.success(request, f"Scheduled: it will appear on the website on {when:%b %d, %Y at %H:%M}.")
            else:
                messages.success(request, "Published! It is now on the website.")
        elif action == "unpublish":
            messages.info(request, "Moved back to drafts. It is no longer on the website.")
        else:
            messages.success(request, "Saved.")
        if request.POST.get("then") == "view":
            return redirect(article.get_absolute_url())
        return redirect("news:edit", article_id=article.id)
    return render(request, "news/edit.html", {"form": form, "article": article})


@login_required
@admin_required
@require_POST
def preview_body(request):
    """Live preview of the article text while writing."""
    return HttpResponse(render_article(request.POST.get("body", "")))


@login_required
@admin_required
@require_POST
def delete(request, article_id):
    article = get_object_or_404(Article, id=article_id)
    if article.cover_image:
        article.cover_image.delete(save=False)
    article.delete()
    messages.success(request, f"“{article.title}” deleted.")
    return redirect("news:manage")


@login_required
@admin_required
@require_POST
def to_newsletter(request, article_id):
    """Start a newsletter draft that announces this article."""
    from newsletter.models import Newsletter

    article = get_object_or_404(Article, id=article_id)
    url = request.build_absolute_uri(article.get_absolute_url())
    body = f"{article.excerpt}\n\nRead the full article: {url}"
    newsletter = Newsletter.objects.create(subject=article.title, body=body, created_by=request.user)
    messages.success(request, "Newsletter draft created from the article. Check it, then send.")
    return redirect(reverse("newsletter:detail", args=[newsletter.id]))

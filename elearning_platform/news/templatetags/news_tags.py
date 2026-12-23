from django import template

from ..formatting import render_article
from ..models import Article

register = template.Library()


@register.filter
def article_html(source):
    return render_article(source)


@register.inclusion_tag("news/_latest.html")
def latest_news(limit=3):
    """'Latest news' for the home page. Renders nothing when there are no articles."""
    return {"articles": list(Article.live().select_related("author")[:limit])}

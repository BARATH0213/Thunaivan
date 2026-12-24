from django import template

from core.i18n_ta import get_request_lang, translate

register = template.Library()


@register.simple_tag(takes_context=True)
def t(context, text):
    """Render bilingual English / Tamil UI string based on active session language."""
    request = context.get('request')
    lang = context.get('th_lang') or get_request_lang(request)
    return translate(str(text), lang)

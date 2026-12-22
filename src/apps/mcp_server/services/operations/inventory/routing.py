"""Inspect Admin routing without dispatching any view, including per-record history."""

from django.contrib import admin
from django.urls import URLResolver, get_resolver

FRAMEWORK = ("add", "change", "delete", "changelist", "confirm_change", "confirm_action")


def history_name(model, ma):
    name = f"{model._meta.app_label}_{model._meta.model_name}_history"
    if getattr(ma.history_view, "__func__", None) is admin.ModelAdmin.history_view:
        if any(getattr(url, "name", None) == name for url in ma.get_urls()):
            return name
    return None


def custom_urls(model, ma):
    prefix = f"{model._meta.app_label}_{model._meta.model_name}_"
    standard = {prefix + s for s in FRAMEWORK}
    if history := history_name(model, ma):
        standard.add(history)
    for url in ma.get_urls():
        if getattr(url, "name", None) in standard or (
            not getattr(url, "name", None) and str(url.pattern) == "<path:object_id>/"
        ):
            continue
        yield from routes([url])


def routes(patterns):
    for url in patterns:
        if isinstance(url, URLResolver):
            yield from routes(url.url_patterns)
        else:
            yield url.name or f"unnamed {url.pattern}"


def global_urls():
    model_prefixes = {f"{m._meta.app_label}/{m._meta.model_name}/" for m in admin.site._registry}
    for url in admin.site.get_urls():
        if str(url.pattern) not in model_prefixes and str(url.pattern) != r"(?P<url>.*)$":
            yield from routes([url])
    for url in get_resolver().url_patterns:
        if str(url.pattern).startswith("admin/") and str(url.pattern) != "admin/":
            yield from routes([url])

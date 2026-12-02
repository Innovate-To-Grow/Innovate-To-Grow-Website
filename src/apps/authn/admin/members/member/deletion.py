"""Deleting a whole member takes their own contact emails and phones with them.

Django's delete page (``get_deleted_objects``) asks the registered admin of every cascaded row for delete permission,
and the Contact Emails admin refuses an owned primary (a member's sign-in address is never deleted on its own). So
every member with a primary email showed "lacking permissions" and both the delete page and "Delete selected members"
answered 403. When the member goes, their rows go with them: for a contact email or phone owned by one of the members
being deleted only the model's delete permission is asked, not the per-row refusal. Every other cascaded row, and a
contact email deleted on its own page, is checked as before. The lockout rules stay in ``lockout``.
"""

from django.contrib.admin.utils import get_deleted_objects

from ....models import ContactEmail, ContactPhone

OWN_CONTACT_MODELS = (ContactEmail, ContactPhone)


class _OwnContactsAdmin:
    """A contact admin seen from the member delete page: the deleted members' own rows need the model permission."""

    def __init__(self, model_admin, member_ids):
        self._model_admin = model_admin
        self._member_ids = member_ids

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.member_id in self._member_ids:
            return self._model_admin.has_delete_permission(request)
        return self._model_admin.has_delete_permission(request, obj)

    def __getattr__(self, name):
        return getattr(self._model_admin, name)


class _MemberDeletionSite:
    """The admin site as ``get_deleted_objects`` reads it, with the contact admins wrapped."""

    def __init__(self, admin_site, member_ids):
        self._admin_site = admin_site
        self._member_ids = member_ids

    def get_model_admin(self, model):
        model_admin = self._admin_site.get_model_admin(model)
        if model in OWN_CONTACT_MODELS:
            return _OwnContactsAdmin(model_admin, self._member_ids)
        return model_admin

    def __getattr__(self, name):
        return getattr(self._admin_site, name)


class MemberDeletionMixin:
    """``MemberAdmin``: the delete page and "Delete selected members" let the members' own contacts cascade."""

    def get_deleted_objects(self, objs, request):
        member_ids = {member.pk for member in objs}
        return get_deleted_objects(objs, request, _MemberDeletionSite(self.admin_site, member_ids))

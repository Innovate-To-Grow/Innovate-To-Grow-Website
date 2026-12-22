from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.hashers import make_password

from apps.authn.models import ContactEmail


class EmailAuthBackend(ModelBackend):
    """
    Authenticate by email via ContactEmail (verified).
    """

    # noinspection PyUnusedLocal
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get("email")
        if not username or password is None:
            return None

        # A verified address that is not linked to a member (an unlinked subscriber row) signs nobody in.
        contact = (
            ContactEmail.objects.select_related("member")
            .filter(email_address__iexact=username, verified=True, member__isnull=False)
            .first()
        )
        if contact is None:
            # Pay the hashing cost an existing account would, so the response time does not tell the two apart.
            make_password(password)
            return None

        user = contact.member
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

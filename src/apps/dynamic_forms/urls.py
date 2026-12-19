"""Public and member API of dynamic forms, mounted at ``dynamic-forms/`` (the SPA calls ``/api/dynamic-forms/...``)."""

from django.urls import path

from .views import (
    FormCodeSendView,
    FormCodeVerifyView,
    FormDefinitionView,
    FormDraftView,
    FormMemberContextView,
    FormResponsesView,
    FormSessionView,
    FormUploadDetailView,
    FormUploadsView,
    OwnResponseView,
)

app_name = "dynamic_forms"

urlpatterns = [
    path("<slug:slug>/", FormDefinitionView.as_view(), name="definition"),
    path("<slug:slug>/me/", FormMemberContextView.as_view(), name="member-context"),
    path("<slug:slug>/responses/", FormResponsesView.as_view(), name="responses"),
    path("<slug:slug>/responses/<uuid:response_id>/", OwnResponseView.as_view(), name="response-detail"),
    path("<slug:slug>/draft/", FormDraftView.as_view(), name="draft"),
    path("<slug:slug>/session/", FormSessionView.as_view(), name="session"),
    path("<slug:slug>/uploads/", FormUploadsView.as_view(), name="uploads"),
    path("<slug:slug>/uploads/<uuid:upload_id>/", FormUploadDetailView.as_view(), name="upload-detail"),
    path("<slug:slug>/verification/send/", FormCodeSendView.as_view(), name="verification-send"),
    path("<slug:slug>/verification/verify/", FormCodeVerifyView.as_view(), name="verification-verify"),
]

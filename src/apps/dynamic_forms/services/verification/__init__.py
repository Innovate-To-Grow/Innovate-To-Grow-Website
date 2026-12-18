"""Form-scoped verification of email/phone answers (DESIGN 5.7) on top of authn's ``dynamic_form`` challenges.

- ``context``: the proof context (form, version, field, principal) and which questions take a code.
- ``codes``: resolving a send/verify request, sending through ``guarded_send``, and checking a code.
- ``proofs``: consuming a proof at submit, inside the submission's transaction.

A form proof never touches the account: it creates no member, verifies no account contact and signs nobody in.
"""

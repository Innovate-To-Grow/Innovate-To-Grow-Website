"""Respondent submissions through the public and member API (DESIGN section 5).

- ``common``: API errors, the respondent principal, form/version/access gates, result bodies.
- ``answers``: answer validation and snapshots (account values, verified contacts, uploads).
- ``flows``: submit, own-response editing, drafts, the member context and the public definition.

Import from the submodules: this package stays empty so ``verification`` and ``uploads`` can depend on ``common``
without import cycles.
"""

"""Who may administer and how sign-in is protected: admin invitations (``invitation``: accepting one makes the member
an Admin), the RSA key pairs that encrypt passwords in transit (``rsa_keypair``), the send-verification
(proof-of-work) settings (``send_verification``) and the view-only pages for the JWT token tables that record which
refresh tokens were issued and revoked (``token_blacklist``)."""

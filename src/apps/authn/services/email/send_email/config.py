PURPOSE_SUBJECTS = {
    "register": "Verify your email - Innovate to Grow",
    "login": "Your login code - Innovate to Grow",
    "password_reset": "Password reset code - Innovate to Grow",
    "password_change": "Password change code - Innovate to Grow",
    "account_delete": "Delete account code - Innovate to Grow",
    "contact_email_verify": "Verify your contact email - Innovate to Grow",
    "event_registration": "Verify your event registration email - Innovate to Grow",
    "admin_login": "Admin login code - Innovate to Grow",
    "dynamic_form": "Your form verification code - Innovate to Grow",
    "account_update": "Confirm your account change - Innovate to Grow",
}

PURPOSE_DISPLAY = {
    "register": "verify your email address",
    "login": "sign in to your account",
    "password_reset": "reset your password",
    "password_change": "change your password",
    "account_delete": "delete your account",
    "contact_email_verify": "verify your contact email",
    "event_registration": "verify your secondary email for event registration",
    "admin_login": "sign in to the admin panel",
    "dynamic_form": "verify the email address you entered on a form",
    "account_update": "confirm a change to your account",
}

PUBLIC_LINK_LABELS = {
    "login": "Sign In to Your Account",
    "subscribe": "Continue to Newsletter",
    "event_registration": "Continue to Event Registration",
    "register": "Continue Registration",
}

PUBLIC_LINK_DESCRIPTIONS = {
    "login": "Use this secure link within the next 10 minutes to sign in instantly.",
    "subscribe": ("Use this secure link within the next 10 minutes to continue with your newsletter access."),
    "event_registration": ("Use this secure link within the next 10 minutes to continue with event registration."),
    "register": ("Use this secure link within the next 10 minutes to continue setting up your account."),
}

# The email-monitoring category (``apps.core.models.EmailCategory`` values) each code purpose is filed under on
# Mail → Delivery Operations → Email Monitoring.
PURPOSE_CATEGORIES = {
    "register": "verification",
    "contact_email_verify": "verification",
    "event_registration": "verification",
    "login": "sign_in",
    "admin_login": "sign_in",
    "password_reset": "password",
    "password_change": "password",
    "account_delete": "account",
    "dynamic_form": "verification",
    "account_update": "account",
}

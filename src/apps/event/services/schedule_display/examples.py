"""Ready-made HTML for the custom HTML blocks: what a new block starts with, and the examples its Start from an example
buttons put in. Apart from their comments they pass the site's sanitizer unchanged (a test pins that), they use classes
rather than style="…" (which the sanitizer removes), and they use synced info such as ``{{event_name}}``, which the site
fills in (winnersPlaceholders.ts; ``placeholders.py`` lists it for the admin). The ``schedule-winners-custom-*``
classes are the site's (scheduleWinnersCustom.css)."""

CUSTOM_HTML_EXAMPLE = """\
<!-- Example: a thank-you box. Change the words and the link, or replace it all. -->
<!-- Words in double curly brackets, like {{event_name}}, show synced info: the site fills them in. -->
<!-- Allowed: headings, paragraphs, lists, links, images, tables and class="...". -->
<!-- Left out on the site: scripts, style="...", on...= attributes and javascript: links. -->
<div class="itg-well schedule-winners-custom-center">
  <p><strong>Thank you to our sponsors and judges!</strong></p>
  <p>Their support makes the {{event_name}} awards possible.
    <a href="/acknowledgement">Meet our partners and sponsors</a></p>
</div>
"""

# The Start from an example buttons, in order: a key, the button's words and the HTML it puts in the box.
CUSTOM_HTML_EXAMPLES = (
    {
        "key": "banner",
        "label": "Big congratulations banner",
        "html": """\
<div class="schedule-winners-custom-banner">
  <h2>Congratulations to {{winner 1}}!</h2>
  <p>Winner of the {{award 1}} at the {{event_name}}.</p>
</div>
""",
    },
    {
        "key": "spotlight",
        "label": "Winner spotlight card",
        "html": """\
<div class="schedule-winners-custom-card">
  <p class="schedule-winners-custom-eyebrow">{{award 1}}</p>
  <h3>{{winner 1 name}}</h3>
  <p>Congratulations from everyone at the {{event_name}}!</p>
</div>
""",
    },
    {
        "key": "thanks",
        "label": "Sponsor thank-you line",
        "html": """\
<p class="schedule-winners-custom-center">Thank you to the sponsors of the {{award 1}}, and to every judge and
  volunteer who made the {{event_name}} possible. <a href="/acknowledgement">Meet our sponsors</a></p>
""",
    },
)

# Site AI Usage Dashboard

Open **System Intelligence → Usage & Logs** at `/admin/system-intelligence/usage/`.
The cards, daily charts, provider and model table, and feature table cover today
and the previous 29 calendar days in the site time zone (America/Los_Angeles).
All views use the same site records. Viewing or refreshing the dashboard needs
no AWS credentials or CloudWatch permissions.

## What counts

Each completed model call counts once, including public chat, past-project AI
search, inbox scam review, and admin connection tests. A successful retry counts
once. A model answer still counts if loading search results later fails.
Blocked requests, searches with no candidates, and failed attempts add nothing.

Input and output use the token counts available to the application. Chat and
search estimate tokens when the provider reports no usable total. A missing
input or output count contributes zero to that column. Use provider billing
reports for charges and [Assistant and AI search limits](assistant-limits.md)
for budget enforcement.

## Coverage and privacy

Daily counters store the date, feature, provider name at the time of the call,
model ID, token counts and invocation count. They contain no prompts, replies,
email content, credentials or visitor identifiers. Disabling conversation
logging or deleting conversations leaves these counters intact.

For earlier activity, the dashboard also reads retained chat and search messages
with positive token usage that have no matching counter entry. Each new message
records whether its call was already counted. Older messages identify providers
by preset, with bare model IDs representing Bedrock. Deleted or unlogged calls
and earlier mail reviews and connection tests cannot be reconstructed.

The admin JSON feed at `/admin/system-intelligence/usage/data/` returns the
aggregate `usage` object. Results are cached for up to 60 seconds. **Refresh**
uses `?force=1` to recompute and update the cache.

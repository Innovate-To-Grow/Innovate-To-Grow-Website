# I2G Admin approval checks in Chromium

Code `ca81b3ae26e3ccf865bd1db4617bffd56a8b0545` · 2026-12-28

The project MCP test client submitted requests against isolated PostgreSQL fixtures. Chromium opened Django Admin, submitted decisions and checked the resulting pages. The tests checked execution separately through MCP and the database. All records were synthetic. No messages or delivery jobs were created.

Checked 15 decision pages and 15 history views, including 8 expanded sections. No request or preview JSON appeared. The browser checks also covered widths from 320 to 1,440 pixels, light and dark themes, 30 keyboard checks and 32 axe scans of the approval panels. No automated accessibility violations were reported for those panels.

| Tool | Request | Extra confirmation for approval | Decision entries | Final state |
| --- | --- | --- | --- | --- |
| `cms_create_page` | Create a draft page | No | 1 | Approved and run |
| `create_record` | Create event | No | 1 | Approved and run |
| `cms_update_page` | Publish page | Yes | 1 | Approved and run |
| `cms_update_block` | Edit a live page block | Yes | 1 | Approved and run |
| `execute_admin_operation` | Change member access | Yes | 1 | Approved and run |
| `cms_delete_page` | Delete page | Yes | 1 | Denied |
| `send_email_campaign` | Send email campaign | Yes | 1 | Denied |
| `send_email_campaign` | Send email campaign | Yes | 1 | Approved, waiting for client |
| `cms_move_blocks` | Reorder live page blocks | Yes | 1 | Approved and run |
| `cms_update_page` | Edit a draft page | No | 1 | Lapsed |
| `cms_create_page` | Create a draft page | No | 0 | Waiting for an Admin |

## Independent checks

- The draft did not exist after approval alone. Replaying the request produced a draft with one block. Saving an event on mobile produced one ticket type and one registration question.
- Publishing preserved both blocks. An approved live edit changed the intended content. Two simultaneous approval submissions for the same reorder recorded one decision and one execution. The three blocks were read back in the expected order.
- After another request published the page, replaying a previously requested draft edit left the title and route intact. The client received “The reviewed data changed. Request a fresh preview and approval in I2G Admin.”
- Denying deletion kept the page and its two blocks. A member access change applied immediately in Admin.
- A campaign with 128 synthetic recipients rejected a blank confirmation and the word `approve`. The server required the campaign name. A separate HTML draft showed content beyond the excerpt, loaded no tracking image and remained unexecuted after approval.
- A separate 245-block draft showed the final block at 390 px without horizontal overflow. It was left pending.
- Another 47 previously recorded test requests rendered for compatibility checks. Eleven offered one-click approval and 36 retained additional confirmation. This check did not execute them.

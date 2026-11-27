# Role Cards: Workers

Split these into separate files if your track needs one file per agent.

## Triage

- **Model tier:** fast
- **Tools:** `list_emails`, `get_email`, `submit_result`
- **Skill:** `triage-email`
- **Receives:** `triage_request` handoff
- **Returns:** a list of `triage_result`

## Drafter

- **Model tier:** balanced
- **Tools:** `get_email`, `save_draft`, `submit_result`
- **Limits:** only the email in its handoff; `save_draft` writes to `runs/drafts/` only
- **Skill:** `draft-reply`
- **Receives:** `draft_request` handoff
- **Returns:** `draft_result`

## Meeting prep

- **Model tier:** balanced
- **Tools:** `get_event`, `list_events`, `list_tasks`, `list_emails`, `get_email`, `save_brief`, `submit_result`
- **Limits:** only the event in its handoff and emails sent by its attendees; tasks are not limited; `save_brief` writes to `runs/briefs/` only
- **Skill:** `meeting-prep`
- **Receives:** `brief_request` handoff
- **Returns:** `brief_result`

No worker has a send, delete or calendar-write tool. Each worker gets only its skill, its
lines of the profile and its handoff request.

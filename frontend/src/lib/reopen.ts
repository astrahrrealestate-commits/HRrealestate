/** What Undo / Reopen tells Harjot. The drafts only come back while they still answer the thread. */
export function reopenMessage(result: { ok: boolean; draftsRestored?: boolean }): string {
  if (!result.ok) return "Could not reopen the thread. Try again.";
  if (result.draftsRestored) return "Thread reopened. Its draft is back.";
  return "Thread reopened. Its old draft was not restored: there is newer mail or a newer draft.";
}

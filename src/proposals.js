export function draftAfterReply(current, reply) {
  if (reply.keep_draft || reply.kind === 'result') return current;
  return reply.draft ?? null;
}

export function taskProposalIsStale(draft, tasks, writable) {
  if (!draft || !tasks) return false;
  if (!writable) return true;
  if (!draft.original?.version || !draft.task_id) return false;
  const task = tasks.find(candidate => candidate.id === draft.task_id);
  return !task || task.version > draft.original.version;
}

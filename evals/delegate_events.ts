/** Library event labels are coarser than app-server item types. Fail closed. */
export function invalidEvidenceEvent(event: {kind: string, text?: string | null}): boolean {
  if (event.kind === 'file' || event.kind === 'approval') return true;
  return event.kind === 'tool' && !/^(reasoning|userMessage) (started|completed)$/.test(event.text ?? '');
}

// Session memory only. Never write clinical notes to browser storage.
const drafts = new Map<string, string>();
export const getDraft = (key: string) => drafts.get(key);
export const setDraft = (key: string, snapshot: string) => drafts.set(key, snapshot);
export const clearDraft = (key: string) => drafts.delete(key);
export const clearRecordDrafts = () => drafts.clear();

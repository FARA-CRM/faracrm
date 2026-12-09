import { useEffect, useRef } from 'react';

interface TrackedForm {
  model: string;
  embedded: boolean;
  isDirty: () => boolean;
}

const trackedForms = new Set<TrackedForm>();

export function useTrackUnsavedForm(model: string, embedded: boolean, isDirty: () => boolean) {
  const dirtyRef = useRef(isDirty);
  dirtyRef.current = isDirty;

  useEffect(() => {
    const form = { model, embedded, isDirty: () => dirtyRef.current() };
    trackedForms.add(form);
    return () => { trackedForms.delete(form); };
  }, [model, embedded]);
}

export function confirmUnsavedForms(message: string, scope?: { embedded: true; model?: string }) {
  for (const form of trackedForms) {
    if (scope && (!form.embedded || (scope.model && form.model !== scope.model))) continue;
    if (form.isDirty()) return window.confirm(message);
  }
  return true;
}

import { useEffect, useRef } from 'react';

const dirtyForms = new Set<() => boolean>();

export function useTrackUnsavedForm(isDirty: () => boolean) {
  const dirtyRef = useRef(isDirty);
  dirtyRef.current = isDirty;

  useEffect(() => {
    const readDirty = () => dirtyRef.current();
    dirtyForms.add(readDirty);
    return () => { dirtyForms.delete(readDirty); };
  }, []);
}

export function confirmLayoutChange(message: string) {
  return !Array.from(dirtyForms).some(isDirty => isDirty()) || window.confirm(message);
}

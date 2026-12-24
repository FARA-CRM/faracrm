import { useEffect, useRef } from 'react';

interface Entry {
  entity: string;
  isInline: boolean;
  itemId?: string;
  checkDirty: () => boolean;
}

export interface CheckScope {
  embedded: true;
  model?: string;
  recordId?: string;
}

const registry = new Set<Entry>();

export function useTrackUnsavedForm(
  entity: string,
  isInline: boolean,
  checkDirty: () => boolean,
  itemId?: string,
) {
  const fnRef = useRef(checkDirty);

  useEffect(() => {
    fnRef.current = checkDirty;
  });

  useEffect(() => {
    const item: Entry = {
      entity,
      isInline,
      itemId,
      checkDirty: () => fnRef.current(),
    };
    registry.add(item);
    return () => {
      registry.delete(item);
    };
  }, [entity, isInline, itemId]);
}

export function confirmUnsavedForms(
  promptText: string,
  scope?: CheckScope,
): boolean {
  for (const item of registry) {
    if (scope) {
      if (!item.isInline) continue;
      if (scope.model && item.entity !== scope.model) continue;
      if (scope.recordId !== undefined && item.itemId !== scope.recordId)
        continue;
    }
    if (item.checkDirty()) {
      return window.confirm(promptText);
    }
  }
  return true;
}

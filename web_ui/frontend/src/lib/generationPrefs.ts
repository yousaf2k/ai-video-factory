'use client';

import { useCallback, useState } from 'react';

/**
 * Generation-dialog selection persistence (browser-side only).
 *
 * Two layers of localStorage:
 *  - per-project keys (`${field}_${projectKey}`) — a project keeps its own
 *    last-used selections once the user changes something inside it; those
 *    load on every generation in that project.
 *  - global keys (`global_${field}`) — mirrored on every selection change and
 *    used as the default for projects that have no value of their own yet
 *    (e.g. a newly created project).
 *
 * Reads: per-project -> global -> caller's fallback chain.
 * Writes: per-project + global mirror (so new projects follow last used).
 */

export function loadGenPref(field: string, projectKey?: string): string | null {
  if (projectKey) {
    const perProject = localStorage.getItem(`${field}_${projectKey}`);
    if (perProject !== null) return perProject;
  }
  return localStorage.getItem(`global_${field}`);
}

export function saveGenPref(
  field: string,
  projectKey: string | undefined,
  value: string,
): void {
  if (projectKey !== undefined) {
    localStorage.setItem(`${field}_${projectKey}`, value);
  }
  localStorage.setItem(`global_${field}`, value);
}

/**
 * useState wired to the two-layer prefs above: loads per-project -> global ->
 * default and mirrors every change back (like usePersistedState, but with the
 * global mirror so new projects follow the last used value).
 */
export function useGenPref(
  field: string,
  projectKey: string | undefined,
  defaultValue: string,
): [string, (value: string) => void] {
  const [value, setValue] = useState<string>(() => {
    try {
      return loadGenPref(field, projectKey) ?? defaultValue;
    } catch {
      // localStorage unavailable (SSR, private mode) — use the default
      return defaultValue;
    }
  });

  const set = useCallback(
    (next: string) => {
      setValue(next);
      try {
        saveGenPref(field, projectKey, next);
      } catch {
        // localStorage unavailable — state still updates
      }
    },
    [field, projectKey],
  );

  return [value, set];
}

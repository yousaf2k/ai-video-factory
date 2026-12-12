'use client';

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

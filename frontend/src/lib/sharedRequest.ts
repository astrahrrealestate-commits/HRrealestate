/**
 * One request in flight per key. Components that ask for the same thing at the same moment (the sidebar badge and the
 * dashboard both want `/api/inbox/stats`) share one network call instead of each making their own; once it settles the
 * next caller asks again, so nothing is ever served stale.
 */
const inFlight = new Map<string, Promise<unknown>>();

export function sharedRequest<T>(key: string, request: () => Promise<T>): Promise<T> {
  const running = inFlight.get(key);
  if (running) return running as Promise<T>;
  const started = request().finally(() => {
    if (inFlight.get(key) === started) inFlight.delete(key);
  });
  inFlight.set(key, started);
  return started;
}

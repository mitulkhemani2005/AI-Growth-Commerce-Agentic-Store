/** Keep Office API requests on the same origin. */
export function officeFetch(path: string, options: RequestInit = {}) {
  const url = new URL(path, window.location.origin);
  if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) {
    throw new Error('Invalid Office API destination');
  }
  return fetch(url, {...options, signal:options.signal || AbortSignal.timeout(60000)});
}

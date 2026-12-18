/** Never forward an owner credential to another origin. */
export function officeFetch(path: string, options: RequestInit = {}) {
  const url = new URL(path, window.location.origin);
  if (url.origin !== window.location.origin || !url.pathname.startsWith('/api/')) {
    throw new Error('Invalid Office API destination');
  }
  const headers = new Headers(options.headers);
  const token = sessionStorage.getItem('novaAdminToken');
  if (token) headers.set('Authorization', 'Bearer ' + token);
  return fetch(url, {...options, headers, signal:options.signal || AbortSignal.timeout(60000)});
}

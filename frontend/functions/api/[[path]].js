export async function onRequest(context) {
  const { request, env } = context;
  const backendOrigin = env.API_BACKEND_URL || env.BACKEND_ORIGIN || 'https://svaasa-backend.onrender.com';

  // Security: Runtime validation of backend origin.
  const allowedBackend = 'https://svaasa-backend.onrender.com';
  if (backendOrigin !== allowedBackend) {
    return new Response(JSON.stringify({ detail: 'Invalid proxy configuration' }), {
      status: 500,
      headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
    });
  }

  const incomingUrl = new URL(request.url);

  // Confirm request path targets /api/
  if (!incomingUrl.pathname.startsWith('/api/')) {
    return new Response(JSON.stringify({ detail: 'Not Found' }), {
      status: 404,
      headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
    });
  }

  const targetUrl = new URL(`${incomingUrl.pathname}${incomingUrl.search}`, backendOrigin);

  const requestHopByHop = new Set([
    'connection',
    'keep-alive',
    'proxy-authenticate',
    'proxy-authorization',
    'te',
    'trailer',
    'transfer-encoding',
    'upgrade',
    'host',
  ]);

  // Account for headers nominated by incoming request Connection header
  const incomingConnection = request.headers.get('connection');
  if (incomingConnection) {
    for (const token of incomingConnection.split(',')) {
      requestHopByHop.add(token.trim().toLowerCase());
    }
  }

  const forwardHeaders = new Headers();
  for (const [key, value] of request.headers.entries()) {
    const lowerKey = key.toLowerCase();
    if (!requestHopByHop.has(lowerKey)) {
      forwardHeaders.set(key, value);
    }
  }

  forwardHeaders.set('X-Forwarded-Host', incomingUrl.host);
  forwardHeaders.set('X-Forwarded-Proto', 'https');

  const method = request.method.toUpperCase();
  const hasBody = !['GET', 'HEAD', 'OPTIONS'].includes(method);

  const fetchOptions = {
    method,
    headers: forwardHeaders,
    redirect: 'manual',
    duplex: 'half',
  };

  if (hasBody && request.body) {
    // In Workers, request.body is a ReadableStream. When passing to fetch(), 
    // fetchOptions.body can be request.body directly without duplicating/reading.
    fetchOptions.body = request.body;
  }

  try {
    const upstreamResponse = await fetch(targetUrl.toString(), fetchOptions);

    const responseHopByHop = new Set([
      'connection',
      'keep-alive',
      'proxy-authenticate',
      'proxy-authorization',
      'te',
      'trailer',
      'transfer-encoding',
      'upgrade',
    ]);

    // Account for headers nominated by upstream Connection header
    const upstreamConnection = upstreamResponse.headers.get('connection');
    if (upstreamConnection) {
      for (const token of upstreamConnection.split(',')) {
        responseHopByHop.add(token.trim().toLowerCase());
      }
    }

    const responseHeaders = new Headers();
    for (const [key, value] of upstreamResponse.headers.entries()) {
      const lowerKey = key.toLowerCase();
      if (lowerKey === 'set-cookie') continue;
      if (responseHopByHop.has(lowerKey)) continue;

      if (lowerKey === 'location') {
        try {
          const loc = new URL(value);
          if (loc.origin === new URL(backendOrigin).origin) {
            responseHeaders.set('Location', `${incomingUrl.origin}${loc.pathname}${loc.search}`);
          } else {
            responseHeaders.set('Location', value); // External redirect remains unchanged
          }
        } catch (_) {
          responseHeaders.set('Location', value);
        }
        continue;
      }
      responseHeaders.set(key, value);
    }

    // Set-Cookie compatibility & safety:
    // Prefer Cloudflare Workers headers.getAll("Set-Cookie"), fallback to getSetCookie().
    let setCookies = [];
    if (typeof upstreamResponse.headers.getAll === 'function') {
      try {
        setCookies = upstreamResponse.headers.getAll('Set-Cookie');
      } catch (_) {}
    }
    if (!setCookies.length && typeof upstreamResponse.headers.getSetCookie === 'function') {
      try {
        setCookies = upstreamResponse.headers.getSetCookie();
      } catch (_) {}
    }
    if (!setCookies.length && upstreamResponse.headers.has('set-cookie')) {
      throw new Error('Unsupported Set-Cookie response format without safe multi-cookie iteration');
    }

    for (const cookieStr of setCookies) {
      if (typeof cookieStr === 'string') {
        const cleanedCookie = cookieStr
          .replace(/;\s*domain=[^;]+/gi, '')
          .trim();
        responseHeaders.append('Set-Cookie', cleanedCookie);
      }
    }

    responseHeaders.set('Cache-Control', 'no-store, no-cache, must-revalidate, proxy-revalidate');

    return new Response(upstreamResponse.body, {
      status: upstreamResponse.status,
      statusText: upstreamResponse.statusText,
      headers: responseHeaders,
    });
  } catch (error) {
    // Production-safe logging: log only error name/code, strictly avoiding cookies, tokens, or request payloads
    console.error('Proxy upstream error encountered:', error?.name || 'Error');
    return new Response(JSON.stringify({ detail: 'Proxy upstream error' }), {
      status: 502,
      headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
    });
  }
}

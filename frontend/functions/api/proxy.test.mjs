import assert from 'node:assert/strict'
import test from 'node:test'
import { onRequest } from './[[path]].js'

test('proxy forwards correct upstream URL, query string, method, and body', async () => {
  const originalFetch = global.fetch
  global.fetch = async (url, options) => {
    assert.equal(url, 'https://svaasa-backend.onrender.com/api/products/search?q=saree')
    assert.equal(options.method, 'POST')
    assert.equal(options.headers.get('Origin'), 'https://svaasa-storefront.pages.dev')
    const bodyText = await new Response(options.body).text()
    assert.equal(bodyText, '{"filter":"color"}')
    return new Response('{"results":[]}', { status: 200, headers: { 'Content-Type': 'application/json' } })
  }
  try {
    const request = new Request('https://svaasa-storefront.pages.dev/api/products/search?q=saree', {
      method: 'POST',
      headers: {
        'Origin': 'https://svaasa-storefront.pages.dev',
        'Content-Type': 'application/json'
      },
      body: '{"filter":"color"}'
    })
    const context = { request, env: {}, params: { path: ['products', 'search'] } }
    const response = await onRequest(context)
    assert.equal(response.status, 200)
  } finally {
    global.fetch = originalFetch
  }
})

test('proxy forwards Cookie, Origin, Referer, X-CSRFToken, and X-SUHAASA-GUEST-TOKEN headers unchanged', async () => {
  const originalFetch = global.fetch
  global.fetch = async (url, options) => {
    assert.equal(options.headers.get('Cookie'), 'sessionid=xyz123')
    assert.equal(options.headers.get('Origin'), 'https://svaasa-storefront.pages.dev')
    assert.equal(options.headers.get('Referer'), 'https://svaasa-storefront.pages.dev/checkout')
    assert.equal(options.headers.get('X-CSRFToken'), 'csrf-token-abc')
    assert.equal(options.headers.get('X-SUHAASA-GUEST-TOKEN'), 'guest-token-xyz')
    return new Response('OK', { status: 200 })
  }
  try {
    const request = new Request('https://svaasa-storefront.pages.dev/api/orders/', {
      method: 'GET',
      headers: {
        'Cookie': 'sessionid=xyz123',
        'Origin': 'https://svaasa-storefront.pages.dev',
        'Referer': 'https://svaasa-storefront.pages.dev/checkout',
        'X-CSRFToken': 'csrf-token-abc',
        'X-SUHAASA-GUEST-TOKEN': 'guest-token-xyz'
      }
    })
    const context = { request, env: {}, params: { path: ['orders'] } }
    const response = await onRequest(context)
    assert.equal(response.status, 200)
  } finally {
    global.fetch = originalFetch
  }
})

test('proxy rewrites backend redirects but leaves external redirects unchanged', async () => {
  const originalFetch = global.fetch
  global.fetch = async (url) => {
    const location = url.includes('/backend-redir') 
      ? 'https://svaasa-backend.onrender.com/api/new-path' 
      : 'https://external.example.com/login'
    return new Response(null, { status: 302, headers: { 'Location': location } })
  }
  try {
    // 1. Backend redirect rewritten to storefront origin
    let response = await onRequest({ 
      request: new Request('https://svaasa-storefront.pages.dev/api/backend-redir'), 
      env: {}, params: { path: 'backend-redir' } 
    })
    assert.equal(response.headers.get('Location'), 'https://svaasa-storefront.pages.dev/api/new-path')

    // 2. External redirect remains unchanged
    response = await onRequest({ 
      request: new Request('https://svaasa-storefront.pages.dev/api/ext-redir'), 
      env: {}, params: { path: 'ext-redir' } 
    })
    assert.equal(response.headers.get('Location'), 'https://external.example.com/login')
  } finally {
    global.fetch = originalFetch
  }
})

test('proxy handles multiple Set-Cookie headers, preserves attributes (Secure, HttpOnly, SameSite, Path, future Expires with comma), and removes Domain', async () => {
  const originalFetch = global.fetch
  global.fetch = async () => {
    const response = new Response('OK', { status: 200 })
    const cookies = [
      'sessionid=abc123xyz; Expires=Wed, 31 Dec 2030 23:59:59 GMT; Path=/; Domain=onrender.com; HttpOnly; Secure; SameSite=Lax',
      'csrftoken=token789; Path=/; Domain=.onrender.com; Secure; SameSite=None'
    ]
    Object.defineProperty(response.headers, 'getAll', { value: (key) => key.toLowerCase() === 'set-cookie' ? cookies : [] })
    return response
  }
  try {
    const request = new Request('https://svaasa-storefront.pages.dev/api/auth/login/')
    const context = { request, env: {}, params: { path: ['auth', 'login'] } }
    const response = await onRequest(context)
    
    const cookies = response.headers.getSetCookie()
    assert.equal(cookies.length, 2)
    
    // Cookie 0: sessionid
    assert.match(cookies[0], /^sessionid=abc123xyz/)
    assert.match(cookies[0], /Expires=Wed, 31 Dec 2030 23:59:59 GMT/)
    assert.match(cookies[0], /Path=\//)
    assert.match(cookies[0], /HttpOnly/)
    assert.match(cookies[0], /Secure/)
    assert.match(cookies[0], /SameSite=Lax/)
    assert.doesNotMatch(cookies[0], /Domain=/)

    // Cookie 1: csrftoken
    assert.match(cookies[1], /^csrftoken=token789/)
    assert.match(cookies[1], /Path=\//)
    assert.match(cookies[1], /Secure/)
    assert.match(cookies[1], /SameSite=None/)
    assert.doesNotMatch(cookies[1], /Domain=/)
  } finally {
    global.fetch = originalFetch
  }
})

test('proxy strips response and request hop-by-hop headers including Connection nominees', async () => {
  const originalFetch = global.fetch
  global.fetch = async (url, options) => {
    // Assert request custom-hop header was stripped
    assert.equal(options.headers.has('Custom-Request-Hop'), false)
    assert.equal(options.headers.get('Content-Type'), 'application/json')

    const h = new Headers({
      'Connection': 'custom-response-hop, another-hop',
      'Custom-Response-Hop': 'remove-me',
      'Another-Hop': 'remove-me-too',
      'Content-Type': 'application/json'
    })
    return new Response('OK', { status: 200, headers: h })
  }
  try {
    const request = new Request('https://svaasa-storefront.pages.dev/api/test', {
      headers: {
        'Connection': 'custom-request-hop',
        'Custom-Request-Hop': 'should-be-removed',
        'Content-Type': 'application/json'
      }
    })
    const response = await onRequest({ request, env: {}, params: { path: 'test' } })
    assert.equal(response.headers.has('Connection'), false)
    assert.equal(response.headers.has('Custom-Response-Hop'), false)
    assert.equal(response.headers.has('Another-Hop'), false)
    assert.equal(response.headers.get('Content-Type'), 'application/json')
  } finally {
    global.fetch = originalFetch
  }
})

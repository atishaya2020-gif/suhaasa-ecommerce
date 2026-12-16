export function validateProductionApiUrl(apiUrl) {
  const value = apiUrl?.trim()
  if (!value) {
    throw new Error('VITE_API_BASE_URL is required for production builds.')
  }

  let parsed
  try {
    parsed = new URL(value)
  } catch {
    throw new Error('VITE_API_BASE_URL must be an absolute HTTP(S) URL.')
  }

  if (parsed.protocol !== 'https:') {
    throw new Error('VITE_API_BASE_URL must use HTTPS in production builds.')
  }
  if (['localhost', '127.0.0.1', '::1'].includes(parsed.hostname)) {
    throw new Error('VITE_API_BASE_URL cannot target localhost in production builds.')
  }

  return value
}

export function validateDemoMode(mode, apiUrl) {
  if (mode === 'true' && !apiUrl?.trim()) {
    throw new Error('VITE_API_BASE_URL is required when VITE_SVAASA_DEMO_MODE is enabled.')
  }
  return mode === 'true'
}

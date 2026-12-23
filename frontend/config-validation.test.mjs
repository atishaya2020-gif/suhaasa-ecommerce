import assert from 'node:assert/strict'
import test from 'node:test'

import { validateDemoMode, validateProductionApiUrl } from './config-validation.mjs'

test('requires a production API URL', () => {
  assert.throws(() => validateProductionApiUrl(''), /required/)
})

test('rejects localhost and HTTP URLs', () => {
  assert.throws(() => validateProductionApiUrl('http://api.example.com/api'), /HTTPS/)
  assert.throws(() => validateProductionApiUrl('https://localhost:8000/api'), /localhost/)
})

test('demo mode requires an API URL', () => {
  assert.throws(() => validateDemoMode('true', ''), /required/)
  assert.equal(validateDemoMode('true', 'https://api.example.com/api'), true)
  assert.equal(validateDemoMode('false', ''), false)
})

test('accepts a valid HTTPS production URL or exact /api path', () => {
  assert.equal(
    validateProductionApiUrl('https://api.example.com/api'),
    'https://api.example.com/api',
  )
  assert.equal(
    validateProductionApiUrl('/api'),
    '/api',
  )
})

test('rejects other relative paths like /api/v2', () => {
  assert.throws(() => validateProductionApiUrl('/api/v2'), /absolute/)
})

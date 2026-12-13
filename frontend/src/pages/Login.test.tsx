import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { AuthProvider } from '../auth.tsx'
import { mockApi } from '../test-utils.ts'
import Login from './Login.tsx'

afterEach(() => vi.unstubAllGlobals())

test('shows the server error on failed sign-in', async () => {
  mockApi([{ method: 'POST', path: '/api/auth/login', status: 401, body: { detail: 'Invalid email or password' } }])
  render(<AuthProvider><MemoryRouter><Login /></MemoryRouter></AuthProvider>)
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@example.com' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password')
})

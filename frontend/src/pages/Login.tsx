import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router'
import { api } from '../api.ts'
import { useAuth } from '../auth.tsx'
import { buttonClass, ErrorText, inputClass } from '../components/ui.tsx'

export default function Login() {
  const { user, signIn } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [form, setForm] = useState({ organizationName: '', displayName: '', email: '', password: '' })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value })

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      signIn(mode === 'login' ? await api.login(form.email, form.password) : await api.register(form))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-100">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-lg border border-slate-200 bg-white p-8">
        <h1 className="text-xl font-semibold">{mode === 'login' ? 'Sign in to OpsPilot' : 'Create an organization'}</h1>
        {mode === 'register' && (
          <>
            <input aria-label="Organization" placeholder="Organization name" className={inputClass} value={form.organizationName} onChange={set('organizationName')} required />
            <input aria-label="Your name" placeholder="Your name" className={inputClass} value={form.displayName} onChange={set('displayName')} required />
          </>
        )}
        <input aria-label="Email" type="email" placeholder="Email" className={inputClass} value={form.email} onChange={set('email')} required />
        <input aria-label="Password" type="password" placeholder={mode === 'register' ? 'Password (12+ characters)' : 'Password'}
          className={inputClass} value={form.password} onChange={set('password')} required minLength={mode === 'register' ? 12 : undefined} />
        <ErrorText error={error} />
        <button className={`${buttonClass} w-full`} disabled={busy}>{mode === 'login' ? 'Sign in' : 'Create organization'}</button>
        <button type="button" className="w-full text-sm text-sky-700 hover:underline"
          onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(null) }}>
          {mode === 'login' ? 'New here? Create an organization' : 'Already have an account? Sign in'}
        </button>
      </form>
    </div>
  )
}

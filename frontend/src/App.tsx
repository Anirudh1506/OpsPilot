import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes } from 'react-router'
import { AuthProvider, useAuth } from './auth.tsx'
import Dashboard from './pages/Dashboard.tsx'
import IncidentDetail from './pages/IncidentDetail.tsx'
import Incidents from './pages/Incidents.tsx'
import Login from './pages/Login.tsx'
import NewIncident from './pages/NewIncident.tsx'
import Approvals from './pages/Approvals.tsx'
import Stats from './pages/Stats.tsx'

function Layout() {
  const { user, loading, signOut } = useAuth()
  if (loading) return <p className="p-8 text-sm text-slate-400">Loading…</p>
  if (!user) return <Navigate to="/login" replace />
  const link = ({ isActive }: { isActive: boolean }) =>
    `block rounded px-3 py-2 ${isActive ? 'bg-slate-800 text-white' : 'hover:bg-slate-800 hover:text-white'}`
  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className="flex w-56 shrink-0 flex-col bg-slate-900 p-4 text-slate-300">
        <div className="mb-6 text-lg font-semibold text-white">OpsPilot</div>
        <nav className="space-y-1 text-sm">
          <NavLink to="/" end className={link}>Dashboard</NavLink>
          <NavLink to="/incidents" className={link}>Incidents</NavLink>
          <NavLink to="/approvals" className={link}>Approvals</NavLink>
          <NavLink to="/stats" className={link}>Statistics</NavLink>
        </nav>
        <div className="mt-auto border-t border-slate-700 pt-3 text-xs">
          <div className="text-slate-200">{user.displayName}</div>
          <div className="mb-2 text-slate-400">{user.role.toLowerCase()}</div>
          <button onClick={signOut} className="text-slate-400 hover:text-white">Sign out</button>
        </div>
      </aside>
      <main className="flex-1 p-8"><Outlet /></main>
    </div>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Layout />}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/incidents" element={<Incidents />} />
            <Route path="/incidents/new" element={<NewIncident />} />
            <Route path="/incidents/:id" element={<IncidentDetail />} />
            <Route path="/approvals" element={<Approvals />} />
            <Route path="/stats" element={<Stats />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}

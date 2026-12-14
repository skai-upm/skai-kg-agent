import { useEffect, useState, type ReactNode } from 'react'
import { BrowserRouter, Link, Navigate, NavLink, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import { api, type Status } from './api'
import { AuthProvider, useAuth } from './auth'
import AuditPage from './admin/Audit'
import KnowledgeGraphPage from './admin/KnowledgeGraph'
import LicensePage from './admin/License'
import UsageAdminPage from './admin/Usage'
import UsersPage from './admin/Users'
import ChatPage from './chat/ChatPage'
import ChangePasswordPage from './pages/ChangePassword'
import { AppLogo } from './brand/AppLogo'
import LoginPage from './pages/Login'
import MyUsagePage from './pages/MyUsage'

/** Routes that need a signed-in user; a pending forced password change takes over everything. */
export function RequireAuth({ admin = false, children }: { admin?: boolean; children: ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <p className="muted pad">Loading…</p>
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (user.must_change_password && location.pathname !== '/change-password')
    return <Navigate to="/change-password" replace />
  if (admin && user.role !== 'admin') return <Navigate to="/" replace />
  return <>{children}</>
}

/** Admin-only banners: subscription token needs attention, or the GraphDB endpoint became unsafe. */
export function AdminBanners() {
  const { user } = useAuth()
  const location = useLocation()
  const [status, setStatus] = useState<Status | null>(null)
  useEffect(() => {
    if (user?.role !== 'admin') return
    api<Status>('/api/status').then(setStatus).catch(() => setStatus(null))
  }, [user, location.pathname])
  const a = status?.admin
  if (!a) return null
  return (
    <>
      {a.license_status === 'needs_attention' && (
        <div className="banner banner-error" role="alert">
          The Claude subscription token needs attention: {a.license_reason ?? 'the last run failed.'} No account
          can chat until it is fixed. <Link to="/admin/license">Open subscription settings</Link>
        </div>
      )}
      {a.kg_status === 'unsafe' && (
        <div className="banner banner-error" role="alert">
          The GraphDB account can now write to the knowledge graph, so every query is blocked. Save read-only
          credentials, or explicitly accept write access. <Link to="/admin/knowledge-graph">Open knowledge graph settings</Link>
        </div>
      )}
      {a.kg_status === 'ok' && a.kg_write_accepted && (
        <div className="banner banner-warn" role="status" data-testid="write-accepted-banner">
          The GraphDB account can write ({(a.kg_writable_repositories ?? []).join(', ')}). Write access was accepted;
          only the platform keeps the assistant read-only. <Link to="/admin/knowledge-graph">Review</Link>
        </div>
      )}
    </>
  )
}

export function Layout() {
  const { user, logout } = useAuth()
  const isAdmin = user?.role === 'admin'
  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand" aria-label="SKAI Knowledge Graph Agent, home">
          <AppLogo layout="inline" />
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Chat
          </NavLink>
          <NavLink to="/usage">My usage</NavLink>
          {isAdmin && (
            <>
              <span className="nav-sep" aria-hidden>
                |
              </span>
              <NavLink to="/admin/users">Users</NavLink>
              <NavLink to="/admin/license">Subscription</NavLink>
              <NavLink to="/admin/knowledge-graph">Knowledge graph</NavLink>
              <NavLink to="/admin/usage">Usage</NavLink>
              <NavLink to="/admin/audit">Audit</NavLink>
            </>
          )}
        </nav>
        <div className="user-menu">
          <span className="muted">{user?.display_name || user?.email}</span>
          <Link to="/change-password">Password</Link>
          <button className="link" onClick={() => void logout()}>
            Sign out
          </button>
        </div>
      </header>
      <AdminBanners />
      <main>
        <Outlet />
      </main>
      <footer className="app-footer">
        <a href="https://skai.etsisi.upm.es/" target="_blank" rel="noopener noreferrer" className="skai-credit">
          <img src="/brand/skai-logo.png" alt="SKAI Research Group" className="skai-footer-logo" />
          <span className="skai-credit-text">
            SKAI Research Group · ETSI Sistemas Informáticos · Universidad Politécnica de Madrid
          </span>
        </a>
      </footer>
    </div>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/change-password"
        element={
          <RequireAuth>
            <ChangePasswordPage />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/" element={<ChatPage />} />
        <Route path="/c/:conversationId" element={<ChatPage />} />
        <Route path="/usage" element={<MyUsagePage />} />
        <Route path="/admin" element={<Navigate to="/admin/users" replace />} />
        <Route path="/admin/users" element={<RequireAuth admin><UsersPage /></RequireAuth>} />
        <Route path="/admin/audit" element={<RequireAuth admin><AuditPage /></RequireAuth>} />
        <Route path="/admin/license" element={<RequireAuth admin><LicensePage /></RequireAuth>} />
        <Route path="/admin/knowledge-graph" element={<RequireAuth admin><KnowledgeGraphPage /></RequireAuth>} />
        <Route path="/admin/usage" element={<RequireAuth admin><UsageAdminPage /></RequireAuth>} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  )
}

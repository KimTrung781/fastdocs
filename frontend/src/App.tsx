import { DatabaseBackup, FileDown, FilePlus2, FileStack, FolderOpen, LayoutDashboard, Receipt } from "lucide-react";
import { HashRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import Problem from "./components/Problem";
import SavedBar from "./components/SavedBar";
import Backup from "./pages/Backup";
import Dashboard from "./pages/Dashboard";
import Export from "./pages/Export";
import NewProject from "./pages/NewProject";
import NewTemplate from "./pages/NewTemplate";
import TemplateEditor from "./pages/TemplateEditor";
import Projects from "./pages/Projects";
import QuoteEditor from "./pages/QuoteEditor";
import Quotes from "./pages/Quotes";
import Templates from "./pages/Templates";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/projects", label: "Project overview", icon: FolderOpen, end: true },
  { to: "/projects/new", label: "New project", icon: FilePlus2, end: true },
  { to: "/templates", label: "Templates", icon: FileStack, end: false }, // also highlighted on its sub-pages
  { to: "/quotes", label: "Quotations", icon: Receipt, end: false },
  { to: "/export", label: "Export", icon: FileDown, end: true },
  { to: "/backup", label: "Backup", icon: DatabaseBackup, end: true },
];

function Pages() {
  const { pathname } = useLocation();
  return (
    <Problem at={pathname}>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/projects" element={<Projects />} />
        <Route path="/projects/new" element={<NewProject />} />
        <Route path="/templates" element={<Templates />} />
        <Route path="/templates/new" element={<NewTemplate />} />
        <Route path="/templates/:id" element={<TemplateEditor />} />
        <Route path="/quotes" element={<Quotes />} />
        <Route path="/quotes/:id" element={<QuoteEditor />} />
        <Route path="/export" element={<Export />} />
        <Route path="/backup" element={<Backup />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Problem>
  );
}

export default function App() {
  return (
    <HashRouter>
      <div className="shell">
        <header className="topbar">WiWiPhotography</header>
        <SavedBar />
        <div className="body">
          <nav className="sidebar" aria-label="Main">
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                title={label}
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                <Icon size={18} aria-hidden />
                <span>{label}</span>
              </NavLink>
            ))}
            <span className="version">Version {__APP_VERSION__}</span>
          </nav>
          <main className="main">
            <Pages />
          </main>
        </div>
      </div>
    </HashRouter>
  );
}

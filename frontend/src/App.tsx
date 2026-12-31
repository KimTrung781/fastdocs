import { DatabaseBackup, FileDown, FilePlus2, FileStack, FolderOpen, Languages, LayoutDashboard, Receipt } from "lucide-react";
import { useState } from "react";
import { HashRouter, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api";
import Problem from "./components/Problem";
import SavedBar from "./components/SavedBar";
import { desktop } from "./desktop";
import { mayLeave } from "./hooks";
import { currentLanguage, setLanguage, tr } from "./i18n";
import type { Text } from "./i18n";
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
] as const satisfies { label: Text; [other: string]: unknown }[];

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
  const [language, setShown] = useState(currentLanguage());
  const other = language === "vi" ? "en" : "vi";

  async function changeLanguage() {
    if (!(await mayLeave())) return;
    try {
      await api.chooseLanguage(other); // the server has texts of its own
    } catch {
      /* then those stay as they were */
    }
    desktop?.languageChosen(); // and so has the desktop app
    setLanguage(other);
    setShown(other);
  }

  return (
    <HashRouter>
      <div className="shell">
        <header className="topbar">WiWiPhotography</header>
        <SavedBar />
        <div className="body">
          <nav className="sidebar" aria-label={tr("Menu")}>
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                title={tr(label)}
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                <Icon size={18} aria-hidden />
                <span>{tr(label)}</span>
              </NavLink>
            ))}
            <button className="nav-link language" lang={other} title={other === "en" ? "Switch to English" : "Chuyển sang tiếng Việt"} onClick={() => void changeLanguage()}>
              <Languages size={18} aria-hidden />
              <span>{other === "en" ? "English" : "Tiếng Việt"}</span>
            </button>
            <span className="version">{tr("Version {version}", { version: __APP_VERSION__ })}</span>
          </nav>
          <main className="main">
            {/* a page also shows words that came from the server, so in the other language it starts afresh */}
            <Pages key={language} />
          </main>
        </div>
      </div>
    </HashRouter>
  );
}

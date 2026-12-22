import { FilePlus2, FileStack, FolderOpen, LayoutDashboard } from "lucide-react";
import { HashRouter, NavLink, Route, Routes } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import NewProject from "./pages/NewProject";
import NewTemplate from "./pages/NewTemplate";
import TemplateEditor from "./pages/TemplateEditor";
import Projects from "./pages/Projects";
import Templates from "./pages/Templates";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/projects", label: "Project overview", icon: FolderOpen, end: true },
  { to: "/projects/new", label: "New project", icon: FilePlus2, end: true },
  { to: "/templates", label: "Templates", icon: FileStack, end: false }, // also highlighted on its sub-pages
];

export default function App() {
  return (
    <HashRouter>
      <div className="shell">
        <header className="topbar">FastDocs</header>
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
          </nav>
          <main className="main">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/projects" element={<Projects />} />
              <Route path="/projects/new" element={<NewProject />} />
              <Route path="/templates" element={<Templates />} />
              <Route path="/templates/new" element={<NewTemplate />} />
              <Route path="/templates/:id" element={<TemplateEditor />} />
            </Routes>
          </main>
        </div>
      </div>
    </HashRouter>
  );
}

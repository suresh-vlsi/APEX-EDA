import { useCallback, useEffect, useMemo, useState } from "react";
import Editor from "@monaco-editor/react";
import Dashboard from "./Dashboard";
import PhysicalDesign from "./PhysicalDesign";

const API = import.meta.env.VITE_APEX_API ?? "http://127.0.0.1:8766";
const request = async <T,>(url: string, options?: RequestInit): Promise<T> => {
  const response = await fetch(`${API}${url}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? response.statusText);
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
};

type Tool = { name: string; found: boolean; version: string | null };
type Project = { id: number; name: string; path: string };
type Run = { id: number; stage: string; status: string; started: number; duration: number };
type FileResult = { content: string };
type RunResult = { id: number; status: string; metrics: Record<string, unknown>; log: string };
type RunArtifact = { name: string; size: number; kind: string };
type RunDetails = { run: Run; manifest: Record<string, any>; artifacts: RunArtifact[] };

const sourceExtensions = /\.(v|sv|vh|svh|sdc|json|md|txt)$/i;
const editorLanguage = (path: string) => {
  const ext = path.split(".").pop()?.toLowerCase();
  if (["v", "sv", "vh", "svh"].includes(ext ?? "")) return "verilog";
  if (ext === "json") return "json";
  if (ext === "sdc" || ext === "tcl") return "tcl";
  if (ext === "md") return "markdown";
  return "plaintext";
};

type ExplorerNode = { name: string; path: string; directories: ExplorerNode[]; files: string[] };

function buildExplorerTree(directoryPaths: string[], filePaths: string[]): ExplorerNode {
  const root: ExplorerNode = { name: "", path: "", directories: [], files: [] };
  const ensureDirectory = (path: string) => {
    let current = root;
    let accumulated = "";
    for (const segment of path.split("/").filter(Boolean)) {
      accumulated = accumulated ? `${accumulated}/${segment}` : segment;
      let child = current.directories.find((item) => item.name === segment);
      if (!child) {
        child = { name: segment, path: accumulated, directories: [], files: [] };
        current.directories.push(child);
      }
      current = child;
    }
  };
  for (const path of directoryPaths) ensureDirectory(path);
  for (const path of filePaths) {
    const parts = path.split("/");
    const filename = parts.pop();
    const parent = parts.join("/");
    if (parent) ensureDirectory(parent);
    let current = root;
    for (const segment of parts) current = current.directories.find((item) => item.name === segment)!;
    if (filename) current.files.push(path);
  }
  const sort = (node: ExplorerNode) => {
    node.directories.sort((a, b) => a.name.localeCompare(b.name));
    node.files.sort((a, b) => a.localeCompare(b));
    node.directories.forEach(sort);
  };
  sort(root);
  return root;
}

export default function App() {
  const [tools, setTools] = useState<Tool[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<Project | null>(null);
  const [files, setFiles] = useState<string[]>([]);
  const [directories, setDirectories] = useState<string[]>([]);
  const [selectedDirectory, setSelectedDirectory] = useState("");
  const [activeFile, setActiveFile] = useState("");
  const [openTabs, setOpenTabs] = useState<string[]>([]);
  const [editorText, setEditorText] = useState("");
  const [savedText, setSavedText] = useState("");
  const [designTop, setDesignTop] = useState("counter");
  const [testbenchTop, setTestbenchTop] = useState("counter_tb");
  const [projectName, setProjectName] = useState("");
  const [createParent, setCreateParent] = useState("");
  const [existingPath, setExistingPath] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedRun, setSelectedRun] = useState<RunDetails | null>(null);
  const [manifestExpanded, setManifestExpanded] = useState(false);
  const [mode, setMode] = useState("native");
  const [backendOnline, setBackendOnline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState("APEX EDA is ready. Open or create a project to begin.");
  const [notice, setNotice] = useState("");
  const [view, setView] = useState<"dashboard" | "workspace">("dashboard");
  const [showPhysical, setShowPhysical] = useState(false);

  const dirty = editorText !== savedText;
  const visibleFiles = useMemo(() => files.filter((f) => sourceExtensions.test(f) && !f.split("/").some((part) => part === "runs")), [files]);
  const explorerTree = useMemo(() => buildExplorerTree(directories, visibleFiles), [directories, visibleFiles]);


  const showError = (error: unknown) => setLog(`ERROR: ${error instanceof Error ? error.message : String(error)}`);
  const refreshProjects = useCallback(async () => {
    const data = await request<Project[]>("/projects");
    setProjects(data);
    return data;
  }, []);
  const refreshRuns = useCallback(async (projectId: number) => {
    setRuns(await request<Run[]>(`/projects/${projectId}/runs`));
  }, []);
  const refreshBackend = useCallback(async () => {
    try {
      await request<{ ok: boolean }>("/health");
      setBackendOnline(true);
      const [toolList, settings] = await Promise.all([request<Tool[]>("/tools"), request<{ mode: string }>("/settings")]);
      setTools(toolList);
      setMode(settings.mode);
      await refreshProjects();
    } catch {
      setBackendOnline(false);
    }
  }, [refreshProjects]);

  useEffect(() => {
    void refreshBackend();
    const timer = window.setInterval(() => { void refreshBackend(); }, 8000);
    return () => window.clearInterval(timer);
  }, [refreshBackend]);

  const openProject = async (project: Project) => {
    setBusy(true);
    try {
      const [projectFiles, projectRuns] = await Promise.all([
        request<string[]>(`/projects/${project.id}/files`),
        request<Run[]>(`/projects/${project.id}/runs`),
      ]);
      const projectDirectories = await request<string[]>(`/projects/${project.id}/directories`);
      setActiveProject(project);
      setFiles(projectFiles);
      setDirectories(projectDirectories);
      setSelectedDirectory("");
      setRuns(projectRuns);
      setSelectedRun(null);
      setActiveFile("");
      setOpenTabs([]);
      setEditorText("");
      setSavedText("");
      setNotice(`Opened ${project.name}`);
      setLog(`Project: ${project.name}\nPath: ${project.path}\n${projectFiles.length} files discovered.`);
    } catch (error) { showError(error); }
    finally { setBusy(false); }
  };

  const openExisting = async () => {
    if (!existingPath.trim()) { setNotice("Enter the exact folder containing project.json."); return; }
    setBusy(true);
    try {
      const result = await request<{ id: number; name: string; path: string; ok?: boolean }>("/projects/open", {
        method: "POST", body: JSON.stringify({ name: projectName.trim() || "project", path: existingPath.trim() }),
      });
      const project = { id: result.id, name: result.name, path: result.path };
      await refreshProjects();
      await openProject(project);
    } catch (error) { showError(error); }
    finally { setBusy(false); }
  };

  const createProject = async () => {
    if (!projectName.trim() || !createParent.trim()) { setNotice("Enter a project name and an existing parent directory."); return; }
    setBusy(true);
    try {
      const project = await request<Project>("/projects", {
        method: "POST", body: JSON.stringify({ name: projectName.trim(), path: createParent.trim() }),
      });
      await refreshProjects();
      await openProject(project);
    } catch (error) { showError(error); }
    finally { setBusy(false); }
  };

  const openFile = async (path: string) => {
    if (!activeProject) return;
    if (dirty && !window.confirm("Discard unsaved changes and open another file?")) return;
    try {
      const result = await request<FileResult>(`/projects/${activeProject.id}/file?rel=${encodeURIComponent(path)}`);
      setActiveFile(path);
      setOpenTabs((tabs) => tabs.includes(path) ? tabs : [...tabs, path]);
      setEditorText(result.content);
      setSavedText(result.content);
    } catch (error) { showError(error); }
  };

  const saveFile = async () => {
    if (!activeProject || !activeFile) return;
    try {
      await request(`/projects/${activeProject.id}/file?rel=${encodeURIComponent(activeFile)}`, {
        method: "PUT", body: JSON.stringify({ content: editorText }),
      });
      setSavedText(editorText);
      setNotice(`Saved ${activeFile}`);
    } catch (error) { showError(error); }
  };

  const createProjectFile = async () => {
    if (!activeProject) return;
    const defaultPath = selectedDirectory ? `${selectedDirectory}/` : "";
    const path = window.prompt("New file path relative to project root (example: rtl/alu.v)", defaultPath);
    if (!path) return;
    try {
      await request(`/projects/${activeProject.id}/files`, { method: "POST", body: JSON.stringify({ path, content: "" }) });
      const next = await request<string[]>(`/projects/${activeProject.id}/files`);
      const nextDirectories = await request<string[]>(`/projects/${activeProject.id}/directories`);
      setFiles(next);
      setDirectories(nextDirectories);
      await openFile(path);
      setNotice(`Created ${path}`);
    } catch (error) { showError(error); }
  };

  const createProjectDirectory = async () => {
    if (!activeProject) return;
    const defaultPath = selectedDirectory ? `${selectedDirectory}/` : "";
    const path = window.prompt("New folder path relative to project root (example: ip/uart)", defaultPath);
    if (!path) return;
    try {
      await request(`/projects/${activeProject.id}/directories`, { method: "POST", body: JSON.stringify({ path }) });
      setDirectories(await request<string[]>(`/projects/${activeProject.id}/directories`));
      setFiles(await request<string[]>(`/projects/${activeProject.id}/files`));
      setSelectedDirectory(path.replace(/\\/g, "/"));
      setNotice(`Created folder ${path}`);
    } catch (error) { showError(error); }
  };

  const renameActiveFile = async () => {
    if (!activeProject || !activeFile) return;
    if (dirty && !window.confirm("Save changes before renaming this file?")) return;
    if (dirty) await saveFile();
    const destination = window.prompt("New path relative to project root", activeFile);
    if (!destination || destination === activeFile) return;
    try {
      await request(`/projects/${activeProject.id}/file/rename`, { method: "POST", body: JSON.stringify({ source: activeFile, destination }) });
      setFiles(await request<string[]>(`/projects/${activeProject.id}/files`));
      setDirectories(await request<string[]>(`/projects/${activeProject.id}/directories`));
      setOpenTabs((tabs) => tabs.map((tab) => tab === activeFile ? destination : tab));
      setActiveFile(destination);
      setNotice(`Renamed to ${destination}`);
    } catch (error) { showError(error); }
  };

  const deleteActiveFile = async () => {
    if (!activeProject || !activeFile) return;
    if (!window.confirm(`Delete ${activeFile}? This removes the file from disk.`)) return;
    try {
      await request(`/projects/${activeProject.id}/file?rel=${encodeURIComponent(activeFile)}`, { method: "DELETE" });
      const removed = activeFile;
      setFiles(await request<string[]>(`/projects/${activeProject.id}/files`));
      setDirectories(await request<string[]>(`/projects/${activeProject.id}/directories`));
      setOpenTabs((tabs) => tabs.filter((tab) => tab !== removed));
      setActiveFile("");
      setEditorText("");
      setSavedText("");
      setNotice(`Deleted ${removed}`);
    } catch (error) { showError(error); }
  };

  const closeTab = (path: string) => {
    if (path === activeFile && dirty && !window.confirm("Discard unsaved changes and close this tab?")) return;
    const remaining = openTabs.filter((tab) => tab !== path);
    setOpenTabs(remaining);
    if (path === activeFile) {
      setActiveFile("");
      setEditorText("");
      setSavedText("");
    }
  };

  const runStage = async (stage: string) => {
    if (!activeProject) return;
    if (dirty) await saveFile();
    const sources = visibleFiles.filter((path) => /\.(v|sv)$/i.test(path) &&
      (stage === "simulate" ? (path.startsWith("rtl/") || path.startsWith("tb/")) : path.startsWith("rtl/")));
    if (sources.length === 0) { setLog("No RTL source files found. Add Verilog/SystemVerilog files under rtl/."); return; }
    setBusy(true);
    try {
      const top = stage === "simulate" ? testbenchTop.trim() : designTop.trim();
      const result = await request<RunResult>(`/projects/${activeProject.id}/run`, {
        method: "POST", body: JSON.stringify({ stage, top, sources }),
      });
      setLog(`Run #${result.id} · ${stage.toUpperCase()} · ${result.status}\nMetrics: ${JSON.stringify(result.metrics)}\n\n${result.log}`);
      await refreshRuns(activeProject.id);
      setSelectedRun(null);
    } catch (error) { showError(error); }
    finally { setBusy(false); }
  };


  const runFullFlow = async () => {
    if (!activeProject) return;
    if (dirty) await saveFile();
    setBusy(true);
    setNotice("Running complete RTL-to-netlist verification flow...");
    try {
      const result = await request<{status:string; stages:Array<{stage:string;status:string;id?:number;metrics?:Record<string,unknown>;error?:string;log?:string}>}>(`/projects/${activeProject.id}/full-flow`, {
        method: "POST", body: JSON.stringify({ top: designTop.trim() }),
      });
      const summary = result.stages.map((stage) => `Run #${stage.id ?? "-"} · ${stage.stage.toUpperCase()} · ${stage.status}${stage.metrics ? ` · ${JSON.stringify(stage.metrics)}` : ""}${stage.error ? ` · ${stage.error}` : ""}`).join("\n");
      const logs = result.stages.map((stage) => `\n===== ${stage.stage.toUpperCase()} =====\n${stage.log ?? stage.error ?? ""}`).join("\n");
      setLog(`APEX EDA FULL FLOW · ${result.status.toUpperCase()}\n${summary}\n${logs}`);
      setNotice(result.status === "success" ? "Full RTL-to-netlist flow passed" : "Full flow stopped; inspect the failing stage");
      await refreshRuns(activeProject.id);
      setSelectedRun(null);
    } catch (error) { showError(error); }
    finally { setBusy(false); }
  };

  const runPreflight = async () => {
    if (!activeProject) return null;
    try {
      return await request<{ready:boolean;issues:Array<{stage:string;type:string;message:string}>;stages:Array<{stage:string;ready:boolean}>;note:string}>(`/projects/${activeProject.id}/preflight`, {
        method: "POST", body: JSON.stringify({ top: designTop.trim(), stages: ["lint", "simulate", "synthesize", "verify_netlist", "sta", "pnr", "drc"] }),
      });
    } catch (error) { showError(error); return null; }
  };

  const showRun = async (run: Run) => {
    try {
      const details = await request<RunDetails>(`/runs/${run.id}/details`);
      const output = await request<{ log: string }>(`/runs/${run.id}/log`);
      setSelectedRun(details);
      setManifestExpanded(false);
      setLog(`Run #${run.id} · ${run.stage.toUpperCase()} · ${run.status}\nDuration: ${run.duration.toFixed(3)} s\nMetrics: ${JSON.stringify(details.manifest.metrics ?? {})}\nArtifacts: ${details.artifacts.map(a => a.name).join(", ") || "None"}\n\n${output.log}`);
    } catch (error) { showError(error); }
  };

  const openWaveform = async () => {
    if (!selectedRun) return;
    try {
      const result = await request<{ ok: boolean; waveform: string }>(`/runs/${selectedRun.run.id}/waveform/open`, { method: "POST" });
      setNotice(`GTKWave opened: ${result.waveform}`);
    } catch (error) { showError(error); }
  };

  const changeMode = async (value: string) => {
    setMode(value);
    try { await request("/settings", { method: "PUT", body: JSON.stringify({ mode: value }) }); }
    catch (error) { showError(error); }
  };

  return (
    <div className="workstation">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark">A</div><div><strong>APEX EDA</strong><small>ENGINEERING WORKSTATION</small></div></div>
        <div className="side-nav"><button className={view === "dashboard" ? "active" : ""} onClick={() => setView("dashboard")}>▦ <span>Dashboard</span></button><button className={view === "workspace" ? "active" : ""} onClick={() => setView("workspace")}>⌘ <span>Design workspace</span></button></div>
        <div className="section-heading">ENGINE STATUS <span className={`status-dot ${backendOnline ? "online" : "offline"}`} /></div>
        <div className="engine-card"><div className="engine-line"><span>Python backend</span><b className={backendOnline ? "text-good" : "text-bad"}>{backendOnline ? "ONLINE" : "OFFLINE"}</b></div>
          <div className="tool-grid">{tools.map((tool) => <div className="tool" key={tool.name}><span className={tool.found ? "text-good" : "text-muted"}>●</span><span>{tool.name}</span><small>{tool.version ?? (tool.found ? "Detected" : "Missing")}</small></div>)}</div>
        </div>
        <div className="section-heading">PROJECTS <span className="count">{projects.length}</span></div>
        <div className="project-list">{projects.map((project) => <button key={project.id} className={`project-entry ${activeProject?.id === project.id ? "selected" : ""}`} onClick={() => { setView("workspace"); void openProject(project); }}><span className="folder-icon">▰</span><span>{project.name}</span><small>#{project.id}</small></button>)}</div>
        <div className="project-actions">
          <details><summary>＋ Create project</summary><div className="form-stack"><input value={projectName} onChange={(e) => setProjectName(e.target.value)} placeholder="Project name (e.g. uart)"/><input value={createParent} onChange={(e) => setCreateParent(e.target.value)} placeholder="Existing parent directory"/><small>Creates a new folder named after the project inside this parent.</small><button onClick={() => void createProject()} disabled={busy}>Create project</button></div></details>
          <details><summary>↗ Open existing project</summary><div className="form-stack"><input value={existingPath} onChange={(e) => setExistingPath(e.target.value)} placeholder="Exact folder containing project.json"/><small>Use the project root itself. Do not append the project name twice.</small><button onClick={() => void openExisting()} disabled={busy}>Open folder</button></div></details>
        </div>
        <div className="section-heading files-heading">DESIGN FILES <span className="count">{visibleFiles.length}</span></div>
        <div className="explorer-actions">
          <button onClick={() => void createProjectFile()} disabled={!activeProject || busy} title="Create file">＋ File</button>
          <button onClick={() => void createProjectDirectory()} disabled={!activeProject || busy} title="Create folder">＋ Folder</button>
          <button onClick={() => void renameActiveFile()} disabled={!activeProject || !activeFile || busy}>Rename</button>
          <button onClick={() => void deleteActiveFile()} disabled={!activeProject || !activeFile || busy}>Delete</button>
        </div>
        <div className="file-tree">
          {(() => {
            const renderNode = (node: ExplorerNode, depth = 0): React.ReactNode => (
              <div className="explorer-node" key={node.path || "root"}>
                {node.path && <details className="folder-node" open><summary className={`folder-entry ${selectedDirectory === node.path ? "selected" : ""}`} style={{ paddingLeft: `${8 + depth * 13}px` }} onClick={() => setSelectedDirectory(node.path)} title={node.path}><span>📁</span>{node.name}/</summary>
                  {node.directories.map((child) => renderNode(child, depth + 1))}
                  {node.files.map((path) => <button key={path} className={`file-entry ${activeFile === path ? "selected" : ""}`} style={{ paddingLeft: `${20 + (depth + 1) * 13}px` }} onClick={() => void openFile(path)} title={path}><span>{path.endsWith(".v") || path.endsWith(".sv") ? "◇" : "▤"}</span>{path.split("/").pop()}</button>)}
                </details>}
                {!node.path && <>{node.directories.map((child) => renderNode(child, depth))}{node.files.map((path) => <button key={path} className={`file-entry ${activeFile === path ? "selected" : ""}`} style={{ paddingLeft: `${20 + depth * 13}px` }} onClick={() => void openFile(path)} title={path}><span>{path.endsWith(".v") || path.endsWith(".sv") ? "◇" : "▤"}</span>{path.split("/").pop()}</button>)}</>}
              </div>
            );
            return renderNode(explorerTree);
          })()}
        </div>
        <div className="section-heading">RUN MANAGER <span className="count">{runs.length}</span></div>
        <div className="run-list">{runs.map((run) => <button key={run.id} className="run-entry" onClick={() => void showRun(run)}><span className={run.status === "success" ? "text-good" : "text-bad"}>●</span><span>#{run.id} {run.stage}</span><small>{run.status}</small></button>)}</div>
        <div className="sidebar-footer"><span>EXECUTION MODE</span><select value={mode} onChange={(e) => void changeMode(e.target.value)}><option value="native">Native</option><option value="wsl">WSL</option><option value="docker">Docker</option></select></div>
      </aside>
      <main className={view === "dashboard" ? "workspace dashboard-workspace" : "workspace"}>
        {view === "dashboard" ? <Dashboard projects={projects} tools={tools} runs={runs} activeProject={activeProject} backendOnline={backendOnline} busy={busy} onRefresh={() => void refreshBackend()} onOpenProject={(project) => void openProject(project)} onOpenWorkspace={() => setView("workspace")} onCreateProject={() => { setView("workspace"); setNotice("Use Create project in the left panel."); }} onPreflight={runPreflight} /> : <>
        <header className="topbar"><div className="breadcrumbs"><span>WORKSPACE</span><b>/</b><strong>{activeProject?.name ?? "No project selected"}</strong>{activeFile && <><b>/</b><strong>{activeFile}</strong></>}</div><div className="topbar-actions"><label>DESIGN TOP<input value={designTop} onChange={(e) => setDesignTop(e.target.value)} /></label><label>TB TOP<input value={testbenchTop} onChange={(e) => setTestbenchTop(e.target.value)} /></label><button className="primary" onClick={() => void saveFile()} disabled={!activeFile || !dirty || busy}>Save {dirty ? "●" : ""}</button></div></header>
        <section className="toolbar"><div className="toolbar-label">RUN</div><button className="primary" onClick={() => void runFullFlow()} disabled={!activeProject || busy}>Run Full RTL → Netlist</button><button onClick={() => setShowPhysical(v => !v)} disabled={!activeProject || busy}>⌁ Physical Design</button>{["lint", "simulate", "synthesize", "sta"].map((stage) => <button key={stage} onClick={() => void runStage(stage)} disabled={!activeProject || busy}>{stage === "synthesize" ? "Synthesis" : stage === "sta" ? "Static Timing Analysis" : stage[0].toUpperCase() + stage.slice(1)}</button>)}<span className="toolbar-spacer"/><span className="notice">{notice || (dirty ? "Unsaved changes" : "All changes saved")}</span></section>
        {showPhysical && <PhysicalDesign projectId={activeProject?.id ?? null} top={designTop.trim()} rtlSources={visibleFiles.filter(path => path.startsWith("rtl/") && /\.(v|sv)$/i.test(path))} busy={busy} onStarted={async id => { setNotice(`OpenROAD physical run #${id} started`); if(activeProject) await refreshRuns(activeProject.id); }} />}
        <section className="editor-panel">
          <div className="open-tabs">{openTabs.map((tab) => <div key={tab} className={`open-tab ${tab === activeFile ? "active" : ""}`}><button className="open-tab-name" onClick={() => void openFile(tab)} title={tab}>{tab}</button><button className="open-tab-close" onClick={() => closeTab(tab)} aria-label={`Close ${tab}`}>×</button></div>)}</div>
          <div className="editor-tab"><span className="file-symbol">◇</span>{activeFile || "RTL EDITOR"}{dirty && <i>●</i>}<span className="editor-tab-spacer"/><span className="editor-language">{activeFile ? editorLanguage(activeFile).toUpperCase() : "MONACO"}</span></div>
          {activeFile ? <Editor height="100%" theme="vs-dark" language={editorLanguage(activeFile)} value={editorText} onChange={(value) => setEditorText(value ?? "")} options={{ minimap: { enabled: true }, fontSize: 14, fontFamily: "JetBrains Mono, Consolas, monospace", automaticLayout: true, scrollBeyondLastLine: false, tabSize: 2, wordWrap: "off", padding: { top: 14 } }} /> : <div className="empty-editor"><div className="empty-icon">⌘</div><h2>RTL Design Workspace</h2><p>Select a source file from the Design Files panel or open an existing project.</p><small>Verilog · SystemVerilog · SDC · JSON</small></div>}
        </section>
        <section className="console-panel">
          <div className="console-header">
            <div><span className="console-indicator"/> EXECUTION CONSOLE {selectedRun && <span className="selected-run-label">· RUN #{selectedRun.run.id}</span>}</div>
            <div className="console-actions">
              {selectedRun?.artifacts.some(a => a.kind === "vcd") && <button onClick={() => void openWaveform()}>Open GTKWave</button>}
              <button onClick={() => setLog("")}>Clear</button>
            </div>
          </div>
          <div className="console-content">
            {selectedRun && <div className="run-artifacts">
              <div className="artifact-heading">RUN ARTIFACTS</div>
              {selectedRun.artifacts.map((artifact) => (
                <div className="artifact-row" key={artifact.name}>
                  <span className="artifact-name">{artifact.name}</span>
                  <span className="artifact-meta">{artifact.kind.toUpperCase()} · {artifact.size.toLocaleString()} bytes</span>
                  <a className="artifact-download" href={`${API}/runs/${selectedRun.run.id}/artifacts/${encodeURIComponent(artifact.name)}`} download={artifact.name}>Download</a>
                </div>
              ))}
              <div className="artifact-row manifest-row">
                <span className="artifact-name">manifest.json</span>
                <span className="artifact-meta">JSON · Full run metadata</span>
                <a className="artifact-download" href={`${API}/runs/${selectedRun.run.id}/manifest/download`} download="manifest.json">Download</a>
                <button className="artifact-download" onClick={() => setManifestExpanded(v => !v)}>{manifestExpanded ? "Hide manifest" : "View manifest"}</button>
              </div>
              {manifestExpanded && <pre className="manifest-viewer">{JSON.stringify(selectedRun.manifest, null, 2)}</pre>}
            </div>}
            <pre className="execution-log">{log}</pre>
          </div>
        </section>
        <footer className="statusbar"><span className={backendOnline ? "text-good" : "text-bad"}>● {backendOnline ? "ENGINE CONNECTED" : "ENGINE DISCONNECTED"}</span><span>{activeProject?.path ?? "No project path"}</span><span>{activeFile ? (dirty ? "MODIFIED" : "SAVED") : "READY"}</span><span>APEX EDA v3.0.0</span></footer>
        </>}
      </main>
    </div>
  );
}

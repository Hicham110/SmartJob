import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const demoMode = new URLSearchParams(location.search).get("mode") === "demo";
const modeText = demoMode ? "Démonstration • Offres fictives, dépôt simulé" : "Recherche réelle • Vous décidez avant tout dépôt";
const modeLink = demoMode ? "Revenir aux offres réelles" : "Essayer avec des offres fictives";
const statuses = {
  to_review: "À examiner", to_apply: "À postuler", sent: "Envoyée",
  interview: "Entretien", rejected: "Refusée", accepted: "Acceptée",
};

const followUpStatuses = {
  to_review: ["to_apply", "rejected"], to_apply: ["to_review", "rejected"],
  sent: ["interview", "rejected", "accepted"], interview: ["accepted", "rejected"],
  rejected: ["to_review"], accepted: [],
};

const stages = {
  ANALYZE_CV: "Analyse du CV",
  SEARCH_JOBS: "Recherche des offres",
  MATCH: "Classement des offres",
  ADAPT_CV: "Adaptation du CV",
  COVER_LETTER: "Rédaction des lettres",
  PREPARE_APPLICATIONS: "Préparation des dossiers",
};

async function api(path, { method = "GET", data, file, signal, binary = false } = {}) {
  if (demoMode && path === "/applications/deliver" && (!data?.items?.length || data.items.some(item => item.method !== "demo"))) throw new Error("Seule la simulation est autorisée en démonstration.");
  const headers = { "X-SmartJob-UI": "1" };
  if (data !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch("/api" + path, {
    headers, method, signal, credentials: "same-origin",
    body: file ?? (data === undefined ? undefined : JSON.stringify(data)),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.message || "Erreur de connexion à SmartJob.");
  }
  return binary ? response.blob() : response.json();
}

function download(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const workflowAgents = [
  { name: "CVAnalysisAgent", step: "ANALYZE_CV", icon: "document" },
  { name: "JobSearchAgent", step: "SEARCH_JOBS", icon: "search" },
  { name: "MatchingAgent", step: "MATCH", icon: "list" },
  { name: "CVAdaptationAgent", step: "ADAPT_CV", icon: "edit" },
  { name: "CoverLetterAgent", step: "COVER_LETTER", icon: "mail" },
  { name: "ApplicationAgent", step: "PREPARE_APPLICATIONS", icon: "folder" },
  { name: "SubmissionAgent", label: "Dépôt des candidatures", step: "DELIVER_APPROVED", icon: "mail" },
  { name: "StorageAgent", label: "Stockage" },
];

const agentIcons = {
  document: "M6 3h9l4 4v14H6z M14 3v5h5 M9 12h7 M9 16h7",
  search: "M16 10a6 6 0 1 1-12 0 6 6 0 0 1 12 0Z M14.5 14.5 21 21",
  list: "M8 5h13 M8 12h13 M8 19h13 M3 5h.1 M3 12h.1 M3 19h.1",
  edit: "M4 20l4.5-1 12-12a2.1 2.1 0 0 0-3-3l-12 12L4 20Z M15.5 6.5l3 3",
  mail: "M3 5h18v14H3z M3 6l9 7 9-7",
  folder: "M3 6h7l2 3h9v11H3z",
  manager: "M15 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z M6 21v-2a6 6 0 0 1 12 0v2z M5.5 14a4 4 0 0 0-3.5 4v1 M18.5 14a4 4 0 0 1 3.5 4v1 M6 7a2.5 2.5 0 0 0 0 5 M18 7a2.5 2.5 0 0 1 0 5",
  completed: "m5 12 4 4 10-10",
  started: "M20 12a8 8 0 1 1-8-8",
  pending: "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z M12 7v5l3 2",
  failed: "M12 5v9 M12 19h.1",
  skipped: "M5 12h14",
};

function AgentIcon({ name }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={agentIcons[name]} />
  </svg>;
}

function AgentCard({ agent }) {
  const status = agentStatus[agent.state] || agent.state;
  const icon = agent.state === "progress" ? "started" : agent.state;
  return <div className="agent-map-card" data-state={agent.state} title={agent.name}>
    <span className="agent-map-icon"><AgentIcon name={agent.icon} /></span>
    <div className="agent-map-card-text">
      <strong>{agent.label || stages[agent.step]}</strong>
      <span className="agent-map-status">
        <AgentIcon name={agentIcons[icon] ? icon : "pending"} />{status}
      </span>
      {agent.result && <small>{agent.result}</small>}
    </div>
  </div>;
}

function AgentLinks({ side, single = false }) {
  return <svg className={`agent-map-links agent-map-links-${side}`} viewBox="0 0 100 300"
    preserveAspectRatio="none" fill="none" aria-hidden="true">
    {!single && <path d="M0 50H19C70 50 54 129 100 129 M0 250H19C70 250 54 171 100 171" />}
    <path d="M0 150H100" />
  </svg>;
}

const agentStatus = {
  pending: "En attente",
  started: "En cours",
  progress: "En cours",
  completed: "Terminé",
  failed: "Échec",
  skipped: "Ignoré",
  unreported: "Aucune activité",
};

function acknowledgedAgentState(agent, messages) {
  const exchange = messages.findLast((message) =>
    (message.receiver === agent && ["REQUEST", "CANCEL"].includes(message.performative))
      || (message.sender === agent && ["AGREE", "INFORM", "FAILURE", "REFUSE"].includes(message.performative)),
  );
  return {
    REQUEST: "started", AGREE: "started", INFORM: "completed",
    FAILURE: "failed", REFUSE: "failed", CANCEL: "skipped",
  }[exchange?.performative];
}

function AgentProgress({ workflow }) {
  if (!workflow) return null;

  const events = workflow.steps || [];
  const messages = workflow.messages || [];
  const delivery = workflow.kind === "deliver";
  const selected = events.findLast((event) => event.step === "MATCH" && event.status === "completed");
  const total = selected?.summary?.selected_for_documents?.length;
  const agents = workflowAgents.map((agent) => {
    const relevant = events.filter((event) => Boolean(agent.step) && event.step === agent.step);
    const latest = relevant.at(-1);
    const state = latest?.status
      || acknowledgedAgentState(agent.name, messages)
      || (agent.step && (delivery === (agent.step === "DELIVER_APPROVED")) ? "pending" : "unreported");
    const stats = latest?.summary || {};
    let result = "";

    if (agent.step === "SEARCH_JOBS" && state === "completed") result = `${stats.offers ?? 0} offres trouvées`;
    if (agent.step === "MATCH" && state === "completed") result = `${total ?? 0} offres retenues`;
    if (agent.step === "PREPARE_APPLICATIONS" && state === "completed") {
      result = `${stats.applications?.length ?? 0} dossiers préparés`;
    }
    if (agent.step === "DELIVER_APPROVED" && state === "completed") {
      result = `${stats.processed ?? 0} dossiers traités`;
    }
    if (["ADAPT_CV", "COVER_LETTER"].includes(agent.step) && ["progress", "completed"].includes(state)) {
      const generated = new Set(relevant.filter((event) => event.status === "progress")
        .map((event) => event.summary?.job_id)).size;
      result = `${stats.documents ?? generated}${total != null ? " / " + total : ""} documents`;
    }
    return { ...agent, state, result };
  });
  const managerState = ({
    pending: "pending", running: "started", succeeded: "completed", failed: "failed",
  })[workflow.status] || "pending";

  const visible = agents.filter(({ step }) => step && (delivery === (step === "DELIVER_APPROVED")));
  const completed = visible.filter(({ state }) => state === "completed").length;

  return (
    <section className="agent-map-panel" aria-label="Activité des agents">
      <header className="agent-map-header">
        <h2>Activité des agents</h2>
        <p role="status">{completed} étape{completed > 1 ? "s" : ""} sur {visible.length} terminée{completed > 1 ? "s" : ""}</p>
      </header>
      <div className="agent-map" data-layout={delivery ? "delivery" : "search"}>
        <div className="agent-map-manager" title={agentStatus[managerState]} data-state={managerState}>
          <AgentIcon name="manager" />
          <strong>ManagerAgent</strong>
        </div>
        {!delivery && <>
          <div className="agent-map-side agent-map-side-left">
            {visible.slice(0, 3).map((agent) => <AgentCard key={agent.name} agent={agent} />)}
          </div>
          <AgentLinks side="left" />
        </>}
        <AgentLinks side="right" single={delivery} />
        <div className="agent-map-side agent-map-side-right">
          {(delivery ? visible : visible.slice(3)).map((agent) => <AgentCard key={agent.name} agent={agent} />)}
        </div>
      </div>
      <details className="agent-map-details">
        <summary>Détail des agents</summary>
        <ul>
          {[...visible, agents.find(({ name }) => name === "StorageAgent")].map((agent) => (
            <li key={agent.name}>
              {agent.name} · {agentStatus[agent.state] || agent.state}
              {agent.result && ` · ${agent.result}`}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

const geography = {
  maroc: "Maroc", remote_maroc: "Télétravail compatible avec le Maroc",
  unknown: "Éligibilité géographique inconnue", other: "Autre localisation",
};

const contractOptions = {
  "": "Tous les types",
  Stage: "Stage (y compris PFE)",
  "Stage PFE": "Stage PFE uniquement",
  Alternance: "Alternance",
  CDI: "CDI",
  CDD: "CDD",
  Freelance: "Freelance",
};

const sourceLabels = {
  pole_digital: "Pôle Digital Maroc", inria: "Inria", jobicy: "Jobicy",
  jooble: "Jooble Maroc", himalayas: "Himalayas",
  remotive: "Remotive", arbeitnow: "Arbeitnow", themuse: "The Muse", local: "Fichiers locaux",
  greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", manual: "Annonce ajoutée",
  smartrecruiters: "SmartRecruiters Maroc", adzuna: "Adzuna", france_travail: "France Travail", demo: "Démonstration",
};

function makeSearchReport(workflow) {
  const summary = workflow.result?.summary || {};
  const steps = workflow.steps || [];
  const search = steps.findLast((step) => step.step === "SEARCH_JOBS" && step.status === "completed");
  const ranking = steps.findLast((step) => step.step === "MATCH" && step.status === "completed");
  return {
    offers: summary.offers_found ?? 0, prepared: summary.application_ids?.length ?? 0,
    ranked: ranking?.summary?.ranked ?? 0, sources: search?.summary?.sources || {},
    candidateId: summary.candidate_id, applicationIds: summary.application_ids || [],
    contract: workflow.params?.criteria?.contract_types?.[0], workflow,
  };
}

function OfferCard({ offer, threshold }) {
  const job = offer.job || {};
  const source = sourceLabels[job.source] || job.source;
  const state = offer.selected ? "Retenue pour préparation"
    : offer.score < threshold ? "Sous le seuil de préparation" : "Hors sélection";
  return <article className="offer-card">
    <header>
      {job.company && <p className="offer-company">{job.company}</p>}
      <h3>{job.title || "Offre"}</h3>
    </header>
    <div className="offer-facts">
      {job.location && <span>{job.location}</span>}
      {job.contract_type && <span className="offer-contract">{job.contract_type}</span>}
    </div>
    <div className="offer-assessment">
      <div><span>Correspondance</span><strong>{Math.round(offer.score)}<small>/100</small></strong></div>
      <meter min="0" max="100" value={offer.score} aria-label="Correspondance" />
      <span className={offer.selected ? "offer-selected" : ""}>{state}</span>
    </div>
    {(source || /^https?:\/\//i.test(job.url || "")) && <footer>
      {job.source === "himalayas"
        ? <a href="https://himalayas.app" target="_blank" rel="noreferrer">Himalayas</a>
        : source && <span>{source}</span>}
      {/^https?:\/\//i.test(job.url || "") &&
        <a href={job.url} target="_blank" rel="noreferrer">Voir l’annonce <span aria-hidden="true">↗</span></a>}
    </footer>}
  </article>;
}

function RankedOffers({ report }) {
  const [open, setOpen] = useState(false);
  const [offers, setOffers] = useState([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const id = report.workflow.id;

  async function load(offset, signal) {
    setLoading(true);
    setError("");
    try {
      const data = await api("/workflows/" + id + "/matches?offset=" + offset, { signal });
      if (signal?.aborted) return;
      setOffers((previous) => offset ? [...previous, ...data.offers] : data.offers);
      setMore(data.more);
    } catch (err) {
      if (err.name !== "AbortError") setError(err.message);
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    load(0, controller.signal);
    return () => controller.abort();
  }, [open, id, report.ranked]);

  return <details className="ranked-offers" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Offres classées <span className="offer-count">{report.ranked}</span></summary>
    {error && <p className="alert" role="alert">{error}</p>}
    {loading && <p role="status">Chargement des offres…</p>}
    {!loading && !error && !offers.length && <p>Aucun résultat classé disponible pour cette recherche.</p>}
    <div className="offer-grid">
      {offers.map((offer) => <OfferCard key={offer.id} offer={offer}
        threshold={report.workflow.params?.min_score ?? 50} />)}
    </div>
    {more && <button type="button" className="secondary" disabled={loading}
      onClick={() => load(offers.length)}>Afficher plus d’offres</button>}
  </details>;
}

function SearchReport({ report }) {
  if (!report) return null;
  return <details className="search-report">
    <summary>Résultats de la dernière recherche</summary>
    {report.contract && <p>Type recherché : {contractOptions[report.contract]}</p>}
    <p>{report.offers} offre(s) après filtrage · {report.ranked} offre(s) classée(s) · {report.prepared} dossier(s) préparé(s)</p>
    <p>Seuil de préparation : {report.workflow.params?.min_score ?? 50}/100.</p>
    {!report.sources.demo && Object.keys(report.sources).length > 0 && !report.sources.linkedin && !report.sources.tavily &&
      <p>Configurez Brave Search ou Tavily dans `.env` pour élargir la recherche aux annonces indexées.</p>}
    <ul>{Object.entries(report.sources).map(([source, row]) => <li key={source}>
      <strong>{source === "tavily" ? "Tavily" : sourceLabels[source] || source}</strong>{row.engine === "Brave" && " (Brave)"} · {row.error ? "Source indisponible"
        : `${row.fetched} reçue(s), ${row.filtered_out ?? 0} écartée(s), ${row.duplicates ?? 0} doublon(s), ${row.kept ?? 0} retenue(s)`}
      {row.boards_searched != null && <small> · {row.boards_searched} page(s) carrière consultée(s)</small>}
      {row.pages_searched != null && <small> · {row.pages_searched} page(s) de résultats consultée(s)</small>}
      {row.budget_reached && <small> · Limite de temps atteinte</small>}
      {row.failed_queries > 0 && <small> · {row.failed_queries} requête(s) en échec</small>}
      {row.indexed != null && <small> · {row.indexed} lien(s) repéré(s), {row.verified_pages ?? 0} annonce(s) lue(s), {row.official_matches ?? 0} rapprochée(s) d’une annonce officielle</small>}
    </li>)}</ul>
  </details>;
}

function Import({ onPrepared, contract, setContract }) {
  const [file, setFile] = useState(null);

  const [workflowState, setWorkflowState] = useState(null);
  const [report, setReport] = useState(null);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function run(event) {
    event.preventDefault();
    if (!file || progress) return;
    setProgress("Import du CV");
    setError("");
    setNotice("");
    setReport(null);
    setWorkflowState(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const upload = await api("/cv/upload", { method: "POST", file: form });
      const input = { kind: "full", upload_path: upload.upload_path };
      const criteria = demoMode ? {sources:["demo"],real_only:false} : {real_only:true};

      if (contract) criteria.contract_types = [contract];
      if (Object.keys(criteria).length) input.criteria = criteria;
      let workflow = await api("/workflows", { method: "POST", data: input });
      setWorkflowState(workflow);
      const deadline = Date.now() + 60 * 60 * 1000;
      while (!["succeeded", "failed"].includes(workflow.status)) {
        setProgress(stages[workflow.current_step] || "Préparation des dossiers");
        if (Date.now() > deadline) {
          throw new Error("Le traitement continue. Consultez vos candidatures dans quelques instants.");
        }
        await new Promise((resolve) => setTimeout(resolve, 900));
        workflow = await api("/workflows/" + workflow.id);
        setWorkflowState(workflow);
      }
      if (workflow.status === "failed") {
        setReport(makeSearchReport(workflow));
        throw new Error(workflow.error || "La préparation des dossiers a échoué.");
      }
      const summary = workflow.result?.summary || {};
      const searchReport = makeSearchReport(workflow);
      setReport(searchReport);
      await onPrepared(summary, searchReport);
      if (!summary.application_ids?.length) {
        setNotice(contract && !searchReport.offers
          ? "Aucune annonce du type demandé ne correspond à ce CV."
          : "Aucun dossier préparé. Aucune offre n’a atteint le seuil de correspondance.");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setProgress("");
    }
  }

  return (
    <main className="workspace welcome">
      <AgentProgress workflow={workflowState || {kind: "full", status: "pending"}} />
      <section className="intro">
        <h1>Préparez vos candidatures à partir de votre CV</h1>
        <p>SmartJob cherche les offres compatibles et prépare un CV adapté et une lettre
          de motivation pour chaque offre retenue.</p>
        <ol className="steps">
          <li>Importez votre CV</li>
          <li>Les agents préparent les dossiers</li>
          <li>Vous relisez et décidez où postuler</li>
        </ol>
      </section>
      <form className="card upload" onSubmit={run}>
        <h2>Importer un CV</h2>
        <div className="mode-note"><strong>{modeText}</strong><a href={demoMode ? "?" : "?mode=demo"}>{modeLink}</a></div>
        <label className="file-label" htmlFor="resume">Fichier PDF, DOCX ou TXT</label>
        <input id="resume" type="file" accept=".pdf,.docx,.txt" required
          disabled={Boolean(progress)} onChange={(event) => setFile(event.target.files[0] || null)} />
        <label className="contract-field">Type d’offre recherché
          <select value={contract} onChange={(event) => setContract(event.target.value)}
            disabled={Boolean(progress)}>
            {Object.entries(contractOptions).map(([value, label]) =>
              <option key={value} value={value}>{label}</option>)}
          </select>
        </label>

        <button className="primary" disabled={!file || Boolean(progress)}>Rechercher et préparer mes dossiers</button>
        {progress && <p className="feedback" role="status">{progress}…</p>}
        {error && <p className="alert" role="alert">{error}</p>}
        {notice && <p className="feedback" role="status">{notice}</p>}
        {progress && workflowState?.result?.match?.target > 0 && <section aria-live="polite">
          <strong>{workflowState.result.match.selected_for_documents?.length || 0} / {workflowState.result.match.target} offres compatibles · tour {workflowState.result.match.round}</strong>
          <RankedOffers report={{workflow: workflowState, ranked: workflowState.result.match.ranked}} />
        </section>}
        <SearchReport report={report} />

      </form>

    </main>
  );
}

async function downloadDocument(doc, format) {
  const ext = format || (doc.formats?.includes("pdf") ? "pdf" : doc.formats?.[0]);
  if (!ext) throw new Error("Document indisponible.");
  const blob = await api("/documents/" + doc.id + "/download?format=" + ext, { binary: true });
  download(blob, (doc.content?.filename || doc.label || (doc.kind === "cv" ? "CV" : "Lettre de motivation")) + "." + ext);
}

function Review({ application, onClose, onApproval }) {
  const [details, setDetails] = useState(null);
  const [docs, setDocs] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const app = await api("/applications/" + application.id, { signal: controller.signal });
      const list = [[app.cv_document_id, "CV adapté"], [app.letter_document_id, "Lettre de motivation"]];
      const documents = await Promise.all(list.filter(([id]) => id).map(async ([id, label]) => ({
        ...await api("/documents/" + id, { signal: controller.signal }), label,
      })));
      setDetails(app);
      setDocs(documents);
    }
    load().catch((err) => { if (err.name !== "AbortError") setError(err.message); });
    return () => controller.abort();
  }, [application.id]);

  const method = details?.submission?.method;
  const destination = details?.submission?.destination;

  async function perform(task) {
    setError("");
    setBusy(true);
    try { await task(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return (
    <section className="card review" aria-labelledby="review-title">
      <div className="section-header">
        <h2 id="review-title">Relire le dossier</h2>
        <button className="secondary" type="button" onClick={onClose}>Fermer</button>
      </div>
      {error && <p className="alert" role="alert">{error}</p>}
      {!details && !error && <p role="status">Chargement du dossier…</p>}
      {details?.match?.explanation && <p>{details.match.explanation}</p>}
      {details?.job?.description && <details className="document">
        <summary>Annonce · {sourceLabels[details.job.source] || details.job.source}</summary>
        <p className="document-text">{details.job.description}</p>
        {details.job.source === "himalayas" && <p><a href="https://himalayas.app" target="_blank" rel="noreferrer">Source Himalayas</a></p>}
        {/^https?:\/\//i.test(details.job.url || "") &&
          <a href={details.job.url} target="_blank" rel="noreferrer">Annonce d’origine</a>}
      </details>}
      {docs.map((doc) => (
        <details className="document" key={doc.id}>
          <summary>{doc.label}</summary>
          {doc.content?.changes?.length > 0 && <ul>
            {doc.content.changes.map((change, index) => <li key={index}>{change}</li>)}
          </ul>}
          <div className="document-text">{doc.text}</div>
          {doc.formats?.map(format => <button key={format} className="secondary" disabled={busy}
            onClick={() => perform(() => downloadDocument(doc, format))}>
            Télécharger le {format.toUpperCase()}
          </button>)}
        </details>
      ))}
      {details && !details.cv_document_id && <p>CV adapté indisponible.</p>}
      {details && !details.letter_document_id && <p>Lettre de motivation indisponible.</p>}
      {method === "demo" && <p className="feedback">Offre fictive. Le dépôt peut être simulé sans envoi externe.</p>}
      {method === "manual" && <p className="feedback">L’offre n’indique pas de canal de candidature.</p>}
      {details?.status === "to_apply" && docs.length === 2 && !application.delivery_state &&
        ["demo", "email", "website"].includes(method) && <div className="handoff">
          {destination && <p className="destination"><strong>Destination</strong><br />{destination}</p>}
          <button className="primary" type="button" onClick={onApproval}>
            {method === "demo" ? "Passer à la simulation" : "Vérifier et approuver ce dossier"}
          </button>
        </div>}
    </section>
  );
}

function FollowUp({ application, onUpdate }) {
  const options = followUpStatuses[application.status] || [];
  const [status, setStatus] = useState("");
  const [notes, setNotes] = useState(application.notes || "");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setFeedback("");
    const path = "/applications/" + application.id;
    try {
      if (notes !== (application.notes || "")) {
        onUpdate(await api(path + "/notes", { method: "PATCH", data: { notes } }));
      }
      if (status) {
        onUpdate(await api(path + "/status", { method: "PATCH", data: { status } }));
      }
      setStatus("");
      setFeedback("Suivi enregistré.");
    } catch (err) {
      setFeedback(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="follow-up">
      <summary>Notes et statut</summary>
      <form onSubmit={save}>
        <label className="field">Notes personnelles
          <textarea rows="3" value={notes} onChange={(event) => setNotes(event.target.value)} />
        </label>
        {options.length > 0 && <label className="field">Changer le statut
          <select value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">Conserver le statut actuel</option>
            {options.map((option) => <option key={option} value={option}>{statuses[option]}</option>)}
          </select>
        </label>}
        <button className="secondary" disabled={busy}>Enregistrer le suivi</button>
        {feedback && <p className="feedback" role="status">{feedback}</p>}
      </form>
    </details>
  );
}

function BatchReview({ items, close, refresh }) {
  const [approved, setApproved] = useState(false);
  const [details, setDetails] = useState([]);
  const [results, setResults] = useState({});
  const [deliveryWorkflow, setDeliveryWorkflow] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.all(items.map((app) => api("/applications/" + app.id, { signal: controller.signal })))
      .then(setDetails)
      .catch((err) => { if (err.name !== "AbortError") setError(err.message); });
    return () => controller.abort();
  }, [items]);

  async function send() {
    setBusy(true);
    setError("");
    const payload = details.map((app) => ({
      application_id: app.id, approved, cv_document_id: app.cv_document_id,
      letter_document_id: app.letter_document_id, ...app.submission,
    }));
    try {
      for (let offset = 0; offset < payload.length; offset += 20) {
        let job = await api("/applications/deliver", {
          method: "POST", data: { approved, items: payload.slice(offset, offset + 20) },
        });
        setDeliveryWorkflow(job);
        const deadline = Date.now() + 26 * 60 * 1000;
        while (!["succeeded", "failed"].includes(job.status)) {
          if (Date.now() > deadline) throw new Error("Le dépôt reste à vérifier dans le suivi.");
          await new Promise((resolve) => setTimeout(resolve, 800));
          job = await api("/workflows/" + job.id);
          setDeliveryWorkflow(job);
        }
        if (job.status === "failed") throw new Error(job.error || "Le dépôt a échoué.");
        setResults((previous) => ({ ...previous, ...job.result.summary.deliveries }));
      }
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function confirmManual(application, method) {
    setBusy(true);
    try {
      await api("/applications/" + application.id + "/status", {
        method: "PATCH", data: { status: "sent", confirm_submission: true, channel: method },
      });
      setResults((previous) => ({ ...previous, [application.id]: {
        state: "sent", message: "Dépôt confirmé.",
      } }));
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  const eligible = details.length === items.length && details.every((app) =>
    app.status === "to_apply" && app.cv_document_id && app.letter_document_id &&
      ["email", "website", "demo"].includes(app.submission?.method));
  const submitted = Object.keys(results).length > 0;
  return <section className="card batch-review">
    <div className="section-header"><h2>Vérifier les dossiers sélectionnés</h2>
      <button className="secondary" disabled={busy} onClick={() => {
        close();
        if (submitted) refresh();
      }}>Fermer</button>
    </div>
    {error && <p className="alert" role="alert">{error}</p>}
    <AgentProgress workflow={deliveryWorkflow} />
    {!error && !details.length && <p role="status">Chargement des dossiers…</p>}
    {details.map((app) => {
      const result = results[app.id];
      return <div className="batch-item" key={app.id}>
        <strong>{app.job.title}</strong>
        <p>{app.submission?.destination || (app.submission?.method === "demo" ? "Simulation locale" : "Canal inconnu")}</p>
        {app.cv_document_id && <button className="secondary" onClick={() =>
          api("/documents/" + app.cv_document_id).then(doc => downloadDocument(doc)).catch((err) => setError(err.message))
        }>CV adapté</button>}
        {app.letter_document_id && <button className="secondary" onClick={() =>
          api("/documents/" + app.letter_document_id + "/download", { binary: true })
            .then((blob) => download(blob, "Lettre-" + app.id + ".pdf")).catch((err) => setError(err.message))
        }>Lettre de motivation</button>}
        {result && <p className={result.state === "failed" ? "alert" : "feedback"} role="status">
          {resultLabels[result.state] || result.state} · {result.message}</p>}
        {result?.state === "manual" && <>
          {result.method === "email" ? <button className="secondary" onClick={async () => {
            try {
              const draft = await api("/applications/" + app.id + "/handoff", {
                method: "POST", data: { approved, ...app.submission, cv_document_id: app.cv_document_id,
                  letter_document_id: app.letter_document_id },
              });
              const bytes = Uint8Array.from(atob(draft.draft), (char) => char.charCodeAt(0));
              download(new Blob([bytes], { type: "message/rfc822" }), "candidature-" + app.id + ".eml");
            } catch (err) { setError(err.message); }
          }}>Télécharger le brouillon</button> : <a className="secondary" href={result.destination}
            target="_blank" rel="noreferrer">Ouvrir le site de candidature</a>}
          <button className="secondary" disabled={busy}
            onClick={() => confirmManual(app, result.method)}>Confirmer le dépôt manuel</button>
        </>}
      </div>;
    })}
    {!eligible && details.length > 0 && <p className="feedback">
      Vérifiez que chaque dossier est complet et dispose d’un canal de candidature.</p>}
    {!submitted && eligible && <>
      <label className="check">
        <input type="checkbox" checked={approved} disabled={busy}
          onChange={(event) => setApproved(event.target.checked)} />
        J’ai relu les documents et j’autorise le dépôt aux destinations affichées.
      </label>
      <button className="primary" disabled={!approved || busy} onClick={send}>
        {busy ? "Dépôt en cours…" : details.every((app) => app.submission?.method === "demo")
          ? "Valider et simuler le dépôt" : "Valider et postuler"}
      </button>
    </>}
  </section>;
}

const resultLabels = {
  sent: "Envoyé", manual: "Action manuelle requise", unknown: "Envoi à vérifier",
  sending: "Envoi à vérifier", failed: "Échec", simulated: "Dépôt simulé",
};

function Applications({ profiles, candidate, choose, selected, setSelected, openImport, searchReport }) {
  const [list, setList] = useState([]);
  const [review, setReview] = useState(false);
  const [loading, setLoading] = useState(Boolean(candidate));
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [showHistory, setShowHistory] = useState(false);
  const [selection, setSelection] = useState([]);
  const [batch, setBatch] = useState(null);
  const [storedReport, setStoredReport] = useState(null);
  useEffect(() => {
    if (!candidate || searchReport?.candidateId === candidate) return;
    const controller = new AbortController();
    api("/workflows/latest-search?candidate_id=" + candidate, { signal: controller.signal })
      .then((workflow) => setStoredReport(workflow && Boolean(workflow.params?.criteria?.sources?.includes("demo")) === demoMode ? makeSearchReport(workflow) : null))
      .catch((err) => { if (err.name !== "AbortError") setError(err.message); });
    return () => controller.abort();
  }, [candidate, searchReport]);
  useEffect(() => {
    setReview(false);
    setBatch(null);
    setSelection([]);
    setList([]);
    setError("");
    setLoading(Boolean(candidate));
    if (!candidate) return;
    const controller = new AbortController();
    api("/applications?candidate_id=" + candidate, { signal: controller.signal })
      .then((apps) => {
        apps = apps.filter((app) => demoMode ? app.job?.source === "demo" : app.job?.source !== "demo" && app.submission?.method !== "demo");
        setList(apps);
        setSelected((previous) => apps.some(({ id }) => id === previous) ? previous
          : (apps.find(({ status }) => status === "to_apply") || apps[0])?.id ?? null);
      })
      .catch((err) => { if (err.name !== "AbortError") setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [candidate, revision, setSelected]);
  const report = searchReport?.candidateId === candidate ? searchReport
    : (storedReport?.candidateId === candidate ? storedReport : null);
  const scoped = Boolean(report);
  const visible = scoped && !showHistory
    ? report.applicationIds.map((id) => list.find((app) => app.id === id)).filter(Boolean) : list;
  const active = visible.find((app) => app.id === selected) || visible[0];
  function replaceApplication(updated) {
    if (updated.status !== active.status) setReview(false);
    setList((previous) => previous.map((app) => app.id === updated.id ? updated : app));
  }

  return (
    <main className="workspace dossiers">
      <section className="intro">
        <h1>Mes candidatures</h1>
        <p>Retrouvez vos dossiers et vérifiez les pièces avant de postuler.</p>
      </section>
      <SearchReport report={report} />
      {report?.ranked > 0 && <RankedOffers key={report.workflow.id} report={report} />}
      {report?.workflow && <details className="agents-summary">
        <summary>Voir le travail des agents</summary><AgentProgress workflow={report.workflow} />
      </details>}
      {selection.length > 0 && !batch && <button className="primary batch-open" onClick={() => {
        setReview(false);
        setBatch(visible.filter(({ id }) => selection.includes(id)));
      }}>Relire les {selection.length} dossiers sélectionnés</button>}
      {batch && <BatchReview items={batch} close={() => setBatch(null)}
        refresh={() => setRevision((value) => value + 1)} />}
      {scoped && list.length > report.applicationIds.length && <label className="check history-toggle">
        <input type="checkbox" checked={showHistory} onChange={(event) => {
          setShowHistory(event.target.checked);
          setReview(false);
        }} /> Afficher aussi les dossiers des recherches précédentes
      </label>}
      {profiles.length > 1 && <label className="field">CV actif
        <select value={candidate ?? ""} onChange={(event) => choose(Number(event.target.value))}>
          {profiles.map((profile) => <option key={profile.id} value={profile.id}>
            {profile.full_name || "CV " + profile.id}
          </option>)}
        </select></label>}
      {loading && <p role="status">Chargement des dossiers…</p>}
      {error && <p className="alert" role="alert">{error}</p>}
      {!loading && !error && !visible.length && <section className="card empty">
        <h2>Aucun dossier préparé</h2>
        <p>{report?.ranked ? "Consultez les offres classées ci-dessus. Aucune n’a produit de dossier."
          : "Importez un CV pour lancer la recherche et préparer vos premiers dossiers."}</p>
        <button className="primary" onClick={openImport}>Importer un CV</button>
      </section>}
      {active && <div className="dossier-layout">
        <section className="card list" aria-label="Dossiers">
          <h2 className="list-heading">Dossiers préparés <span className="offer-count">{visible.length}</span></h2>
          {visible.map((app) => <div className="dossier-row" key={app.id}>
            {app.status === "to_apply" && app.cv_document_id && app.letter_document_id && !app.delivery_state &&
              <input type="checkbox" aria-label={`Sélectionner ${app.job?.title || "ce dossier"}`}
                disabled={Boolean(batch)} checked={selection.includes(app.id)}
                onChange={(event) => setSelection((items) => event.target.checked
                  ? [...items, app.id] : items.filter((item) => item !== app.id))} />}
            <button className="dossier"
            aria-pressed={active.id === app.id} onClick={() => { setSelected(app.id); setReview(false); }}>
            <strong>{app.job?.title || "Candidature"}</strong>
            <span>{app.job?.company}</span>
            <span className="state">{resultLabels[app.delivery_state] || statuses[app.status] || app.status}</span>
          </button></div>)}
        </section>
        <div>
          <section className="card dossier-detail">
            <h2>{active.job?.title || "Dossier"}</h2>
            {active.job?.company && <p>{active.job.company}</p>}
            <p className="metadata">
              <span>{statuses[active.status] || active.status}</span>
              {active.job?.contract_type && <span>{active.job.contract_type}</span>}
              <span>{geography[active.job?.analysis?.geographic_fit] || geography.unknown}</span>
              {active.match_score != null && <span>Correspondance {Math.round(active.match_score)}/100</span>}
            </p>
            {active.submitted_at && <p>Dépôt confirmé le {active.submitted_at.slice(0, 10)}.</p>}
            {!review && !batch && <button className="primary" onClick={() => setReview(true)}>
              {active.status === "to_apply" ? "Relire le dossier" : "Consulter le dossier"}
            </button>}
            <FollowUp key={active.id} application={active} onUpdate={replaceApplication} />
          </section>
          {review && <Review key={active.id} application={active} onClose={() => setReview(false)}
            onApproval={() => {
              setReview(false);
              setBatch([active]);
            }} />}
        </div>
      </div>}
    </main>
  );
}

function App() {
  const [view, setView] = useState("import");
  const [profiles, setProfiles] = useState([]);
  const [candidate, setCandidate] = useState(null);
  const [selected, setSelected] = useState(null);
  const [sessionError, setSessionError] = useState("");
  const [searchReport, setSearchReport] = useState(null);
  const [contract, setContract] = useState("");

  async function loadProfiles(preferred, signal) {
    const profiles = await api("/candidates", { signal });
    setProfiles(profiles);
    setCandidate((previous) => profiles.some(({ id }) => id === (preferred ?? previous))
      ? (preferred ?? previous) : (profiles[0]?.id ?? null));
    setSessionError("");
  }

  useEffect(() => {
    const controller = new AbortController();
    loadProfiles(undefined, controller.signal)
      .catch((err) => { if (err.name !== "AbortError") setSessionError(err.message); });
    return () => controller.abort();
  }, []);

  return (
    <>
      <header className="top">
        <div className="top-inner">
          <span className="brand">{demoMode ? "SmartJob · Démo" : "SmartJob"}</span>
          <nav aria-label="Navigation principale">
            <button aria-current={view === "import" ? "page" : undefined}
              onClick={() => setView("import")}>Importer un CV</button>
            <button aria-current={view === "applications" ? "page" : undefined}
              onClick={() => setView("applications")}>Mes candidatures</button>
          </nav>
        </div>
      </header>
      {sessionError && <div className="workspace alert" role="alert">{sessionError}</div>}
      {view === "import" ? <Import contract={contract} setContract={setContract} onPrepared={async (summary, report) => {
        setSearchReport(report);
        await loadProfiles(summary.candidate_id);
        if (summary.application_ids?.length || report.ranked > 0) {
          setSelected(summary.application_ids?.[0] ?? null);
          setView("applications");
        }
      }} /> : <Applications profiles={profiles} candidate={candidate} choose={setCandidate}
        selected={selected} setSelected={setSelected} openImport={() => setView("import")}
        searchReport={searchReport} />}
    </>
  );
}

createRoot(document.getElementById("root")).render(<App />);

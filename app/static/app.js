(() => {
  "use strict";

  const state = {
    config: null,
    auth: null,
    companies: [],
    companyId: null,
    companyRole: null,
    user: null,
    generalTranscript: [],
  };

  const $ = (selector) => document.querySelector(selector);
  const elements = {
    loginView: $("#login-view"),
    dashboardView: $("#dashboard-view"),
    loginButton: $("#login-button"),
    loginError: $("#login-error"),
    setupNote: $("#setup-note"),
    accountControls: $("#account-controls"),
    userLabel: $("#user-label"),
    logoutButton: $("#logout-button"),
    companySelect: $("#company-select"),
    integrationList: $("#integration-list"),
    connectionCount: $("#connection-count"),
    integrationError: $("#integration-error"),
    askPanel: $("#ask-panel"),
    askForm: $("#ask-form"),
    questionInput: $("#question-input"),
    askButton: $("#ask-button"),
    askError: $("#ask-error"),
    answerPanel: $("#answer-panel"),
    answerText: $("#answer-text"),
    sourceList: $("#source-list"),
    employeeNote: $("#employee-note"),
    toast: $("#toast"),
    generalForm: $("#general-conversation-form"),
    generalMessage: $("#general-message"),
    generalSend: $("#general-send"),
    generalTranscript: $("#general-transcript"),
    generalError: $("#general-conversation-error"),
    decisionForm: $("#decision-plan-form"),
    decisionMessage: $("#decision-message"),
    decisionSubmit: $("#decision-plan-submit"),
    decisionPlanError: $("#decision-plan-error"),
    decisionPlanResult: $("#decision-plan-result"),
    decisionRunList: $("#decision-run-list"),
    decisionRunError: $("#decision-run-error"),
  };


  const knowledgeList = $("#knowledge-list");
  const knowledgeCount = $("#knowledge-count");
  const knowledgeError = $("#knowledge-error");
  const knowledgeForm = $("#knowledge-form");
  const knowledgeFormError = $("#knowledge-form-error");
  const conversationList = $("#conversation-list");
  const historyCount = $("#history-count");
  const historyError = $("#history-error");

  function switchView(name) {
    document.querySelectorAll("[data-panel]").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.panel === name);
    });
    document.querySelectorAll(".nav-item[data-view]").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === name);
    });
    if (name === "knowledge") loadKnowledge();
    if (name === "history") loadHistory();
    if (name === "tasks") loadDecisionRuns();
    if (name === "integrations") loadIntegrations().catch((error) => {
      elements.integrationError.textContent = error.message || "Verbindungen konnten nicht geladen werden.";
    });
  }

  function renderKnowledgeDocuments(documents) {
    knowledgeList.replaceChildren();
    knowledgeCount.textContent = String(documents.length);
    if (!documents.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "Noch keine aktiven Wissensdokumente. Füge rechts die ersten Firmeninformationen hinzu.";
      knowledgeList.append(empty);
      return;
    }
    for (const documentItem of documents) {
      const row = document.createElement("article");
      row.className = "document-row";
      const main = document.createElement("div");
      main.className = "document-main";
      const title = document.createElement("div");
      title.className = "document-title";
      title.textContent = documentItem.title;
      const meta = document.createElement("div");
      meta.className = "document-meta";
      meta.textContent = `${documentItem.source_type} · ${documentItem.chunk_count} Abschnitte · Version ${documentItem.current_version_number}`;
      main.append(title, meta);
      row.append(main);
      if (["owner", "admin"].includes(state.companyRole)) {
        const actions = document.createElement("div");
        actions.className = "document-actions";
        actions.append(makeButton("Archivieren", "button button-quiet", async () => {
          if (!window.confirm(`„${documentItem.title}“ archivieren?`)) return;
          try {
            await api(`/api/companies/${state.companyId}/knowledge/documents/${documentItem.document_id}/archive`, { method: "POST" });
            showToast("Dokument archiviert.");
            await loadKnowledge();
          } catch (error) {
            knowledgeError.textContent = error.message || "Dokument konnte nicht archiviert werden.";
          }
        }));
        row.append(actions);
      }
      knowledgeList.append(row);
    }
  }

  async function loadKnowledge() {
    if (!knowledgeList || !state.companyId) return;
    knowledgeError.textContent = "";
    knowledgeList.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "muted";
    loading.textContent = "Firmenwissen wird geladen …";
    knowledgeList.append(loading);
    try {
      const documents = await api(`/api/companies/${state.companyId}/knowledge/documents?status=active&limit=100`);
      renderKnowledgeDocuments(Array.isArray(documents) ? documents : []);
    } catch (error) {
      knowledgeList.replaceChildren();
      knowledgeError.textContent = error.message || "Firmenwissen konnte nicht geladen werden.";
      knowledgeCount.textContent = "–";
    }
  }

  async function createKnowledgeDocument(event) {
    event.preventDefault();
    knowledgeFormError.textContent = "";
    const title = $("#knowledge-title").value.trim();
    const content = $("#knowledge-content").value.trim();
    const language = $("#knowledge-language").value;
    if (!title || !content) return;
    const saveButton = $("#knowledge-save");
    saveButton.disabled = true;
    saveButton.textContent = "Wird gespeichert …";
    try {
      await api(`/api/companies/${state.companyId}/knowledge/documents`, {
        method: "POST",
        body: JSON.stringify({ title, content, language }),
      });
      knowledgeForm.reset();
      showToast("Firmenwissen wurde gespeichert.");
      await loadKnowledge();
    } catch (error) {
      knowledgeFormError.textContent = error.message || "Wissen konnte nicht gespeichert werden.";
    } finally {
      saveButton.disabled = false;
      saveButton.textContent = "Wissen speichern →";
    }
  }

  async function loadHistory() {
    if (!conversationList || !state.companyId) return;
    historyError.textContent = "";
    conversationList.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "muted";
    loading.textContent = "Unterhaltungen werden geladen …";
    conversationList.append(loading);
    try {
      const conversations = await api(`/api/companies/${state.companyId}/conversations?limit=50`);
      historyCount.textContent = String(conversations.length);
      conversationList.replaceChildren();
      if (!conversations.length) {
        const empty = document.createElement("p");
        empty.className = "muted";
        empty.textContent = "Noch keine gespeicherten Unterhaltungen.";
        conversationList.append(empty);
        return;
      }
      for (const item of conversations) {
        const row = document.createElement("article");
        row.className = "document-row";
        const main = document.createElement("div");
        main.className = "document-main";
        const title = document.createElement("div");
        title.className = "document-title";
        title.textContent = item.title || "VANDAL-Unterhaltung";
        const meta = document.createElement("div");
        meta.className = "document-meta";
        meta.textContent = `${item.message_count} Nachrichten · ${new Date(item.last_message_at || item.created_at).toLocaleString()}`;
        main.append(title, meta);
        const actions = document.createElement("div");
        actions.className = "document-actions";
        actions.append(makeButton("Ansehen", "button button-quiet", async () => {
          try {
            const detail = await api(`/api/companies/${state.companyId}/conversations/${item.conversation_id}`);
            const transcript = document.createElement("div");
            transcript.className = "transcript";
            const heading = document.createElement("h3");
            heading.textContent = detail.title || "Unterhaltung";
            transcript.append(heading);
            for (const message of detail.messages || []) {
              const bubble = document.createElement("div");
              bubble.className = "transcript-message";
              const label = document.createElement("strong");
              label.textContent = message.sender_type === "assistant" ? "VANDAL" : "DU";
              const body = document.createElement("p");
              body.textContent = message.content;
              bubble.append(label, body);
              transcript.append(bubble);
            }
            const existing = conversationList.querySelector(".transcript");
            if (existing) existing.remove();
            conversationList.append(transcript);
            transcript.scrollIntoView({ behavior: "smooth", block: "nearest" });
          } catch (error) {
            historyError.textContent = error.message || "Unterhaltung konnte nicht geladen werden.";
          }
        }));
        row.append(main, actions);
        conversationList.append(row);
      }
    } catch (error) {
      conversationList.replaceChildren();
      historyCount.textContent = "–";
      historyError.textContent = error.message || "Verlauf konnte nicht geladen werden.";
    }
  }

  function showToast(message) {
    elements.toast.textContent = message;
    elements.toast.classList.add("visible");
    window.setTimeout(() => elements.toast.classList.remove("visible"), 3600);
  }

  function showLogin(message = "") {
    elements.loginView.hidden = false;
    elements.dashboardView.hidden = true;
    elements.accountControls.hidden = true;
    elements.loginError.textContent = message;
  }

  function showDashboard() {
    elements.loginView.hidden = true;
    elements.dashboardView.hidden = false;
    elements.accountControls.hidden = false;
    elements.loginError.textContent = "";
  }

  async function getAccessToken() {
    if (!state.auth) throw new Error("Bitte melde dich erneut an.");
    return state.auth.getTokenSilently({
      authorizationParams: {
        audience: state.config.audience,
        scope: "openid profile email",
      },
    });
  }

  async function api(path, options = {}) {
    const token = await getAccessToken();
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", `Bearer ${token}`);
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(path, {
      ...options,
      headers,
      credentials: "same-origin",
      cache: "no-store",
    });
    if (response.status === 204) return null;
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof payload.detail === "string" ? payload.detail : "Die Anfrage konnte nicht abgeschlossen werden.";
      const error = new Error(detail);
      error.status = response.status;
      throw error;
    }
    return payload;
  }

  function makeButton(label, className, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.textContent = label;
    button.addEventListener("click", onClick);
    return button;
  }

  function renderCompanySelector() {
    elements.companySelect.replaceChildren();
    for (const company of state.companies) {
      const option = document.createElement("option");
      option.value = company.id;
      option.textContent = company.name;
      elements.companySelect.append(option);
    }
    if (state.companyId) elements.companySelect.value = state.companyId;
  }

  async function loadCompanies() {
    state.companies = await api("/api/me/companies");
    if (!Array.isArray(state.companies) || state.companies.length === 0) {
      throw new Error("Dein Konto hat noch keine aktive Unternehmensmitgliedschaft.");
    }
    const selected = state.companies.find((company) => company.id === state.companyId) || state.companies[0];
    state.companyId = selected.id;
    state.companyRole = selected.role;
    renderCompanySelector();
    const user = await state.auth.getUser();
    state.user = user;
    elements.userLabel.textContent = user?.email || user?.name || "Angemeldet";
    const canReadConnectedData = ["owner", "admin"].includes(state.companyRole);
    elements.askPanel.hidden = !canReadConnectedData;
    elements.employeeNote.hidden = canReadConnectedData;
    const knowledgeCreatePanel = $("#knowledge-create-panel");
    if (knowledgeCreatePanel) knowledgeCreatePanel.hidden = !["owner", "admin"].includes(state.companyRole);
  }

  function renderConnectionCard(catalogItem, connections) {
    const card = document.createElement("article");
    card.className = "integration-card";

    const main = document.createElement("div");
    main.className = "integration-main";

    const icon = document.createElement("div");
    icon.className = "provider-icon";
    icon.textContent = catalogItem.provider === "google" ? "G" : "M";

    const details = document.createElement("div");
    details.className = "integration-details";

    const name = document.createElement("div");
    name.className = "integration-name";
    name.textContent = catalogItem.display_name;

    const accountList = connections.map((connection) => connection.display_name).filter(Boolean);
    const detail = document.createElement("div");
    detail.className = "integration-detail";
    detail.textContent = accountList.length ? accountList.join(", ") : "Noch kein Konto verbunden.";

    const status = document.createElement("div");
    status.className = connections.length ? "status connected" : "status";
    if (!catalogItem.configured) {
      status.textContent = "Nicht konfiguriert";
    } else if (connections.length > 1) {
      status.textContent = "Mehrere Konten verbunden";
    } else if (connections.length === 1) {
      status.textContent = "Verbunden";
    } else {
      status.textContent = "Nicht verbunden";
    }

    details.append(name, detail, status);
    main.append(icon, details);

    const actions = document.createElement("div");
    actions.className = "card-actions";
    const canManage = ["owner", "admin"].includes(state.companyRole);

    if (canManage && catalogItem.configured && connections.length === 0) {
      actions.append(makeButton("Verbinden", "button button-primary", () => connectProvider(catalogItem.provider)));
    } else if (canManage && connections.length > 0) {
      for (const connection of connections) {
        const label = connections.length > 1 ? `Trennen: ${connection.display_name}` : "Trennen";
        actions.append(makeButton(label, "button button-quiet", () => disconnectProvider(connection)));
      }
    } else if (!catalogItem.configured) {
      const note = document.createElement("span");
      note.className = "muted small";
      note.textContent = "Admin-Konfiguration erforderlich";
      actions.append(note);
    }

    card.append(main, actions);
    return card;
  }

  async function loadIntegrations() {
    elements.integrationError.textContent = "";
    elements.integrationList.replaceChildren();
    const [catalog, connections] = await Promise.all([
      api(`/api/companies/${state.companyId}/integrations/catalog`),
      api(`/api/companies/${state.companyId}/integrations`),
    ]);
    const active = connections.filter((connection) => connection.status === "connected");
    elements.connectionCount.textContent = `${active.length} verbunden`;
    const overviewConnections = $("#overview-connections");
    if (overviewConnections) overviewConnections.textContent = String(active.length);

    if (!Array.isArray(catalog) || catalog.length === 0) {
      const note = document.createElement("p");
      note.className = "muted";
      note.textContent = "Derzeit sind keine App-Provider verfügbar.";
      elements.integrationList.append(note);
      return;
    }

    for (const item of catalog) {
      const providerConnections = connections.filter(
        (connection) => connection.provider === item.provider && connection.status === "connected"
      );
      elements.integrationList.append(renderConnectionCard(item, providerConnections));
    }
  }

  async function connectProvider(provider) {
    try {
      const result = await api(
        `/api/companies/${state.companyId}/integrations/${provider}/authorize-url`,
        { method: "POST" }
      );
      if (!result.authorization_url) throw new Error("Der sichere Verbindungslink fehlt.");
      const authorizationUrl = new URL(result.authorization_url);
      const allowedHosts = provider === "google"
        ? ["accounts.google.com"]
        : ["login.microsoftonline.com"];
      if (authorizationUrl.protocol !== "https:" || !allowedHosts.includes(authorizationUrl.hostname)) {
        throw new Error("Der Verbindungslink stammt nicht vom erwarteten Anbieter.");
      }
      window.location.assign(authorizationUrl.href);
    } catch (error) {
      elements.integrationError.textContent = error.message || "Die Verbindung konnte nicht gestartet werden.";
    }
  }

  async function disconnectProvider(connection) {
    const label = connection.display_name || connection.provider;
    if (!window.confirm(`Verbindung zu ${label} wirklich trennen?`)) return;
    try {
      await api(
        `/api/companies/${state.companyId}/integrations/${connection.id}`,
        { method: "DELETE" }
      );
      showToast("App wurde getrennt.");
      await loadIntegrations();
    } catch (error) {
      elements.integrationError.textContent = error.message || "Die App konnte nicht getrennt werden.";
    }
  }

  function safeSourceLink(value) {
    if (typeof value !== "string") return null;
    try {
      const url = new URL(value);
      if (url.protocol !== "https:") return null;
      return url.href;
    } catch {
      return null;
    }
  }

  function renderSources(sources) {
    elements.sourceList.replaceChildren();
    if (!Array.isArray(sources) || sources.length === 0) return;
    const heading = document.createElement("h3");
    heading.textContent = "Quellen";
    elements.sourceList.append(heading);
    for (const source of sources) {
      const row = document.createElement("div");
      row.className = "source-item";
      const text = document.createElement("div");
      const title = document.createElement("div");
      title.className = "source-title";
      title.textContent = source.label || source.id || "Quelle";
      const meta = document.createElement("div");
      meta.className = "source-meta";
      meta.textContent = [source.provider, source.kind, source.date].filter(Boolean).join(" · ");
      text.append(title, meta);
      row.append(text);
      const href = safeSourceLink(source.web_url);
      if (href) {
        const link = document.createElement("a");
        link.className = "source-link";
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = "Öffnen ↗";
        row.append(link);
      }
      elements.sourceList.append(row);
    }
  }

  async function askVandal(event) {
    event.preventDefault();
    const rawQuestion = elements.questionInput.value.trim();
    if (!rawQuestion) return;
    const replyLanguage = $("#reply-language")?.value || "de";
    const languageNames = { de: "German", pl: "Polish", en: "English", tr: "Turkish", ar: "Arabic", uk: "Ukrainian" };
    const question = `${rawQuestion}\n\nPrepare the response in ${languageNames[replyLanguage] || "German"}.`;
    elements.askError.textContent = "";
    elements.askError.className = "error-text";
    elements.askError.setAttribute("role", "alert");
    elements.askButton.disabled = true;
    elements.askButton.textContent = "VANDAL sucht …";
    elements.answerPanel.hidden = true;
    try {
      const result = await api(
        `/api/companies/${state.companyId}/agent/ask`,
        {
          method: "POST",
          body: JSON.stringify({ question }),
        }
      );
      elements.answerText.textContent = result.answer || "Keine Antwort verfügbar.";
      renderSources(result.sources || []);
      elements.answerPanel.hidden = false;
      elements.answerPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      if (error.status === 409) {
        const notices = {
          de: "Verbinde zuerst eine unterstützte Arbeits-App mit Leseberechtigung unter Integrationen, um Unternehmensdaten zu durchsuchen.",
          pl: "Połącz najpierw obsługiwaną aplikację firmową z uprawnieniem do odczytu w zakładce Integracje, aby przeszukiwać dane firmy.",
          en: "Connect a supported work app with read-only access in Integrations before searching company data.",
          tr: "Şirket verilerini aramak için önce Entegrasyonlar bölümünden salt okunur erişime sahip desteklenen bir iş uygulaması bağlayın.",
          ar: "للبحث في بيانات الشركة، اربط أولاً تطبيق عمل مدعوماً بصلاحية القراءة فقط من قسم التكاملات.",
          uk: "Щоб шукати дані компанії, спочатку підключіть підтримуваний робочий застосунок із правами лише для читання в розділі інтеграцій."
        };
        elements.askError.className = "info-text";
        elements.askError.setAttribute("role", "status");
        elements.askError.textContent = notices[replyLanguage] || notices.de;
      } else {
        elements.askError.className = "error-text";
        elements.askError.setAttribute("role", "alert");
        elements.askError.textContent = error.message || "VANDAL konnte die verbundenen Apps nicht durchsuchen.";
      }
    } finally {
      elements.askButton.disabled = false;
      elements.askButton.textContent = "VANDAL fragen →";
    }
  }

  function renderGeneralTranscript() {
    if (!elements.generalTranscript) return;
    elements.generalTranscript.replaceChildren();
    if (!state.generalTranscript.length) {
      const empty = document.createElement("p");
      empty.className = "conversation-empty";
      empty.textContent = "Schreib VANDAL einfach, was dich beschäftigt. Du kannst Deutsch, Polski, English, Türkçe, العربية oder Українська verwenden.";
      elements.generalTranscript.append(empty);
      return;
    }
    for (const item of state.generalTranscript) {
      const article = document.createElement("article");
      article.className = `general-message ${item.role === "user" ? "from-user" : "from-assistant"}`;
      const label = document.createElement("strong");
      label.textContent = item.role === "user" ? "DU" : "VANDAL";
      const content = document.createElement("p");
      content.textContent = item.content;
      article.append(label, content);
      elements.generalTranscript.append(article);
    }
    elements.generalTranscript.scrollTop = elements.generalTranscript.scrollHeight;
  }


  const TASK_TYPE_LABELS = {
    complaint: "Reklamation",
    inquiry: "Kundenanfrage",
    order: "Bestellung",
    document: "Dokument",
    employee_issue: "Personalangelegenheit",
    appointment: "Termin",
    other: "Manuelle Klärung",
  };

  const RUN_STATUS_LABELS = {
    pending_review: "Wartet auf Prüfung",
    approved: "Plan geprüft – nicht ausgeführt",
    rejected: "Abgelehnt",
    needs_info: "Weitere Informationen nötig",
  };

  function appendDecisionList(parent, headingText, values) {
    if (!Array.isArray(values) || !values.length) return;
    const section = document.createElement("section");
    section.className = "decision-detail-section";
    const heading = document.createElement("h4");
    heading.textContent = headingText;
    const list = document.createElement("ul");
    list.className = "decision-list";
    for (const value of values) {
      const item = document.createElement("li");
      item.textContent = typeof value === "string" ? value.replaceAll("_", " ") : String(value);
      list.append(item);
    }
    section.append(heading, list);
    parent.append(section);
  }

  function renderDecisionPlan(plan) {
    const target = elements.decisionPlanResult;
    if (!target || !plan) return;
    target.replaceChildren();
    target.hidden = false;

    const card = document.createElement("article");
    card.className = "decision-plan-card";
    const heading = document.createElement("div");
    heading.className = "decision-plan-heading";
    const title = document.createElement("h3");
    title.textContent = TASK_TYPE_LABELS[plan.task_type] || "Vorgang";
    const status = document.createElement("span");
    status.className = "read-only-pill";
    status.textContent = RUN_STATUS_LABELS[plan.status] || "Prüfung erforderlich";
    heading.append(title, status);
    card.append(heading);

    const facts = document.createElement("div");
    facts.className = "decision-meta-grid";
    const confidence = Number.isFinite(Number(plan.confidence))
      ? `${Math.round(Number(plan.confidence) * 100)} %`
      : "Nicht verfügbar";
    const knowledgeLabels = {
      available: "Firmenwissen verwendet",
      empty: "Kein passender Wissenseintrag",
      not_configured: "Semantische Suche ohne Embedding-Anbieter nicht aktiv",
      unavailable: "Firmenwissen vorübergehend nicht verfügbar",
    };
    [
      ["Konfidenz der Regelanalyse", confidence],
      ["Verfahren", plan.procedure_code || "Nicht festgelegt"],
      ["Algorithmus", plan.algorithm_version || "Unbekannt"],
      ["Firmenwissen", knowledgeLabels[plan.knowledge_status] || "Status unbekannt"],
    ].forEach(([labelText, valueText]) => {
      const item = document.createElement("div");
      item.className = "decision-meta";
      const label = document.createElement("span");
      label.textContent = labelText;
      const value = document.createElement("strong");
      value.textContent = String(valueText);
      item.append(label, value);
      facts.append(item);
    });
    card.append(facts);

    appendDecisionList(card, "Erkannte Signale", plan.matched_signals);
    appendDecisionList(card, "Noch benötigte Angaben", plan.missing_information);
    appendDecisionList(card, "Bekannte Unternehmensbereiche", plan.known_company_context);
    appendDecisionList(card, "Risikohinweise", plan.risk_flags);

    if (Array.isArray(plan.steps) && plan.steps.length) {
      const section = document.createElement("section");
      section.className = "decision-detail-section";
      const sectionHeading = document.createElement("h4");
      sectionHeading.textContent = "Vorgeschlagene Arbeitsschritte";
      const steps = document.createElement("ol");
      steps.className = "decision-steps";
      plan.steps.forEach((step) => {
        const item = document.createElement("li");
        const code = document.createElement("strong");
        code.textContent = String(step.code || "Schritt").replaceAll("_", " ");
        const description = document.createElement("p");
        description.textContent = step.description || "";
        item.append(code, description);
        steps.append(item);
      });
      section.append(sectionHeading, steps);
      card.append(section);
    }

    if (Array.isArray(plan.knowledge_sources) && plan.knowledge_sources.length) {
      const section = document.createElement("section");
      section.className = "decision-detail-section";
      const sectionHeading = document.createElement("h4");
      sectionHeading.textContent = "Verwendete Firmenquellen";
      section.append(sectionHeading);
      plan.knowledge_sources.forEach((source) => {
        const item = document.createElement("article");
        item.className = "decision-source";
        const sourceTitle = document.createElement("strong");
        sourceTitle.textContent = source.title || "Firmenwissen";
        const excerpt = document.createElement("p");
        excerpt.textContent = source.excerpt || "";
        item.append(sourceTitle, excerpt);
        section.append(item);
      });
      card.append(section);
    }

    if (plan.quality_review) {
      const review = document.createElement("div");
      review.className = plan.quality_review.passed ? "decision-quality passed" : "decision-quality failed";
      const reviewTitle = document.createElement("strong");
      reviewTitle.textContent = plan.quality_review.passed ? "Qualitätsprüfung bestanden" : "Qualitätsprüfung mit Hinweisen";
      review.append(reviewTitle);
      appendDecisionList(review, "Prüfprobleme", plan.quality_review.issues);
      appendDecisionList(review, "Warnungen", plan.quality_review.warnings);
      card.append(review);
    }

    const safety = document.createElement("p");
    safety.className = "decision-safety-note";
    safety.textContent = plan.external_actions_allowed === false
      ? "Sicherheitsgrenze: Menschliche Prüfung erforderlich. Externe Aktionen sind deaktiviert."
      : "Warnung: Der Plan meldet eine unerwartete Aktionsfreigabe. Nicht weiterverwenden.";
    card.append(safety);
    target.append(card);
  }

  function renderDecisionRuns(runs) {
    const target = elements.decisionRunList;
    if (!target) return;
    target.replaceChildren();
    if (!Array.isArray(runs) || !runs.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = "Noch keine gespeicherten Arbeitspläne.";
      target.append(empty);
      return;
    }

    for (const run of runs) {
      const item = document.createElement("article");
      item.className = "decision-run-card";
      const title = document.createElement("strong");
      title.textContent = TASK_TYPE_LABELS[run.task_type] || "Vorgang";
      const status = document.createElement("span");
      status.className = "status";
      status.textContent = RUN_STATUS_LABELS[run.status] || run.status || "Status unbekannt";
      const meta = document.createElement("p");
      const createdAt = run.created_at ? new Date(run.created_at).toLocaleString() : "Datum unbekannt";
      meta.className = "document-meta";
      meta.textContent = `${run.procedure_code || "Ohne Verfahren"} · ${createdAt}`;
      item.append(title, status, meta);

      if (run.operator_decision) {
        const note = document.createElement("p");
        note.className = "decision-review-note";
        note.textContent = run.operator_decision;
        item.append(note);
      }

      if (["owner", "admin"].includes(state.companyRole) && run.status === "pending_review") {
        const actions = document.createElement("div");
        actions.className = "decision-review-actions";
        actions.append(
          makeButton("Plan freigeben", "button button-primary", () => reviewDecisionRun(run.run_id, "approved")),
          makeButton("Info anfordern", "button button-quiet", () => reviewDecisionRun(run.run_id, "needs_info")),
          makeButton("Ablehnen", "button button-quiet", () => reviewDecisionRun(run.run_id, "rejected")),
        );
        item.append(actions);
      }
      target.append(item);
    }
  }

  async function loadDecisionRuns() {
    if (!elements.decisionRunList || !state.companyId) return;
    elements.decisionRunError.textContent = "";
    elements.decisionRunList.replaceChildren();
    const loading = document.createElement("p");
    loading.className = "muted";
    loading.textContent = "Arbeitspläne werden geladen …";
    elements.decisionRunList.append(loading);
    try {
      const runs = await api(`/api/companies/${state.companyId}/decision-runs?limit=50`);
      renderDecisionRuns(runs);
    } catch (error) {
      elements.decisionRunList.replaceChildren();
      elements.decisionRunError.textContent = error.message || "Arbeitspläne konnten nicht geladen werden.";
    }
  }

  async function createDecisionPlan(event) {
    event.preventDefault();
    const message = elements.decisionMessage.value.trim();
    if (!message || !state.companyId) return;
    elements.decisionPlanError.textContent = "";
    elements.decisionPlanResult.hidden = true;
    elements.decisionSubmit.disabled = true;
    elements.decisionSubmit.textContent = "Plan wird erstellt …";
    try {
      const plan = await api("/api/decision-plan", {
        method: "POST",
        body: JSON.stringify({ customer_message: message, company_id: state.companyId }),
      });
      renderDecisionPlan(plan);
      elements.decisionMessage.value = "";
      await loadDecisionRuns();
      showToast("Arbeitsplan wurde gespeichert und wartet auf Prüfung.");
    } catch (error) {
      elements.decisionPlanError.textContent = error.message || "Der Arbeitsplan konnte nicht erstellt werden.";
    } finally {
      elements.decisionSubmit.disabled = false;
      elements.decisionSubmit.textContent = "Arbeitsplan erstellen →";
    }
  }

  async function reviewDecisionRun(runId, status) {
    const decisions = {
      approved: "Plan freigeben",
      needs_info: "Weitere Informationen anfordern",
      rejected: "Plan ablehnen",
    };
    const action = decisions[status];
    if (!action) return;
    if (!window.confirm(`${action}? Dies bestätigt nur den Arbeitsplan und führt keine externe Aktion aus.`)) return;
    const rationale = window.prompt("Kommentar für das Audit-Protokoll (optional):", "");
    if (rationale === null) return;
    elements.decisionRunError.textContent = "";
    try {
      await api(`/api/companies/${state.companyId}/decision-runs/${runId}/review`, {
        method: "POST",
        body: JSON.stringify({ status, operator_decision: rationale.trim() || null }),
      });
      showToast("Prüfentscheidung wurde protokolliert. Es wurde keine externe Aktion ausgeführt.");
      await loadDecisionRuns();
    } catch (error) {
      elements.decisionRunError.textContent = error.message || "Die Prüfentscheidung konnte nicht gespeichert werden.";
    }
  }

  async function sendGeneralConversation(event) {
    event.preventDefault();
    const message = elements.generalMessage.value.trim();
    if (!message || !state.companyId) return;
    elements.generalError.textContent = "";
    elements.generalSend.disabled = true;
    elements.generalSend.textContent = "VANDAL denkt …";
    try {
      const context = state.generalTranscript.slice(-8).map(({ role, content }) => ({
        role,
        content: content.slice(0, 2000),
      }));
      const result = await api(`/api/companies/${state.companyId}/agent/conversation`, {
        method: "POST",
        body: JSON.stringify({ message, context }),
      });
      state.generalTranscript.push(
        { role: "user", content: message },
        { role: "assistant", content: result.answer || "Ich konnte gerade keine Antwort erstellen." },
      );
      state.generalTranscript = state.generalTranscript.slice(-16);
      elements.generalMessage.value = "";
      renderGeneralTranscript();
    } catch (error) {
      if (error.status === 409) {
        elements.generalError.textContent = "Diese Anfrage benötigt eine eigene Business-Funktion. Nutze dafür die App-Suche oder den passenden Arbeitsbereich.";
      } else if (error.status === 429) {
        elements.generalError.textContent = "Du sendest gerade sehr viele Nachrichten. Bitte warte kurz und versuche es erneut.";
      } else {
        elements.generalError.textContent = error.message || "VANDAL konnte gerade nicht antworten.";
      }
    } finally {
      elements.generalSend.disabled = false;
      elements.generalSend.textContent = "Senden →";
    }
  }

  async function loadDashboard() {
    await loadCompanies();
    showDashboard();
    switchView("overview");
    try {
      await loadIntegrations();
    } catch (error) {
      elements.integrationError.textContent = error.message || "Verbindungen konnten nicht geladen werden.";
    }
    await Promise.all([loadKnowledge(), loadHistory()]);
    const params = new URLSearchParams(window.location.search);
    const connected = params.get("connected");
    if (connected) {
      showToast(connected === "google" ? "Google Workspace wurde verbunden." : "Microsoft 365 wurde verbunden.");
      window.history.replaceState({}, document.title, "/app");
    }
  }

  async function initialize() {
    try {
      const response = await fetch("/api/public-config", { cache: "no-store" });
      state.config = await response.json();
      if (!state.config.auth_configured) {
        elements.setupNote.hidden = false;
        elements.setupNote.textContent =
          "Die Browser-Anmeldung ist noch nicht konfiguriert. Lege eine Auth0 Single Page Application an und setze VANDAL_PUBLIC_CLIENT_ID. Verwende niemals ein Client Secret im Browser.";
        return;
      }
      if (!window.auth0 || typeof window.auth0.createAuth0Client !== "function") {
        throw new Error("Die sichere Anmeldekomponente konnte nicht geladen werden.");
      }

      state.auth = await window.auth0.createAuth0Client({
        domain: state.config.domain,
        clientId: state.config.client_id,
        cacheLocation: "memory",
        useRefreshTokens: false,
        authorizationParams: {
          redirect_uri: `${window.location.origin}/app`,
          audience: state.config.audience,
          scope: "openid profile email",
        },
      });

      const params = new URLSearchParams(window.location.search);
      if (params.has("code") && params.has("state")) {
        await state.auth.handleRedirectCallback();
        const connected = params.get("connected");
        window.history.replaceState({}, document.title, connected ? `/app?connected=${encodeURIComponent(connected)}` : "/app");
      }

      elements.loginButton.disabled = false;
      if (await state.auth.isAuthenticated()) {
        await loadDashboard();
      } else {
        showLogin();
      }
    } catch (error) {
      showLogin(error.message || "Die Anmeldung konnte nicht initialisiert werden.");
    }
  }

  elements.loginButton.addEventListener("click", async () => {
    try {
      await state.auth.loginWithRedirect();
    } catch (error) {
      elements.loginError.textContent = error.message || "Die Anmeldung konnte nicht gestartet werden.";
    }
  });

  elements.logoutButton.addEventListener("click", async () => {
    if (!state.auth) return;
    try {
      // Revoke the current API access token before ending the IdP browser session.
      await api("/api/auth/logout", { method: "POST" });
    } catch (error) {
      // Fail closed: keep the session available so the operator can retry revocation.
      showToast(error.message || "Die Sitzung konnte serverseitig nicht widerrufen werden.");
      return;
    }
    await state.auth.logout({
      logoutParams: { returnTo: `${window.location.origin}/app` },
    });
  });

  elements.companySelect.addEventListener("change", async (event) => {
    state.companyId = event.target.value;
    const selected = state.companies.find((company) => company.id === state.companyId);
    state.companyRole = selected?.role || "employee";
    state.generalTranscript = [];
    renderGeneralTranscript();
    const canRead = ["owner", "admin"].includes(state.companyRole);
    elements.askPanel.hidden = !canRead;
    elements.employeeNote.hidden = canRead;
    const knowledgeCreatePanel = $("#knowledge-create-panel");
    if (knowledgeCreatePanel) knowledgeCreatePanel.hidden = !canRead;
    elements.answerPanel.hidden = true;
    try {
      await loadIntegrations();
      await Promise.all([loadKnowledge(), loadHistory(), loadDecisionRuns()]);
    } catch (error) {
      elements.integrationError.textContent = error.message || "Unternehmensdaten konnten nicht geladen werden.";
    }
  });

  elements.askForm.addEventListener("submit", askVandal);
  elements.generalForm?.addEventListener("submit", sendGeneralConversation);
  elements.decisionForm?.addEventListener("submit", createDecisionPlan);
  $("#refresh-decision-runs")?.addEventListener("click", loadDecisionRuns);
  knowledgeForm?.addEventListener("submit", createKnowledgeDocument);
  $("#refresh-knowledge")?.addEventListener("click", loadKnowledge);
  $("#refresh-history")?.addEventListener("click", loadHistory);
  $("#refresh-integrations")?.addEventListener("click", () => loadIntegrations().catch((error) => { elements.integrationError.textContent = error.message || "Verbindungen konnten nicht geladen werden."; }));
  document.querySelectorAll(".nav-item[data-view], [data-go]").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view || button.dataset.go)));

  window.addEventListener("load", initialize);
  window.addEventListener("message", (event) => {
    if (event.origin !== window.location.origin) return;
    if (event.data?.type === "vandal-integration-connected") {
      showToast("App wurde verbunden.");
      loadIntegrations().catch((error) => {
        elements.integrationError.textContent = error.message || "Verbindungen konnten nicht aktualisiert werden.";
      });
    }
  });
})();

(() => {
  "use strict";

  const state = {
    config: null,
    auth: null,
    companies: [],
    companyId: null,
    companyRole: null,
    user: null,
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
  };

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
      throw new Error(detail);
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
    const question = elements.questionInput.value.trim();
    if (!question) return;
    elements.askError.textContent = "";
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
      elements.askError.textContent = error.message || "VANDAL konnte die verbundenen Apps nicht durchsuchen.";
    } finally {
      elements.askButton.disabled = false;
      elements.askButton.textContent = "VANDAL fragen →";
    }
  }

  async function loadDashboard() {
    await loadCompanies();
    showDashboard();
    try {
      await loadIntegrations();
    } catch (error) {
      elements.integrationError.textContent = error.message || "Verbindungen konnten nicht geladen werden.";
    }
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
    const canRead = ["owner", "admin"].includes(state.companyRole);
    elements.askPanel.hidden = !canRead;
    elements.employeeNote.hidden = canRead;
    elements.answerPanel.hidden = true;
    try {
      await loadIntegrations();
    } catch (error) {
      elements.integrationError.textContent = error.message || "Unternehmensdaten konnten nicht geladen werden.";
    }
  });

  elements.askForm.addEventListener("submit", askVandal);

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

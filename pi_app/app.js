(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const state = {
    config: null,
    auth: null,
    piReady: false,
    linkIntent: null,
    // Kept only in memory for the explicit confirmation step; cleared on every exit.
    pendingPiAccessToken: null,
    verifiedPiUser: null,
    piLiveAiEnabled: false,
    companies: [],
    currentDecisionRunId: null,
    currentDecisionCompanyId: null,
  };

  const welcome = $("#welcome");
  const workspace = $("#workspace");
  const vandalLogin = $("#vandal-login");
  const piLogin = $("#pi-login");
  const confirmLink = $("#confirm-link");
  const cancelLink = $("#cancel-link");
  const logoutButton = $("#logout-button");
  const authStatus = $("#auth-status");
  const runtimeLabel = $("#runtime-label");
  const confirmation = $("#link-confirmation");
  const companySelect = $("#company-select");
  const liveDraftButton = $("#live-draft-submit");
  const liveDraftStatus = $("#live-draft-status");
  const operatorReview = $("#operator-review");
  const operatorDecision = $("#operator-decision");
  const operatorComment = $("#operator-comment");
  const recordOperatorDecision = $("#record-operator-decision");
  const operatorDecisionStatus = $("#operator-decision-status");
  const operatorReviewNote = $("#operator-review-note");

  function setStatus(message) {
    authStatus.textContent = message;
  }

  async function loadCompanies() {
    companySelect.disabled = true;
    liveDraftButton.disabled = true;
    companySelect.replaceChildren();
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = "Loading your companies…";
    companySelect.append(placeholder);
    try {
      const token = await getVandalAccessToken();
      const companies = await vandalApi("/api/me/companies", token);
      if (!Array.isArray(companies)) throw new Error("Company list is unavailable.");
      state.companies = companies.filter((item) =>
        item && typeof item.id === "string" && typeof item.name === "string"
      );
      companySelect.replaceChildren();
      if (!state.companies.length) {
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = "No active company membership";
        companySelect.append(empty);
        liveDraftStatus.textContent = "This VANDAL account has no active company membership. Ask a company owner to provision access before generating a business draft.";
        return;
      }
      for (const company of state.companies) {
        const option = document.createElement("option");
        option.value = company.id;
        option.textContent = `${company.name} · ${company.role}`;
        companySelect.append(option);
      }
      companySelect.disabled = false;
      liveDraftButton.disabled = !state.piLiveAiEnabled;
    } catch (_error) {
      companySelect.replaceChildren();
      const failed = document.createElement("option");
      failed.value = "";
      failed.textContent = "Company list unavailable";
      companySelect.append(failed);
      liveDraftStatus.textContent = "Your company access could not be verified. Live generation remains disabled.";
    }
  }

  function showWorkspace(user) {
    $("#pi-username").textContent = user?.username ? `@${user.username}` : "Pi Pioneer";
    $("#pi-state").textContent = "Identity linked";
    $("#verification-banner").textContent =
      "Pi identity linked to your authenticated VANDAL account. Workspace access is not provisioned by Pi linking; no company data has been accessed.";
    welcome.hidden = true;
    workspace.hidden = false;
    openPanel("overview");
    void loadCompanies();
  }

  function clearPendingLink() {
    state.pendingPiAccessToken = null;
    state.linkIntent = null;
    state.verifiedPiUser = null;
    confirmation.hidden = true;
    confirmLink.disabled = false;
  }

  async function getVandalAccessToken() {
    if (!state.auth || !(await state.auth.isAuthenticated())) {
      throw new Error("Sign in to your VANDAL account first.");
    }
    return state.auth.getTokenSilently({
      authorizationParams: {
        audience: state.config.audience,
        scope: "openid profile email",
      },
    });
  }

  async function vandalApi(path, token, options = {}) {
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
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const safeDetail = typeof payload.detail === "string" ? payload.detail : "";
      const messages = {
        401: "Your VANDAL sign-in expired. Sign in again.",
        409: "A Pi identity is already linked or a link attempt is pending. Sign out and contact the operator if this looks incorrect.",
        503: "The secure linking service is temporarily unavailable. Please retry later.",
      };
      const error = new Error(messages[response.status] || safeDetail || "The secure request could not be completed.");
      error.status = response.status;
      throw error;
    }
    return payload;
  }

  async function initializeVandalAuth() {
    const response = await fetch("/api/public-config", { cache: "no-store" });
    if (!response.ok) throw new Error("VANDAL sign-in configuration is unavailable.");
    state.config = await response.json();
    state.piLiveAiEnabled = state.config.pi_live_ai_enabled === true;
    liveDraftStatus.textContent = state.piLiveAiEnabled
      ? "Live AI is enabled by the operator. A request is made only when you press Generate live AI draft."
      : "Live AI generation is disabled until the operator explicitly enables PI_APP_LIVE_AI_ENABLED.";
    if (!state.config.auth_configured) {
      throw new Error("VANDAL OIDC is not configured on this environment yet.");
    }
    if (!window.auth0 || typeof window.auth0.createAuth0Client !== "function") {
      throw new Error("The secure VANDAL sign-in library could not be loaded.");
    }
    state.auth = await window.auth0.createAuth0Client({
      domain: state.config.domain,
      clientId: state.config.client_id,
      cacheLocation: "memory",
      useRefreshTokens: false,
      authorizationParams: {
        redirect_uri: `${window.location.origin}/pi-app/`,
        audience: state.config.audience,
        scope: "openid profile email",
      },
    });
    const params = new URLSearchParams(window.location.search);
    if (params.has("code") && params.has("state")) {
      await state.auth.handleRedirectCallback();
      window.history.replaceState({}, document.title, "/pi-app/");
    }
    vandalLogin.disabled = false;
    if (await state.auth.isAuthenticated()) {
      vandalLogin.hidden = true;
      logoutButton.hidden = false;
      piLogin.disabled = true;
      try {
        const token = await getVandalAccessToken();
        const linkStatus = await vandalApi("/api/pi/auth/link-status", token);
        if (linkStatus?.linked === true) {
          showWorkspace(null);
          setStatus("Your Pi identity is already linked to this VANDAL account.");
        } else {
          piLogin.disabled = !state.piReady;
          setStatus("VANDAL account authenticated. Continue by verifying your Pi identity.");
        }
      } catch (error) {
        setStatus(error?.message || "Your Pi link status could not be checked. Linking is disabled until this is resolved.");
      }
    } else {
      vandalLogin.hidden = false;
      logoutButton.hidden = true;
      piLogin.disabled = true;
      setStatus("First sign in with your existing VANDAL account. Pi identity alone cannot create a VANDAL session.");
    }
  }

  async function initializePi() {
    if (!window.Pi || typeof window.Pi.init !== "function") {
      runtimeLabel.textContent = "OPEN IN PI BROWSER";
      setStatus("Open this page in Pi Browser to use Pi authentication. VANDAL sign-in can be initialized separately.");
      return;
    }
    await window.Pi.init({ version: "2.0", sandbox: true });
    state.piReady = true;
    runtimeLabel.textContent = "PI SANDBOX";
    if (state.auth && (await state.auth.isAuthenticated())) piLogin.disabled = false;
  }

  function onIncompletePaymentFound() {
    // Do not write provider payment identifiers or callback payloads to browser logs.
    setStatus("An incomplete Pi payment was detected. Payment recovery is not enabled in this prototype.");
  }

  vandalLogin.addEventListener("click", async () => {
    if (!state.auth) return;
    vandalLogin.disabled = true;
    try {
      await state.auth.loginWithRedirect();
    } catch (_error) {
      setStatus("VANDAL sign-in could not be started. Please retry.");
      vandalLogin.disabled = false;
    }
  });

  piLogin.addEventListener("click", async () => {
    if (!state.auth || !state.piReady || !window.Pi) return;
    piLogin.disabled = true;
    clearPendingLink();
    try {
      setStatus("Waiting for Pi Browser authentication…");
      const auth = await window.Pi.authenticate(["username"], onIncompletePaymentFound);
      if (!auth || typeof auth.accessToken !== "string" || !auth.accessToken) {
        throw new Error("Pi did not return an access token.");
      }

      setStatus("Verifying your Pi identity with the VANDAL server…");
      const verifyResponse = await fetch("/api/pi/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        cache: "no-store",
        credentials: "same-origin",
        body: JSON.stringify({ accessToken: auth.accessToken }),
      });
      const verified = await verifyResponse.json().catch(() => ({}));
      if (!verifyResponse.ok || verified?.verified !== true || typeof verified.uid !== "string" || !verified.uid) {
        throw new Error("The VANDAL server could not verify this Pi identity. Please retry.");
      }

      state.pendingPiAccessToken = auth.accessToken;
      state.verifiedPiUser = verified;
      $("#confirmed-pi-username").textContent = verified.username ? `@${verified.username}` : "Verified Pi account";
      confirmation.hidden = false;
      setStatus("Review the verified Pi account below. Nothing is linked until you explicitly confirm.");
    } catch (error) {
      clearPendingLink();
      setStatus(error?.message || "Pi authentication was cancelled or failed.");
    } finally {
      piLogin.disabled = !state.piReady;
    }
  });

  confirmLink.addEventListener("click", async () => {
    if (!state.pendingPiAccessToken || !state.auth) return;
    confirmLink.disabled = true;
    try {
      setStatus("Preparing a short-lived link request…");
      const vandalToken = await getVandalAccessToken();
      const intent = await vandalApi("/api/pi/auth/link-intent", vandalToken, { method: "POST" });
      state.linkIntent = intent.intent;
      setStatus("Saving the confirmed account link…");
      const result = await vandalApi("/api/pi/auth/link", vandalToken, {
        method: "POST",
        body: JSON.stringify({
          intent: state.linkIntent,
          accessToken: state.pendingPiAccessToken,
          confirm: true,
        }),
      });
      if (result?.linked !== true || result?.workspace_access !== false) {
        throw new Error("The server returned an unexpected account-linking result.");
      }
      const user = state.verifiedPiUser;
      clearPendingLink();
      showWorkspace(user);
      setStatus("Pi identity linked. Continue using your authenticated VANDAL account.");
    } catch (error) {
      // A successful commit may have reached the server even if its response was
      // lost. Reconcile with the authenticated account before asking the user to retry.
      if (error?.status === 409 && state.auth) {
        try {
          const statusToken = await getVandalAccessToken();
          const linkStatus = await vandalApi("/api/pi/auth/link-status", statusToken);
          if (linkStatus?.linked === true) {
            const user = state.verifiedPiUser;
            clearPendingLink();
            showWorkspace(user);
            setStatus("Pi identity linked. The server confirmed the saved link; continue using your authenticated VANDAL account.");
            return;
          }
        } catch (_statusError) {
          // Fall through to the safe generic error state if reconciliation is unavailable.
        }
      }
      // If the intent was created but the API is temporarily unavailable, keep
      // the short-lived intent and token in memory so the user can safely retry.
      if (state.linkIntent && (!error?.status || error.status >= 500)) {
        confirmLink.disabled = false;
        setStatus("The link service is temporarily unavailable. Your confirmation is still pending in memory; retry now or cancel.");
      } else {
        clearPendingLink();
        setStatus(error?.message || "The Pi identity could not be linked.");
      }
    }
  });

  cancelLink.addEventListener("click", () => {
    clearPendingLink();
    setStatus("Account linking cancelled. No Pi identity was linked.");
    piLogin.disabled = !state.piReady;
  });

  logoutButton.addEventListener("click", async () => {
    if (!state.auth) return;
    logoutButton.disabled = true;
    clearPendingLink();
    try {
      const token = await getVandalAccessToken();
      await vandalApi("/api/auth/logout", token, { method: "POST" });
    } catch (_error) {
      setStatus("VANDAL session revocation failed. Please retry sign-out.");
      logoutButton.disabled = false;
      return;
    }
    await state.auth.logout({ logoutParams: { returnTo: `${window.location.origin}/pi-app/` } });
  });

  companySelect.addEventListener("change", () => {
    liveDraftButton.disabled = !state.piLiveAiEnabled || !companySelect.value;
  });

  liveDraftButton.addEventListener("click", async () => {
    if (!state.piLiveAiEnabled || !companySelect.value || !state.auth) return;
    const message = $("#customer-message").value.trim();
    if (!message) {
      liveDraftStatus.textContent = "Enter a customer message before generating a draft.";
      return;
    }
    liveDraftButton.disabled = true;
    state.currentDecisionRunId = null;
    state.currentDecisionCompanyId = null;
    operatorReview.hidden = true;
    liveDraftStatus.textContent = "VANDAL is preparing a company-grounded draft. Nothing will be sent.";
    try {
      const token = await getVandalAccessToken();
      const result = await vandalApi("/api/draft-reply", token, {
        method: "POST",
        body: JSON.stringify({
          customer_message: message,
          customer_language: $("#source-language").value,
          reply_language: $("#reply-language").value,
          operator_language: "en",
          company_id: companySelect.value,
        }),
      });
      if (typeof result.suggested_reply !== "string" || result.sent !== false || result.requires_human_approval !== true || typeof result.decision_run_id !== "string") {
        throw new Error("The draft response did not satisfy the human-review contract.");
      }
      $("#draft-category").textContent = "Live VANDAL employee draft";
      $("#draft-summary").textContent = [
        result.understanding,
        result.operator_note,
        result.missing_information?.length ? `Missing information: ${result.missing_information.join("; ")}` : "",
        result.risk_flags?.length ? `Risk flags: ${result.risk_flags.join("; ")}` : "",
      ].filter(Boolean).join("\n\n");
      const evidence = $("#draft-evidence");
      evidence.replaceChildren();
      const sources = Array.isArray(result.knowledge_sources) ? result.knowledge_sources : [];
      if (sources.length) {
        const heading = document.createElement("strong");
        heading.textContent = "Approved knowledge sources";
        evidence.append(heading);
        for (const source of sources) {
          if (!source || typeof source.title !== "string" || typeof source.excerpt !== "string") continue;
          const item = document.createElement("p");
          item.textContent = `${source.title}: ${source.excerpt}`;
          evidence.append(item);
        }
      } else {
        evidence.textContent = "No approved knowledge document was matched for this request.";
      }
      const quality = result.answer_quality_review || result.decision_quality_review;
      $("#draft-quality").textContent = quality
        ? [
            `Quality review: ${quality.passed === true ? "passed" : "needs attention"}`,
            ...(Array.isArray(quality.issues) ? quality.issues.map((issue) => `Issue: ${issue}`) : []),
            ...(Array.isArray(quality.warnings) ? quality.warnings.map((warning) => `Warning: ${warning}`) : []),
          ].join(" · ")
        : "Quality review unavailable. Human review remains required.";
      $("#draft-workflow").hidden = true;
      state.currentDecisionRunId = result.decision_run_id;
      state.currentDecisionCompanyId = companySelect.value;
      const reviewCompany = state.companies.find((company) => company.id === state.currentDecisionCompanyId);
      const canReview = Boolean(reviewCompany && ["owner", "admin"].includes(reviewCompany.role));
      operatorReview.hidden = false;
      operatorDecision.disabled = !canReview;
      operatorComment.disabled = !canReview;
      recordOperatorDecision.disabled = !canReview;
      operatorReviewNote.textContent = canReview
        ? "This saved decision is awaiting your review. Recording a decision does not send the customer reply."
        : "The draft is saved for review. Only a company owner or admin can record the decision; the customer reply remains unsent.";
      operatorDecisionStatus.textContent = canReview
        ? "Pending operator review · run " + result.decision_run_id
        : "Awaiting review by a company owner or admin.";
      operatorDecisionStatus.dataset.recorded = "false";
      $("#draft-reply").value = result.suggested_reply;
      $("#draft-result-label").textContent = "LIVE AI OUTPUT · HUMAN REVIEW REQUIRED";
      $("#draft-disclaimer").textContent = "Generated by the configured VANDAL AI provider using authorized company context. Not sent, approved, or externally actioned.";
      $("#draft-result").hidden = false;
      $("#draft-status").textContent = "Live draft prepared and saved to the VANDAL conversation history. Human review is required; nothing was sent.";
      liveDraftStatus.textContent = "Live AI request completed. Review the draft, sources and risk flags before taking any action.";
    } catch (error) {
      liveDraftStatus.textContent = error?.message || "VANDAL could not safely prepare the live draft.";
    } finally {
      liveDraftButton.disabled = !state.piLiveAiEnabled || !companySelect.value;
    }
  });

  recordOperatorDecision.addEventListener("click", async () => {
    if (!state.currentDecisionRunId || !state.currentDecisionCompanyId || !state.auth) {
      operatorDecisionStatus.textContent = "No live decision run is available to review.";
      return;
    }
    recordOperatorDecision.disabled = true;
    operatorDecision.disabled = true;
    operatorComment.disabled = true;
    operatorDecisionStatus.textContent = "Recording the operator decision…";
    try {
      const token = await getVandalAccessToken();
      const reviewPath = "/api/companies/" + encodeURIComponent(state.currentDecisionCompanyId)
        + "/decision-runs/" + encodeURIComponent(state.currentDecisionRunId) + "/review";
      const result = await vandalApi(reviewPath, token, {
        method: "POST",
        body: JSON.stringify({
          status: operatorDecision.value,
          operator_decision: operatorComment.value.trim() || null,
        }),
      });
      if (!result || result.run_id !== state.currentDecisionRunId || result.status !== operatorDecision.value) {
        throw new Error("The operator decision response could not be verified.");
      }
      operatorDecisionStatus.textContent = "Decision recorded: " + result.status
        + ". This records the internal workflow review only; the customer reply remains unsent.";
      operatorDecisionStatus.dataset.recorded = "true";
    } catch (error) {
      operatorDecisionStatus.textContent = error?.message || "The operator decision could not be recorded.";
      recordOperatorDecision.disabled = false;
      operatorDecision.disabled = false;
      operatorComment.disabled = false;
    }
  });

  function openPanel(name) {
    document.querySelectorAll(".panel-view").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.view === name);
    });
    document.querySelectorAll(".nav[data-panel]").forEach((button) => {
      button.classList.toggle("active", button.dataset.panel === name);
    });
  }

  document.querySelectorAll(".nav[data-panel]").forEach((button) => {
    button.addEventListener("click", () => openPanel(button.dataset.panel));
  });
  document.querySelectorAll("[data-open]").forEach((button) => {
    button.addEventListener("click", () => openPanel(button.dataset.open));
  });
  $("#draft-form").addEventListener("submit", (event) => {
    event.preventDefault();
    const message = $("#customer-message").value.trim();
    const language = $("#reply-language").value;
    if (!message) {
      $("#draft-status").textContent = "Enter a sample customer request first.";
      $("#draft-result").hidden = true;
      return;
    }

    // Deterministic local-only demo: no fetch, storage, external AI, or customer data.
    const normalized = message.toLocaleLowerCase();
    const rules = [
      { category: "Order status", pattern: /order|bestellung|zam[oó]wien|sipari[sş]|замовлен/i },
      { category: "Invoice request", pattern: /invoice|rechnung|faktur|rachunek|fatura|рахунок/i },
      { category: "Complaint", pattern: /complaint|beschwerde|reklamac|şikayet|скарг/i },
      { category: "Appointment", pattern: /appointment|termin|spotkani|randevu|зустріч/i },
    ];
    const match = rules.find((rule) => rule.pattern.test(normalized));
    const category = match ? match.category : "General customer inquiry";
    const complaintWorkflow = category === "Complaint" ? {
      priority: "Operator review required · urgency not inferred",
      missing: "Confirm the order reference, delivery date, evidence (for example photos), requested resolution and the company's approved returns or warranty policy.",
      steps: "1. Acknowledge receipt without admitting liability. 2. Verify the order and delivery facts. 3. Check the approved company policy and available evidence. 4. Prepare a neutral response with no unverified promises. 5. Ask an authorized operator to approve or edit the reply.",
      risk: "Do not promise a refund or replacement, admit fault, or commit to a deadline before the facts and policy are verified."
    } : null;
    const replies = {
      de: "Vielen Dank für Ihre Nachricht. Wir haben Ihre Anfrage erhalten und prüfen die Details. Sobald uns eine bestätigte Information vorliegt, melden wir uns bei Ihnen. Vielen Dank für Ihre Geduld.",
      pl: "Dziękujemy za wiadomość. Otrzymaliśmy zapytanie i sprawdzimy szczegóły. Wrócimy z odpowiedzią, gdy tylko będziemy mieć potwierdzone informacje. Dziękujemy za cierpliwość.",
      en: "Thank you for your message. We have received your request and will review the details. We will get back to you as soon as we have confirmed information. Thank you for your patience.",
      tr: "Mesajınız için teşekkür ederiz. Talebinizi aldık ve ayrıntıları kontrol edeceğiz. Doğrulanmış bilgiye sahip olduğumuzda size geri döneceğiz. Anlayışınız için teşekkür ederiz.",
      ar: "شكرًا لرسالتك. لقد استلمنا طلبك وسنراجع التفاصيل. سنرد عليك بمجرد توفر معلومات مؤكدة. شكرًا لصبرك.",
      uk: "Дякуємо за ваше повідомлення. Ми отримали запит і перевіримо деталі. Ми відповімо, щойно матимемо підтверджену інформацію. Дякуємо за терпіння.",
    };
    state.currentDecisionRunId = null;
    state.currentDecisionCompanyId = null;
    operatorReview.hidden = true;
    $("#draft-result-label").textContent = "SIMULATED AI OUTPUT · LOCAL ONLY";
    $("#draft-disclaimer").textContent = "This is a deterministic demo template, not an AI-generated answer. Nothing was sent or saved.";
    $("#draft-category").textContent = category;
    $("#draft-summary").textContent = "A local rule matched the message. No order, invoice, appointment or customer record was looked up.";
    const workflowPanel = $("#draft-workflow");
    workflowPanel.hidden = !complaintWorkflow;
    if (complaintWorkflow) {
      $("#draft-priority").textContent = complaintWorkflow.priority;
      $("#draft-missing").textContent = complaintWorkflow.missing;
      $("#draft-next-steps").textContent = complaintWorkflow.steps;
      $("#draft-risk").textContent = complaintWorkflow.risk;
    }
    $("#draft-evidence").replaceChildren();
    $("#draft-quality").textContent = "Local demo only — no company sources or quality review were used.";
    $("#draft-reply").value = replies[language] || replies.en;
    $("#draft-result").hidden = false;
    $("#draft-status").textContent = "Local demo complete. Review the simulated draft before any real workflow is connected.";
  });

  async function initialize() {
    // Pi SDK failure must not block the independent VANDAL OIDC sign-in.
    try {
      await initializePi();
    } catch (_error) {
      state.piReady = false;
      runtimeLabel.textContent = "PI SDK UNAVAILABLE";
      setStatus("Pi authentication is unavailable in this browser. You can still sign in to VANDAL.");
    }
    try {
      await initializeVandalAuth();
      if (!state.piReady) piLogin.disabled = true;
    } catch (_error) {
      setStatus("VANDAL sign-in could not be initialized. Check the environment configuration and try again.");
      vandalLogin.disabled = true;
      piLogin.disabled = true;
    }
  }

  initialize();
})();

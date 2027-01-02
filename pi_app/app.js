(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const state = {
    config: null,
    sessionToken: null,
    piReady: false,
    piUsername: null,
    piLiveAiEnabled: false,
    piSignInReady: false,
    companies: [],
    currentDecisionRunId: null,
    currentDecisionCompanyId: null,
  };

  const welcome = $("#welcome");
  const workspace = $("#workspace");
  const piLogin = $("#pi-login");
  const logoutButton = $("#logout-button");
  const authStatus = $("#auth-status");
  const runtimeLabel = $("#runtime-label");
  const companySelect = $("#company-select");
  const liveDraftButton = $("#live-draft-submit");
  const liveDraftStatus = $("#live-draft-status");
  const operatorReview = $("#operator-review");
  const operatorDecision = $("#operator-decision");
  const operatorComment = $("#operator-comment");
  const recordOperatorDecision = $("#record-operator-decision");
  const operatorDecisionStatus = $("#operator-decision-status");
  const operatorReviewNote = $("#operator-review-note");
  const teamNav = $("#team-nav");
  const teamCompanySelect = $("#team-company-select");
  const piInviteRole = $("#pi-invite-role");
  const piInviteSubmit = $("#pi-invite-submit");
  const piInviteToken = $("#pi-invite-token");
  const piAcceptSubmit = $("#pi-accept-submit");
  const firstWorkspaceCard = $("#first-workspace-card");
  const firstWorkspaceForm = $("#first-workspace-form");
  const firstWorkspaceSubmit = $("#first-workspace-submit");
  const firstWorkspaceStatus = $("#first-workspace-status");

  function setStatus(message) {
    authStatus.textContent = message;
  }

  function syncTeamAccess() {
    const previousSelection = teamCompanySelect.value;
    const manageable = state.companies.filter((company) =>
      company && ["owner", "admin"].includes(company.role)
    );
    teamNav.hidden = manageable.length === 0;
    teamCompanySelect.replaceChildren();
    if (!manageable.length) {
      const empty = document.createElement("option");
      empty.value = "";
      empty.textContent = "No company management access";
      teamCompanySelect.append(empty);
      piInviteSubmit.disabled = true;
      return false;
    }
    for (const company of manageable) {
      const option = document.createElement("option");
      option.value = company.id;
      option.textContent = company.name + " · " + company.role;
      teamCompanySelect.append(option);
    }
    const selected = manageable.find((company) => company.id === previousSelection) || manageable[0];
    teamCompanySelect.value = selected.id;
    const adminOption = piInviteRole.querySelector('option[value="admin"]');
    adminOption.disabled = selected.role !== "owner";
    if (adminOption.disabled && piInviteRole.value === "admin") {
      piInviteRole.value = "employee";
    }
    piInviteSubmit.disabled = !state.sessionToken;
    return true;
  }

  async function loadPiInvitations() {
    const companyId = teamCompanySelect.value;
    const list = $("#pi-invitation-list");
    list.replaceChildren();
    if (!companyId || !state.sessionToken) {
      list.textContent = "Choose a company to load its invitations.";
      return;
    }
    list.textContent = "Loading Pi invitations…";
    try {
      const token = await getVandalAccessToken();
      const invitations = await vandalApi(
        "/api/companies/" + encodeURIComponent(companyId) + "/pi-invitations",
        token,
      );
      list.replaceChildren();
      if (!Array.isArray(invitations) || invitations.length === 0) {
        list.textContent = "No Pi invitations have been created for this company.";
        return;
      }
      const actor = state.companies.find((company) => company.id === companyId);
      for (const invitation of invitations) {
        const card = document.createElement("article");
        card.className = "card";
        const heading = document.createElement("strong");
        heading.textContent = invitation.pi_uid + " · " + invitation.role;
        const details = document.createElement("p");
        details.textContent = "Status: " + invitation.status
          + " · Expires: " + invitation.expires_at;
        card.append(heading, details);
        if (invitation.status === "pending"
          && (actor?.role === "owner" || invitation.role === "employee")) {
          const revoke = document.createElement("button");
          revoke.className = "button secondary";
          revoke.type = "button";
          revoke.textContent = "Revoke invitation";
          revoke.addEventListener("click", async () => {
            revoke.disabled = true;
            try {
              const currentToken = await getVandalAccessToken();
              await vandalApi(
                "/api/companies/" + encodeURIComponent(companyId)
                  + "/pi-invitations/" + encodeURIComponent(invitation.invitation_id) + "/revoke",
                currentToken,
                { method: "POST" },
              );
              $("#team-status").textContent = "Pi invitation revoked. The token can no longer be used.";
              await loadPiInvitations();
            } catch (error) {
              $("#team-status").textContent = error?.message || "The Pi invitation could not be revoked.";
              revoke.disabled = false;
            }
          });
          card.append(revoke);
        }
        list.append(card);
      }
    } catch (error) {
      list.textContent = error?.message || "Pi invitations could not be loaded.";
    }
  }

  async function loadCompanies() {
    companySelect.disabled = true;
    liveDraftButton.disabled = true;
    teamNav.hidden = true;
    teamCompanySelect.replaceChildren();
    piInviteSubmit.disabled = true;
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
      const hasTeamAccess = syncTeamAccess();
      if (hasTeamAccess) await loadPiInvitations();
      companySelect.replaceChildren();
      if (!state.companies.length) {
        firstWorkspaceCard.hidden = false;
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = "No active company membership";
        companySelect.append(empty);
        liveDraftStatus.textContent = "Create your first workspace or accept an invitation before generating a company-grounded draft.";
        $("#verification-banner").textContent = "Pi identity verified. No company workspace is assigned yet. You can create your first workspace or accept an invitation.";
        firstWorkspaceStatus.textContent = "Your verified Pi account can create one first workspace and become its initial owner.";
        setStatus("Pi sign-in successful. Create your first company workspace or accept an invitation.");
        return;
      }
      firstWorkspaceCard.hidden = true;
      for (const company of state.companies) {
        const option = document.createElement("option");
        option.value = company.id;
        option.textContent = `${company.name} · ${company.role}`;
        companySelect.append(option);
      }
      companySelect.disabled = false;
      liveDraftButton.disabled = !state.piLiveAiEnabled;
      $("#verification-banner").textContent = "Pi identity verified. Company access is provided only through the memberships and roles assigned to this account.";
      setStatus("Pi sign-in successful. Your company membership has been verified.");
    } catch (_error) {
      firstWorkspaceCard.hidden = true;
      companySelect.replaceChildren();
      const failed = document.createElement("option");
      failed.value = "";
      failed.textContent = "Company list unavailable";
      companySelect.append(failed);
      liveDraftStatus.textContent = "Your company access could not be verified. Live generation remains disabled.";
      $("#verification-banner").textContent = "Pi identity verified, but company authorization could not be checked.";
      setStatus("Pi sign-in succeeded, but company authorization is temporarily unavailable.");
    }
  }

  function showPublicPreview() {
    clearSession();
    welcome.hidden = true;
    workspace.hidden = false;
    piLogin.hidden = false;
    logoutButton.hidden = true;
    $("#show-pi-uid").disabled = true;
    $("#pi-username").textContent = "Public preview";
    $("#pi-state").textContent = "Preview mode";
    $("#verification-banner").textContent =
      "Public PiNet preview. You can explore the product without signing in; Pi authentication is required only for personalized company data and protected actions.";
    companySelect.disabled = true;
    liveDraftButton.disabled = true;
    operatorReview.hidden = true;
    openPanel("overview");
    setStatus(state.piReady
      ? "Explore the public preview. Sign in with Pi when you want to access protected company features."
      : "Explore the public preview in this browser. Open the app in Pi Browser to sign in and use protected features.");
  }

  function showWorkspace(user) {
    $("#pi-username").textContent = user?.username ? `@${user.username}` : "Pi Pioneer";
    $("#pi-state").textContent = "Pi authenticated";
    $("#verification-banner").textContent =
      "Signed in with a server-verified Pi identity. Company membership and roles are provisioned separately; this sign-in does not grant workspace access.";
    welcome.hidden = true;
    workspace.hidden = false;
    piLogin.hidden = true;
    logoutButton.hidden = false;
    $("#show-pi-uid").disabled = false;
    openPanel("overview");
    void loadCompanies();
  }

  function clearSession() {
    state.sessionToken = null;
    state.piUsername = null;
    state.companies = [];
    firstWorkspaceCard.hidden = true;
    firstWorkspaceForm.reset();
    firstWorkspaceSubmit.disabled = false;
    firstWorkspaceStatus.textContent = "Only your verified Pi session can create the first workspace.";
    state.currentDecisionRunId = null;
    state.currentDecisionCompanyId = null;
    teamNav.hidden = true;
    teamCompanySelect.replaceChildren();
    $("#show-pi-uid").disabled = true;
    piAcceptSubmit.disabled = true;
    $("#pi-accept-token").value = "";
    $("#pi-accept-status").textContent = "Sign in with Pi to accept a company invitation.";
    $("#my-pi-uid").textContent = "Sign in with Pi to reveal your verified UID.";
    $("#pi-invite-uid").value = "";
    $("#team-status").textContent = "Invitation tokens are shown once. Share them only with the intended Pioneer through a trusted channel.";
    $("#pi-invitation-list").textContent = "Choose a company to load its invitations.";
    piInviteToken.value = "";
    piInviteToken.hidden = true;
  }

  async function getVandalAccessToken() {
    if (!state.sessionToken) {
      throw new Error("Sign in with Pi to continue.");
    }
    return state.sessionToken;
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
        401: "Your Pi session expired. Sign in with Pi again.",
        409: "This request conflicts with the current account state. Sign out and sign in with the intended Pi account.",
        503: "The Pi sign-in service is temporarily unavailable. Please retry later.",
      };
      const error = new Error(messages[response.status] || safeDetail || "The request could not be completed securely.");
      error.status = response.status;
      throw error;
    }
    return payload;
  }

  async function initializeVandalAuth() {
    try {
      const response = await fetch("/api/public-config", { cache: "no-store" });
      if (!response.ok) throw new Error("Configuration unavailable.");
      state.config = await response.json();
      state.piLiveAiEnabled = state.config.pi_live_ai_enabled === true;
      state.piSignInReady = typeof state.config.pi_signin_client_id === "string"
        && state.config.pi_signin_client_id.length > 0
        && typeof state.config.pi_signin_redirect_uri === "string"
        && state.config.pi_signin_redirect_uri.length > 0;
    } catch (_error) {
      // Public preview and Pi sign-in remain available if optional workspace config is down.
      state.config = {};
      state.piLiveAiEnabled = false;
    }
    liveDraftStatus.textContent = state.piLiveAiEnabled
      ? "Live AI is enabled by the operator. A request is made only when you press Generate live AI draft."
      : "Live AI generation is disabled until the operator explicitly enables PI_APP_LIVE_AI_ENABLED.";
    piLogin.disabled = !state.piReady;
    logoutButton.hidden = true;
  }

  async function exchangePiAccessToken(accessToken, username = null) {
    if (typeof accessToken !== "string" || !accessToken || accessToken.length > 8192) {
      throw new Error("Pi did not return a valid access token.");
    }
    setStatus("Verifying Pi identity and creating a secure VANDAL session…");
    const response = await fetch("/api/pi/auth/session", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      cache: "no-store",
      credentials: "same-origin",
      body: JSON.stringify({ accessToken }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok || result.authenticated !== true || typeof result.access_token !== "string" || result.token_type !== "Bearer") {
      const messages = {
        401: "Pi authentication was rejected. Please try again.",
        503: "Pi sign-in is temporarily unavailable or has not been configured by the operator.",
      };
      throw new Error(messages[response.status] || "VANDAL could not create a secure Pi session.");
    }
    // Never retain the Pi provider access token; only the short-lived VANDAL token stays in memory.
    state.sessionToken = result.access_token;
    state.piUsername = typeof username === "string" ? username : null;
    authStatus.textContent = "Pi sign-in successful. Checking company access…";
    logoutButton.hidden = false;
    showWorkspace({ username: state.piUsername });
    setStatus("Pi sign-in successful. Checking your company membership…");
  }

  async function handlePiSignInCallback() {
    if (!window.location.hash) return false;
    const params = new URLSearchParams(window.location.hash.slice(1));
    if (!params.has("state") && !params.has("access_token") && !params.has("error")) return false;

    // Remove the fragment immediately so the provider token is not left in browser history.
    window.history.replaceState(null, "", window.location.pathname);
    const expectedState = window.sessionStorage.getItem("pi_oauth_state");
    window.sessionStorage.removeItem("pi_oauth_state");
    if (!expectedState || params.get("state") !== expectedState) {
      setStatus("Pi Sign-in state validation failed. Please start sign-in again.");
      return true;
    }
    if (params.has("error")) {
      setStatus("Pi Sign-in was cancelled or could not be completed. You can try again.");
      return true;
    }
    const accessToken = params.get("access_token");
    if (params.get("token_type") !== "Bearer" || !accessToken) {
      setStatus("Pi Sign-in returned an incomplete response. Please try again.");
      return true;
    }
    try {
      await exchangePiAccessToken(accessToken);
    } catch (error) {
      clearSession();
      setStatus(error?.message || "Pi Sign-in could not be completed.");
    }
    return true;
  }

  async function initializePi() {
    if (!window.Pi || typeof window.Pi.init !== "function") {
      runtimeLabel.textContent = "OPEN IN PI BROWSER";
      setStatus("Public preview is available in this browser. Open the app in Pi Browser to sign in with Pi.");
      return;
    }
    const sdkOptions = { version: "2.0" };
    // Pi Sign-in is the standard-browser OAuth flow; Pi Browser Sandbox uses
    // the SDK authentication mode and its explicit sandbox flag.
    if (!state.piSignInReady) {
      sdkOptions.sandbox = state.config.pi_sandbox !== false;
    }
    await window.Pi.init(sdkOptions);
    state.piReady = true;
    runtimeLabel.textContent = "PI SANDBOX";
    piLogin.disabled = false;
  }

  function onIncompletePaymentFound() {
    // Do not write provider payment identifiers or callback payloads to browser logs.
    setStatus("An incomplete Pi payment was detected. Payment recovery is not enabled in this prototype.");
  }

  piLogin.addEventListener("click", async () => {
    if (!state.piReady || !window.Pi) return;
    piLogin.disabled = true;
    try {
      if (state.piSignInReady && typeof window.Pi.signIn === "function") {
        const stateBytes = new Uint8Array(32);
        window.crypto.getRandomValues(stateBytes);
        const oauthState = Array.from(stateBytes, (value) => value.toString(16).padStart(2, "0")).join("");
        window.sessionStorage.setItem("pi_oauth_state", oauthState);
        setStatus("Opening secure Pi Sign-in…");
        window.Pi.signIn({
          clientId: state.config.pi_signin_client_id,
          redirectUri: state.config.pi_signin_redirect_uri,
          scopes: ["username"],
          state: oauthState,
        });
        return;
      }
      if (typeof window.Pi.authenticate !== "function") {
        throw new Error("Pi Sign-in is not configured for this app yet.");
      }
      setStatus("Waiting for Pi Browser authentication…");
      const auth = await window.Pi.authenticate(["username"], onIncompletePaymentFound);
      await exchangePiAccessToken(auth?.accessToken, auth?.user?.username);
    } catch (error) {
      clearSession();
      setStatus(error?.message || "Pi authentication was cancelled or failed.");
    } finally {
      piLogin.disabled = !state.piReady;
    }
  });

  logoutButton.addEventListener("click", async () => {
    if (!state.sessionToken) return;
    logoutButton.disabled = true;
    try {
      const token = await getVandalAccessToken();
      await vandalApi("/api/auth/logout", token, { method: "POST" });
    } catch (_error) {
      setStatus("VANDAL session revocation failed. Please retry sign-out.");
      logoutButton.disabled = false;
      return;
    }
    clearSession();
    logoutButton.disabled = false;
    showPublicPreview();
    setStatus("Signed out. Your VANDAL session was revoked. The public preview remains available.");
  });

  companySelect.addEventListener("change", () => {
    liveDraftButton.disabled = !state.piLiveAiEnabled || !companySelect.value;
    if (state.companies.some((company) => company.id === companySelect.value
      && ["owner", "admin"].includes(company.role))) {
      teamCompanySelect.value = companySelect.value;
      syncTeamAccess();
      void loadPiInvitations();
    }
  });

  teamCompanySelect.addEventListener("change", () => {
    syncTeamAccess();
    void loadPiInvitations();
  });

  firstWorkspaceForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!state.sessionToken || state.companies.length) {
      firstWorkspaceStatus.textContent = "A verified Pi session without an active company membership is required.";
      return;
    }
    const companyName = $("#first-company-name").value.trim();
    const industry = $("#first-company-industry").value.trim();
    const description = $("#first-company-description").value.trim();
    if (!companyName || !industry) {
      firstWorkspaceStatus.textContent = "Enter the company name and industry.";
      return;
    }
    firstWorkspaceSubmit.disabled = true;
    firstWorkspaceStatus.textContent = "Creating your first workspace and owner membership securely…";
    try {
      const token = await getVandalAccessToken();
      const result = await vandalApi("/api/pi/workspace/first", token, {
        method: "POST",
        body: JSON.stringify({ company_name: companyName, industry, description }),
      });
      if (!result || typeof result.company_id !== "string"
        || result.role !== "owner" || typeof result.company_name !== "string") {
        throw new Error("The workspace creation response could not be verified.");
      }
      firstWorkspaceStatus.textContent = "Workspace created. Your owner membership is active.";
      await loadCompanies();
    } catch (error) {
      firstWorkspaceStatus.textContent = error?.message || "The first workspace could not be created.";
      firstWorkspaceSubmit.disabled = false;
    }
  });

  $("#pi-accept-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const invitationToken = $("#pi-accept-token").value.trim();
    if (!state.sessionToken || !invitationToken) {
      $("#pi-accept-status").textContent = "Sign in with Pi and enter the invitation token.";
      return;
    }
    piAcceptSubmit.disabled = true;
    $("#pi-accept-status").textContent = "Verifying the invitation against your Pi identity…";
    try {
      const token = await getVandalAccessToken();
      const result = await vandalApi("/api/pi/invitations/accept", token, {
        method: "POST",
        body: JSON.stringify({ token: invitationToken }),
      });
      if (!result || typeof result.company_id !== "string"
        || !["admin", "employee"].includes(result.role) || result.active !== true) {
        throw new Error("The invitation acceptance response could not be verified.");
      }
      $("#pi-accept-token").value = "";
      $("#pi-accept-status").textContent = "Invitation accepted. Your " + result.role
        + " membership is active. Company access is now available in the workspace selector.";
      await loadCompanies();
    } catch (error) {
      $("#pi-accept-status").textContent = error?.message || "The Pi invitation could not be accepted.";
    } finally {
      piAcceptSubmit.disabled = !state.sessionToken;
    }
  });

  $("#show-pi-uid").addEventListener("click", async () => {
    const button = $("#show-pi-uid");
    button.disabled = true;
    try {
      const token = await getVandalAccessToken();
      const identity = await vandalApi("/api/pi/auth/me", token);
      if (!identity || typeof identity.pi_uid !== "string" || !identity.pi_uid) {
        throw new Error("The verified Pi UID could not be retrieved.");
      }
      $("#my-pi-uid").textContent = "Your verified Pi UID: " + identity.pi_uid;
    } catch (error) {
      $("#my-pi-uid").textContent = error?.message || "Your Pi UID could not be loaded.";
    } finally {
      button.disabled = false;
    }
  });

  $("#pi-invitation-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const companyId = teamCompanySelect.value;
    const piUid = $("#pi-invite-uid").value.trim();
    const role = piInviteRole.value;
    const company = state.companies.find((item) => item.id === companyId);
    if (!company || !["owner", "admin"].includes(company.role) || !piUid) {
      $("#team-status").textContent = "Choose a company you can manage and enter the intended Pioneer Pi UID.";
      return;
    }
    if (role === "admin" && company.role !== "owner") {
      $("#team-status").textContent = "Only a company owner can invite an admin.";
      return;
    }
    piInviteSubmit.disabled = true;
    piInviteToken.hidden = true;
    piInviteToken.value = "";
    $("#team-status").textContent = "Creating a one-time Pi invitation…";
    try {
      const token = await getVandalAccessToken();
      const invitation = await vandalApi(
        "/api/companies/" + encodeURIComponent(companyId) + "/pi-invitations",
        token,
        {
          method: "POST",
          body: JSON.stringify({ pi_uid: piUid, role }),
        },
      );
      if (!invitation || typeof invitation.invitation_token !== "string"
        || typeof invitation.invitation_id !== "string") {
        throw new Error("The Pi invitation response could not be verified.");
      }
      piInviteToken.value = invitation.invitation_token;
      piInviteToken.hidden = false;
      $("#team-status").textContent = "Invitation created. The token is shown once, bound to the exact Pi UID, and expires in 72 hours. Share it only with the intended Pioneer through a trusted channel.";
      $("#pi-invite-uid").value = "";
      await loadPiInvitations();
    } catch (error) {
      $("#team-status").textContent = error?.message || "The Pi invitation could not be created.";
    } finally {
      syncTeamAccess();
    }
  });

  $("#refresh-pi-invitations").addEventListener("click", () => {
    void loadPiInvitations();
  });

  liveDraftButton.addEventListener("click", async () => {
    if (!state.piLiveAiEnabled || !companySelect.value || !state.sessionToken) return;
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
    if (!state.currentDecisionRunId || !state.currentDecisionCompanyId || !state.sessionToken) {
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
    // Load public Pi Sign-in settings before initializing the SDK.
    await initializeVandalAuth();
    // The public preview is available outside Pi Browser; protected actions require Pi sign-in.
    try {
      await initializePi();
    } catch (_error) {
      state.piReady = false;
      runtimeLabel.textContent = "PI SDK UNAVAILABLE";
      piLogin.disabled = true;
    }
    showPublicPreview();
    await handlePiSignInCallback();
  }

  initialize();
})();

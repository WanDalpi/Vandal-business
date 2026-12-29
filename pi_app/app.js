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

  function setStatus(message) {
    authStatus.textContent = message;
  }

  function showWorkspace(user) {
    $("#pi-username").textContent = user?.username ? `@${user.username}` : "Pi Pioneer";
    $("#pi-state").textContent = "Identity linked";
    $("#verification-banner").textContent =
      "Pi identity linked to your authenticated VANDAL account. Workspace access is not provisioned by Pi linking; no company data has been accessed.";
    welcome.hidden = true;
    workspace.hidden = false;
    openPanel("overview");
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

  function onIncompletePaymentFound(payment) {
    console.warn("Incomplete Pi payment requires server reconciliation:", payment?.identifier);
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
    if (!state.pendingPiAccessToken || !state.linkIntent || !state.auth) return;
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
    $("#draft-status").textContent = "Preview only: no message was sent and no AI request was made.";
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

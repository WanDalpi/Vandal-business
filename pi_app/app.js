(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const welcome = $("#welcome");
  const workspace = $("#workspace");
  const loginButton = $("#pi-login");
  const authStatus = $("#auth-status");
  const runtimeLabel = $("#runtime-label");

  function setStatus(message) {
    authStatus.textContent = message;
  }

  function showWorkspace(user) {
    $("#pi-username").textContent = user?.username ? `@${user.username}` : "Pi Pioneer";
    $("#pi-state").textContent = "Identity verified";
    $("#verification-banner").textContent =
      "Pi identity verified by the VANDAL server. Company workspace access is not yet provisioned; no company data has been accessed.";
    welcome.hidden = true;
    workspace.hidden = false;
  }

  function onIncompletePaymentFound(payment) {
    // Recovery is deliberately disabled until the server-side payment
    // lifecycle is implemented. Never mark an incomplete payment as paid.
    console.warn("Incomplete Pi payment requires server reconciliation:", payment?.identifier);
    setStatus("An incomplete Pi payment was detected. Payment recovery is not enabled in this prototype.");
  }

  async function initialize() {
    if (!window.Pi || typeof window.Pi.init !== "function") {
      runtimeLabel.textContent = "PI SDK NOT AVAILABLE";
      setStatus("Open this app in Pi Browser to use Pi authentication. The preview UI remains available for review.");
      loginButton.disabled = true;
      return;
    }
    try {
      // Pi.init is awaited before any other SDK method, as required by Pi docs.
      await window.Pi.init({ version: "2.0", sandbox: true });
      runtimeLabel.textContent = "PI SANDBOX";
      loginButton.disabled = false;
      setStatus("Pi Sandbox is ready. Sign in to verify your identity with the VANDAL server.");
    } catch (_error) {
      loginButton.disabled = true;
      setStatus("Pi SDK initialization failed. No session was created.");
    }
  }

  loginButton.addEventListener("click", async () => {
    if (!window.Pi || typeof window.Pi.authenticate !== "function") return;
    loginButton.disabled = true;
    setStatus("Waiting for Pi Browser authentication…");
    try {
      const auth = await window.Pi.authenticate(["username"], onIncompletePaymentFound);
      if (!auth || typeof auth.accessToken !== "string" || !auth.accessToken) {
        throw new Error("Pi did not return an access token.");
      }

      setStatus("Verifying Pi identity with the VANDAL server…");
      const response = await fetch("/api/pi/auth/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        cache: "no-store",
        credentials: "same-origin",
        body: JSON.stringify({ accessToken: auth.accessToken })
      });

      // Do not retain the Pi access token in browser storage or app state.
      if (!response.ok) {
        const safeErrors = {
          401: "Pi rejected this access token. Please sign in again.",
          502: "Pi returned an invalid identity response. Please retry later.",
          503: "Pi identity verification is temporarily unavailable. Please retry."
        };
        throw new Error(safeErrors[response.status] || "Pi identity verification failed.");
      }
      const verified = await response.json();
      if (verified?.verified !== true || typeof verified.uid !== "string" || !verified.uid) {
        throw new Error("The VANDAL server did not confirm this Pi identity.");
      }
      showWorkspace(verified);
      openPanel("overview");
    } catch (error) {
      setStatus(error?.message || "Pi authentication was cancelled or failed.");
    } finally {
      loginButton.disabled = false;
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
    $("#draft-status").textContent = "Preview only: no message was sent and no AI request was made.";
  });

  initialize();
})();

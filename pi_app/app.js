(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const welcome = $("#welcome");
  const workspace = $("#workspace");
  const loginButton = $("#pi-login");
  const authStatus = $("#auth-status");
  const runtimeLabel = $("#runtime-label");
  let piUser = null;

  function setStatus(message) {
    authStatus.textContent = message;
  }

  function showWorkspace(user) {
    piUser = user;
    $("#pi-username").textContent = user?.username ? `@${user.username}` : "Pi Pioneer";
    $("#pi-state").textContent = "Identity received";
    welcome.hidden = true;
    workspace.hidden = false;
  }

  function onIncompletePaymentFound(payment) {
    // Recovery is deliberately not implemented until the server-side
    // payment lifecycle exists. Never mark an incomplete payment as paid.
    console.warn("Incomplete Pi payment requires server reconciliation:", payment?.identifier);
    setStatus("An incomplete payment was detected. Server-side reconciliation is not enabled in this prototype.");
  }

  async function initialize() {
    if (!window.Pi || typeof window.Pi.init !== "function") {
      runtimeLabel.textContent = "PI SDK NOT AVAILABLE";
      setStatus("Open this app in Pi Browser to use Pi authentication. The preview UI remains available for review.");
      loginButton.disabled = true;
      return;
    }
    try {
      // Sandbox mode is mandatory for this isolated development prototype.
      window.Pi.init({ version: "2.0", sandbox: true });
      runtimeLabel.textContent = "PI SANDBOX";
      loginButton.disabled = false;
    } catch (error) {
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
      // IMPORTANT: the access token has not yet been verified by our backend.
      // Do not call this an authenticated application session or authorize
      // any company data until the server-side /me verification is shipped.
      setStatus("Pi returned an access token. Server verification is the next implementation milestone; no company data has been accessed.");
      showWorkspace(auth.user || null);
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

const loginPanel = document.querySelector("[data-admin-login-panel]");
const loginForm = document.querySelector("[data-admin-login]");
const loginStatus = document.querySelector("[data-login-status]");
const dashboard = document.querySelector("[data-admin-dashboard]");
const dashboardStatus = document.querySelector("[data-dashboard-status]");
const messageList = document.querySelector("[data-message-list]");
const emptyMessages = document.querySelector("[data-empty-messages]");
const messageDetail = document.querySelector("[data-message-detail]");
const deleteSelectedButton = document.querySelector("[data-delete-selected]");
let selectedMessageId = null;

async function adminRequest(url, options) {
  const response = await fetch(url, options);
  const responseBody = await response.text();
  let result;

  try {
    result = JSON.parse(responseBody);
  } catch {
    throw new Error(`The server returned an unexpected response (HTTP ${response.status}).`);
  }

  if (!response.ok) {
    const error = new Error(result.error || `Request failed (HTTP ${response.status}).`);
    error.status = response.status;
    throw error;
  }
  return result;
}

function showLogin(message) {
  loginPanel.hidden = false;
  dashboard.hidden = true;
  loginStatus.textContent = message || "";
}

function formatDate(value) {
  const date = new Date(`${value.replace(" ", "T")}Z`);
  return Number.isNaN(date.getTime()) ? `${value} UTC` : date.toLocaleString();
}

function renderMessages(messages) {
  messageList.replaceChildren();
  emptyMessages.hidden = messages.length !== 0;
  messageDetail.hidden = true;
  selectedMessageId = null;

  messages.forEach((message) => {
    const item = document.createElement("li");
    item.className = "admin-message-item";

    const summary = document.createElement("div");
    summary.className = "admin-message-summary";
    const sender = document.createElement("strong");
    sender.textContent = message.name;
    const email = document.createElement("span");
    email.textContent = message.email;
    const date = document.createElement("time");
    date.dateTime = `${message.created_at.replace(" ", "T")}Z`;
    date.textContent = formatDate(message.created_at);
    summary.append(sender, email, date);

    const actions = document.createElement("div");
    actions.className = "admin-message-actions";
    const viewButton = document.createElement("button");
    viewButton.className = "button button-secondary";
    viewButton.type = "button";
    viewButton.textContent = "View";
    viewButton.addEventListener("click", () => viewMessage(message.id));

    const deleteButton = document.createElement("button");
    deleteButton.className = "button button-danger";
    deleteButton.type = "button";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => deleteMessage(message.id, message.name));
    actions.append(viewButton, deleteButton);

    item.append(summary, actions);
    messageList.append(item);
  });
}

async function loadMessages() {
  try {
    const session = await adminRequest("/api/admin/session");
    if (!session.authenticated) {
      showLogin("");
      return;
    }
    const result = await adminRequest("/api/admin/messages");
    loginPanel.hidden = true;
    dashboard.hidden = false;
    dashboardStatus.textContent = "";
    renderMessages(result.messages);
  } catch (error) {
    if (error.status === 401) {
      showLogin("");
      return;
    }
    dashboardStatus.textContent = error.message;
    loginPanel.hidden = true;
    dashboard.hidden = false;
  }
}

async function viewMessage(id) {
  dashboardStatus.textContent = "";
  try {
    const message = await adminRequest(`/api/admin/messages/${id}`);
    selectedMessageId = message.id;
    document.querySelector("[data-detail-title]").textContent = `Message from ${message.name}`;
    document.querySelector("[data-detail-email]").textContent = message.email;
    document.querySelector("[data-detail-date]").textContent = formatDate(message.created_at);
    document.querySelector("[data-detail-message]").textContent = message.message;
    messageDetail.hidden = false;
  } catch (error) {
    dashboardStatus.textContent = error.message;
  }
}

async function deleteMessage(id, name) {
  if (!window.confirm(`Delete the message from ${name}? This cannot be undone.`)) {
    return;
  }

  dashboardStatus.textContent = "";
  try {
    await adminRequest(`/api/admin/messages/${id}`, { method: "DELETE" });
    await loadMessages();
  } catch (error) {
    dashboardStatus.textContent = error.message;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  loginStatus.textContent = "Signing in...";
  const submitButton = loginForm.querySelector('button[type="submit"]');
  submitButton.disabled = true;

  try {
    await adminRequest("/api/admin/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(loginForm))),
    });
    loginForm.reset();
    await loadMessages();
  } catch (error) {
    loginStatus.textContent = error.message;
  } finally {
    submitButton.disabled = false;
  }
});

document.querySelector("[data-admin-logout]").addEventListener("click", async () => {
  try {
    await adminRequest("/api/admin/logout", { method: "POST" });
    showLogin("You have signed out.");
  } catch (error) {
    dashboardStatus.textContent = error.message;
  }
});

deleteSelectedButton.addEventListener("click", () => {
  if (selectedMessageId === null) {
    return;
  }
  const name = document.querySelector("[data-detail-title]").textContent.replace("Message from ", "");
  deleteMessage(selectedMessageId, name);
});

loadMessages();

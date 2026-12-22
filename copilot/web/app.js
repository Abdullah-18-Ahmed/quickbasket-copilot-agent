"use strict";

const element = (id) => document.getElementById(id);
const conversations = new Map();
let current;
let renderedThread;
let renderedMessages = 0;
let view = "Chat";
let dashboardRequest = 0;
let selectedReview = null;
let decisionBusy = false;
let decisionError = "";
const uncertainTickets = new Set();
const dashboards = {
  Tickets: { endpoint: "/tickets?include_reviews=true", icon: "ticket", description: "Follow up on support tickets and review refund requests.", columns: [
    ["ticket_id", "Ticket"], ["summary", "Summary"], ["category", "Category"],
    ["priority", "Priority"], ["order_id", "Order"], ["status", "Status"],
  ] },
  Refunds: { endpoint: "/refunds?include_tickets=true", icon: "refund", description: "Review completed refunds and their support tickets.", columns: [
    ["refund_id", "Refund"], ["ticket_id", "Ticket"], ["order_id", "Order"], ["sku", "SKU"],
    ["reason", "Reason"], ["amount", "Amount (Rs)"],
  ] },
  Activity: { endpoint: "/logs/summary", icon: "activity", description: "Review conversation, tool, guardrail, and refund activity.", columns: [
    ["messages_in", "Messages in"], ["messages_out", "Messages out"],
    ["tool_calls", "Tool calls"], ["tool_errors", "Tool errors"], ["blocked", "Blocked"],
    ["refunds_approved", "Refunds approved"], ["refunds_rejected", "Refunds rejected"],
    ["errors", "Errors"],
  ] },
};

function safeText(text) {
  return String(text)
    .replace(/\bQB-SECRET-[A-Z0-9]+/gi, "[REDACTED]")
    .replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, "[EMAIL]")
    .replace(/\b\d{4}(?:[ -]?\d{4}){3}\b/g, "[CARD]")
    .replace(/\b\d{5}-\d{7}-\d\b/g, "[CNIC]")
    .replace(/(?<!\d)(?:\+92[ -]*3\d{2}[ -]*\d{7}|03\d{2}[ -]?\d{7})(?!\d)/g, "[PHONE]");
}

function addThreadButton(thread) {
  const row = document.createElement("li");
  const button = document.createElement("button");
  const title = document.createElement("span");
  button.type = "button";
  title.className = "thread-title";
  title.dir = "auto";
  button.addEventListener("click", () => {
    current = thread;
    render();
  });
  button.append(title);
  row.append(button);
  element("thread-list").append(row);
  return { button, title };
}

function render() {
  for (const thread of conversations.values()) {
    const { button, title } = thread.controls;
    button.setAttribute("aria-current", String(thread === current));
    title.textContent = thread.title;
  }
  element("conversation-title").textContent = current.title;
  element("chat-empty").hidden = current.messages.length > 0;
  const transcript = element("transcript");
  const sameThread = renderedThread === current;
  if (!sameThread) {
    transcript.replaceChildren();
    renderedMessages = 0;
  }
  for (const entry of current.messages.slice(renderedMessages)) {
    if (entry.dismissed) continue;
    const { speaker, text, ticket } = entry;
    const row = document.createElement("div");
    const label = document.createElement("span");
    const message = document.createElement("p");
    row.className = speaker === "Customer" ? "entry customer" : "entry";
    if (sameThread) row.classList.add("is-new");
    label.className = "entry-label";
    label.textContent = speaker;
    message.className = "entry-text";
    message.dir = "auto";
    message.textContent = text;
    row.append(label, message);
    if (ticket) {
      row.classList.add("ticket-confirmation");
      const dismiss = document.createElement("button");
      dismiss.type = "button";
      dismiss.className = "ticket-dismiss";
      dismiss.textContent = "×";
      dismiss.setAttribute("aria-label", `Dismiss confirmation for ${safeText(ticket)}`);
      dismiss.addEventListener("click", () => {
        entry.dismissed = true;
        row.remove();
        element("message").focus();
      });
      row.append(dismiss);
    }
    transcript.append(row);
  }
  if (!sameThread || renderedMessages !== current.messages.length) {
    transcript.scrollTop = transcript.scrollHeight;
  }
  renderedThread = current;
  renderedMessages = current.messages.length;
  if (renderedMessages) transcript.tabIndex = 0;
  else transcript.removeAttribute("tabindex");
  element("progress").textContent = current.progress;
  element("chat-error").hidden = !current.error;
  element("chat-error").textContent = current.error;
  const input = element("message");
  if (input.value !== current.draft) input.value = current.draft;
  element("send").disabled = current.busy;
  transcript.setAttribute("aria-busy", String(current.busy));
}

function renderReview() {
  element("review-error").textContent = view === "Tickets" ? decisionError : "";
  element("review-error").hidden = !element("review-error").textContent;
  element("review").hidden = view !== "Tickets" || !selectedReview;
  if (element("review").hidden) return;
  const { ticket_id, review: { order_id, sku, reason, amount } } = selectedReview;
  element("review-title").textContent = `Refund review · ${safeText(ticket_id)}`;
  element("review-order").textContent = safeText(order_id);
  element("review-sku").textContent = safeText(sku);
  element("review-reason").textContent = safeText(reason);
  element("review-amount").textContent = `Rs ${amount.toLocaleString("en-PK")}`;
  element("review-progress").textContent = decisionBusy ? "Submitting decision…" : "";
  const unavailable = decisionBusy || uncertainTickets.has(ticket_id);
  const input = element("decision-reason");
  input.disabled = unavailable;
  element("approve").disabled = unavailable;
  element("reject").disabled = unavailable || !input.value.trim();
}

function newChat(focusComposer = false) {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (value) =>
    value.toString(16).padStart(2, "0")).join("");
  current = { id, title: `Chat ${conversations.size + 1}`, messages: [],
    draft: "", busy: false, progress: "", error: "" };
  current.controls = addThreadButton(current);
  conversations.set(id, current);
  element("message").value = "";
  render();
  if (focusComposer) {
    current.controls.button.scrollIntoView({ block: "nearest", inline: "nearest" });
    element("message").focus();
  }
}

async function postTurn(path, payload, thread) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = new Error("Request failed");
    error.status = response.status;
    throw error;
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let end = buffer.indexOf("\n\n");
      while (end !== -1) {
        const lines = buffer.slice(0, end).split("\n");
        buffer = buffer.slice(end + 2);
        const event = lines.find((line) => line.startsWith("event: "))?.slice(7);
        const raw = lines.find((line) => line.startsWith("data: "))?.slice(6);
        if (event === "final" && raw) return JSON.parse(raw);
        if (event === "error") throw new Error("Chat interrupted");
        if (event === "tool" && raw && thread) {
          thread.progress = `Using ${safeText(JSON.parse(raw).tool)}…`;
          if (thread === current) element("progress").textContent = thread.progress;
        }
        end = buffer.indexOf("\n\n");
      }
    }
    throw new Error("Chat response ended early");
  } finally {
    await reader.cancel().catch(() => {});
  }
}

function applyTurn(thread, result) {
  if (result.status === "pending_approval") {
    if (!result.ticket_id || typeof result.reply !== "string") {
      throw new Error("The server did not return a ticket confirmation");
    }
    if (thread.messages.some((entry) => entry.ticket === result.ticket_id)) return;
    thread.messages.push({
      speaker: "Copilot",
      text: safeText(result.reply),
      ticket: result.ticket_id,
    });
  } else {
    thread.messages.push({ speaker: "Copilot", text: safeText(result.reply) });
  }
}

function renderTable(rows, columns) {
  const table = document.createElement("table");
  const heading = table.createTHead().insertRow();
  for (const [, label] of columns) {
    const header = document.createElement("th");
    header.scope = "col";
    header.textContent = label;
    heading.append(header);
  }
  const body = table.createTBody();
  for (const record of rows) {
    const row = body.insertRow();
    for (const [key] of columns) {
      const cell = row.insertCell();
      cell.textContent = safeText(record[key] ?? "—");
      if (key.endsWith("_id") || key === "sku") cell.className = "identifier";
      if (key === "priority" || key === "amount") cell.className = key;
      if (key === "ticket_id" && record.status === "Pending review") {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "secondary ticket-review";
        button.textContent = "Review";
        button.setAttribute("aria-label", `Review ${safeText(record.ticket_id)}`);
        button.addEventListener("click", () => {
          if (decisionBusy) return;
          selectedReview = record;
          decisionError = uncertainTickets.has(record.ticket_id) ?
            "Could not confirm the refund decision. Check Refunds and Activity before taking further action." : "";
          element("decision-reason").value = "";
          renderReview();
          element("review-title").focus();
        });
        cell.append(button);
      }
    }
  }
  return table;
}

async function loadDashboard() {
  const name = view;
  const id = ++dashboardRequest;
  const { endpoint, columns, icon } = dashboards[name];
  const status = element("dashboard-status");
  const content = element("dashboard-data");
  const stateIcon = element("dashboard-icon");
  stateIcon.querySelector("use").setAttribute("href", `#icon-${icon}`);
  stateIcon.hidden = false;
  status.textContent = "Loading…";
  content.replaceChildren();
  content.removeAttribute("tabindex");
  try {
    const response = await fetch(endpoint);
    if (!response.ok) throw new Error("Could not load data");
    const data = await response.json();
    if (id !== dashboardRequest) return;
    if (name === "Tickets" && !decisionBusy) {
      if (selectedReview && !data.some((ticket) =>
        ticket.ticket_id === selectedReview.ticket_id && ticket.status === "Pending review")) {
        selectedReview = null;
      }
      renderReview();
    }
    status.textContent = "";
    stateIcon.hidden = true;
    if (name === "Activity") {
      const counters = document.createElement("ul");
      counters.className = "counters";
      for (const [key, label] of columns) {
        const item = document.createElement("li");
        const title = document.createElement("span");
        const value = document.createElement("strong");
        title.className = "counter-label";
        title.textContent = `${label}: `;
        value.className = "counter-value";
        value.textContent = data[key];
        item.append(title, value);
        counters.append(item);
      }
      content.append(counters);
    } else if (data.length) {
      content.append(renderTable(data, columns));
      content.tabIndex = 0;
    } else {
      stateIcon.hidden = false;
      status.textContent = `No ${name.toLowerCase()} yet.`;
    }
  } catch {
    if (id === dashboardRequest) status.textContent = "Could not load data. Use Refresh to try again.";
  }
}

function openView(name) {
  view = name;
  dashboardRequest += 1;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view) {
      button.setAttribute("aria-current", "page");
    } else {
      button.removeAttribute("aria-current");
    }
  }
  element("workspace").hidden = view !== "Chat";
  element("dashboard").hidden = view === "Chat";
  element("refresh").hidden = view === "Chat";
  element("page-title").textContent = view;
  element("page-description").textContent = dashboards[view]?.description ??
    "Work through customer messages.";
  renderReview();
  if (view !== "Chat") loadDashboard();
}

async function decide(decision) {
  if (!selectedReview) return;
  const { ticket_id, review: { thread_id } } = selectedReview;
  const thread = conversations.get(thread_id);
  const reason = element("decision-reason").value.trim();
  if (decisionBusy || uncertainTickets.has(ticket_id) ||
      (decision === "reject" && !reason)) return;
  decisionBusy = true;
  decisionError = "";
  renderReview();
  try {
    const result = await postTurn("/approve", { thread_id, ticket_id, decision, reason });
    if (thread) applyTurn(thread, result);
    selectedReview = null;
  } catch (error) {
    if (error.status === 422) {
      decisionError = "Check the decision and reason, then try again.";
    } else if (error.status === 409) {
      decisionError = "The chat is busy or the ticket has changed. Refresh Tickets before trying again.";
    } else {
      uncertainTickets.add(ticket_id);
      decisionError = "Could not confirm the refund decision. Check Refunds and Activity before taking further action.";
    }
  } finally {
    decisionBusy = false;
    render();
    renderReview();
    if (view !== "Chat") loadDashboard();
  }
}

element("composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const thread = current;
  if (thread.busy) return;
  const input = element("message");
  const message = input.value;
  const display = safeText(message);
  if (!thread.messages.length) thread.title = display.trim().slice(0, 48) || thread.title;
  const entry = { speaker: "Customer", text: display };
  thread.messages.push(entry);
  thread.draft = "";
  thread.busy = true;
  thread.progress = "Working…";
  thread.error = "";
  render();
  try {
    applyTurn(thread, await postTurn("/chat", {
      thread_id: thread.id, message, continue_pending: true,
    }, thread));
  } catch (error) {
    if (error.status === 409) {
      thread.messages = thread.messages.filter((item) => item !== entry);
      if (thread === renderedThread) renderedThread = null;
      if (!thread.draft) thread.draft = message;
      thread.error = "This chat is busy. Try sending your message again in a moment.";
    } else {
      thread.error = "Could not complete the chat request. Check the connection and try again.";
    }
  } finally {
    thread.busy = false;
    thread.progress = "";
    render();
    if (view !== "Chat") loadDashboard();
  }
});

element("new-chat").addEventListener("click", () => newChat(true));
element("message").addEventListener("input", (event) => { current.draft = event.target.value; });
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click", () => openView(button.dataset.view));
}
element("refresh").addEventListener("click", loadDashboard);
element("decision-reason").addEventListener("input", renderReview);
element("approve").addEventListener("click", () => decide("approve"));
element("reject").addEventListener("click", () => decide("reject"));
newChat();

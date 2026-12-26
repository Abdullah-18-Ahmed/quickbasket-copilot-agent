const loginView = document.querySelector("#login-view");
const loginForm = document.querySelector("#login-form");
const loginButton = loginForm.querySelector("button");
const customerId = document.querySelector("#customer-id");
const lastFour = document.querySelector("#last-four");
const loginError = document.querySelector("#login-error");
const supportView = document.querySelector("#support-view");
const supportNav = document.querySelector("#support-nav");
const navToggle = document.querySelector("#nav-toggle");
const chatForm = document.querySelector("#chat-form");
const messageInput = document.querySelector("#message");
const sendButton = document.querySelector("#send");
const handoverButton = document.querySelector("#handover");
const typing = document.querySelector("#typing");
const chatError = document.querySelector("#chat-error");
const transcript = document.querySelector("#transcript");
const chatEmpty = document.querySelector("#chat-empty");
const topics = Array.from(chatEmpty.querySelectorAll("[data-question]"));
const chatView = document.querySelector("#chat-view");
const chatTitle = document.querySelector("#chat-title");
const ticketsView = document.querySelector("#tickets-view");
const ticketsStatus = document.querySelector("#tickets-status");
const ticketsError = document.querySelector("#tickets-error");
const ticketList = document.querySelector("#ticket-list");

let session = null;
let chat = null;
let ticketLoad = null;

// Keep the composer within the visible area on phones with an on-screen keyboard.
const viewport = window.visualViewport;
function fitViewport() {
  const height = viewport?.scale === 1 ? `${viewport.height}px` : "";
  document.documentElement.style.setProperty("--viewport-height", height);
}
viewport?.addEventListener("resize", fitViewport);
fitViewport();

function closeSupportOptions() {
  navToggle.setAttribute("aria-expanded", "false");
}

navToggle.addEventListener("click", () => {
  const wasOpen = navToggle.getAttribute("aria-expanded") === "true";
  navToggle.setAttribute("aria-expanded", String(!wasOpen));
});

document.addEventListener("click", (event) => {
  if (!supportNav.contains(event.target)) closeSupportOptions();
});

supportNav.addEventListener("focusout", (event) => {
  if (!supportNav.contains(event.relatedTarget)) closeSupportOptions();
});

supportNav.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || navToggle.getAttribute("aria-expanded") !== "true") return;
  closeSupportOptions();
  navToggle.focus();
});

function createChat() {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
  return { id, pending: false, unread: false };
}

function showError(element, message = "") {
  element.textContent = message;
  element.hidden = !message;
}

async function request(path, fallback, { method = "GET", body, auth } = {}) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) headers.Authorization = `Bearer ${auth.token}`;

  let response;
  let data;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: JSON.stringify(body),
      mode: "same-origin",
      redirect: "error",
      cache: "no-store",
    });
    if (response.status === 401 && auth && session === auth) {
      clearSession("Your session has expired. Please sign in again.");
    }
    data = await response.json();
  } catch {
    throw new Error(fallback);
  }
  if (!response.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : fallback);
  }
  return data;
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (loginButton.disabled) return;
  showError(loginError);
  const id = customerId.value.trim();
  if (!id) {
    showError(loginError, "Enter your customer ID.");
    customerId.focus();
    return;
  }
  if (!/^[0-9]{4}$/.test(lastFour.value)) {
    showError(loginError, "Enter the last four digits of your phone number.");
    lastFour.focus();
    return;
  }

  loginButton.disabled = true;
  try {
    const result = await request("/api/login", "Could not sign in. Please try again.", {
      method: "POST",
      body: { customer_id: id, last4: lastFour.value },
    });
    session = { token: result.token };
    chat = createChat();
    const firstName = result.name?.trim().split(/\s+/)[0];
    document.querySelector("#signed-in-name").textContent = firstName ? `, ${firstName}` : "";
    loginForm.reset();
    loginView.hidden = true;
    supportView.hidden = false;
    supportNav.hidden = false;
    document.body.classList.add("signed-in");
    chatTitle.focus();
  } catch (error) {
    showError(loginError, error.message);
  } finally {
    loginButton.disabled = false;
  }
});

function appendMessage(text, author, sources = [], ticket = null) {
  chatEmpty.hidden = true;
  const turn = document.createElement("article");
  turn.className = `message message-${author}`;
  turn.setAttribute("aria-label", author === "user" ? "You" : "QuickBasket");

  const reply = document.createElement("p");
  reply.className = "message-text";
  reply.dir = "auto";
  reply.textContent = text;
  turn.append(reply);

  if (sources.length) {
    const list = document.createElement("ul");
    list.className = "sources";
    list.setAttribute("aria-label", "Sources");
    for (const source of sources) {
      const item = document.createElement("li");
      item.textContent = source;
      list.append(item);
    }
    turn.append(list);
  }
  if (ticket && !text.includes(`Ticket ${ticket.ticket_id} (${ticket.status}).`)) {
    const details = document.createElement("p");
    details.className = "ticket-details";
    details.textContent = `Ticket ${ticket.ticket_id} · ${ticket.status}`;
    turn.append(details);
  }
  transcript.append(turn);
  if (chatView.hidden) {
    chat.unread = true;
  } else {
    transcript.scrollTop = transcript.scrollHeight;
  }
}

function updatePending() {
  const pending = chat?.pending ?? false;
  const draft = messageInput.value.trim();
  sendButton.disabled = pending || !draft;
  if (!chatEmpty.hidden) {
    const customDraft = draft.length > 0 && !topics.some(topic => topic.dataset.question === draft);
    for (const topic of topics) topic.disabled = customDraft;
  }
  handoverButton.disabled = pending;
  typing.hidden = !pending;
}

messageInput.addEventListener("input", updatePending);

chatEmpty.addEventListener("click", (event) => {
  const topic = event.target.closest("[data-question]");
  if (!topic) return;
  messageInput.value = topic.dataset.question;
  updatePending();
  messageInput.focus();
});

async function sendMessage(message) {
  const currentSession = session;
  const currentChat = chat;
  if (!currentSession || !currentChat || currentChat.pending || !message) return;

  currentChat.pending = true;
  updatePending();
  showError(chatError);
  appendMessage(message, "user");
  try {
    const result = await request("/api/chat", "Could not send your message. Please try again.", {
      method: "POST",
      auth: currentSession,
      body: { chat_id: currentChat.id, message },
    });
    if (session === currentSession && chat === currentChat && result.chat_id === currentChat.id) {
      appendMessage(result.reply, "support", result.sources, result.ticket);
    }
  } catch (error) {
    if (session === currentSession && chat === currentChat) showError(chatError, error.message);
  } finally {
    currentChat.pending = false;
    if (chat === currentChat) updatePending();
  }
}

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = messageInput.value.trim();
  if (!message || chat?.pending) return;
  messageInput.value = "";
  messageInput.focus();
  void sendMessage(message);
});

handoverButton.addEventListener("click", () => void sendMessage("Talk to a person"));

function showChat() {
  ticketLoad = null;
  ticketsView.hidden = true;
  chatView.hidden = false;
  if (chat.unread) {
    transcript.scrollTop = transcript.scrollHeight;
    chat.unread = false;
  }
  closeSupportOptions();
  chatTitle.focus();
}

function clearConversation() {
  transcript.replaceChildren();
  chatEmpty.hidden = false;
  chatForm.reset();
  showError(chatError);
  updatePending();
}

function clearSession(message = "") {
  session = null;
  chat = null;
  clearConversation();
  ticketLoad = null;
  ticketList.replaceChildren();
  ticketsStatus.textContent = "";
  ticketsStatus.hidden = true;
  showError(ticketsError);
  ticketsView.hidden = true;
  chatView.hidden = false;
  supportView.hidden = true;
  closeSupportOptions();
  supportNav.hidden = true;
  document.body.classList.remove("signed-in");
  document.querySelector("#signed-in-name").textContent = "";
  loginForm.reset();
  loginView.hidden = false;
  showError(loginError, message);
  customerId.focus();
}

document.querySelector("#new-chat").addEventListener("click", () => {
  if (!session) return;
  chat = createChat();
  clearConversation();
  showChat();
});

document.querySelector("#logout").addEventListener("click", async () => {
  const auth = session;
  if (!auth) return;
  const failure = "Could not confirm logout with QuickBasket. Please try again later.";
  loginButton.disabled = true;
  clearSession();
  try {
    const result = await request("/api/logout", failure, { method: "POST", auth });
    if (result.ok !== true) throw new Error(failure);
  } catch {
    showError(loginError, failure);
  } finally {
    loginButton.disabled = false;
  }
});

function renderTickets(tickets) {
  for (const ticket of tickets) {
    const item = document.createElement("li");
    const title = document.createElement("h3");
    title.textContent = ticket.ticket_id;
    const status = document.createElement("span");
    status.className = "ticket-status";
    status.textContent = ticket.status.replaceAll("_", " ");
    const heading = document.createElement("header");
    heading.append(title, status);
    item.append(heading);

    const summary = document.createElement("p");
    summary.textContent = ticket.summary;
    item.append(summary);
    if (ticket.order_id) {
      const order = document.createElement("p");
      order.textContent = `Order ${ticket.order_id}`;
      item.append(order);
    }
    if (ticket.staff_reply) {
      const reply = document.createElement("p");
      reply.className = "message-text";
      reply.textContent = `Staff reply: ${ticket.staff_reply}`;
      item.append(reply);
    }
    ticketList.append(item);
  }
}

document.querySelector("#show-chat").addEventListener("click", showChat);
document.querySelector("#show-tickets").addEventListener("click", async () => {
  const currentSession = session;
  if (!currentSession) return;
  const load = Symbol();
  ticketLoad = load;
  chatView.hidden = true;
  ticketsView.hidden = false;
  ticketList.replaceChildren();
  showError(ticketsError);
  ticketsStatus.textContent = "Loading tickets…";
  ticketsStatus.hidden = false;
  document.querySelector("#tickets-title").focus();
  closeSupportOptions();
  try {
    const result = await request("/api/tickets", "Could not load your tickets. Please try again.", {
      auth: currentSession,
    });
    if (ticketLoad !== load || session !== currentSession) return;
    if (result.tickets.length) {
      ticketsStatus.hidden = true;
      renderTickets(result.tickets);
    } else {
      ticketsStatus.textContent = "You don’t have any tickets yet.";
    }
  } catch (error) {
    if (ticketLoad !== load || session !== currentSession) return;
    ticketsStatus.hidden = true;
    showError(ticketsError, error.message);
  }
});

const state = { groups: [], activeId: null, toastTimer: null, requestSequence: 0 };
const $ = (selector) => document.querySelector(selector);
const currency = (amount) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(amount || 0);
const initials = (name) => name.split(/\s+/).map((part) => part[0]).join("").slice(0, 2).toUpperCase();
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  return data;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("visible");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove("visible"), 2600);
}

function openModal(id) {
  const modal = document.getElementById(id);
  modal.classList.remove("hidden");
  const input = modal.querySelector("input");
  if (input) setTimeout(() => input.focus(), 50);
}

function closeModal(modal) {
  modal.classList.add("hidden");
  const form = modal.querySelector("form");
  if (form) form.reset();
  const error = modal.querySelector(".form-error");
  if (error) error.textContent = "";
}

function activeGroup() {
  return state.groups.find((group) => group.id === state.activeId) || null;
}

function renderGroups() {
  $("#group-nav").innerHTML = state.groups.map((group) => `
    <button class="group-link ${group.id === state.activeId ? "selected" : ""}" type="button" data-group="${group.id}">
      <span class="group-glyph">◌</span><span>${escapeHtml(group.name)}</span>
    </button>`).join("");
  document.querySelectorAll(".group-link").forEach((button) => {
    button.addEventListener("click", () => selectGroup(Number(button.dataset.group)));
  });
}

function render() {
  renderGroups();
  const group = activeGroup();
  const empty = state.groups.length === 0;
  $("#empty-state").classList.toggle("hidden", !empty);
  $("#dashboard").classList.toggle("hidden", empty);
  $("#breadcrumb-group").textContent = group ? group.name : "Overview";

  if (empty) {
    $("#page-title").innerHTML = 'Shared, not complicated<span class="title-period">.</span>';
    $("#page-subtitle").textContent = "A little clarity goes a long way. Pick a group to get started.";
    return;
  }

  $("#page-title").innerHTML = `${escapeHtml(group.name)}<span class="title-period">.</span>`;
  $("#page-subtitle").textContent = "A little clarity goes a long way. Here's where things stand.";
  $("#total-spent").textContent = currency(group.total_spent);
  $("#expense-count").textContent = `Across ${group.expenses.length} ${group.expenses.length === 1 ? "expense" : "expenses"}`;
  $("#member-count").textContent = `${group.members.length} ${group.members.length === 1 ? "person" : "people"}`;
  $("#member-stack").innerHTML = group.members.slice(0, 5).map((member) =>
    `<span class="mini-avatar" title="${escapeHtml(member.name)}">${escapeHtml(initials(member.name))}</span>`
  ).join("") + (group.members.length > 5 ? `<span class="mini-more">+${group.members.length - 5} more</span>` : "");
  $("#settlement-count").textContent = group.settlements.length
    ? `${group.settlements.length} ${group.settlements.length === 1 ? "payment" : "payments"}`
    : "All even";
  $("#settlement-note").textContent = group.settlements.length
    ? "A few quick payments and you're square"
    : "Everyone's squared away";
  renderExpenses(group);
  renderBalances(group);
  renderSettlements(group);
}

function renderExpenses(group) {
  const list = $("#expense-list");
  if (!group.expenses.length) {
    list.innerHTML = `<div class="empty-list">Nothing here yet. <button type="button" data-add-expense> Add the first expense →</button></div>`;
  } else {
    list.innerHTML = group.expenses.map((expense) => {
      const description = expense.description.toLowerCase();
      const iconClass = /hotel|stay|airbnb|room|lodging/.test(description) ? "icon-stay"
        : /taxi|uber|train|flight|bus|fuel|transport/.test(description) ? "icon-transport"
          : /dinner|lunch|food|coffee|restaurant|grocer|brunch/.test(description) ? "icon-food" : "";
      const icon = iconClass === "icon-stay" ? "⌂" : iconClass === "icon-transport" ? "↗" : iconClass === "icon-food" ? "♨" : "◈";
      const share = expense.shares.length ? currency(expense.shares[0].amount) : currency(expense.amount);
      return `<article class="expense-row">
        <div class="expense-icon ${iconClass}">${icon}</div>
        <div><div class="expense-description">${escapeHtml(expense.description)}</div>
          <div class="expense-meta">${escapeHtml(expense.paid_by)} paid · ${escapeHtml(expense.created_at.slice(0, 10))}</div></div>
        <div class="expense-amount">${currency(expense.amount)}<span class="expense-share">${share} / person</span></div>
      </article>`;
    }).join("");
  }
  list.querySelectorAll("[data-add-expense]").forEach((button) => button.addEventListener("click", () => openExpenseModal(group)));
}

function renderBalances(group) {
  const list = $("#balance-list");
  if (!group.members.length) {
    list.innerHTML = `<div class="empty-list">Add a person to start your group.</div>`;
    return;
  }
  list.innerHTML = group.balances.map((balance, index) => {
    const amount = Math.abs(balance.amount);
    const cls = balance.amount > 0.004 ? "positive" : balance.amount < -0.004 ? "negative" : "neutral";
    const label = balance.amount > 0.004 ? "gets back" : balance.amount < -0.004 ? "owes" : "all settled";
    return `<div class="balance-row">
      <span class="mini-avatar">${escapeHtml(initials(balance.member))}</span>
      <span class="balance-person">${escapeHtml(balance.member)}</span>
      <span class="balance-amount ${cls}">${amount < 0.005 ? "—" : currency(amount)}<span class="balance-hint">${label}</span></span>
    </div>`;
  }).join("") + `<button class="add-person-link" type="button" data-add-member>+ Add a person</button>`;
  list.querySelector("[data-add-member]").addEventListener("click", () => openModal("member-modal"));
}

function renderSettlements(group) {
  const list = $("#settlement-list");
  if (!group.settlements.length) {
    list.innerHTML = `<div class="settlement-row"><span>Everyone is all settled up ✨</span></div>`;
    return;
  }
  list.innerHTML = group.settlements.map((settlement) => `
    <div class="settlement-row"><span>${escapeHtml(settlement.from)} <span aria-hidden="true">→</span> ${escapeHtml(settlement.to)}</span>
      <strong>${currency(settlement.amount)}</strong></div>`).join("");
}

function openExpenseModal(group) {
  if (!group.members.length) {
    showToast("Add at least one person before logging an expense.");
    openModal("member-modal");
    return;
  }
  $("#expense-payer").innerHTML = group.members.map((member) =>
    `<option value="${member.id}">${escapeHtml(member.name)}</option>`
  ).join("");
  $("#split-note-text").textContent = `Split equally between ${group.members.length} ${group.members.length === 1 ? "person" : "people"}`;
  openModal("expense-modal");
}

async function loadGroups(preferredId = state.activeId) {
  const sequence = ++state.requestSequence;
  try {
    const result = await request("/api/groups");
    if (sequence !== state.requestSequence) return;
    state.groups = result.groups;
    if (preferredId && state.groups.some((group) => group.id === preferredId)) {
      state.activeId = preferredId;
    } else {
      state.activeId = state.groups[0]?.id ?? null;
    }
    render();
  } catch (error) {
    showToast(error.message);
  }
}

async function selectGroup(id) {
  state.activeId = id;
  render();
  try {
    const group = await request(`/api/groups/${id}`);
    const index = state.groups.findIndex((item) => item.id === id);
    if (index >= 0) state.groups[index] = group;
    render();
  } catch (error) {
    showToast(error.message);
  }
}

$("#new-group-open").addEventListener("click", () => openModal("group-modal"));
$("#new-group-button").addEventListener("click", () => openModal("group-modal"));
$("#empty-create-button").addEventListener("click", () => openModal("group-modal"));
$("#add-expense-button").addEventListener("click", () => {
  const group = activeGroup();
  if (group) openExpenseModal(group);
});
document.querySelectorAll("[data-close-modal]").forEach((button) => {
  button.addEventListener("click", () => closeModal(button.closest(".modal-backdrop")));
});
document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
  backdrop.addEventListener("click", (event) => {
    if (event.target === backdrop) closeModal(backdrop);
  });
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") document.querySelectorAll(".modal-backdrop:not(.hidden)").forEach(closeModal);
});

$("#group-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = $("#group-error");
  error.textContent = "";
  try {
    const group = await request("/api/groups", {
      method: "POST",
      body: JSON.stringify({ name: $("#group-name").value }),
    });
    closeModal($("#group-modal"));
    await loadGroups(group.id);
    showToast("Your new group is ready.");
    openModal("member-modal");
  } catch (exception) {
    error.textContent = exception.message;
  }
});

$("#member-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const group = activeGroup();
  if (!group) return;
  const error = $("#member-error");
  error.textContent = "";
  try {
    const updated = await request(`/api/groups/${group.id}/members`, {
      method: "POST",
      body: JSON.stringify({ name: $("#member-name").value }),
    });
    closeModal($("#member-modal"));
    state.groups = state.groups.map((item) => item.id === updated.id ? updated : item);
    render();
    showToast("Added to the group.");
  } catch (exception) {
    error.textContent = exception.message;
  }
});

$("#expense-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const group = activeGroup();
  if (!group) return;
  const error = $("#expense-error");
  error.textContent = "";
  try {
    const updated = await request(`/api/groups/${group.id}/expenses`, {
      method: "POST",
      body: JSON.stringify({
        description: $("#expense-description").value,
        amount: $("#expense-amount").value,
        paid_by: $("#expense-payer").value,
      }),
    });
    closeModal($("#expense-modal"));
    state.groups = state.groups.map((item) => item.id === updated.id ? updated : item);
    render();
    showToast("Expense added and split evenly.");
  } catch (exception) {
    error.textContent = exception.message;
  }
});

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "e") {
    const group = activeGroup();
    if (group) {
      event.preventDefault();
      openExpenseModal(group);
    }
  }
});

loadGroups();
setInterval(() => loadGroups(), 5000);

"use strict";

const $ = id => document.getElementById(id);
const emptyState = () => ({groups: [], files: [], folders: [], invitations: []});
let state = emptyState();
let currentUser = null;
let updates = null;
let authMode = "login";
let currentPage = "home";
let modalAction = null;
let modalTrigger;
let toastTimer;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

function notify(message) {
  $("toast").textContent = message;
  $("toast").classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.add("hidden"), 4500);
}

function notice(id, text = "", success = false) {
  $(id).textContent = text;
  $(id).className = text ? "notice " + (success ? "good" : "bad") : "hidden";
}

async function api(path, options = {}) {
  const response = await fetch(path, options);
  if (response.ok) return response;
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && currentUser) signedOut("Session expired. Sign in again.");
  const message = Array.isArray(data.detail)
    ? data.detail.map(issue => issue.msg).join(" ")
    : data.detail;
  throw new Error(message || `Request failed (${response.status}).`);
}

async function json(path, method = "GET", data) {
  const options = data === undefined ? {method} : {
    method, headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  };
  return (await api(path, options)).json();
}

function setAuthMode(mode) {
  authMode = mode;
  const signup = mode === "signup";
  $("loginTab").classList.toggle("active", !signup);
  $("signupTab").classList.toggle("active", signup);
  $("usernameField").classList.toggle("hidden", !signup);
  $("authUsername").required = signup;
  $("authPassword").autocomplete = signup ? "new-password" : "current-password";
  $("authPassword").minLength = signup ? 8 : 1;
  $("authTitle").textContent = signup ? "Create your account" : "Welcome back";
  $("authIntro").textContent = signup ? "Create an account to start sharing files." : "Sign in to access your workspace.";
  $("authSubmit").textContent = signup ? "Create account" : "Sign in";
  notice("authMessage");
}

function signedOut(message = "") {
  updates?.close();
  updates = null;
  currentUser = null;
  state = emptyState();
  closeModal();
  $("authPassword").value = "";
  $("searchInput").value = "";
  $("fileGroupFilter").replaceChildren(new Option("Personal", "personal"));
  $("folderFilter").replaceChildren(new Option("Root folder", ""));
  renderInvitations();
  $("nodeStatus").textContent = "Check replica availability.";
  $("statFiles").textContent = "—";
  $("statGroups").textContent = "—";
  $("statInvites").textContent = "—";
  notice("inviteMessage");
  renderGroups();
  renderFiles();
  $("appView").classList.add("hidden");
  $("authView").classList.remove("hidden");
  setAuthMode("login");
  notice("authMessage", message);
}

function showPage(page) {
  currentPage = page;
  document.querySelectorAll(".page").forEach(el => el.classList.toggle("hidden", el.id !== "page-" + page));
  document.querySelectorAll(".nav[data-page]").forEach(el => {
    const active = el.dataset.page === page;
    el.classList.toggle("active", active);
    if (active) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  });
  renderFiles();
}



async function showWorkspace() {
  currentUser = await json("/auth/me");
  $("authPassword").value = "";
  $("userEmail").textContent = currentUser.email;
  $("avatar").textContent = currentUser.username.charAt(0).toUpperCase();
  $("authView").classList.add("hidden");
  $("appView").classList.remove("hidden");
  showPage("home");
  updates?.close();
  const connection = new EventSource("/events");
  updates = connection;
  connection.addEventListener("workspace", event => {
    if (connection === updates) renderSnapshot(JSON.parse(event.data));
  });
  connection.addEventListener("expired", () => signedOut("Session expired. Sign in again."));
  connection.onerror = async () => {
    if (connection !== updates) return;
    try {
      await json("/auth/me");
    } catch (error) {
      if (currentUser) notify("Live updates are reconnecting.");
    }
  };
  await refreshData();
}

$("loginTab").onclick = () => setAuthMode("login");
$("signupTab").onclick = () => setAuthMode("signup");
$("authForm").onsubmit = async event => {
  event.preventDefault();
  $("authSubmit").disabled = true;
  notice("authMessage");
  const email = $("authEmail").value.trim();
  const password = $("authPassword").value;
  try {
    if (authMode === "signup") {
      await json("/signup", "POST", {email, password, username: $("authUsername").value.trim()});
      setAuthMode("login");
    }
    await json("/login", "POST", {email, password});
    await showWorkspace();
  } catch (error) {
    notice("authMessage", error.message);
  } finally {
    $("authSubmit").disabled = false;
  }
};

$("logoutBtn").onclick = async () => {
  $("logoutBtn").disabled = true;
  try {
    await json("/logout", "POST");
    
    signedOut();
  } catch (error) {
    notify(error.message);
  } finally {
    $("logoutBtn").disabled = false;
  }
};

function groupName(id) {
  return id === null ? "Personal" : state.groups.find(group => group.id === id)?.name || "Group";
}

function replaceOptions(select, items, previous) {
  select.replaceChildren(...items.map(([value, label]) => new Option(label, value)));
  if (items.some(([value]) => String(value) === previous)) select.value = previous;
}

function folderLabel(id) {
  const folder = state.folders.find(item => item.id === id);
  if (!folder) return "";
  return folder.parent_id ? folderLabel(folder.parent_id) + " / " + folder.name : folder.name;
}

function selectedGroup() {
  const value = $("fileGroupFilter").value;
  return value === "personal" || !value ? null : Number(value);
}

function selectedFolder() {
  const value = $("folderFilter").value;
  return value ? Number(value) : null;
}

function renderFolders(previous = $("folderFilter").value) {
  const folders = state.folders.filter(folder => folder.group_id === selectedGroup());
  replaceOptions($("folderFilter"), [["", "Root folder"], ...folders.map(folder => [
    folder.id, folderLabel(folder.id)
  ])], previous);
}

function renderSnapshot(next) {
  if (!currentUser) return;
  state = next;
  replaceOptions($("fileGroupFilter"), [["personal", "Personal"], ...state.groups.map(group => [
    group.id, group.name
  ])], $("fileGroupFilter").value);
  renderFolders();
  renderGroups();
  renderFiles();
  $("statFiles").textContent = state.files.length;
  $("statGroups").textContent = state.groups.length;
  $("statInvites").textContent = state.invitations.length;
 renderInvitations();
}
function renderInvitations() {
    const count = state.invitations.length;

    $("notificationCount").textContent = count;

    $("notificationCount").classList.toggle(
        "hidden", count === 0
    );

    $("invitationsEmpty").classList.toggle(
        "hidden", count > 0
    );

    $("pendingInvites").replaceChildren(
        ...state.invitations.map(invite => {

            const element = document.createElement("li");

            element.className = "invitation-card";

            element.innerHTML = `
                <h3>${escapeHtml(invite.group_name)}</h3>

                <p>You have received a group invitation.</p>

                <div class="invitation-actions">

                    <button class="btn btn-primary"
                            data-invitation-id="${invite.id}"
                            data-invitation-action="accept">
                        ✓ Accept
                    </button>

                    <button class="btn btn-danger"
                            data-invitation-id="${invite.id}"
                            data-invitation-action="decline">
                        ✕ Decline
                    </button>

                </div>
            `;

            return element;
        })
    );
}
async function refreshData() {
  const user = currentUser;
  if (!user) return;
  try {
    const data = await json("/workspace");
    if (user === currentUser) renderSnapshot(data);
  } catch (error) {
    if (currentUser) notify(error.message);
  }
}

function renderGroups() {
  const grid = $("groupsGrid");
  grid.innerHTML = state.groups.map(group => `
    <article class="card group-card">
      <div class="group-top"><span class="group-icon">♧</span><span class="badge">${group.role === "admin" ? "Admin" : "Member"}</span></div>
      <h3>${escapeHtml(group.name)}</h3>
      <div class="group-actions">
        <button class="btn btn-light btn-small" data-open-group="${group.id}">Open files</button>
        ${group.role === "admin" ? `<button class="btn btn-light btn-small" data-invite="${group.id}">＋ Invite</button>` : ""}
      </div>
    </article>`).join("");
  $("groupsEmpty").classList.toggle("hidden", state.groups.length > 0);
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const index = Math.min(3, Math.floor(Math.log(bytes) / Math.log(1024)));
  return `${(bytes / 1024 ** index).toFixed(1)} ${["B", "KB", "MB", "GB"][index]}`;
}

function renderTable(id, emptyId, list) {
  $(id).innerHTML = list.map(file => `
    <tr>
      <td><div class="file-name"><span class="file-icon" aria-hidden="true">▤</span>
      <span>${escapeHtml(file.filename)}<span class="file-meta">${escapeHtml(folderLabel(file.folder_id))}</span></span></div></td>
      <td><span class="badge">${escapeHtml(groupName(file.group_id))}</span></td>
      <td>${formatSize(file.file_size)}</td>
      <td>${escapeHtml(new Date(file.uploaded_at).toLocaleDateString())}</td>
      <td><div class="file-actions">
        <button class="btn btn-light btn-small" data-file-action="download" data-file="${file.id}">Download</button>
        <button class="btn btn-light btn-small" data-file-action="integrity" data-file="${file.id}">Verify</button>
        ${file.can_delete ? `<button class="btn btn-light btn-small" data-file-action="delete" data-file="${file.id}">Delete</button>` : ""}
      </div></td>
    </tr>`).join("");
  $(emptyId).classList.toggle("hidden", list.length > 0);
}

function renderFiles() {
  const query = $("searchInput").value.trim().toLowerCase();
  const matches = state.files.filter(file => (
    file.filename + " " + groupName(file.group_id) + " " + folderLabel(file.folder_id)
  ).toLowerCase().includes(query));
  const scoped = matches.filter(file => file.group_id === selectedGroup() && file.folder_id === selectedFolder());
  renderTable("filesBody", "filesEmpty", query ? matches : scoped);
  renderTable("sharedBody", "sharedEmpty", matches.filter(file =>
    file.group_id !== null && file.uploaded_by !== currentUser?.id
  ));
  renderTable("recentBody", "recentEmpty", matches.slice(0, 5));
}

function openModal(title, description, fields, label, action) {
  modalTrigger = document.activeElement;
  $("modalTitle").textContent = title;
  $("modalDescription").textContent = description;
  $("modalFields").innerHTML = fields;
  $("modalSubmit").textContent = label;
  notice("modalMessage");
  modalAction = action;
  $("modalBackdrop").classList.remove("hidden");
  ($("modalFields").querySelector("input, select") || $("modalCancel")).focus();
}

function closeModal() {
  $("modalBackdrop").classList.add("hidden");
  modalAction = null;
  modalTrigger?.focus();
  modalTrigger = null;
}

function nameFields(label) {
  return `<div class="field"><label for="newName">${label}</label><input id="newName" required maxlength="150"></div>`;
}

function createGroup() {
  openModal("Create a group", "Invite teammates to share files in this workspace.",
    nameFields("Group name"), "Create group", async () => {
      await json("/groups", "POST", {name: $("newName").value});
      showPage("groups");
      notify("Group created.");
    });
}

function invite(groupId) {
  const groups = state.groups.filter(group => group.role === "admin");
  if (!groups.length) {
    notify("Create a group to invite teammates.");
    return;
  }
  const options = groups.map(group => `<option value="${group.id}" ${groupId === group.id ? "selected" : ""}>${escapeHtml(group.name)}</option>`).join("");
  openModal("Invite a member", "Enter the email address of a registered EdgeSync user.",
    `<div class="field"><label for="inviteGroup">Group</label><select id="inviteGroup">${options}</select></div>
    <div class="field"><label for="inviteEmail">Email address</label><input id="inviteEmail" type="email" required></div>`,
    "Send invitation", async () => {
      const result = await json("/groups/invite", "POST", {
        group_id: Number($("inviteGroup").value), invited_email: $("inviteEmail").value.trim()
      });
     notify("Invitation sent successfully.");
    });
}

$("modalForm").onsubmit = async event => {
  event.preventDefault();
  const action = modalAction;
  if (!action) return;
  $("modalSubmit").disabled = true;
  try {
    await action();
    if (modalAction === action) closeModal();
    await refreshData();
  } catch (error) {
    if (modalAction === action) notice("modalMessage", error.message);
  } finally {
    $("modalSubmit").disabled = false;
  }
};

$("modalCancel").onclick = closeModal;
$("modalBackdrop").onclick = event => {
  if (event.target === $("modalBackdrop")) closeModal();
};
document.addEventListener("keydown", event => {
  if (!modalAction) return;
  if (event.key === "Escape") closeModal();
  if (event.key === "Tab") {
    const focusable = [...$("modalForm").querySelectorAll("input, select, button:not(:disabled)")];
    const first = focusable[0], last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }
});

async function fileAction(button) {
  const file = state.files.find(item => item.id === Number(button.dataset.file));
  if (!file) return;
  const base = "/files/" + file.id;
  const type = button.dataset.fileAction;
  button.disabled = true;
  try {
    if (type === "download") {
      const response = await api(base + "/download");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } else if (type === "integrity") {
      const info = await json(base + "/integrity");
      openModal("File integrity", file.filename, "<ul>" + Object.entries(info.nodes).map(([node, status]) =>
        `<li>${escapeHtml(node)} · ${escapeHtml(status.replaceAll("_", " ").toLowerCase())}</li>`).join("") + "</ul>",
        "Done", async () => {});
    } else if (type === "delete") {
      openModal("Delete file?", file.filename, "", "Delete file", async () => {
        const result = await json(base, "DELETE");
        notify(result.cleanup_pending ? "File deleted. Offline replicas will be cleared when they reconnect." : "File deleted.");
      });
    }
  } catch (error) {
    notify(error.message);
  } finally {
    button.disabled = false;
  }
}

document.addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.page || button.dataset.goto) showPage(button.dataset.page || button.dataset.goto);
  if (button.dataset.fileAction) void fileAction(button);
  if (button.dataset.invite) invite(Number(button.dataset.invite));
  if (button.dataset.openGroup) {
    $("fileGroupFilter").value = button.dataset.openGroup;
    renderFolders("");
    showPage("files");
  }
});
$("notificationBtn").onclick = () => {
  showPage("invitations");
};
$("createGroupBtn").onclick = createGroup;
$("quickGroup").onclick = createGroup;
$("quickInvite").onclick = () => invite();
$("newFolderBtn").onclick = () => {
  const group_id = selectedGroup(), parent_id = selectedFolder();
  openModal("Create a folder", groupName(group_id), nameFields("Folder name"), "Create folder", async () => {
    await json("/folders", "POST", {name: $("newName").value, group_id, parent_id});
    notify("Folder created.");
  });
};

function pickFile() {
  showPage("files");
  $("hiddenFileInput").click();
}

$("quickUploadBtn").onclick = pickFile;
$("quickUploadCard").onclick = pickFile;
$("filesUploadBtn").onclick = pickFile;
$("hiddenFileInput").onchange = async () => {
  const file = $("hiddenFileInput").files[0];
  if (!file) return;
  const body = new FormData();
  body.append("file", file);
  const group = selectedGroup(), folder = selectedFolder();
  if (group !== null) body.append("group_id", group);
  if (folder !== null) body.append("folder_id", folder);
  $("hiddenFileInput").value = "";
  $("filesUploadBtn").disabled = true;
  try {
    notify("Uploading " + file.name + "…");
    const result = await (await api("/upload-file", {method: "POST", body})).json();
    const count = Object.values(result.replication_status).filter(value => value === "REPLICATED").length;
    notify(`Upload complete · ${count} of 3 copies verified`);
    await refreshData();
  } catch (error) {
    notify(error.message);
  } finally {
    $("filesUploadBtn").disabled = false;
  }
};


  $("pendingInvites").onclick = async event => {

    const button = event.target.closest(
        "button[data-invitation-action]"
    );

    if (!button || !currentUser) return;

    const user = currentUser;
    const id = Number(button.dataset.invitationId);
    const action = button.dataset.invitationAction;

    if (!["accept", "decline"].includes(action)) return;

    const buttons = button.closest(
        ".invitation-actions"
    ).querySelectorAll("button");

    buttons.forEach(btn => btn.disabled = true);

    try {

        await json(
            `/groups/invitations/${id}/${action}`,
            "POST"
        );

        if (user !== currentUser) return;

        const message = action === "accept"
            ? "Invitation accepted successfully."
            : "Invitation declined successfully.";

        notice("inviteMessage", message, true);

        notify(message);

        await refreshData();

    } catch (error) {

        if (user === currentUser) {
            notice("inviteMessage", error.message);
        }

    } finally {

        buttons.forEach(btn => btn.disabled = false);

    }
};

$("fileGroupFilter").onchange = () => {
  renderFolders("");
  renderFiles();
};
$("folderFilter").onchange = renderFiles;
$("refreshFilesBtn").onclick = refreshData;
$("checkNodesBtn").onclick = async () => {
  try {
    const result = await json("/check-nodes");
    $("nodeStatus").textContent = Object.entries(result.nodes).map(([node, info]) =>
      `Node ${node.at(-1)} ${info.status === "UP" ? "online" : "offline"}`
    ).join(" · ");
  } catch (error) {
    notify(error.message);
  }
};
$("searchInput").oninput = () => {
  if (currentPage !== "files" && currentPage !== "shared") showPage("files");
  else renderFiles();
};

// Old dashboard versions stored credentials and group lists in local storage.
localStorage.removeItem("edgesync_access_token");
localStorage.removeItem("edgesync_groups");
showWorkspace().catch(() => {});

// Document Continuity Assistant — frontend tanpa build step.
// Semua data berasal dari API backend; tidak ada data tiruan.
(function () {
  "use strict";

  const F = window.DCAFormat;
  const $ = (id) => document.getElementById(id);

  const state = {
    identity: null,
    chat: [],
    organizationId: null,
    periods: [],
    divisions: [],
    programs: [],
    // Nama untuk semua periode/divisi/program organisasi (untuk katalog).
    names: { period: new Map(), division: new Map(), program: new Map() },
    catalogLoadedFor: null,
    asking: false,
    uploading: false,
    // Konten hasil unggahan terakhir (untuk tombol "Review teks ini").
    lastUploadedContentId: null,
    review: { detail: null, interview: null, busy: false },
    checklist: null,
    pendingExclusion: null,
    files: [],
    folders: [],
    // Folder yang sedang dibuka di halaman Dokumen: "root" atau id folder.
    folderFilter: "root",
    // Folder untuk membatasi pencarian chatbot ("" = semua dokumen).
    askFolder: "",
    moveDocumentId: null,
    renameDocumentId: null,
    deleteDocumentId: null,
    folderEditing: null,
  };

  // ---------- API ----------

  function errorDetail(body, status) {
    if (body && typeof body.detail === "string") return body.detail;
    if (body && Array.isArray(body.detail)) {
      return body.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    }
    return `Permintaan gagal (HTTP ${status}).`;
  }

  async function api(path, options = {}) {
    // FormData menentukan Content-Type (multipart) sendiri.
    const headers = options.body instanceof FormData
      ? { Accept: "application/json" }
      : { "Content-Type": "application/json", Accept: "application/json" };
    const response = await fetch(path, { headers, ...options });
    let body = null;
    try {
      body = await response.json();
    } catch (_) {
      body = null;
    }
    if (!response.ok) {
      const error = new Error(errorDetail(body, response.status));
      error.status = response.status;
      throw error;
    }
    return body;
  }

  // Mengirim berkas sebagai versi baru. Jika server memakai Supabase
  // Storage, berkas dikirim langsung ke Supabase lalu server memprosesnya;
  // jika tidak, berkas dikirim ke server seperti biasa.
  async function sendFile(documentId, file) {
    const ticket = await api(`/documents/${documentId}/versions/upload-url`, {
      method: "POST",
      body: JSON.stringify({ filename: file.name, size: file.size }),
    });
    if (!ticket.direct) {
      const form = new FormData();
      form.append("file", file);
      return api(`/documents/${documentId}/versions/upload`, { method: "POST", body: form });
    }
    const put = await fetch(ticket.upload_url, {
      method: "PUT",
      headers: { "Content-Type": file.type || "application/octet-stream" },
      body: file,
    });
    if (!put.ok) {
      const error = new Error("Berkas gagal dikirim ke penyimpanan. Periksa koneksi lalu coba lagi.");
      error.status = put.status;
      throw error;
    }
    return api(`/documents/${documentId}/versions/upload-complete`, {
      method: "POST",
      body: JSON.stringify({ filename: file.name, upload_key: ticket.upload_key }),
    });
  }

  function query(params) {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== "") search.set(key, value);
    });
    const text = search.toString();
    return text ? `?${text}` : "";
  }

  // ---------- util tampilan ----------

  function showGlobal(message) {
    const box = $("global-message");
    box.textContent = message || "";
    box.hidden = !message;
  }

  function status(el, html, kind) {
    el.innerHTML = html ? `<div class="notice ${kind ? `notice-${kind}` : ""}">${html}</div>` : "";
  }

  function fillSelect(select, items, emptyLabel, selected) {
    select.innerHTML =
      `<option value="">${F.escapeHtml(emptyLabel)}</option>` +
      items
        .map((item) => `<option value="${item.id}">${F.escapeHtml(item.name)}</option>`)
        .join("");
    select.value = items.some((item) => String(item.id) === String(selected)) ? String(selected) : "";
  }

  function selectedId(select) {
    return select.value ? Number(select.value) : null;
  }

  function context() {
    return {
      period_id: selectedId($("period-select")),
      division_id: selectedId($("division-select")),
      program_id: selectedId($("program-select")),
    };
  }

  function remember(key, value) {
    try {
      localStorage.setItem(key, String(value));
    } catch (_) {
      /* penyimpanan lokal opsional */
    }
  }

  function recall(key) {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  // ---------- organisasi & konteks ----------

  async function loadOrganizations() {
    const organizations = await api("/organizations/");
    const select = $("org-select");

    if (!organizations.length) {
      select.innerHTML = `<option value="">Belum ada organisasi</option>`;
      select.disabled = true;
      showGlobal("Belum ada organisasi. Tambahkan organisasi dan dokumen melalui API (/docs).");
      return;
    }

    select.innerHTML = organizations
      .map((org) => `<option value="${org.id}">${F.escapeHtml(org.name)}</option>`)
      .join("");

    const saved = recall("dca.organizationId");
    if (saved && organizations.some((org) => String(org.id) === saved)) select.value = saved;

    await selectOrganization(Number(select.value));
  }

  async function selectOrganization(organizationId) {
    state.organizationId = organizationId;
    state.catalogLoadedFor = null;
    state.folderFilter = "root";
    state.askFolder = "";
    remember("dca.organizationId", organizationId);
    clearChat();

    const scope = query({ organization_id: organizationId });
    const [periods, divisions, programs] = await Promise.all([
      api(`/periods/${scope}`),
      api(`/divisions/${scope}`),
      api(`/programs/${scope}`),
    ]);

    state.names.period = new Map(periods.map((p) => [p.id, p.name]));
    state.names.division = new Map(divisions.map((d) => [d.id, d.name]));
    state.names.program = new Map(programs.map((p) => [p.id, p.name]));
    state.periods = periods;
    state.divisions = divisions;
    state.programs = programs;

    fillSelect($("period-select"), periods, "Tidak diisi", null);
    refreshDependentSelects();
    await loadFolders();

    if (docsVisible()) loadDocsView();
    closeReview(true);
    refreshReviewCount();
    if (!$("view-review").hidden) loadReviewQueue();
  }

  // Divisi bergantung pada periode; program pada periode dan divisi.
  function refreshDependentSelects() {
    const periodId = selectedId($("period-select"));
    const divisionSelect = $("division-select");
    const programSelect = $("program-select");

    const divisions = state.divisions.filter((d) => periodId === null || d.period_id === periodId);
    fillSelect(divisionSelect, divisions, "Tidak diisi", divisionSelect.value);

    const divisionId = selectedId(divisionSelect);
    const programs = state.programs.filter(
      (p) =>
        (periodId === null || p.period_id === periodId) &&
        (divisionId === null || p.division_id === divisionId)
    );
    fillSelect(programSelect, programs, "Tidak diisi", programSelect.value);
  }

  function onContextChange() {
    refreshDependentSelects();
    updateUploadContext();
  }

  // ---------- tanya (chat) ----------

  function contextSummary(filters) {
    const parts = [];
    if (filters.period_id) parts.push(`periode ${state.names.period.get(filters.period_id) || filters.period_id}`);
    if (filters.division_id) parts.push(`divisi ${state.names.division.get(filters.division_id) || filters.division_id}`);
    if (filters.program_id) parts.push(`program ${state.names.program.get(filters.program_id) || filters.program_id}`);
    return parts.length ? parts.join(" · ") : "semua dokumen";
  }

  function clearChat() {
    $("chat-log").querySelectorAll(".msg").forEach((node) => node.remove());
    $("chat-empty").hidden = false;
  }

  // ---------- identitas peserta & riwayat chat ----------
  // Peserta mengetik nama panggilan yang sama dengan di formulir UAT; sistem
  // mencari kode pesertanya. Riwayat chat disimpan di perangkat ini per peserta.

  const CHAT_LIMIT = 40;        // pesan per percakapan
  const CONVERSATION_LIMIT = 30; // percakapan yang disimpan per peserta

  // Riwayat disimpan per peserta di perangkat ini sebagai beberapa percakapan,
  // seperti daftar riwayat di aplikasi chat: { current, list: [{id, title, updated, entries}] }.
  function chatKey() {
    const who = state.identity && (state.identity.code || state.identity.nickname);
    return who ? `dca.chats.${who.toLowerCase()}` : null;
  }

  function newConversationId() {
    return `c${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  }

  function loadStore() {
    const key = chatKey();
    let store = null;
    try {
      store = JSON.parse((key && localStorage.getItem(key)) || "null");
    } catch (_) {
      store = null;
    }
    if (!store || !Array.isArray(store.list)) {
      store = { current: null, list: [] };
      // Riwayat lama (satu percakapan) dipindahkan menjadi percakapan pertama.
      const who = state.identity && (state.identity.code || state.identity.nickname);
      try {
        const old = JSON.parse((who && localStorage.getItem(`dca.chat.${who.toLowerCase()}`)) || "[]");
        if (Array.isArray(old) && old.length) {
          const id = newConversationId();
          store.list.push({ id, title: titleOf(old), updated: Date.now(), entries: old });
          store.current = id;
        }
      } catch (_) { /* abaikan */ }
    }
    return store;
  }

  function writeStore(store) {
    const key = chatKey();
    if (!key) return;
    store.list = store.list
      .filter((c) => c.entries.length || c.id === store.current)
      .sort((x, y) => y.updated - x.updated)
      .slice(0, CONVERSATION_LIMIT);
    try {
      localStorage.setItem(key, JSON.stringify(store));
    } catch (_) {
      /* penyimpanan penuh: riwayat tidak disimpan */
    }
  }

  function titleOf(entries) {
    const first = entries.find((e) => e.kind === "user");
    const text = first ? first.text.replace(/\s+/g, " ").trim() : "Percakapan baru";
    return text.length > 48 ? `${text.slice(0, 47)}…` : text;
  }

  function saveChat() {
    if (!chatKey()) return;
    const store = loadStore();
    if (!store.current) store.current = state.conversationId || newConversationId();
    let convo = store.list.find((c) => c.id === store.current);
    if (!convo) {
      convo = { id: store.current, title: "", updated: Date.now(), entries: [] };
      store.list.push(convo);
    }
    convo.entries = state.chat.slice(-CHAT_LIMIT);
    convo.title = titleOf(convo.entries);
    if (convo.entries.length) convo.updated = Date.now();
    state.conversationId = store.current;
    writeStore(store);
    renderHistory(store);
  }

  function showConversation(entries) {
    clearChat();
    state.chat = [];
    entries.forEach((entry) => {
      if (entry.kind === "user") addMessage("user", userHtml(entry.text, entry.folder), false);
      else if (entry.kind === "bot" && entry.data) addMessage("bot", renderAnswer(entry.data), false);
      else return;
      state.chat.push(entry);
    });
  }

  function restoreChat() {
    const store = loadStore();
    const convo = store.list.find((c) => c.id === store.current);
    state.conversationId = store.current;
    showConversation(convo ? convo.entries : []);
    renderHistory(store);
  }

  function openConversation(id) {
    const store = loadStore();
    const convo = store.list.find((c) => c.id === id);
    if (!convo) return;
    store.current = id;
    state.conversationId = id;
    writeStore(store);
    showConversation(convo.entries);
    renderHistory(store);
    showTab("ask");
  }

  function startNewChat() {
    const store = loadStore();
    store.current = newConversationId();
    state.conversationId = store.current;
    writeStore(store);
    clearChat();
    state.chat = [];
    renderHistory(store);
  }

  function renderHistory(store = loadStore()) {
    const box = $("chat-history");
    const items = store.list.filter((c) => c.entries.length);
    const open = recall("dca.historyOpen") !== "0";
    $("history-toggle").hidden = items.length === 0;
    $("history-toggle").setAttribute("aria-expanded", String(open));
    box.hidden = items.length === 0 || !open;
    box.innerHTML = `<ul>${items.map((c) => `
      <li><button type="button" class="history-item${c.id === store.current ? " active" : ""}"
        data-conversation="${F.escapeHtml(c.id)}" title="${F.escapeHtml(c.title)}">${F.escapeHtml(c.title)}</button></li>`).join("")}</ul>`;
  }

  function userHtml(text, folderName) {
    const scope = folderName ? `<span class="msg-scope">Dicari di folder ${F.escapeHtml(folderName)}</span>` : "";
    return F.escapeHtml(text).replace(/\n/g, "<br>") + scope;
  }

  async function setIdentity(identity) {
    state.identity = identity;
    remember("dca.nickname", identity.nickname);
    remember("dca.participant", identity.code || "");
    $("identity-name").textContent = identity.code ? `${identity.nickname} (${identity.code})` : identity.nickname;
    $("identity").hidden = false;
    // Formulir etik: data prototipe peserta UAT hanya memuat kode peserta.
    if (identity.code) $("reviewer-name").value = identity.code;
    else if (!$("reviewer-name").value.trim()) $("reviewer-name").value = identity.nickname;
    await enterWorkspace(identity);
    restoreChat();
  }

  // Setiap peserta UAT bekerja di salinan korpus FKD miliknya sendiri, sehingga
  // unggahan dan pemeriksaan peserta lain tidak terlihat. Tamu memakai korpus asli.
  async function enterWorkspace(identity) {
    let workspace;
    try {
      workspace = await api("/uat/workspaces", {
        method: "POST",
        body: JSON.stringify({ participant_code: identity.code || null }),
      });
    } catch (error) {
      // Server tanpa korpus UAT (pengembangan): tetap di organisasi yang ada.
      if (error.status === 404 || error.status === 409) return;
      throw error;
    }
    if (identity.code) {
      // Peserta hanya melihat ruang kerjanya sendiri di pilihan organisasi.
      const select = $("org-select");
      select.innerHTML = `<option value="${workspace.organization_id}">Festival Karya Digital (ruang kerja ${F.escapeHtml(identity.code)})</option>`;
      select.disabled = true;
    }
    if (workspace.organization_id !== state.organizationId) {
      await selectOrganization(workspace.organization_id);
    }
  }

  function cleanName(value) {
    return String(value || "").replace(/\s+/g, " ").trim();
  }

  function askIdentity() {
    $("identity-input").value = recall("dca.nickname") || "";
    status($("identity-status"), "");
    $("identity-guest").hidden = true;
    $("identity-dialog").showModal();
    $("identity-input").focus();
  }

  async function submitIdentity(event) {
    event.preventDefault();
    const nickname = cleanName($("identity-input").value);
    if (!nickname) return;
    $("identity-save").disabled = true;
    try {
      const response = await fetch(`/uat/participants/lookup?${new URLSearchParams({ nickname })}`);
      if (response.ok) {
        const found = await response.json();
        status($("identity-status"), "Menyiapkan ruang kerja Anda...");
        await setIdentity({ nickname: found.nickname, code: found.participant_code });
        $("identity-dialog").close();
        return;
      }
      if (response.status === 404) {
        status($("identity-status"),
          "Nama masuk ini belum terdaftar. Periksa ejaannya, atau tanyakan nama masuk Anda kepada peneliti.", "warn");
        $("identity-guest").hidden = false;
        return;
      }
      throw new Error(`HTTP ${response.status}`);
    } catch (error) {
      status($("identity-status"), `Server belum dapat dihubungi (${F.escapeHtml(error.message)}). Coba lagi.`, "error");
    } finally {
      $("identity-save").disabled = false;
    }
  }

  async function continueAsGuest() {
    const nickname = cleanName($("identity-input").value);
    if (!nickname) return;
    $("identity-dialog").close();
    await setIdentity({ nickname, code: null });
  }

  function sourceLine(source) {
    const parts = [`<strong>${F.escapeHtml(source.document_title)}</strong>`];
    if (source.locator) parts.push(F.escapeHtml(F.formatLocator(source.locator)));
    if (!source.is_latest_version) {
      parts.push(`<span class="badge badge-warn">versi ${source.version_number}, bukan terbaru</span>`);
    }
    return parts.join(" · ");
  }

  function renderSources(sources) {
    return sources.map((source) => `
      <li>
        <details class="excerpt">
          <summary><span class="src-num">[${source.number}]</span> ${sourceLine(source)}</summary>
          <div class="excerpt-body">${F.excerptHtml(source.excerpt)}</div>
        </details>
      </li>`).join("");
  }

  function renderAnswer(data) {
    const info = F.answerStatus(data.status);
    const others = data.retrieved.filter(
      (r) => !data.citations.some((c) => c.number === r.number)
    );
    const warnings = (data.warnings || [])
      .map((w) => `<p class="notice notice-warn">${F.escapeHtml(w)}</p>`).join("");
    const missing = data.missing && data.status !== "insufficient_evidence"
      ? `<p class="answer-missing"><strong>Belum ditemukan di dokumen:</strong> ${F.escapeHtml(data.missing)}</p>` : "";
    const escalate = renderEscalation(data);
    const cited = data.citations.length
      ? `<div class="sources"><h3>Sumber</h3><ol>${renderSources(data.citations)}</ol></div>` : "";
    const rest = others.length
      ? `<details class="others"><summary>Potongan lain yang dibaca sistem (${others.length})</summary>
           <ol>${renderSources(others)}</ol></details>` : "";

    return `
      <span class="badge badge-${info.kind}" title="${F.escapeHtml(info.hint)}">${F.escapeHtml(info.label)}</span>
      <div class="answer-text">${F.escapeHtml(data.answer).replace(/\n/g, "<br>")}</div>
      ${missing}${escalate}${warnings}${cited}${rest}`;
  }

  // DP5: jawaban yang tidak pasti diarahkan ke verifikasi manusia.
  // Pihak hanya disebut jika tertulis di sumber; selain itu arahan umum.
  function renderEscalation(data) {
    if (data.status === "answered") return "";
    const lead = data.status === "conflict"
      ? "Pastikan versi yang berlaku"
      : "Perlu dicek ke manusia";
    const people = data.verify_with || [];
    const body = people.length
      ? `${lead} ke: ${people.map((p) => `<strong>${F.escapeHtml(p.who)}</strong>
          <span class="src-num" title="${F.escapeHtml(p.document_title)}">[${p.source_number}]</span>`).join(", ")}.`
      : `${lead}. Dokumen tidak menyebut siapa yang bisa dikonfirmasi, jadi tanyakan ke pengurus periode sebelumnya.`;
    return `<p class="escalate">${body}</p>`;
  }

  function addMessage(kind, html, scroll = true) {
    $("chat-empty").hidden = true;
    const node = document.createElement("div");
    node.className = `msg msg-${kind}`;
    node.innerHTML = html;
    $("chat-log").appendChild(node);
    if (scroll) node.scrollIntoView({ block: "end" });
    return node;
  }

  function autoGrow() {
    const box = $("question-input");
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`;
  }

  async function runAsk(event) {
    event.preventDefault();
    if (state.asking || !state.organizationId) return;

    const text = $("question-input").value.trim();
    if (!text) return;

    const payload = { question: text, organization_id: state.organizationId };
    const participant = state.identity && state.identity.code;
    if (participant) payload.participant_code = participant;
    const scope = folderById(state.askFolder);
    if (scope) payload.folder_id = scope.id;

    state.asking = true;
    $("ask-button").disabled = true;
    $("question-input").value = "";
    autoGrow();
    addMessage("user", userHtml(text, scope && scope.name));
    const reply = addMessage("bot", `
      <div class="thinking">
        <span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>
        <span class="thinking-text">Mencari bagian dokumen yang relevan…</span>
        <span class="thinking-time"></span>
      </div>`);
    const started = Date.now();
    const stages = [
      [0, "Mencari bagian dokumen yang relevan…"],
      [2500, "Membaca dokumen yang ditemukan…"],
      [5000, "Menyusun jawaban dari sumber…"],
      [15000, "Masih menyusun jawaban. Model AI sedang ramai, mohon tunggu…"],
    ];
    const ticker = setInterval(() => {
      const elapsed = Date.now() - started;
      const stage = stages.filter(([at]) => elapsed >= at).pop();
      const text = reply.querySelector(".thinking-text");
      if (text) text.textContent = stage[1];
      const time = reply.querySelector(".thinking-time");
      if (time) time.textContent = `${Math.floor(elapsed / 1000)} dtk`;
    }, 500);

    try {
      const data = await api("/answers/", { method: "POST", body: JSON.stringify(payload) });
      reply.innerHTML = renderAnswer(data);
      state.chat.push({ kind: "user", text, folder: scope ? scope.name : undefined }, { kind: "bot", data });
      saveChat();
    } catch (error) {
      reply.classList.add("msg-error");
      reply.innerHTML = `<span class="badge badge-error">Gagal</span>
        <div class="answer-text">${F.escapeHtml(error.message)}</div>`;
      $("question-input").value = text;
    } finally {
      clearInterval(ticker);
      state.asking = false;
      $("ask-button").disabled = false;
      $("question-input").focus();
    }
  }

  // ---------- dokumen (daftar file) ----------

  const FILE_STATUS = {
    ready: ["Siap ditanya", "ok"],
    not_indexed: ["Disetujui, belum diproses", "info"],
    needs_review: ["Menunggu pemeriksaan", "warn"],
    rejected: ["Ditolak", "error"],
    failed: ["Gagal dibaca", "error"],
    no_file: ["Belum ada file", "muted"],
  };

  const DOWNLOAD_ICON = `<svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v12"/><path d="m6 10 6 6 6-6"/><path d="M4 20h16"/></svg>`;

  const FOLDER_ICON = `<svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 11v5"/><path d="m9.5 13.5 2.5 2.5 2.5-2.5"/></svg>`;

  // Ikon garis abu-abu yang sama untuk semua jenis berkas (tanpa huruf W/X).
  function fileIcon() {
    return `<span class="file-icon-line" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M9 13h6M9 17h4"/></svg></span>`;
  }

  function formatSize(bytes) {
    if (bytes === null || bytes === undefined) return "—";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function formatDate(value) {
    if (!value) return "—";
    return new Date(value).toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });
  }

  function fileRow(file) {
    const v = file.latest_version;
    const [label, kind] = FILE_STATUS[file.status] || [file.status, "muted"];
    const versions = file.version_count > 1
      ? `<button type="button" class="file-versions linkish" data-file-action="history" data-document="${file.document_id}"
           aria-expanded="false">${file.version_count} versi, lihat riwayat</button>`
      : "";
    const unclear = file.generic_title
      ? `<button type="button" class="linkish name-unclear" data-file-action="rename" data-document="${file.document_id}">Nama belum menjelaskan isi, beri nama</button>`
      : "";
    const name = v
      ? `<a class="file-name" href="/library/${file.document_id}/file" data-preview="${file.document_id}"
           title="${F.escapeHtml(v.file_name)}">${F.escapeHtml(file.title)}</a>`
      : `<span class="file-name">${F.escapeHtml(file.title)}</span>`;
    return `
      <tr draggable="true" data-drag-document="${file.document_id}">
        <td><div class="file-cell">${fileIcon(v && v.extension)}<div>${name}${unclear}${versions}</div></div></td>
        <td class="col-date">${formatDate(v && v.uploaded_at)}</td>
        <td class="col-size">${formatSize(v && v.size_bytes)}</td>
        <td class="col-status"><span class="file-status status-${kind}" title="${F.escapeHtml(label)}">
          <span class="dot" aria-hidden="true"></span>${F.escapeHtml(label)}</span></td>
        <td class="col-actions">
          <button type="button" class="icon-button" data-file-action="rename" data-document="${file.document_id}"
            title="Ganti nama" aria-label="Ganti nama ${F.escapeHtml(file.title)}">${EDIT_ICON}</button>
          <button type="button" class="icon-button" data-file-action="move" data-document="${file.document_id}"
            title="Pindahkan ke folder" aria-label="Pindahkan ${F.escapeHtml(file.title)} ke folder">${FOLDER_ICON}</button>
          <button type="button" class="icon-button" data-file-action="version" data-document="${file.document_id}"
            title="Unggah versi baru" aria-label="Unggah versi baru ${F.escapeHtml(file.title)}"><svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 16V4"/><path d="m6 10 6-6 6 6"/><path d="M4 20h16"/></svg></button>
          ${v ? `<a class="icon-button" href="/library/${file.document_id}/file?download=true"
            title="Unduh" aria-label="Unduh ${F.escapeHtml(file.title)}">${DOWNLOAD_ICON}</a>` : ""}
          <button type="button" class="icon-button" data-file-action="delete" data-document="${file.document_id}"
            title="Hapus" aria-label="Hapus ${F.escapeHtml(file.title)}">${TRASH_ICON}</button>
        </td>
      </tr>
      ${file.version_count > 1 ? historyRows(file) : ""}`;
  }

  // DR02: bedakan versi terbaru dan versi lama; versi lama tetap bisa dibuka.
  function historyRows(file) {
    return (file.versions || []).map((v, i) => `
      <tr class="history-row" data-history="${file.document_id}" hidden>
        <td><div class="file-cell history-cell">
          <span class="version-tag ${i === 0 ? "tag-latest" : "tag-old"}">${i === 0 ? "Terbaru" : "Lama"}</span>
          <a class="file-name" href="/library/${file.document_id}/file?version_id=${v.id}"
            data-preview="${file.document_id}" data-version="${v.id}" data-version-label="${i === 0 ? "terbaru" : "lama"}">
            Versi ${v.version_number} · ${F.escapeHtml(v.file_name)}</a></div></td>
        <td class="col-date">${formatDate(v.uploaded_at)}</td>
        <td class="col-size">${formatSize(v.size_bytes)}</td>
        <td class="col-status"></td>
        <td class="col-actions">
          <a class="icon-button" href="/library/${file.document_id}/file?version_id=${v.id}&download=true"
            title="Unduh versi ${v.version_number}" aria-label="Unduh versi ${v.version_number}">${DOWNLOAD_ICON}</a>
        </td>
      </tr>`).join("");
  }

  async function loadCatalog() {
    const key = JSON.stringify([state.organizationId]);
    if (!state.organizationId || state.catalogLoadedFor === key) return;
    state.catalogLoadedFor = key;

    try {
      const files = await api(`/library/${query({ organization_id: state.organizationId })}`);
      if (state.catalogLoadedFor !== key) return;
      state.files = files;
      status($("files-status"), "");
      renderFiles();
    } catch (error) {
      state.catalogLoadedFor = null;
      status($("files-status"), F.escapeHtml(error.message), "error");
    }
  }

  // ---------- folder ----------

  function folderById(id) {
    return state.folders.find((f) => String(f.id) === String(id)) || null;
  }

  function folderOptions(emptyLabel, selected) {
    return `<option value="">${emptyLabel}</option>` + state.folders
      .map((f) => `<option value="${f.id}"${String(f.id) === String(selected) ? " selected" : ""}>${F.escapeHtml(f.name)}</option>`)
      .join("");
  }

  async function loadFolders() {
    if (!state.organizationId) return;
    state.folders = await api(`/folders/${query({ organization_id: state.organizationId })}`);
    if (state.folderFilter !== "root" && !folderById(state.folderFilter)) state.folderFilter = "root";
    if (!folderById(state.askFolder)) state.askFolder = "";
    $("ask-scope").innerHTML = folderOptions("Semua dokumen", state.askFolder);
    $("ask-scope-wrap").hidden = state.folders.length === 0;
    $("move-folder").innerHTML = folderOptions("Tanpa folder", "");
    $("upload-folder").innerHTML = folderOptions("Tanpa folder", $("upload-folder").value);
    renderFiles();
  }

  const FOLDER_SVG = `<svg width="28" height="28" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 6.5A2.5 2.5 0 0 1 5.5 4h3.6c.6 0 1.2.25 1.6.7L12 6h6.5A2.5 2.5 0 0 1 21 8.5v9a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5z"/></svg>`;
  const EDIT_ICON = `<svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>`;
  const TRASH_ICON = `<svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>`;
  const touchOnly = window.matchMedia ? window.matchMedia("(hover: none)") : { matches: false };

  function inRoot() {
    return state.folderFilter === "root";
  }

  function visibleFiles() {
    if (inRoot()) return state.files.filter((f) => !f.folder_id);
    return state.files.filter((f) => String(f.folder_id) === String(state.folderFilter));
  }

  function folderRow(folder) {
    const n = state.files.filter((f) => f.folder_id === folder.id).length;
    const name = F.escapeHtml(folder.name);
    return `
      <tr class="folder-row" data-folder-row="${folder.id}" tabindex="0" aria-label="Folder ${name}, ${n} file"
        title="Klik dua kali untuk membuka">
        <td><div class="file-cell"><span class="folder-icon">${FOLDER_SVG}</span><span class="file-name">${name}</span></div></td>
        <td class="col-date">—</td>
        <td class="col-size">${n} file</td>
        <td class="col-status"></td>
        <td class="col-actions">
          <button type="button" class="icon-button" data-folder-action="rename" data-folder-id="${folder.id}"
            title="Ganti nama" aria-label="Ganti nama folder ${name}">${EDIT_ICON}</button>
          <button type="button" class="icon-button" data-folder-action="delete" data-folder-id="${folder.id}"
            title="Hapus folder" aria-label="Hapus folder ${name}">${TRASH_ICON}</button>
        </td>
      </tr>`;
  }

  function renderBreadcrumb() {
    const open = folderById(state.folderFilter);
    $("crumb-root").classList.toggle("crumb-link", Boolean(open));
    $("crumb-folder").hidden = !open;
    $("folder-back").hidden = !open;
    if (open) $("crumb-folder").innerHTML = `<span aria-hidden="true">›</span> ${F.escapeHtml(open.name)}`;
  }

  function renderFiles() {
    renderBreadcrumb();
    const files = visibleFiles();
    const folders = inRoot() ? state.folders : [];
    $("files-body").innerHTML = folders.map(folderRow).join("") + files.map(fileRow).join("");
    const empty = files.length === 0 && folders.length === 0;
    $("files-empty").hidden = !empty;
    document.querySelector(".files thead").hidden = empty;
    $("files-empty-title").textContent = inRoot() ? "Belum ada dokumen" : "Folder ini masih kosong";
  }

  function openFolder(value) {
    state.folderFilter = value;
    renderFiles();
  }

  function selectRow(row) {
    $("files-body").querySelectorAll("tr.selected").forEach((r) => r.classList.remove("selected"));
    if (row) row.classList.add("selected");
  }

  async function moveDocument(documentId, folderId) {
    const file = state.files.find((f) => f.document_id === documentId);
    if (!file || (file.folder_id || null) === (folderId || null)) return;
    await api(`/documents/${documentId}/folder`, { method: "PUT", body: JSON.stringify({ folder_id: folderId }) });
    file.folder_id = folderId;
    renderFiles();
    const target = folderById(folderId);
    toast(target
      ? `<strong>${F.escapeHtml(file.title)}</strong> dipindahkan ke folder <strong>${F.escapeHtml(target.name)}</strong>.`
      : `<strong>${F.escapeHtml(file.title)}</strong> dikeluarkan dari folder.`, "ok");
  }

  function openFolderDialog(folder) {
    state.folderEditing = folder || null;
    $("folder-form").reset();
    status($("folder-status"), "");
    $("folder-dialog-title").textContent = folder ? "Ganti nama folder" : "Folder baru";
    $("folder-name").value = folder ? folder.name : "";
    $("folder-dialog").showModal();
    $("folder-name").focus();
  }

  async function saveFolder(event) {
    event.preventDefault();
    const name = $("folder-name").value.trim();
    if (!name) return;
    const editing = state.folderEditing;
    $("folder-save").disabled = true;
    try {
      const saved = editing
        ? await api(`/folders/${editing.id}`, { method: "PUT", body: JSON.stringify({ name }) })
        : await api("/folders/", { method: "POST", body: JSON.stringify({ organization_id: state.organizationId, name }) });
      $("folder-dialog").close();
      await loadFolders();
      if (!editing) toast(`Folder <strong>${F.escapeHtml(saved.name)}</strong> dibuat.`, "ok");
    } catch (error) {
      status($("folder-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("folder-save").disabled = false;
    }
  }

  // Konfirmasi memakai jendela aplikasi, bukan pop-up bawaan browser
  // (yang menampilkan alamat situs seperti "127.0.0.1 says").
  function askConfirm(message, { title = "Konfirmasi", ok = "Lanjutkan", danger = false } = {}) {
    return new Promise((resolve) => {
      const dialog = $("confirm-dialog");
      $("confirm-title").textContent = title;
      $("confirm-message").textContent = message;
      $("confirm-ok").textContent = ok;
      $("confirm-ok").classList.toggle("danger", danger);
      const finish = (answer) => {
        $("confirm-ok").onclick = $("confirm-cancel").onclick = dialog.oncancel = null;
        dialog.close();
        resolve(answer);
      };
      $("confirm-ok").onclick = () => finish(true);
      $("confirm-cancel").onclick = () => finish(false);
      dialog.oncancel = (event) => { event.preventDefault(); finish(false); };
      dialog.showModal();
      $("confirm-cancel").focus();
    });
  }

  async function deleteFolder(folder) {
    if (!folder) return;
    const n = state.files.filter((f) => f.folder_id === folder.id).length;
    const detail = n ? ` ${n} dokumen di dalamnya tidak ikut terhapus, hanya keluar dari folder.` : "";
    if (!(await askConfirm(`Hapus folder "${folder.name}"?${detail}`, { title: "Hapus folder", ok: "Hapus", danger: true }))) return;
    try {
      await api(`/folders/${folder.id}`, { method: "DELETE" });
      state.folderFilter = "root";
      state.catalogLoadedFor = null;
      await loadFolders();
      await loadCatalog();
      toast(`Folder <strong>${F.escapeHtml(folder.name)}</strong> dihapus.`, "ok");
    } catch (error) {
      showGlobal(error.message);
    }
  }

  function openMoveDialog(documentId) {
    const file = state.files.find((f) => f.document_id === documentId);
    if (!file) return;
    if (!state.folders.length) {
      openFolderDialog(null);
      status($("folder-status"), "Buat folder dulu, lalu pindahkan dokumennya.", "info");
      return;
    }
    state.moveDocumentId = documentId;
    status($("move-status"), "");
    $("move-doc-name").textContent = file.title;
    $("move-folder").innerHTML = folderOptions("Tanpa folder", file.folder_id || "");
    $("move-dialog").showModal();
  }

  async function saveMove(event) {
    event.preventDefault();
    $("move-save").disabled = true;
    try {
      await moveDocument(state.moveDocumentId, Number($("move-folder").value) || null);
      $("move-dialog").close();
    } catch (error) {
      status($("move-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("move-save").disabled = false;
    }
  }

  function renderCompleteness(data) {
    const box = $("completeness");
    const items = data.programs.flatMap((program) => program.items);
    const counted = items.filter((item) => item.status !== "excluded");
    if (!counted.length) {
      box.hidden = true;
      return;
    }
    const labels = (status) => [...new Set(counted.filter((i) => i.status === status).map((i) => i.label.replace(/_/g, " ")))];
    const present = labels("found");
    const missing = labels("missing");
    const pending = labels("needs_review");
    const total = present.length + missing.length + pending.length;
    const CHECK = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>`;
    const EMPTY = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="8"/></svg>`;
    const WAIT = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l2.5 2"/></svg>`;
    const row = (label, cls, icon, text) => `<li class="kl-item ${cls}"><span class="kl-icon">${icon}</span>
      <span class="kl-label">${F.escapeHtml(label)}</span><span class="kl-state">${text}</span></li>`;
    const rows = [
      ...missing.map((l) => row(l, "kl-missing", EMPTY, "Belum ada")),
      ...pending.map((l) => row(l, "kl-pending", WAIT, "Menunggu pemeriksaan")),
      ...present.map((l) => row(l, "kl-found", CHECK, "Ada")),
    ].join("");
    box.innerHTML = `
      <div class="kl-head">
        <strong>Kelengkapan dokumen wajib</strong>
        <span class="kl-count">${present.length} dari ${total} jenis ada</span>
      </div>
      <ul class="kl-list">${rows}</ul>
      <p class="kl-note">Hanya menghitung jenis dokumen wajib. Dokumen lain, misalnya rundown, tidak dihitung.</p>`;
    box.hidden = false;
  }

  // ---------- pratinjau ----------

  async function openPreview(documentId, versionId, versionLabel) {
    const file = state.files.find((f) => f.document_id === documentId);
    const version = file && (versionId
      ? file.versions.find((v) => v.id === versionId)
      : file.latest_version);
    $("preview-title").textContent = file ? file.title : "Dokumen";
    $("preview-sub").textContent = version
      ? `${version.file_name} · versi ${version.version_number}${versionLabel === "lama" ? " (versi lama)" : ""}`
      : "";
    $("preview-dialog").showModal();
    const data = await renderPreviewInto($("preview-body"), documentId, versionId);
    if (data) $("preview-download").href = data.download_url;
  }

  async function renderPreviewInto(body, documentId, versionId) {
    body.innerHTML = `<div class="thinking"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> Membuka dokumen…</div>`;
    try {
      const data = await api(`/library/${documentId}/preview${query({ version_id: versionId || undefined })}`);
      if (data.kind === "pdf") {
        body.innerHTML = `<iframe class="preview-frame" title="Pratinjau ${F.escapeHtml(data.file_name)}"
          src="${F.escapeHtml(data.file_url)}"></iframe>`;
      } else if (data.kind === "image") {
        body.innerHTML = `<img class="preview-image" alt="Pratinjau ${F.escapeHtml(data.file_name)}"
          src="${F.escapeHtml(data.file_url)}">`;
      } else if (data.kind === "html") {
        body.innerHTML = data.html; // HTML disusun dan di-escape oleh server
      } else {
        body.innerHTML = `<p class="pv-note">Pratinjau tidak tersedia untuk jenis file ini. Gunakan tombol Unduh.</p>`;
      }
      return data;
    } catch (error) {
      body.innerHTML = `<p class="notice notice-error">${F.escapeHtml(error.message)}</p>`;
      return null;
    }
  }

  // ---------- unggah ----------

  function uploadMode() {
    return document.querySelector('input[name="upload-mode"]:checked').value;
  }

  function updateUploadContext() {
    const c = context();
    const parts = [
      c.program_id && state.names.program.get(c.program_id),
      c.period_id && `periode ${state.names.period.get(c.period_id)}`,
      c.division_id && state.names.division.get(c.division_id),
    ].filter(Boolean);
    $("upload-context-summary").innerHTML = parts.length
      ? `Disimpan ke: <strong>${F.escapeHtml(parts.join(" · "))}</strong>`
      : "Disimpan tanpa label program (tidak terhitung di checklist).";
  }

  function onUploadModeChange() {
    const existing = uploadMode() === "existing";
    $("new-doc-fields").hidden = existing;
    $("existing-doc-fields").hidden = !existing;
  }

  // Jika organisasi hanya punya satu program, dokumen baru otomatis
  // diberi label program itu (agar terhitung di checklist).
  function applyDefaultContext() {
    if (state.programs.length !== 1 || selectedId($("program-select"))) return;
    const only = state.programs[0];
    $("period-select").value = String(only.period_id);
    refreshDependentSelects();
    $("division-select").value = String(only.division_id);
    refreshDependentSelects();
    $("program-select").value = String(only.id);
  }

  async function loadUploadView() {
    applyDefaultContext();
    updateUploadContext();
    onUploadModeChange();
    if (!state.organizationId) return;

    fillTypeSelect();

    const documents = await api(`/documents/${query({ organization_id: state.organizationId })}`);
    const select = $("existing-doc-select");
    const current = select.value;
    if (!documents.length) {
      select.innerHTML = `<option value="">Belum ada dokumen</option>`;
      return;
    }
    select.innerHTML = documents
      .map((doc) => `<option value="${doc.id}">${F.escapeHtml(doc.title)}</option>`)
      .join("");
    if (documents.some((doc) => String(doc.id) === current)) select.value = current;
  }

  // DR02: jenis dokumen dipilih dari daftar acuan checklist agar
  // kelengkapan dapat dihitung; "Lainnya" untuk dokumen di luar daftar.
  function requiredTypes() {
    return (state.checklist && state.checklist.required_types) || [];
  }

  function typeLabel(documentType) {
    const found = requiredTypes().find((t) => t.document_type === documentType);
    return found ? found.label : String(documentType || "").replace(/_/g, " ");
  }

  function fillTypeSelect() {
    const select = $("doc-type");
    const current = select.value;
    select.innerHTML = `<option value="">Pilih jenis dokumen</option>` +
      requiredTypes().map((t) => `<option value="${F.escapeHtml(t.document_type)}">${F.escapeHtml(t.label)}</option>`).join("") +
      `<option value="__other">Lainnya…</option>`;
    if ([...select.options].some((o) => o.value === current)) select.value = current;
    onTypeChange();
  }

  function onTypeChange() {
    $("doc-type-other-field").hidden = $("doc-type").value !== "__other";
  }

  function chosenType() {
    const value = $("doc-type").value;
    if (value === "__other") return $("doc-type-other").value.trim().toLowerCase().replace(/\s+/g, "_");
    return value;
  }

  function checklistMessage(documentType) {
    const required = requiredTypes().some((t) => t.document_type === documentType);
    if (!required) return "";
    if (!context().program_id) return " Belum terhitung di checklist karena tidak berlabel program.";
    return ` Masuk checklist sebagai <strong>${F.escapeHtml(typeLabel(documentType))}</strong>,
      dihitung lengkap setelah diperiksa.`;
  }

  function titleFromFile(name) {
    return name.replace(/\.[^.]+$/, "").replace(/[_]+/g, " ").trim();
  }

  function setUploadFile(file) {
    $("file-drop-text").textContent = file ? file.name : "Klik untuk memilih file, atau seret ke sini";
    $("file-drop").classList.toggle("has-file", Boolean(file));
    if (file && uploadMode() === "new" && !$("doc-title").value.trim()) {
      $("doc-title").value = titleFromFile(file.name);
    }
    updateTitleHint();
  }

  function updateTitleHint() {
    const title = $("doc-title").value.trim();
    $("doc-title-hint").hidden = !title || !F.isGenericTitle(title);
  }

  // ---------- hapus dokumen ----------

  function openDeleteDialog(documentId) {
    const file = state.files.find((f) => f.document_id === documentId);
    if (!file) return;
    state.deleteDocumentId = documentId;
    status($("delete-status"), "");
    const versions = file.version_count > 1 ? ` (${file.version_count} versi)` : "";
    $("delete-doc-name").textContent = `${file.title}${versions}`;
    $("delete-dialog").showModal();
    $("delete-cancel").focus();
  }

  async function confirmDelete(event) {
    event.preventDefault();
    const documentId = state.deleteDocumentId;
    if (!documentId) return;
    const file = state.files.find((f) => f.document_id === documentId);
    $("delete-save").disabled = true;
    status($("delete-status"), `<span class="dots"><i></i><i></i><i></i></span> Menghapus…`, "info");
    try {
      await api(`/documents/${documentId}`, { method: "DELETE" });
      $("delete-dialog").close();
      state.deleteDocumentId = null;
      state.catalogLoadedFor = null;
      loadDocsView();
      loadFolders().catch(() => null);
      refreshReviewCount();
      toast(`<strong>${F.escapeHtml(file ? file.title : "Dokumen")}</strong> sudah dihapus.`, "ok");
    } catch (error) {
      status($("delete-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("delete-save").disabled = false;
    }
  }

  // ---------- nama dokumen ----------
  // Nama bawaan ponsel ("WhatsApp Image ...") tidak menjelaskan isi; sistem
  // menyarankan nama dari isi yang sudah terbaca, pengguna yang memutuskan.

  function openRenameDialog(documentId, options = {}) {
    const file = state.files.find((f) => f.document_id === documentId);
    const title = options.title || (file ? file.title : "");
    state.renameDocumentId = documentId;
    status($("rename-status"), "");
    $("rename-input").value = title;
    $("rename-intro").textContent = F.isGenericTitle(title)
      ? `Nama "${title}" belum menjelaskan isinya. Penerus dan chatbot lebih mudah memakai dokumen ini jika namanya jelas.`
      : `Nama sekarang: "${title}".`;
    $("rename-dialog").showModal();
    if (options.suggest) requestTitleSuggestion();
  }

  async function requestTitleSuggestion() {
    const documentId = state.renameDocumentId;
    if (!documentId) return;
    $("rename-suggest").disabled = true;
    status($("rename-status"), `<span class="dots"><i></i><i></i><i></i></span> Membaca isi dokumen untuk menyarankan nama…`, "info");
    try {
      const result = await api(`/documents/${documentId}/title-suggestion`, { method: "POST" });
      if (state.renameDocumentId !== documentId) return;
      $("rename-input").value = result.suggestion;
      status($("rename-status"), "Saran dari isi dokumen. Periksa dulu, ubah bila perlu, lalu simpan.", "ok");
    } catch (error) {
      status($("rename-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("rename-suggest").disabled = false;
    }
  }

  async function saveRename(event) {
    event.preventDefault();
    const title = $("rename-input").value.trim();
    if (!title) {
      status($("rename-status"), "Nama dokumen tidak boleh kosong.", "warn");
      return;
    }
    $("rename-save").disabled = true;
    try {
      await api(`/documents/${state.renameDocumentId}/title`, { method: "PUT", body: JSON.stringify({ title }) });
      $("rename-dialog").close();
      state.catalogLoadedFor = null;
      loadDocsView();
    } catch (error) {
      status($("rename-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("rename-save").disabled = false;
    }
  }

  function openUploadDialog(options = {}) {
    showTab("docs");
    $("upload-form").reset();
    status($("upload-status"), "");
    document.querySelector(`input[name="upload-mode"][value="${options.documentId ? "existing" : "new"}"]`).checked = true;
    const openFolderNow = folderById(state.folderFilter);
    $("upload-folder").innerHTML = folderOptions("Tanpa folder", openFolderNow ? openFolderNow.id : "");
    loadUploadView()
      .then(() => {
        if (options.documentId) $("existing-doc-select").value = String(options.documentId);
        if (options.documentType) {
          fillTypeSelect();
          $("doc-type").value = options.documentType;
          onTypeChange();
        }
      })
      .catch((error) => status($("upload-status"), F.escapeHtml(error.message), "error"));
    if (options.file) {
      const transfer = new DataTransfer();
      transfer.items.add(options.file);
      $("file-input").files = transfer.files;
    }
    setUploadFile(options.file || null);
    onUploadModeChange();
    $("upload-dialog").showModal();
  }

  let toastTimer = null;
  function toast(html, kind) {
    const box = $("toast");
    box.className = `toast ${kind ? `toast-${kind}` : ""}`;
    box.innerHTML = html;
    box.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { box.hidden = true; }, 7000);
  }

  async function runUpload(event) {
    event.preventDefault();
    if (state.uploading || !state.organizationId) return;

    const file = $("file-input").files[0];
    if (!file) {
      status($("upload-status"), "Pilih file terlebih dahulu.", "warn");
      return;
    }

    let documentId = null;
    let newDocument = null;
    let documentType = "";

    if (uploadMode() === "existing") {
      documentId = Number($("existing-doc-select").value) || null;
      if (!documentId) {
        status($("upload-status"), "Pilih dokumen terlebih dahulu.", "warn");
        return;
      }
      const existing = state.files.find((f) => f.document_id === documentId);
      documentType = existing ? existing.document_type : "";
    } else {
      const title = $("doc-title").value.trim() || titleFromFile(file.name);
      documentType = chosenType();
      if (!documentType) {
        status($("upload-status"), "Pilih jenis dokumen terlebih dahulu.", "warn");
        return;
      }
      newDocument = { title, document_type: documentType, folder_id: Number($("upload-folder").value) || null };
    }

    state.uploading = true;
    state.lastUploadedContentId = null;
    $("upload-button").disabled = true;
    status($("upload-status"), `<span class="dots"><i></i><i></i><i></i></span> Mengunggah dan membaca isi file…`, "info");

    try {
      if (newDocument) {
        const doc = await api("/documents/", {
          method: "POST",
          body: JSON.stringify({ organization_id: state.organizationId, ...newDocument, ...context() }),
        });
        documentId = doc.id;
      }

      let result;
      try {
        result = await sendFile(documentId, file);
      } catch (error) {
        // Jangan tinggalkan dokumen tanpa versi jika berkasnya ditolak.
        if (newDocument) await api(`/documents/${documentId}`, { method: "DELETE" }).catch(() => null);
        throw error;
      }

      state.catalogLoadedFor = null;
      $("upload-dialog").close();
      loadDocsView();
      loadFolders().catch(() => null);

      if (result.extraction_error) {
        toast(`<strong>${F.escapeHtml(file.name)}</strong> tersimpan, tetapi isinya tidak bisa dibaca.`, "warn");
      } else {
        state.lastUploadedContentId = result.extracted_content_id;
        refreshReviewCount();
        if (newDocument && F.isGenericTitle(newDocument.title)) {
          openRenameDialog(documentId, { title: newDocument.title, suggest: true });
        }
        toast(
          `<strong>${F.escapeHtml(file.name)}</strong> terunggah. Bisa ditanyakan setelah diperiksa peneliti.` +
            checklistMessage(documentType) +
            ` <button type="button" class="linklike" id="toast-review">Periksa sekarang</button>`,
          "ok"
        );
      }
    } catch (error) {
      status($("upload-status"), F.escapeHtml(error.message), "error");
    } finally {
      state.uploading = false;
      $("upload-button").disabled = false;
    }
  }

  // ---------- pemeriksaan (tanya-jawab pengetahuan) ----------

  const REVIEW_LABELS = {
    needs_review: ["Perlu diperiksa", "warn"],
    approved: ["Sudah diperiksa", "ok"],
    rejected: ["Bermasalah", "error"],
  };

  const ACTION_LABELS = {
    approve: "memeriksa dan menyetujui",
    reject: "menandai bermasalah",
    correct: "mengoreksi teks",
    unpublish: "menarik dari pencarian",
    migrate: "migrasi sistem",
    publish: "memasukkan ke pencarian",
  };

  function reviewBadge(value) {
    const [label, kind] = REVIEW_LABELS[value] || [value || "—", "muted"];
    return `<span class="file-status status-${kind}"><span class="dot" aria-hidden="true"></span>${F.escapeHtml(label)}</span>`;
  }

  function formatDateTime(value) {
    if (!value) return "—";
    return new Date(value).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
  }

  function reviewerName() {
    return $("reviewer-name").value.trim();
  }

  async function refreshReviewCount() {
    if (!state.organizationId) return;
    try {
      const queue = await api(`/reviews/${query({ organization_id: state.organizationId, status: "needs_review" })}`);
      const badge = $("review-count");
      badge.textContent = String(queue.length);
      badge.hidden = queue.length === 0;
      badge.title = `${queue.length} dokumen menunggu pemeriksaan`;
    } catch (_) {
      /* lencana hanya pelengkap */
    }
  }

  async function loadReviewQueue() {
    if (!state.organizationId) return;
    const filter = $("review-filter").value;
    const body = $("review-body");
    status($("review-status"), "");

    try {
      const items = await api(`/reviews/${query({ organization_id: state.organizationId, status: filter })}`);
      if (!items.length) {
        body.innerHTML = "";
        status($("review-status"), filter === "needs_review"
          ? "Semua dokumen sudah diperiksa."
          : "Tidak ada dokumen dengan status ini.", "");
        return;
      }
      body.innerHTML = items.map((item) => `
        <li class="review-item">
          <div class="review-item-main">
            <strong>${F.escapeHtml(item.document_title)}</strong>
            <span class="hint">Versi ${item.version_number} · diunggah ${F.escapeHtml(formatDate(item.created_at))}
              ${item.reviewed_by ? ` · diperiksa ${F.escapeHtml(item.reviewed_by)}` : ""}</span>
          </div>
          ${reviewBadge(item.review_status)}
          <button type="button" class="${item.review_status === "needs_review" ? "primary" : "secondary"}"
            data-review-id="${item.id}">${item.review_status === "needs_review" ? "Periksa" : "Buka"}</button>
        </li>`).join("");
    } catch (error) {
      status($("review-status"), F.escapeHtml(error.message), "error");
    }
  }

  function reviewIsDirty() {
    if (!state.review.detail) return false;
    return [...document.querySelectorAll("#review-form textarea")].some((box) => box.value !== (box.dataset.saved || ""));
  }

  async function closeReview(force) {
    if (!force && reviewIsDirty()
      && !(await askConfirm("Jawaban yang sudah diketik belum disimpan dan akan hilang.", { title: "Kembali tanpa menyimpan?", ok: "Kembali" }))) return false;
    state.review.detail = null;
    $("review-detail").hidden = true;
    $("review-list-view").hidden = false;
    return true;
  }

  function onCorrectChange() {
    const wrong = document.querySelector('input[name="review-correct"]:checked').value === "no";
    $("review-problem").hidden = !wrong;
    $("review-questions-step").hidden = wrong;
    $("review-extra-step").hidden = wrong;
    $("review-submit").textContent = wrong ? "Tandai bermasalah" : saveLabel();
    $("review-submit").classList.toggle("danger", wrong);
  }

  function saveLabel() {
    const detail = state.review.detail;
    return detail && detail.review_status === "approved" ? "Simpan perubahan" : "Simpan dan jadikan siap ditanya";
  }

  const AI_ICON = `<svg class="ico" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.8 4.7L18.5 9.5l-4.7 1.8L12 16l-1.8-4.7L5.5 9.5l4.7-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></svg>`;

  function renderQuestions(interview, error) {
    const box = $("review-questions");
    const hasQuestions = interview.questions.length > 0;
    const answered = interview.questions.some((q) => q.answer);
    const failure = error ? `<p class="notice notice-warn">${F.escapeHtml(error)}</p>` : "";

    if (!hasQuestions) {
      $("review-questions-hint").textContent =
        "AI akan membaca isi dokumen, lalu menyusun tiga pertanyaan tentang hal penting yang belum tertulis. Bagian ini boleh dilewati.";
      box.innerHTML = `${failure}
        <button type="button" class="primary ai-generate" data-generate-questions>${AI_ICON} Buat pertanyaan dengan AI</button>`;
    } else {
      $("review-questions-hint").textContent = interview.generated_by === "template"
        ? "Pertanyaan umum. Jawab sebisanya, boleh dikosongkan."
        : "Pertanyaan ini dibuat AI dari isi dokumen. Jawab sebisanya, boleh dikosongkan.";
      box.innerHTML = interview.questions.map((q) => `
        <label class="question">
          <span>${F.escapeHtml(q.text)}</span>
          <textarea rows="2" maxlength="5000" data-question-id="${q.id}"
            data-saved="${F.escapeHtml(q.answer)}">${F.escapeHtml(q.answer)}</textarea>
        </label>`).join("") + failure + (answered ? "" : `
        <button type="button" class="link-button ai-regenerate" data-generate-questions data-regenerate="1">${AI_ICON} Buat ulang pertanyaan</button>`);
    }
    $("review-extra").value = interview.extra_info || "";
    $("review-extra").dataset.saved = interview.extra_info || "";
  }

  async function generateQuestions(regenerate) {
    const detail = state.review.detail;
    if (!detail || state.review.busy) return;
    if (regenerate) {
      const typed = [...$("review-questions").querySelectorAll("textarea")].some((t) => t.value.trim());
      if (typed && !(await askConfirm("Jawaban yang sudah diketik akan hilang.", { title: "Buat ulang pertanyaan?", ok: "Buat ulang" }))) return;
    }
    const id = detail.id;
    state.review.busy = true;
    $("review-submit").disabled = true;
    $("review-questions").innerHTML = `<div class="thinking"><span class="dots" aria-hidden="true"><i></i><i></i><i></i></span>
      AI sedang membaca dokumen dan menyusun pertanyaan…</div>`;
    try {
      const interview = await api(`/reviews/${id}/interview/questions${regenerate ? "?regenerate=true" : ""}`, { method: "POST" });
      if (!state.review.detail || state.review.detail.id !== id) return;
      state.review.interview = interview;
      renderQuestions(interview);
    } catch (error) {
      if (state.review.detail && state.review.detail.id === id) renderQuestions(state.review.interview, error.message);
    } finally {
      state.review.busy = false;
      $("review-submit").disabled = false;
    }
  }

  function renderReviewHistory(detail) {
    $("review-history").innerHTML = detail.history.length
      ? detail.history.map((h) => `<li><strong>${F.escapeHtml(h.reviewer)}</strong>
          ${F.escapeHtml(ACTION_LABELS[h.action] || h.action)} · ${F.escapeHtml(formatDateTime(h.created_at))}
          ${h.note ? ` · ${F.escapeHtml(h.note)}` : ""}</li>`).join("")
      : '<li class="empty">Belum ada.</li>';
  }

  async function openReview(id) {
    if (state.review.detail && state.review.detail.id !== id && !(await closeReview(false))) return;
    status($("review-action-status"), "");
    try {
      const detail = await api(`/reviews/${id}`);
      state.review.detail = detail;
      $("review-detail-title").textContent = detail.document_title;
      $("review-detail-meta").innerHTML =
        `Versi ${detail.version_number} · ${F.escapeHtml(typeLabel(detail.document_type))} · ${reviewBadge(detail.review_status)}`;
      document.querySelector('input[name="review-correct"][value="yes"]').checked = true;
      $("review-note").value = "";
      onCorrectChange();
      renderReviewHistory(detail);
      $("review-list-view").hidden = true;
      $("review-detail").hidden = false;
      window.scrollTo({ top: 0 });

      renderPreviewInto($("review-preview"), detail.document_id, detail.document_version_id);

      $("review-questions").innerHTML = "";
      $("review-submit").disabled = true;
      const interview = await api(`/reviews/${id}/interview`, { method: "POST" });
      if (!state.review.detail || state.review.detail.id !== id) return;
      state.review.interview = interview;
      renderQuestions(interview);
    } catch (error) {
      status($("review-action-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("review-submit").disabled = false;
    }
  }

  async function submitReview(event) {
    event.preventDefault();
    const detail = state.review.detail;
    if (!detail || state.review.busy) return;

    const reviewer = reviewerName();
    if (!reviewer) {
      status($("review-action-status"), "Isi nama pemeriksa terlebih dahulu.", "warn");
      $("reviewer-name").focus();
      return;
    }
    remember("dca.reviewer", reviewer);
    const wrong = document.querySelector('input[name="review-correct"]:checked').value === "no";

    let path;
    let payload;
    if (wrong) {
      const note = $("review-note").value.trim();
      if (!note) {
        status($("review-action-status"), "Tulis apa yang salah supaya bisa diperbaiki.", "warn");
        $("review-note").focus();
        return;
      }
      path = `/reviews/${detail.id}/reject`;
      payload = { reviewer, note };
    } else {
      path = `/reviews/${detail.id}/complete`;
      payload = {
        reviewer,
        answers: [...document.querySelectorAll("[data-question-id]")].map((box) => ({
          question_id: Number(box.dataset.questionId),
          answer: box.value.trim(),
        })),
        extra_info: $("review-extra").value.trim() || null,
      };
    }

    state.review.busy = true;
    $("review-submit").disabled = true;
    status($("review-action-status"),
      `<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span> ${wrong ? "Menyimpan…" : "Menyimpan dan memasukkan ke pencarian…"}`, "info");
    try {
      await api(path, { method: "POST", body: JSON.stringify(payload) });
      document.querySelectorAll("#review-form textarea").forEach((box) => { box.dataset.saved = box.value; });
      status($("review-action-status"), "");
      state.catalogLoadedFor = null;
      refreshReviewCount();
      closeReview(true);
      loadReviewQueue();
      toast(wrong
        ? `<strong>${F.escapeHtml(detail.document_title)}</strong> ditandai bermasalah.`
        : `<strong>${F.escapeHtml(detail.document_title)}</strong> sudah diperiksa dan siap ditanya.`, wrong ? "warn" : "ok");
    } catch (error) {
      status($("review-action-status"), `Gagal: ${F.escapeHtml(error.message)}`, "error");
    } finally {
      state.review.busy = false;
      $("review-submit").disabled = false;
    }
  }

  // ---------- checklist ----------

  const CHECKLIST_LABELS = {
    found: ["ditemukan", "ok"],
    needs_review: ["perlu review", "warn"],
    missing: ["belum ditemukan", "error"],
    excluded: ["tidak berlaku", "muted"],
  };

  function checklistBadge(value) {
    const [label, kind] = CHECKLIST_LABELS[value] || [value, "muted"];
    return `<span class="badge badge-${kind}">${F.escapeHtml(label)}</span>`;
  }

  function checklistDocs(docs) {
    if (!docs.length) return "";
    return `<ul class="cell-docs">${docs
      .map((doc) => {
        const state = !doc.has_file
          ? "belum ada berkas"
          : !doc.approved ? "belum disetujui" : doc.indexed ? "di pencarian" : "disetujui, belum di pencarian";
        return `<li>${F.escapeHtml(doc.title)} <small class="chip-muted">(${state})</small></li>`;
      })
      .join("")}</ul>`;
  }

  function checklistCell(program, item) {
    const key = `data-program="${program.program_id}" data-type="${F.escapeHtml(item.document_type)}"`;
    const actions = [];
    let note = "";

    if (item.status === "missing") {
      actions.push(`<button type="button" class="secondary" data-action="upload" ${key}>Unggah</button>`);
      actions.push(`<button type="button" class="linklike" data-action="exclude" ${key}>Tidak berlaku…</button>`);
    }
    if (item.status === "needs_review") {
      if (item.documents.some((doc) => doc.has_file)) {
        actions.push(`<button type="button" class="secondary" data-action="review">Buka review</button>`);
      } else {
        actions.push(`<button type="button" class="secondary" data-action="upload-version" data-document="${item.documents[0].document_id}">Unggah berkas</button>`);
      }
    }
    if (item.exclusion) {
      note = `<p class="cell-note">Tidak berlaku: “${F.escapeHtml(item.exclusion.reason)}” — ${F.escapeHtml(item.exclusion.excluded_by)},
        ${F.escapeHtml(formatDateTime(item.exclusion.created_at))}</p>`;
      actions.push(`<button type="button" class="linklike" data-action="unexclude" data-exclusion="${item.exclusion.id}">Batalkan tanda tidak berlaku</button>`);
    }

    return `<td>${checklistBadge(item.status)}${checklistDocs(item.documents)}${note}
      ${actions.length ? `<div class="cell-actions">${actions.join("")}</div>` : ""}</td>`;
  }

  function programOptions(programs) {
    return programs
      .map((p) => `<option value="${p.program_id}">${F.escapeHtml(p.program_name)} · ${F.escapeHtml(p.period_name)} · ${F.escapeHtml(p.division_name)}</option>`)
      .join("");
  }

  async function loadChecklist() {
    if (!state.organizationId) return;
    status($("checklist-status"), "Memuat checklist…", "info");

    try {
      const data = await api(`/checklist/${query({ organization_id: state.organizationId })}`);
      state.checklist = data;
      renderCompleteness(data);
      fillTypeSelect();

      $("checklist-head").innerHTML = `<tr><th scope="col">Program</th>${data.required_types
        .map((t) => `<th scope="col">${F.escapeHtml(t.label)}</th>`)
        .join("")}</tr>`;

      if (!data.programs.length) {
        $("checklist-body").innerHTML = "";
        status($("checklist-status"), "Belum ada program. Program dibuat lewat API (/docs, bagian Programs).", "warn");
      } else {
        const s = data.summary;
        const total = Object.values(s).reduce((a, b) => a + b, 0);
        status(
          $("checklist-status"),
          `${data.programs.length} program · ${total} dokumen wajib: ` +
            `${s.found} ditemukan, ${s.needs_review} perlu review, ${s.missing} belum ditemukan, ${s.excluded} tidak berlaku.`,
          s.missing || s.needs_review ? "warn" : ""
        );
        $("checklist-body").innerHTML = data.programs
          .map(
            (program) => `
            <tr>
              <th scope="row">${F.escapeHtml(program.program_name)}
                <div class="meta"><span class="chip">${F.escapeHtml(program.period_name)}</span>
                <span class="chip">${F.escapeHtml(program.division_name)}</span>
                <span class="chip chip-muted">#${program.program_id}</span></div>
              </th>
              ${program.items.map((item) => checklistCell(program, item)).join("")}
            </tr>`
          )
          .join("");
      }

      const unlabeled = data.unlabeled_documents;
      $("unlabeled-panel").hidden = !unlabeled.length;
      $("unlabeled-list").innerHTML = unlabeled
        .map(
          (doc) => `
          <li>
            <span>${F.escapeHtml(doc.title)} <span class="chip chip-muted">${F.escapeHtml(doc.document_type)}</span></span>
            ${data.programs.length
              ? `<span class="label-form">
                  <select aria-label="Program untuk ${F.escapeHtml(doc.title)}" data-label-select="${doc.document_id}">${programOptions(data.programs)}</select>
                  <button type="button" class="secondary" data-action="label" data-document="${doc.document_id}">Beri label</button>
                </span>`
              : ""}
          </li>`
        )
        .join("");
    } catch (error) {
      status($("checklist-status"), F.escapeHtml(error.message), "error");
    }
  }

  function findProgram(programId) {
    return state.checklist && state.checklist.programs.find((p) => p.program_id === programId);
  }

  function setContext(program) {
    $("period-select").value = String(program.period_id);
    refreshDependentSelects();
    $("division-select").value = String(program.division_id);
    refreshDependentSelects();
    $("program-select").value = String(program.program_id);
    state.catalogLoadedFor = null;
    clearChat();
  }

  function prefillUpload(programId, documentType) {
    const program = findProgram(programId);
    if (!program) return;
    setContext(program);
    openUploadDialog({ documentType });
  }

  function openExclusion(programId, documentType) {
    const program = findProgram(programId);
    if (!program) return;
    const type = state.checklist.required_types.find((t) => t.document_type === documentType);
    state.pendingExclusion = { programId, documentType };
    $("exclusion-context").textContent = `${type ? type.label : documentType} untuk program ${program.program_name} (${program.period_name}).`;
    $("exclusion-reason").value = "";
    $("exclusion-by").value = reviewerName() || recall("dca.reviewer") || "";
    status($("exclusion-status"), "");
    $("exclusion-dialog").showModal();
    $("exclusion-reason").focus();
  }

  async function saveExclusion(event) {
    event.preventDefault();
    const pending = state.pendingExclusion;
    if (!pending) return;
    const reason = $("exclusion-reason").value.trim();
    const by = $("exclusion-by").value.trim();
    if (!reason || !by) {
      status($("exclusion-status"), "Alasan dan nama pencatat wajib diisi.", "warn");
      return;
    }

    $("exclusion-save").disabled = true;
    try {
      await api("/checklist/exclusions", {
        method: "POST",
        body: JSON.stringify({
          organization_id: state.organizationId,
          program_id: pending.programId,
          document_type: pending.documentType,
          reason,
          excluded_by: by,
        }),
      });
      remember("dca.reviewer", by);
      if (!reviewerName()) $("reviewer-name").value = by;
      state.pendingExclusion = null;
      $("exclusion-dialog").close();
      loadChecklist();
    } catch (error) {
      status($("exclusion-status"), F.escapeHtml(error.message), "error");
    } finally {
      $("exclusion-save").disabled = false;
    }
  }

  async function removeExclusion(exclusionId) {
    if (!(await askConfirm("Status akan kembali menjadi belum ditemukan.", { title: "Batalkan tanda “tidak berlaku”?", ok: "Batalkan tanda" }))) return;
    try {
      await api(`/checklist/exclusions/${exclusionId}${query({ organization_id: state.organizationId })}`, { method: "DELETE" });
      loadChecklist();
    } catch (error) {
      status($("checklist-status"), F.escapeHtml(error.message), "error");
    }
  }

  async function labelDocument(documentId) {
    const select = document.querySelector(`[data-label-select="${documentId}"]`);
    const program = findProgram(Number(select.value));
    if (!program) return;

    try {
      const doc = await api(`/documents/${documentId}`);
      await api(`/documents/${documentId}`, {
        method: "PUT",
        body: JSON.stringify({
          title: doc.title,
          document_type: doc.document_type,
          period_id: program.period_id,
          division_id: program.division_id,
          program_id: program.program_id,
        }),
      });
      state.catalogLoadedFor = null;
      loadChecklist();
    } catch (error) {
      status($("checklist-status"), F.escapeHtml(error.message), "error");
    }
  }

  function onChecklistClick(event) {
    const button = event.target.closest("[data-action]");
    if (!button) return;
    const programId = Number(button.dataset.program);
    const type = button.dataset.type;

    switch (button.dataset.action) {
      case "upload":
        prefillUpload(programId, type);
        break;
      case "exclude":
        openExclusion(programId, type);
        break;
      case "unexclude":
        removeExclusion(Number(button.dataset.exclusion));
        break;
      case "upload-version":
        document.querySelector('input[name="upload-mode"][value="existing"]').checked = true;
        openUploadDialog();
        loadUploadView().then(() => {
          $("existing-doc-select").value = button.dataset.document;
        });
        break;
      case "review":
        $("review-filter").value = "needs_review";
        showTab("review");
        break;
      case "label":
        labelDocument(Number(button.dataset.document));
        break;
    }
  }

  // ---------- navigasi ----------

  function docsVisible() {
    return !$("view-docs").hidden;
  }

  function loadDocsView() {
    loadCatalog();
    loadChecklist();
    wrap(loadUploadView)();
  }

  function showTab(name) {
    ["ask", "docs", "review"].forEach((tab) => {
      const active = tab === name;
      $(`tab-${tab}`).setAttribute("aria-selected", String(active));
      $(`view-${tab}`).hidden = !active;
    });
    if (name === "docs") loadDocsView();
    if (name === "review") loadReviewQueue();
  }

  function wrap(fn) {
    return (...args) =>
      Promise.resolve(fn(...args)).catch((error) => showGlobal(error.message));
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("tab-ask").addEventListener("click", () => showTab("ask"));
    $("tab-docs").addEventListener("click", () => showTab("docs"));
    document.querySelectorAll('input[name="upload-mode"]').forEach((radio) =>
      radio.addEventListener("change", onUploadModeChange)
    );
    $("upload-form").addEventListener("submit", runUpload);
    $("upload-open").addEventListener("click", () => openUploadDialog());
    $("preview-close").addEventListener("click", () => $("preview-dialog").close());
    $("preview-dialog").addEventListener("click", (event) => {
      if (event.target === $("preview-dialog")) $("preview-dialog").close(); // klik di luar
    });
    $("upload-cancel").addEventListener("click", () => $("upload-dialog").close());
    $("file-input").addEventListener("change", (e) => setUploadFile(e.target.files[0]));
    $("doc-type").addEventListener("change", onTypeChange);
    $("files-body").addEventListener("click", (event) => {
      const link = event.target.closest("[data-preview]");
      if (link) {
        event.preventDefault();
        openPreview(Number(link.dataset.preview), Number(link.dataset.version) || null, link.dataset.versionLabel);
        return;
      }
      const folderButton = event.target.closest("[data-folder-action]");
      if (folderButton) {
        const folder = folderById(folderButton.dataset.folderId);
        if (folderButton.dataset.folderAction === "rename") openFolderDialog(folder);
        else deleteFolder(folder);
        return;
      }
      const folderRowEl = event.target.closest("[data-folder-row]");
      if (folderRowEl) {
        if (touchOnly.matches) openFolder(Number(folderRowEl.dataset.folderRow));
        else selectRow(folderRowEl);
        return;
      }
      const button = event.target.closest("[data-file-action]");
      if (!button) return;
      if (button.dataset.fileAction === "history") {
        const open = button.getAttribute("aria-expanded") !== "true";
        button.setAttribute("aria-expanded", String(open));
        button.textContent = button.textContent.replace(open ? "lihat riwayat" : "tutup riwayat", open ? "tutup riwayat" : "lihat riwayat");
        document.querySelectorAll(`[data-history="${button.dataset.document}"]`).forEach((row) => { row.hidden = !open; });
        return;
      }
      if (button.dataset.fileAction === "move") {
        openMoveDialog(Number(button.dataset.document));
        return;
      }
      if (button.dataset.fileAction === "rename") {
        openRenameDialog(Number(button.dataset.document));
        return;
      }
      if (button.dataset.fileAction === "delete") {
        openDeleteDialog(Number(button.dataset.document));
        return;
      }
      openUploadDialog({ documentId: Number(button.dataset.document) });
    });
    $("folder-new").addEventListener("click", () => openFolderDialog(null));
    $("crumb-root").addEventListener("click", () => openFolder("root"));
    $("folder-back").addEventListener("click", () => openFolder("root"));
    const body = $("files-body");
    body.addEventListener("dblclick", (event) => {
      const row = event.target.closest("[data-folder-row]");
      if (row && !event.target.closest("button")) openFolder(Number(row.dataset.folderRow));
    });
    body.addEventListener("keydown", (event) => {
      const row = event.target.closest("[data-folder-row]");
      if (row && event.key === "Enter" && event.target === row) openFolder(Number(row.dataset.folderRow));
    });
    // Seret dokumen ke folder (atau ke "Dokumen" untuk keluar dari folder).
    body.addEventListener("dragstart", (event) => {
      const row = event.target.closest("[data-drag-document]");
      if (!row) return;
      event.dataTransfer.setData("application/x-dca-document", row.dataset.dragDocument);
      event.dataTransfer.effectAllowed = "move";
    });
    const dropTargets = [
      [body, (event) => event.target.closest("[data-folder-row]"), (el) => Number(el.dataset.folderRow)],
      [$("breadcrumb"), (event) => (inRoot() ? null : $("crumb-root")), () => null],
    ];
    dropTargets.forEach(([area, find, folderOf]) => {
      area.addEventListener("dragover", (event) => {
        if (![...event.dataTransfer.types].includes("application/x-dca-document")) return;
        const target = find(event);
        if (!target) return;
        event.preventDefault();
        target.classList.add("drop-target");
      });
      area.addEventListener("dragleave", (event) => {
        const target = find(event);
        if (target && !target.contains(event.relatedTarget)) target.classList.remove("drop-target");
      });
      area.addEventListener("drop", (event) => {
        const id = Number(event.dataTransfer.getData("application/x-dca-document"));
        const target = find(event);
        if (!id || !target) return;
        event.preventDefault();
        event.stopPropagation();
        target.classList.remove("drop-target");
        moveDocument(id, folderOf(target)).catch((error) => showGlobal(error.message));
      });
    });
    $("folder-form").addEventListener("submit", saveFolder);
    $("folder-cancel").addEventListener("click", () => $("folder-dialog").close());
    $("move-form").addEventListener("submit", saveMove);
    $("rename-form").addEventListener("submit", saveRename);
    $("delete-form").addEventListener("submit", confirmDelete);
    $("delete-cancel").addEventListener("click", () => $("delete-dialog").close());
    $("rename-cancel").addEventListener("click", () => $("rename-dialog").close());
    $("rename-suggest").addEventListener("click", requestTitleSuggestion);
    $("doc-title").addEventListener("input", updateTitleHint);
    $("move-cancel").addEventListener("click", () => $("move-dialog").close());
    $("ask-scope").addEventListener("change", (event) => { state.askFolder = event.target.value; });
    $("toast").addEventListener("click", (event) => {
      if (event.target.id !== "toast-review") return;
      const id = state.lastUploadedContentId;
      $("toast").hidden = true;
      showTab("review");
      if (id) openReview(id);
    });
    // Seret-lepas file ke daftar dokumen atau ke kotak unggah.
    const zone = $("drop-zone");
    ["dragenter", "dragover"].forEach((type) => zone.addEventListener(type, (e) => {
      if (!e.dataTransfer || ![...e.dataTransfer.types].includes("Files")) return;
      e.preventDefault();
      zone.classList.add("dragging");
    }));
    ["dragleave", "drop"].forEach((type) => zone.addEventListener(type, (e) => {
      if (type === "dragleave" && zone.contains(e.relatedTarget)) return;
      zone.classList.remove("dragging");
    }));
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      const file = e.dataTransfer.files[0];
      if (file) openUploadDialog({ file });
    });
    const drop = $("file-drop");
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("dragging"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("dragging"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("dragging");
      const file = e.dataTransfer.files[0];
      if (!file) return;
      const transfer = new DataTransfer();
      transfer.items.add(file);
      $("file-input").files = transfer.files;
      setUploadFile(file);
    });

    $("tab-review").addEventListener("click", () => showTab("review"));
    $("view-checklist").addEventListener("click", onChecklistClick);
    $("exclusion-form").addEventListener("submit", saveExclusion);
    $("exclusion-cancel").addEventListener("click", () => $("exclusion-dialog").close());
    $("review-filter").addEventListener("change", loadReviewQueue);
    $("review-body").addEventListener("click", (event) => {
      const button = event.target.closest("[data-review-id]");
      if (button) openReview(Number(button.dataset.reviewId));
    });
    $("review-close").addEventListener("click", () => closeReview(false));
    $("review-form").addEventListener("submit", submitReview);
    $("review-questions").addEventListener("click", (event) => {
      const button = event.target.closest("[data-generate-questions]");
      if (button) generateQuestions(Boolean(button.dataset.regenerate));
    });
    document.querySelectorAll('input[name="review-correct"]').forEach((radio) =>
      radio.addEventListener("change", onCorrectChange)
    );
    $("reviewer-name").value = recall("dca.reviewer") || "";
    window.addEventListener("beforeunload", (event) => {
      if (reviewIsDirty()) event.preventDefault();
    });
    $("org-select").addEventListener("change", wrap((e) => selectOrganization(Number(e.target.value))));
    ["period-select", "division-select", "program-select"].forEach((id) =>
      $(id).addEventListener("change", onContextChange)
    );
    $("ask-form").addEventListener("submit", runAsk);
    // Identitas peserta: ditanyakan setiap kali prototipe dibuka.
    $("identity-form").addEventListener("submit", submitIdentity);
    $("identity-guest").addEventListener("click", continueAsGuest);
    $("identity-change").addEventListener("click", askIdentity);
    $("identity-dialog").addEventListener("cancel", (event) => {
      if (!state.identity) event.preventDefault();
    });
    $("history-toggle").addEventListener("click", () => {
      const open = $("history-toggle").getAttribute("aria-expanded") !== "true";
      remember("dca.historyOpen", open ? "1" : "0");
      renderHistory();
    });
    $("chat-history").addEventListener("click", (event) => {
      const item = event.target.closest("[data-conversation]");
      if (item) openConversation(item.dataset.conversation);
    });
    $("new-chat").addEventListener("click", () => {
      startNewChat();
      showTab("ask");
      $("question-input").focus();
    });
    $("chat-empty").addEventListener("click", (event) => {
      const button = event.target.closest("[data-question]");
      if (!button) return;
      $("question-input").value = button.dataset.question;
      $("ask-form").requestSubmit();
    });
    $("question-input").addEventListener("input", autoGrow);
    $("question-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        $("ask-form").requestSubmit();
      }
    });

    wrap(loadOrganizations)();
    askIdentity();
  });
})();

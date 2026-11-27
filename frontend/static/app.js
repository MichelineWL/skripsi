// Document Continuity Assistant — frontend tanpa build step.
// Semua data berasal dari API backend; tidak ada data tiruan.
(function () {
  "use strict";

  const F = window.DCAFormat;
  const $ = (id) => document.getElementById(id);

  const state = {
    organizationId: null,
    periods: [],
    divisions: [],
    programs: [],
    // Nama untuk semua periode/divisi/program organisasi (untuk katalog).
    names: { period: new Map(), division: new Map(), program: new Map() },
    catalogLoadedFor: null,
    asking: false,
    researcher: false,
    uploading: false,
    // Konten hasil unggahan terakhir (untuk tombol "Review teks ini").
    lastUploadedContentId: null,
    review: { detail: null, baseline: "", busy: false },
    checklist: null,
    pendingExclusion: null,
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

    if (docsVisible()) loadDocsView();
    closeReview(true);
    if (state.researcher) refreshReviewCount();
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
          <p>${F.escapeHtml(source.excerpt)}</p>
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
    const cited = data.citations.length
      ? `<div class="sources"><h3>Sumber</h3><ol>${renderSources(data.citations)}</ol></div>` : "";
    const rest = others.length
      ? `<details class="others"><summary>Potongan lain yang dibaca sistem (${others.length})</summary>
           <ol>${renderSources(others)}</ol></details>` : "";

    return `
      <span class="badge badge-${info.kind}" title="${F.escapeHtml(info.hint)}">${F.escapeHtml(info.label)}</span>
      <div class="answer-text">${F.escapeHtml(data.answer).replace(/\n/g, "<br>")}</div>
      ${missing}${warnings}${cited}${rest}`;
  }

  function addMessage(kind, html) {
    $("chat-empty").hidden = true;
    const node = document.createElement("div");
    node.className = `msg msg-${kind}`;
    node.innerHTML = html;
    $("chat-log").appendChild(node);
    node.scrollIntoView({ block: "end" });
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

    state.asking = true;
    $("ask-button").disabled = true;
    $("question-input").value = "";
    autoGrow();
    addMessage("user", F.escapeHtml(text).replace(/\n/g, "<br>"));
    const reply = addMessage("bot", `<span class="typing">Membaca dokumen…</span>`);

    try {
      const data = await api("/answers/", { method: "POST", body: JSON.stringify(payload) });
      reply.innerHTML = renderAnswer(data);
    } catch (error) {
      reply.classList.add("msg-error");
      reply.innerHTML = `<span class="badge badge-error">Gagal</span>
        <div class="answer-text">${F.escapeHtml(error.message)}</div>`;
      $("question-input").value = text;
    } finally {
      state.asking = false;
      $("ask-button").disabled = false;
      $("question-input").focus();
    }
  }

  // ---------- katalog ----------

  function statusBadge(value) {
    const kinds = { completed: "ok", processing: "info", pending: "muted", failed: "error" };
    return `<span class="badge badge-${kinds[value] || "muted"}">${F.escapeHtml(value || "—")}</span>`;
  }

  function fileName(path) {
    return String(path || "").split(/[\\/]/).pop();
  }

  function renderVersions(versions) {
    if (!versions.length) return `<span class="badge badge-muted">belum ada versi</span>`;
    const sorted = [...versions].sort((a, b) => b.version_number - a.version_number);
    const latest = sorted[0];
    const rows = sorted
      .map(
        (v) => `<li>v${v.version_number} · ${F.escapeHtml(fileName(v.file_path))} ·
          ${F.escapeHtml(new Date(v.uploaded_at).toLocaleDateString("id-ID"))} ${statusBadge(v.processing_status)}</li>`
      )
      .join("");
    return `
      <details class="versions">
        <summary>v${latest.version_number} ${statusBadge(latest.processing_status)}
          <small>(${versions.length} versi)</small></summary>
        <ul>${rows}</ul>
      </details>`;
  }

  function nameCell(kind, id) {
    if (id === null || id === undefined) return `<span class="missing" title="Belum diberi label">—</span>`;
    return F.escapeHtml(state.names[kind].get(id) || `#${id}`);
  }

  async function loadCatalog() {
    const key = JSON.stringify([state.organizationId]);
    if (!state.organizationId || state.catalogLoadedFor === key) return;
    state.catalogLoadedFor = key;

    const body = $("catalog-body");
    body.innerHTML = "";
    status($("catalog-status"), "Memuat dokumen…", "info");

    try {
      const documents = await api(`/documents/${query({ organization_id: state.organizationId })}`);
      const versions = await Promise.all(
        documents.map((doc) => api(`/documents/${doc.id}/versions`).catch(() => []))
      );
      if (state.catalogLoadedFor !== key) return; // konteks berubah saat memuat

      if (!documents.length) {
        status($("catalog-status"), "Belum ada dokumen. Klik \"+ Unggah dokumen\" untuk menambahkan.", "warn");
        return;
      }

      const unlabeled = documents.filter((d) => !d.period_id || !d.division_id || !d.program_id).length;
      status(
        $("catalog-status"),
        `${documents.length} dokumen.` +
          (unlabeled ? ` ${unlabeled} dokumen belum memiliki label konteks lengkap (ditandai “—”).` : ""),
        unlabeled ? "warn" : ""
      );

      body.innerHTML = documents
        .map(
          (doc, i) => `
          <tr>
            <th scope="row">${F.escapeHtml(doc.title)}</th>
            <td>${F.escapeHtml(doc.document_type)}</td>
            <td>${nameCell("period", doc.period_id)}</td>
            <td>${nameCell("division", doc.division_id)}</td>
            <td>${nameCell("program", doc.program_id)}</td>
            <td>${renderVersions(versions[i])}</td>
          </tr>`
        )
        .join("");
    } catch (error) {
      state.catalogLoadedFor = null;
      status($("catalog-status"), F.escapeHtml(error.message), "error");
    }
  }

  // ---------- unggah ----------

  function uploadMode() {
    return document.querySelector('input[name="upload-mode"]:checked').value;
  }

  function updateUploadContext() {
    const summary = contextSummary(context());
    $("upload-context-summary").textContent = summary === "semua dokumen"
      ? "Dokumen akan disimpan tanpa label periode/divisi/program."
      : `Dokumen akan diberi label: ${summary}.`;
  }

  function onUploadModeChange() {
    const existing = uploadMode() === "existing";
    $("new-doc-fields").hidden = existing;
    $("existing-doc-fields").hidden = !existing;
  }

  async function loadUploadView() {
    updateUploadContext();
    onUploadModeChange();
    if (!state.organizationId) return;

    const documents = await api(`/documents/${query({ organization_id: state.organizationId })}`);
    const select = $("existing-doc-select");
    const current = select.value;
    if (!documents.length) {
      select.innerHTML = `<option value="">Belum ada dokumen</option>`;
      return;
    }
    select.innerHTML = documents
      .map((doc) => `<option value="${doc.id}">${F.escapeHtml(doc.title)} (${F.escapeHtml(doc.document_type)})</option>`)
      .join("");
    if (documents.some((doc) => String(doc.id) === current)) select.value = current;
  }

  function previewText(content) {
    const limit = 4000;
    const text = String(content || "").replace(/\f/g, "\n\n──────── bagian/halaman berikutnya ────────\n\n");
    return text.length > limit
      ? `${text.slice(0, limit)}\n\n… (${(text.length - limit).toLocaleString("id-ID")} karakter lagi tidak ditampilkan)`
      : text;
  }

  function summaryRow(label, valueHtml) {
    return `<dt>${F.escapeHtml(label)}</dt><dd>${valueHtml}</dd>`;
  }

  async function runUpload(event) {
    event.preventDefault();
    if (state.uploading || !state.organizationId) return;

    const file = $("file-input").files[0];
    if (!file) return;

    let documentId = null;
    let documentLabel = "";
    let newDocument = null;

    if (uploadMode() === "existing") {
      documentId = Number($("existing-doc-select").value) || null;
      if (!documentId) {
        status($("upload-status"), "Pilih dokumen terlebih dahulu.", "warn");
        return;
      }
      documentLabel = $("existing-doc-select").selectedOptions[0].textContent;
    } else {
      const title = $("doc-title").value.trim();
      const type = $("doc-type").value.trim();
      if (!title || !type) {
        status($("upload-status"), "Judul dan jenis dokumen wajib diisi.", "warn");
        return;
      }
      newDocument = { title, document_type: type };
      documentLabel = title;
    }

    state.uploading = true;
    state.lastUploadedContentId = null;
    $("upload-button").disabled = true;
    $("upload-result").hidden = true;
    status($("upload-status"), "Mengunggah dan mengekstrak teks…", "info");

    try {
      if (newDocument) {
        const doc = await api("/documents/", {
          method: "POST",
          body: JSON.stringify({ organization_id: state.organizationId, ...newDocument, ...context() }),
        });
        documentId = doc.id;
      }

      const form = new FormData();
      form.append("file", file);

      let result;
      try {
        result = await api(`/documents/${documentId}/versions/upload`, { method: "POST", body: form });
      } catch (error) {
        // Jangan tinggalkan dokumen tanpa versi jika berkasnya ditolak.
        if (newDocument) await api(`/documents/${documentId}`, { method: "DELETE" }).catch(() => null);
        throw error;
      }

      state.catalogLoadedFor = null;
      const version = result.version;
      const ok = !result.extraction_error;

      $("upload-summary").innerHTML =
        summaryRow("Dokumen", F.escapeHtml(documentLabel)) +
        summaryRow("Versi", `v${version.version_number} ${statusBadge(version.processing_status)}`) +
        summaryRow("Berkas", F.escapeHtml(file.name)) +
        summaryRow("Hash SHA-256", `<code>${F.escapeHtml(version.file_hash)}</code>`) +
        summaryRow(
          "Ekstraksi",
          ok
            ? `${result.extracted_characters.toLocaleString("id-ID")} karakter · metode <code>${F.escapeHtml(result.extraction_method)}</code>`
            : `<span class="badge badge-error">gagal</span> ${F.escapeHtml(result.extraction_error)}`
        );

      if (ok) {
        const extracted = await api(
          `/documents/${documentId}/versions/${version.id}/extracted-contents/${result.extracted_content_id}`
        );
        $("extract-preview").textContent = previewText(extracted.content);
        state.lastUploadedContentId = result.extracted_content_id;
        refreshReviewCount();
        status($("upload-status"), "Berkas tersimpan dan teks berhasil diekstrak. Langkah berikutnya: review.", "");
      } else {
        status($("upload-status"), "Berkas tersimpan, tetapi teksnya tidak dapat diekstrak sehingga belum bisa dicari.", "warn");
      }

      $("extract-preview").hidden = !ok;
      $("open-review-button").hidden = !ok;
      $("upload-result").hidden = false;
      $("upload-form").reset();
      loadUploadView().catch(() => null);
    } catch (error) {
      status($("upload-status"), F.escapeHtml(error.message), "error");
    } finally {
      state.uploading = false;
      $("upload-button").disabled = false;
    }
  }

  // ---------- review ekstraksi ----------

  const REVIEW_LABELS = {
    needs_review: ["perlu review", "warn"],
    approved: ["disetujui", "ok"],
    rejected: ["ditolak", "error"],
  };

  const ACTION_LABELS = {
    approve: "menyetujui",
    reject: "menolak",
    correct: "mengoreksi teks",
    unpublish: "menarik dari pencarian",
    migrate: "migrasi sistem",
    publish: "memasukkan ke pencarian",
  };

  function reviewBadge(value) {
    const [label, kind] = REVIEW_LABELS[value] || [value || "—", "muted"];
    return `<span class="badge badge-${kind}">${F.escapeHtml(label)}</span>`;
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
      badge.title = `${queue.length} teks menunggu review`;
    } catch (_) {
      /* lencana hanya pelengkap */
    }
  }

  async function loadReviewQueue() {
    if (!state.organizationId) return;
    const filter = $("review-filter").value;
    const body = $("review-body");
    status($("review-status"), "Memuat antrean review…", "info");

    try {
      const items = await api(`/reviews/${query({ organization_id: state.organizationId, status: filter })}`);
      body.innerHTML = "";

      if (!items.length) {
        const empty = filter === "needs_review"
          ? "Tidak ada teks yang menunggu review."
          : "Tidak ada teks dengan status ini.";
        status($("review-status"), empty, filter === "needs_review" ? "" : "warn");
        return;
      }

      status($("review-status"), `${items.length} teks hasil ekstraksi.`, "");
      const selected = state.review.detail && state.review.detail.id;
      body.innerHTML = items
        .map(
          (item) => `
          <tr${item.id === selected ? ' class="selected"' : ""}>
            <th scope="row">${F.escapeHtml(item.document_title)}
              <div class="meta"><span class="chip chip-muted">${F.escapeHtml(item.document_type)}</span>
              <span class="chip chip-muted" title="Metode ekstraksi">${F.escapeHtml(item.extraction_method)}</span>
              <span class="chip chip-muted">${item.character_count.toLocaleString("id-ID")} karakter</span>
              ${item.has_correction ? '<span class="chip">dikoreksi</span>' : ""}</div>
            </th>
            <td>v${item.version_number}</td>
            <td>${reviewBadge(item.review_status)}</td>
            <td>${item.chunk_count ? `${item.chunk_count} potongan` : '<span class="missing" title="Belum masuk indeks pencarian">belum</span>'}</td>
            <td>${item.reviewed_by ? `${F.escapeHtml(item.reviewed_by)}<br><small>${F.escapeHtml(formatDateTime(item.reviewed_at))}</small>` : "—"}</td>
            <td><button type="button" class="secondary" data-review-id="${item.id}">Buka</button></td>
          </tr>`
        )
        .join("");
    } catch (error) {
      status($("review-status"), F.escapeHtml(error.message), "error");
    }
  }

  function reviewIsDirty() {
    const detail = state.review.detail;
    return Boolean(detail) && $("review-text").value !== state.review.baseline;
  }

  function updateDirty() {
    const dirty = reviewIsDirty();
    const detail = state.review.detail;
    $("review-dirty").hidden = !dirty;
    if (!detail) return;

    // Teks yang sudah disetujui hanya perlu disimpan ulang bila dikoreksi.
    const approved = detail.review_status === "approved";
    $("approve-button").hidden = approved && !dirty;
    $("approve-button").textContent = dirty
      ? (approved ? "Simpan koreksi & setujui ulang" : "Simpan koreksi & setujui")
      : "Setujui";
  }

  function closeReview(force) {
    if (!force && reviewIsDirty() && !window.confirm("Perubahan teks belum disimpan. Tetap tutup?")) return false;
    state.review.detail = null;
    $("review-detail").hidden = true;
    document.querySelectorAll("#review-body tr.selected").forEach((row) => row.classList.remove("selected"));
    return true;
  }

  function structureHint(method) {
    if (method === "pypdf-paged") return "Satu bagian per halaman PDF. Penanda batas halaman menentukan nomor halaman, jadi jangan dihapus atau ditambah.";
    if (method === "openpyxl-rows") return "Satu bagian per sheet. Baris pertama adalah nama sheet; setiap baris diawali nomor baris lalu tab. Ubah isi sel saja.";
    if (method === "python-docx-blocks") return "Satu blok per paragraf/baris tabel, dipisah baris kosong. Jangan menambah atau menghapus baris kosong pemisah.";
    return "Teks polos tanpa penanda lokasi.";
  }

  function renderReview(detail) {
    state.review.detail = detail;
    const editable = F.toEditable(detail.reviewed_content ?? detail.content);
    state.review.baseline = editable;

    $("review-detail-title").textContent = detail.document_title;
    $("review-detail-meta").innerHTML = [
      `<span class="chip chip-muted">${F.escapeHtml(detail.document_type)}</span>`,
      `<span class="chip chip-muted">versi ${detail.version_number}</span>`,
      `<span class="chip chip-muted">metode <code>${F.escapeHtml(detail.extraction_method)}</code></span>`,
      reviewBadge(detail.review_status),
      detail.chunk_count
        ? `<span class="badge badge-info">${detail.chunk_count} potongan di pencarian</span>`
        : `<span class="badge badge-muted">belum di pencarian</span>`,
    ].join(" ");

    $("review-warnings").innerHTML = detail.warnings.length
      ? `<div class="notice notice-warn"><strong>Perlu diperhatikan:</strong><ul>${detail.warnings
          .map((w) => `<li>${F.escapeHtml(w)}</li>`)
          .join("")}</ul></div>`
      : `<div class="notice">Tidak ada masalah kualitas yang terdeteksi otomatis. Tetap baca sekilas sebelum menyetujui.</div>`;

    $("review-structure-hint").textContent = structureHint(detail.extraction_method);
    $("review-text").value = editable;
    $("review-raw").textContent = F.toEditable(detail.content);
    $("review-raw-wrap").hidden = detail.reviewed_content === null;
    $("review-reset").hidden = detail.reviewed_content === null;
    $("review-note").value = "";

    const approved = detail.review_status === "approved";
    $("reject-button").hidden = detail.review_status === "rejected";
    $("publish-button").hidden = !approved;
    $("publish-button").textContent = detail.chunk_count ? "Indeks ulang" : "Masukkan ke pencarian";

    $("review-history").innerHTML = detail.history.length
      ? detail.history
          .map(
            (h) => `<li><strong>${F.escapeHtml(h.reviewer)}</strong> ${F.escapeHtml(ACTION_LABELS[h.action] || h.action)}
              · ${F.escapeHtml(formatDateTime(h.created_at))}${h.note ? ` — ${F.escapeHtml(h.note)}` : ""}</li>`
          )
          .join("")
      : '<li class="empty">Belum ada tindakan.</li>';

    updateDirty();
    $("review-detail").hidden = false;
    document.querySelectorAll("#review-body tr").forEach((row) => {
      const button = row.querySelector("[data-review-id]");
      row.classList.toggle("selected", Boolean(button) && Number(button.dataset.reviewId) === detail.id);
    });
  }

  async function openReview(id) {
    if (state.review.detail && state.review.detail.id !== id && !closeReview(false)) return;
    status($("review-action-status"), "");
    try {
      renderReview(await api(`/reviews/${id}`));
      $("review-detail").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      status($("review-status"), F.escapeHtml(error.message), "error");
    }
  }

  function setReviewBusy(busy) {
    state.review.busy = busy;
    ["approve-button", "reject-button", "publish-button", "review-close"].forEach((id) => ($(id).disabled = busy));
  }

  async function reviewAction(kind) {
    const detail = state.review.detail;
    if (!detail || state.review.busy) return;

    const reviewer = reviewerName();
    if (!reviewer) {
      status($("review-action-status"), "Isi nama reviewer di bagian atas terlebih dahulu.", "warn");
      $("reviewer-name").focus();
      return;
    }
    remember("dca.reviewer", reviewer);

    const note = $("review-note").value.trim();
    let path;
    let payload;

    if (kind === "reject") {
      if (!note) {
        status($("review-action-status"), "Tulis alasan penolakan di kolom catatan.", "warn");
        $("review-note").focus();
        return;
      }
      if (detail.chunk_count && !window.confirm(`Menolak akan menarik ${detail.chunk_count} potongan dari pencarian. Lanjutkan?`)) return;
      path = `/reviews/${detail.id}/reject`;
      payload = { reviewer, note };
    } else {
      const text = F.fromEditable($("review-text").value);
      const current = detail.reviewed_content ?? detail.content;
      if (text !== current && detail.chunk_count &&
          !window.confirm("Teks ini sudah ada di pencarian. Mengoreksinya akan menarik potongan lama; kamu perlu memasukkannya lagi. Lanjutkan?")) return;
      path = `/reviews/${detail.id}/approve`;
      payload = { reviewer, note: note || null, corrected_content: text !== current ? text : null };
    }

    setReviewBusy(true);
    status($("review-action-status"), "Menyimpan…", "info");
    try {
      const updated = await api(path, { method: "POST", body: JSON.stringify(payload) });
      renderReview(updated);
      let message = kind === "reject" ? "Teks ditolak dan tidak akan muncul di pencarian." : "Teks disetujui.";
      if (kind !== "reject" && !updated.chunk_count) message += " Klik “Masukkan ke pencarian” agar bisa dicari.";
      if (updated.cleanup_warning) message += ` Catatan: ${updated.cleanup_warning}`;
      status($("review-action-status"), F.escapeHtml(message), updated.cleanup_warning ? "warn" : "");
      state.catalogLoadedFor = null;
      loadReviewQueue();
      refreshReviewCount();
    } catch (error) {
      status($("review-action-status"), F.escapeHtml(error.message), "error");
    } finally {
      setReviewBusy(false);
    }
  }

  async function publishReviewed() {
    const detail = state.review.detail;
    if (!detail || state.review.busy) return;
    if (reviewIsDirty()) {
      status($("review-action-status"), "Ada perubahan teks yang belum disimpan. Setujui dulu koreksinya.", "warn");
      return;
    }

    setReviewBusy(true);
    status($("review-action-status"), "Memotong teks dan membuat embedding… (dokumen panjang bisa memakan beberapa menit)", "info");
    try {
      const result = await api(
        `/documents/${detail.document_id}/versions/${detail.document_version_id}/extracted-contents/${detail.id}/ingest`,
        { method: "POST" }
      );
      renderReview(await api(`/reviews/${detail.id}`));
      let message = `Selesai: ${result.chunk_count} potongan masuk ke indeks pencarian.`;
      if (result.cleanup_warning) message += ` Catatan: ${result.cleanup_warning}`;
      status($("review-action-status"), F.escapeHtml(message), result.cleanup_warning ? "warn" : "");
      state.catalogLoadedFor = null;
      loadReviewQueue();
    } catch (error) {
      status($("review-action-status"), `Gagal: ${F.escapeHtml(error.message)}`, "error");
    } finally {
      setReviewBusy(false);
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

      $("checklist-head").innerHTML = `<tr><th scope="col">Program</th>${data.required_types
        .map((t) => `<th scope="col">${F.escapeHtml(t.label)}</th>`)
        .join("")}</tr>`;

      if (!data.programs.length) {
        $("checklist-body").innerHTML = "";
        status($("checklist-status"), "Belum ada program dalam konteks ini. Program dibuat lewat API (/docs → Programs).", "warn");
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
    document.querySelector('input[name="upload-mode"][value="new"]').checked = true;
    $("doc-type").value = documentType;
    openUpload();
    $("doc-title").focus();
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
    if (!window.confirm("Batalkan tanda “tidak berlaku”? Status akan kembali menjadi belum ditemukan.")) return;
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
        openUpload();
        loadUploadView().then(() => {
          $("existing-doc-select").value = button.dataset.document;
        });
        break;
      case "review":
        $("review-filter").value = "needs_review";
        setResearcherMode(true);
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

  function openUpload() {
    showTab("docs");
    $("upload-panel").open = true;
    $("upload-panel").scrollIntoView({ block: "start" });
  }

  function setResearcherMode(on) {
    state.researcher = on;
    $("researcher-mode").checked = on;
    remember("dca.researcher", on ? "1" : "");
    document.querySelectorAll(".researcher-only").forEach((node) => { node.hidden = !on; });
    if (on && state.organizationId) refreshReviewCount();
    if (!on && !$("view-review").hidden) showTab("docs");
  }

  function wrap(fn) {
    return (...args) =>
      Promise.resolve(fn(...args)).catch((error) => showGlobal(error.message));
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("tab-ask").addEventListener("click", () => showTab("ask"));
    $("tab-docs").addEventListener("click", () => showTab("docs"));
    $("researcher-mode").addEventListener("change", (e) => setResearcherMode(e.target.checked));
    setResearcherMode(recall("dca.researcher") === "1");
    document.querySelectorAll('input[name="upload-mode"]').forEach((radio) =>
      radio.addEventListener("change", onUploadModeChange)
    );
    $("upload-form").addEventListener("submit", runUpload);
    $("open-review-button").addEventListener("click", () => {
      const id = state.lastUploadedContentId;
      setResearcherMode(true);
      showTab("review");
      if (id) openReview(id);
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
    $("review-text").addEventListener("input", updateDirty);
    $("review-reset").addEventListener("click", () => {
      if (!state.review.detail) return;
      $("review-text").value = F.toEditable(state.review.detail.content);
      updateDirty();
    });
    $("approve-button").addEventListener("click", () => reviewAction("approve"));
    $("reject-button").addEventListener("click", () => reviewAction("reject"));
    $("publish-button").addEventListener("click", publishReviewed);
    $("reviewer-name").value = recall("dca.reviewer") || "";
    window.addEventListener("beforeunload", (event) => {
      if (reviewIsDirty()) event.preventDefault();
    });
    $("org-select").addEventListener("change", wrap((e) => selectOrganization(Number(e.target.value))));
    ["period-select", "division-select", "program-select"].forEach((id) =>
      $(id).addEventListener("change", onContextChange)
    );
    $("ask-form").addEventListener("submit", runAsk);
    $("new-chat").addEventListener("click", () => {
      clearChat();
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
  });
})();

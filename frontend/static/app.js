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
    searching: false,
    uploading: false,
    // Hasil unggahan terakhir yang menunggu dimasukkan ke pencarian.
    pendingIngest: null,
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
    clearResults();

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

    fillSelect($("period-select"), periods, "Semua periode", null);
    refreshDependentSelects();

    if (!$("view-catalog").hidden) loadCatalog();
    if (!$("view-upload").hidden) loadUploadView();
  }

  // Divisi bergantung pada periode; program pada periode dan divisi.
  function refreshDependentSelects() {
    const periodId = selectedId($("period-select"));
    const divisionSelect = $("division-select");
    const programSelect = $("program-select");

    const divisions = state.divisions.filter((d) => periodId === null || d.period_id === periodId);
    fillSelect(divisionSelect, divisions, "Semua divisi", divisionSelect.value);

    const divisionId = selectedId(divisionSelect);
    const programs = state.programs.filter(
      (p) =>
        (periodId === null || p.period_id === periodId) &&
        (divisionId === null || p.division_id === divisionId)
    );
    fillSelect(programSelect, programs, "Semua program", programSelect.value);
  }

  function onContextChange() {
    refreshDependentSelects();
    state.catalogLoadedFor = null;
    clearResults();
    if (!$("view-catalog").hidden) loadCatalog();
    if (!$("view-upload").hidden) updateUploadContext();
  }

  // ---------- pencarian ----------

  function clearResults() {
    $("results").innerHTML = "";
    status($("search-status"), "");
  }

  function contextSummary(filters) {
    const parts = [];
    if (filters.period_id) parts.push(`periode ${state.names.period.get(filters.period_id) || filters.period_id}`);
    if (filters.division_id) parts.push(`divisi ${state.names.division.get(filters.division_id) || filters.division_id}`);
    if (filters.program_id) parts.push(`program ${state.names.program.get(filters.program_id) || filters.program_id}`);
    if (filters.latest_versions_only) parts.push("versi terbaru saja");
    return parts.length ? parts.join(" · ") : "seluruh dokumen organisasi";
  }

  function sourceContext(source) {
    return [source.period_name, source.division_name, source.program_name]
      .filter(Boolean)
      .map((name) => `<span class="chip">${F.escapeHtml(name)}</span>`)
      .join("");
  }

  function renderResult(result, rank, terms) {
    const source = result.source || {};
    const versionBadge = source.is_latest_version
      ? `<span class="badge badge-ok">versi ${source.version_number} · terbaru</span>`
      : `<span class="badge badge-warn" title="Ada versi yang lebih baru untuk dokumen ini">versi ${source.version_number} · bukan terbaru</span>`;

    return `
      <li class="result">
        <div class="result-head">
          <span class="rank" aria-label="Peringkat">${rank}</span>
          <div class="result-title">
            <h3>${F.escapeHtml(source.document_title || "Dokumen tanpa judul")}</h3>
            <div class="meta">
              <span class="locator">${F.escapeHtml(F.formatLocator(result.locator))}</span>
              <span class="chip chip-muted">${F.escapeHtml(source.document_type || "—")}</span>
              ${versionBadge}
              ${sourceContext(source)}
            </div>
          </div>
          <span class="score" title="Skor kemiripan kosinus antara pertanyaan dan potongan ini">
            <small>kemiripan</small>${F.formatScore(result.score)}
          </span>
        </div>
        <details class="excerpt" ${rank === 1 ? "open" : ""}>
          <summary>Tampilkan potongan dokumen</summary>
          <p>${F.highlight(result.content, terms)}</p>
          <p class="trace">Jejak sumber: <code>${F.escapeHtml(result.locator || "—")}</code></p>
        </details>
      </li>`;
  }

  async function runSearch(event) {
    event.preventDefault();
    if (state.searching || !state.organizationId) return;

    const text = $("query-input").value.trim();
    if (!text) return;

    const payload = {
      query: text,
      organization_id: state.organizationId,
      limit: Number($("limit-select").value),
      latest_versions_only: $("latest-only").checked,
      ...context(),
    };

    state.searching = true;
    $("search-button").disabled = true;
    $("results").innerHTML = "";
    status($("search-status"), "Mencari potongan dokumen yang relevan…", "info");

    try {
      const data = await api("/retrieval/search", { method: "POST", body: JSON.stringify(payload) });
      const filters = data.filters || payload;
      const terms = F.queryTerms(text);

      let message = `${data.result_count} potongan ditemukan dalam <strong>${F.escapeHtml(contextSummary(filters))}</strong>.`;
      if (data.result_count === 0) {
        message = `Tidak ada potongan dokumen dalam <strong>${F.escapeHtml(contextSummary(filters))}</strong>. ` +
          "Coba longgarkan filter konteks atau ubah kata kunci.";
      }
      if (data.excluded_count > 0) {
        message += ` ${data.excluded_count} hasil disembunyikan karena sumbernya tidak dapat dilacak.`;
      }
      status($("search-status"), message, data.result_count === 0 ? "warn" : "");

      $("results").innerHTML = data.results.map((r, i) => renderResult(r, i + 1, terms)).join("");
    } catch (error) {
      status($("search-status"), F.escapeHtml(error.message), "error");
    } finally {
      state.searching = false;
      $("search-button").disabled = false;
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
    const key = JSON.stringify([state.organizationId, context()]);
    if (!state.organizationId || state.catalogLoadedFor === key) return;
    state.catalogLoadedFor = key;

    const body = $("catalog-body");
    body.innerHTML = "";
    status($("catalog-status"), "Memuat dokumen…", "info");

    try {
      const documents = await api(`/documents/${query({ organization_id: state.organizationId, ...context() })}`);
      const versions = await Promise.all(
        documents.map((doc) => api(`/documents/${doc.id}/versions`).catch(() => []))
      );
      if (state.catalogLoadedFor !== key) return; // konteks berubah saat memuat

      if (!documents.length) {
        status($("catalog-status"), "Tidak ada dokumen dalam konteks ini.", "warn");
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
    $("upload-context-summary").textContent =
      summary === "seluruh dokumen organisasi"
        ? "belum ada label (dokumen tidak akan muncul saat pencarian difilter)."
        : `${summary}.`;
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
    state.pendingIngest = null;
    $("upload-button").disabled = true;
    $("upload-result").hidden = true;
    status($("ingest-status"), "");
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
        state.pendingIngest = { documentId, versionId: version.id, extractedId: result.extracted_content_id };
        status($("upload-status"), "Berkas tersimpan dan teks berhasil diekstrak. Periksa cuplikannya di bawah.", "");
      } else {
        status($("upload-status"), "Berkas tersimpan, tetapi teksnya tidak dapat diekstrak sehingga belum bisa dicari.", "warn");
      }

      $("extract-preview").hidden = !ok;
      $("ingest-button").hidden = !ok;
      $("ingest-button").disabled = false;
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

  async function runIngest() {
    const pending = state.pendingIngest;
    if (!pending) return;

    $("ingest-button").disabled = true;
    status($("ingest-status"), "Memotong teks dan membuat embedding… (dokumen panjang bisa memakan beberapa menit)", "info");

    try {
      const result = await api(
        `/documents/${pending.documentId}/versions/${pending.versionId}/extracted-contents/${pending.extractedId}/ingest`,
        { method: "POST" }
      );
      state.pendingIngest = null;
      let message = `Selesai: ${result.chunk_count} potongan masuk ke indeks pencarian.`;
      if (result.cleanup_warning) message += ` Catatan: ${F.escapeHtml(result.cleanup_warning)}`;
      status($("ingest-status"), message, result.cleanup_warning ? "warn" : "");
      $("ingest-button").hidden = true;
    } catch (error) {
      $("ingest-button").disabled = false;
      status($("ingest-status"), `Gagal: ${F.escapeHtml(error.message)}`, "error");
    }
  }

  // ---------- navigasi ----------

  function showTab(name) {
    ["search", "catalog", "upload"].forEach((tab) => {
      const active = tab === name;
      $(`tab-${tab}`).setAttribute("aria-selected", String(active));
      $(`view-${tab}`).hidden = !active;
    });
    if (name === "catalog") loadCatalog();
    if (name === "upload") wrap(loadUploadView)();
  }

  function wrap(fn) {
    return (...args) =>
      Promise.resolve(fn(...args)).catch((error) => showGlobal(error.message));
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("tab-search").addEventListener("click", () => showTab("search"));
    $("tab-catalog").addEventListener("click", () => showTab("catalog"));
    $("tab-upload").addEventListener("click", () => showTab("upload"));
    document.querySelectorAll('input[name="upload-mode"]').forEach((radio) =>
      radio.addEventListener("change", onUploadModeChange)
    );
    $("upload-form").addEventListener("submit", runUpload);
    $("ingest-button").addEventListener("click", runIngest);
    $("org-select").addEventListener("change", wrap((e) => selectOrganization(Number(e.target.value))));
    ["period-select", "division-select", "program-select"].forEach((id) =>
      $(id).addEventListener("change", onContextChange)
    );
    $("latest-only").addEventListener("change", clearResults);
    $("search-form").addEventListener("submit", runSearch);
    $("query-input").addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        $("search-form").requestSubmit();
      }
    });

    wrap(loadOrganizations)();
  });
})();

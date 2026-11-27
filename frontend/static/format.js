// Fungsi murni untuk menampilkan data retrieval.
// Dipakai di browser (global DCAFormat) dan diuji dengan node --test.
(function (root) {
  "use strict";

  function range(start, end) {
    return start === end ? String(start) : `${start}–${end}`;
  }

  // Locator dari backend:
  //   extracted_content:{id}:chunk:{i}
  //   ...:page:N | :pages:N-M                 (PDF)
  //   ...:block:N | :blocks:N-M               (DOCX)
  //   ...:sheet:{nama}:row:N | :rows:N-M      (XLSX)
  function parseLocator(locator) {
    const result = { kind: "unknown", chunk: null, sheet: null, start: null, end: null };
    if (typeof locator !== "string") return result;

    const chunk = locator.match(/:chunk:(\d+)/);
    if (chunk) result.chunk = Number(chunk[1]);

    const tail = chunk ? locator.slice(chunk.index + chunk[0].length) : "";
    let rest = tail;

    const sheet = rest.match(/^:sheet:(.+?)(?=:rows?:)/);
    if (sheet) {
      result.sheet = sheet[1];
      rest = rest.slice(sheet[0].length);
    }

    const unit = rest.match(/^:(page|pages|block|blocks|row|rows):(\d+)(?:-(\d+))?$/);
    if (unit) {
      const kinds = { page: "page", pages: "page", block: "block", blocks: "block", row: "row", rows: "row" };
      result.kind = kinds[unit[1]];
      result.start = Number(unit[2]);
      result.end = unit[3] ? Number(unit[3]) : result.start;
    } else if (chunk && tail === "") {
      result.kind = "chunk";
    }

    return result;
  }

  function formatLocator(locator) {
    const parsed = parseLocator(locator);
    const span = parsed.start === null ? "" : range(parsed.start, parsed.end);

    switch (parsed.kind) {
      case "page":
        return `hlm. ${span}`;
      case "block":
        return `blok ${span}`;
      case "row":
        return parsed.sheet ? `sheet “${parsed.sheet}”, baris ${span}` : `baris ${span}`;
      case "chunk":
        return `potongan #${parsed.chunk + 1} (tanpa nomor halaman)`;
      default:
        return locator ? String(locator) : "lokasi tidak tersedia";
    }
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  // Kata kueri (>= 3 huruf) untuk ditandai pada potongan teks.
  function queryTerms(query) {
    const seen = new Set();
    return String(query || "")
      .toLowerCase()
      .split(/[^\p{L}\p{N}]+/u)
      .filter((term) => term.length >= 3 && !seen.has(term) && seen.add(term));
  }

  function highlight(text, terms) {
    const safe = escapeHtml(text);
    if (!terms || terms.length === 0) return safe;
    const pattern = terms
      .map((term) => escapeHtml(term).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
      .sort((a, b) => b.length - a.length)
      .join("|");
    return safe.replace(new RegExp(`(${pattern})`, "giu"), "<mark>$1</mark>");
  }

  function formatScore(score) {
    return typeof score === "number" && Number.isFinite(score) ? score.toFixed(3) : "—";
  }

  // Teks ekstraksi memakai form feed (\f) sebagai batas halaman PDF /
  // sheet XLSX. Di editor, batas itu ditampilkan sebagai baris penanda
  // yang terlihat, lalu dikembalikan persis saat disimpan.
  const BOUNDARY = "════════ batas halaman/sheet (jangan dihapus) ════════";
  const BOUNDARY_PATTERN = /\n?════════ batas halaman\/sheet \(jangan dihapus\) ════════\n?/;

  function toEditable(content) {
    return String(content ?? "").split("\f").join(`\n${BOUNDARY}\n`);
  }

  function fromEditable(text) {
    return String(text ?? "").replace(/\r\n/g, "\n").split(BOUNDARY_PATTERN).join("\f");
  }

  // Status jawaban chat (DR06): label untuk pengguna awam.
  const ANSWER_STATUS = {
    answered: { label: "Terjawab dari dokumen", kind: "ok", hint: "Semua bagian jawaban didukung sumber." },
    partial: { label: "Terjawab sebagian", kind: "warn", hint: "Sebagian informasi tidak ada atau tidak bersumber." },
    insufficient_evidence: { label: "Tidak ada di dokumen", kind: "muted", hint: "Dokumen yang tersedia tidak memuat jawabannya." },
    conflict: { label: "Sumber bertentangan", kind: "error", hint: "Dokumen memberi informasi berbeda; periksa sumbernya." },
  };

  function answerStatus(value) {
    return ANSWER_STATUS[value] || { label: "Status tidak dikenal", kind: "muted", hint: "" };
  }

  const api = {
    parseLocator, formatLocator, escapeHtml, queryTerms, highlight, formatScore,
    toEditable, fromEditable, BOUNDARY, answerStatus,
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.DCAFormat = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

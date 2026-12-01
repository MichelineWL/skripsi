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

  // Potongan sumber berisi teks hasil ekstraksi: baris tabel Word ditulis
  // "Kolom: isi | Kolom: isi", baris Excel diawali "Baris N: ". Untuk
  // pembaca, baris seperti itu ditampilkan sebagai tabel sungguhan.
  const KEYED_CELL = /^([^:|]{1,60}):\s?(.*)$/;

  function splitCells(line) {
    return line.split(" | ").map((cell) => cell.trim());
  }

  function parseTableLine(line) {
    const cells = splitCells(line);
    const keyed = cells.map((cell) => cell.match(KEYED_CELL));
    if (cells.length > 1 && keyed.every(Boolean)) {
      return { kind: "keyed", cells: keyed.map((m) => [m[1].trim(), m[2].trim()]) };
    }
    if (cells.length > 1) return { kind: "plain", cells };
    return null;
  }

  function tableHtml(rows) {
    const columns = [];
    rows.forEach((row) => {
      if (row.kind === "keyed") row.cells.forEach(([key]) => { if (!columns.includes(key)) columns.push(key); });
    });
    // Baris judul tabel ("Waktu | Kegiatan | ...") tidak perlu diulang bila
    // kolomnya sudah dipakai sebagai kepala tabel.
    const body = rows.filter((row) => !(row.kind === "plain" && columns.length
      && row.cells.every((cell) => columns.includes(cell))));
    if (!columns.length) {
      return `<table class="excerpt-table"><tbody>${body.map((row) =>
        `<tr>${row.cells.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    }
    const head = `<thead><tr>${columns.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
    const lines = body.map((row) => {
      if (row.kind === "plain") {
        return `<tr>${columns.map((_, i) => `<td>${escapeHtml(row.cells[i] || "")}</td>`).join("")}</tr>`;
      }
      const values = new Map(row.cells);
      return `<tr>${columns.map((c) => `<td>${escapeHtml(values.get(c) || "")}</td>`).join("")}</tr>`;
    }).join("");
    return `<table class="excerpt-table">${head}<tbody>${lines}</tbody></table>`;
  }

  function excerptHtml(text) {
    const out = [];
    let table = [];
    let paragraph = [];
    const flushTable = () => { if (table.length) out.push(tableHtml(table)); table = []; };
    const flushParagraph = () => {
      if (paragraph.length) out.push(`<p>${paragraph.map(escapeHtml).join("<br>")}</p>`);
      paragraph = [];
    };

    String(text ?? "").replace(/\r\n/g, "\n").split("\n").forEach((raw) => {
      let line = raw.trim();
      if (!line) {
        flushParagraph();
        return;
      }
      const sheet = line.match(/^Sheet:\s*(.+)$/);
      if (sheet) {
        flushParagraph();
        flushTable();
        out.push(`<p class="excerpt-label">Sheet ${escapeHtml(sheet[1])}</p>`);
        return;
      }
      line = line.replace(/^Baris \d+:\s*/, "");
      const heading = line.match(/^#{1,6}\s+(.+)$/);
      if (heading) {
        flushParagraph();
        flushTable();
        out.push(`<p class="excerpt-heading">${escapeHtml(heading[1])}</p>`);
        return;
      }
      const row = parseTableLine(line);
      if (row) {
        flushParagraph();
        table.push(row);
        return;
      }
      flushTable();
      // Sel tunggal Excel ("A: teks") cukup ditampilkan isinya.
      const single = line.match(/^[A-Z]{1,3}:\s(.+)$/);
      paragraph.push(single ? single[1] : line);
    });
    flushParagraph();
    flushTable();
    return out.join("");
  }

  // Nama bawaan ponsel/pemindai ("WhatsApp Image ...", "IMG_2026...") tidak
  // menjelaskan isi. Sama dengan app/services/title_service.py.
  const GENERIC_TITLE = new RegExp([
    /whats ?app/,
    /^(img|image|gambar|foto|photo|pic|pxl|dsc|dcim|mvimg|vid|video)\b/,
    /^(img|pxl|dsc|dscn|mvimg|vid)[\s_-]*\d/,
    /^(screenshot|screen shot|tangkapan layar|capture)/,
    /^(scan|scanned|camscanner|adobe scan|genius scan|doc scanner)/,
    /^(untitled|tanpa judul|dokumen tanpa judul|new document|dokumen baru|document|dokumen|doc|file|berkas|download|unduhan)\s*\d*$/,
    /^(telegram|line|signal)[\s_-]/,
  ].map((p) => `(?:${p.source})`).join("|"), "i");

  function isGenericTitle(title) {
    const name = String(title || "").trim().replace(/\.[a-z0-9]{2,5}$/i, "").replace(/_+/g, " ").trim();
    if (!name) return true;
    if (GENERIC_TITLE.test(name)) return true;
    return name.replace(/[^a-zA-Z]/g, "").length < 3;
  }

  const api = {
    parseLocator, formatLocator, escapeHtml, queryTerms, highlight, formatScore,
    toEditable, fromEditable, BOUNDARY, answerStatus, excerptHtml, isGenericTitle,
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.DCAFormat = api;
})(typeof globalThis !== "undefined" ? globalThis : this);

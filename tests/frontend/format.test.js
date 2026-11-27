// Jalankan: node --test tests/frontend/format.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const F = require("../../frontend/static/format.js");

const base = "extracted_content:7:chunk:4";

test("locator PDF", () => {
  assert.equal(F.formatLocator(`${base}:page:12`), "hlm. 12");
  assert.equal(F.formatLocator(`${base}:pages:12-14`), "hlm. 12–14");
});

test("locator DOCX", () => {
  assert.equal(F.formatLocator(`${base}:block:3`), "blok 3");
  assert.equal(F.formatLocator(`${base}:blocks:40-55`), "blok 40–55");
});

test("locator XLSX, termasuk nama sheet berspasi", () => {
  assert.equal(F.formatLocator(`${base}:sheet:General:rows:1-34`), "sheet “General”, baris 1–34");
  assert.equal(F.formatLocator(`${base}:sheet:RAB Main Event:row:7`), "sheet “RAB Main Event”, baris 7");
  assert.deepEqual(F.parseLocator(`${base}:sheet:A-B:rows:2-9`), {
    kind: "row", chunk: 4, sheet: "A-B", start: 2, end: 9,
  });
});

test("locator lama tanpa halaman", () => {
  assert.equal(F.formatLocator(base), "potongan #5 (tanpa nomor halaman)");
});

test("locator tak dikenal dikembalikan apa adanya", () => {
  assert.equal(F.formatLocator("page:3"), "page:3");
  assert.equal(F.formatLocator(null), "lokasi tidak tersedia");
});

test("highlight meng-escape HTML sebelum menandai", () => {
  const html = F.highlight("<b>Dana</b> kegiatan & dana", F.queryTerms("dana"));
  assert.equal(html, "&lt;b&gt;<mark>Dana</mark>&lt;/b&gt; kegiatan &amp; <mark>dana</mark>");
});

test("queryTerms membuang kata pendek dan duplikat", () => {
  assert.deepEqual(F.queryTerms("Apa SOP rab, RAB di 2026?"), ["apa", "sop", "rab", "2026"]);
});

test("formatScore", () => {
  assert.equal(F.formatScore(0.81234), "0.812");
  assert.equal(F.formatScore(undefined), "—");
});

test("toEditable/fromEditable bolak-balik tanpa mengubah teks", () => {
  const samples = [
    "Hal 1\fHal 2\f\fHal 4",
    "\fawal kosong",
    "General\n1\tA\n2\tB\fSheet 2\n1\tC",
    "baris akhir\n\fberikut",
    "tanpa pemisah",
  ];
  for (const sample of samples) {
    assert.equal(F.fromEditable(F.toEditable(sample)), sample);
  }
});

test("toEditable menampilkan penanda batas yang terlihat", () => {
  assert.equal(F.toEditable("A\fB"), `A\n${F.BOUNDARY}\nB`);
});

test("fromEditable menormalkan CRLF dari textarea", () => {
  assert.equal(F.fromEditable(`A\r\n${F.BOUNDARY}\r\nB`), "A\fB");
});

test("label status jawaban", () => {
  assert.equal(F.answerStatus("answered").kind, "ok");
  assert.equal(F.answerStatus("insufficient_evidence").label, "Tidak ada di dokumen");
  assert.equal(F.answerStatus("conflict").label, "Sumber bertentangan");
  assert.equal(F.answerStatus("aneh").kind, "muted");
});

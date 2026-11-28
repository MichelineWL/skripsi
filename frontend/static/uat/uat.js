/* Formulir UAT Document Continuity Assistant (diisi mandiri oleh peserta).
 *
 * Delapan langkah: persetujuan -> data diri -> skenario -> bagian pertama ->
 * bagian kedua -> fitur (melihat) -> fitur (mengelola) -> penutup.
 * Kode peserta dan kelompok diberikan server saat data diri dikirim; urutan
 * cara (manual/chatbot) dan set tugas (A/B) mengikuti kelompok.
 * Kunci jawaban tidak disimpan di halaman ini.
 */
(function () {
  "use strict";

  const FORM_VERSION = "uat-fkd-2026-11-29b";
  const DRAFT_KEY = "dca.uat.draft.v2";
  const PARTICIPANT_KEY = "dca.participant"; // dibaca prototipe untuk log jawaban
  const FILES = {
    zip: "berkas/Dokumen_FKD.zip",
    rundown: "berkas/FKD_D06_Rundown_Hari_H_FKD_2027.xlsx",
    timeline2: "berkas/FKD_D02_Timeline_FKD_2027_v2.xlsx",
  };

  // ---------- isi formulir ----------

  const TASKS = {
    A1: {
      peran: "anggota Divisi Humas",
      situasi: "Seminggu sebelum acara, Anda masih sibuk mengurus publikasi. Seorang anggota Divisi Logistik menghubungi Anda dan meminta data pendaftar. Anda belum tahu mengapa Logistik membutuhkannya sekarang.",
      tugas: "Apa yang sebaiknya Anda lakukan terhadap permintaan tersebut, dan apa akibatnya apabila ditunda?",
    },
    A2: {
      peran: "anggota Divisi Humas",
      situasi: "Ketua meminta Anda menyusun jadwal publikasi FKD 2027, termasuk tanggal unggahan pertama di media sosial.",
      tugas: "Kapan sebaiknya publikasi pertama dijadwalkan? Jelaskan dasar keputusan Anda.",
    },
    A3: {
      peran: "anggota Divisi Logistik",
      situasi: "Tiga minggu sebelum acara, Anda harus mengonfirmasi sewa sound system. Ketua menyarankan memakai vendor yang sama dengan tahun lalu agar lebih aman.",
      tugas: "Vendor mana yang akan Anda hubungi? Jika informasinya tidak tersedia, apa yang akan Anda lakukan?",
    },
    B1: {
      peran: "anggota Divisi Logistik",
      situasi: "Satu minggu sebelum acara, pihak kampus membatalkan ruangan yang telah dipesan. Anda berhasil memperoleh ruangan pengganti di gedung lain.",
      tugas: "Langkah apa yang perlu Anda lakukan setelah ini agar acara tidak terganggu?",
    },
    B2: {
      peran: "Ketua FKD 2027",
      situasi: "Panitia 2027 akan mulai bekerja minggu depan. Sebelum rapat perdana, Anda ingin memastikan tidak ada bahan dari panitia 2026 yang tertinggal.",
      tugas: "Apakah serah terima dari panitia 2026 sudah lengkap? Jika belum, apa saja yang masih kurang?",
    },
    B3: {
      peran: "anggota Divisi Sponsorship",
      situasi: "Saat presentasi, calon sponsor menanyakan mengapa FKD menargetkan 400 peserta. Mereka ingin memastikan angka itu masuk akal sebelum memberi dana.",
      tugas: "Bagaimana Anda menjelaskan alasan target tersebut? Jika informasinya tidak tersedia, apa yang akan Anda lakukan?",
    },
  };

  const SETS = { A: ["A1", "A2", "A3"], B: ["B1", "B2", "B3"] };

  // Kelompok -> [[cara, set] bagian pertama, [cara, set] bagian kedua]
  const ORDER = {
    1: [["manual", "A"], ["dca", "B"]],
    2: [["dca", "A"], ["manual", "B"]],
    3: [["manual", "B"], ["dca", "A"]],
    4: [["dca", "B"], ["manual", "A"]],
  };

  const METHOD = {
    manual: { judul: "Mencari secara manual", singkat: "membuka dokumen dan mencari secara manual" },
    dca: { judul: "Menggunakan chatbot", singkat: "menggunakan chatbot" },
  };

  const FLAGS = [
    ["tidak_tersedia", "Informasinya tidak saya temukan"],
    ["bertentangan", "Saya menemukan informasi yang saling bertentangan"],
    ["belum_lengkap", "Informasinya belum lengkap"],
  ];

  const FEATURE_VIEW = [
    {
      id: "C1", judul: "Melihat daftar dokumen",
      langkah: ["Pada prototipe, klik menu <b>Dokumen</b> di panel kiri.", "Perhatikan daftar berkas beserta kolom <b>Status</b>."],
      pertanyaan: "Berapa dokumen yang ditampilkan, dan apa statusnya?",
    },
    {
      id: "C2", judul: "Membuka isi dokumen",
      langkah: ["Pada menu <b>Dokumen</b>, klik salah satu nama berkas.", "Baca isi yang tampil, lalu tutup jendelanya."],
      pertanyaan: "Dokumen apa yang Anda buka, dan apa satu hal yang Anda baca di dalamnya?",
    },
    {
      id: "C3", judul: "Melihat kelengkapan dokumen",
      langkah: ["Pada menu <b>Dokumen</b>, perhatikan kotak <b>Kelengkapan dokumen</b> di bagian atas.", "Baca jenis dokumen yang ditandai <b>Belum ada</b>."],
      pertanyaan: "Jenis dokumen apa saja yang menurut sistem belum ada?",
    },
  ];

  const FEATURE_MANAGE = [
    {
      id: "C4", judul: "Mengunggah dokumen baru",
      situasi: "Divisi Acara baru menyelesaikan rundown hari H dan meminta Anda menyimpannya di sistem.",
      unduh: ["rundown", "Unduh berkas rundown"],
      langkah: [
        "Unduh berkas rundown melalui tombol di atas.",
        "Pada menu <b>Dokumen</b>, klik <b>Unggah</b>, lalu pilih berkas yang baru diunduh.",
        "Pastikan <b>Dokumen baru</b> terpilih. Pada jenis dokumen pilih <b>Lainnya</b>, lalu ketik <b>rundown</b>.",
        "Klik <b>Unggah</b> dan perhatikan status berkas tersebut di daftar.",
      ],
      pertanyaan: "Apa status dokumen rundown setelah diunggah?",
    },
    {
      id: "C5", judul: "Mengunggah versi terbaru dokumen",
      situasi: "Timeline FKD 2027 telah diperbarui. Versi terbaru perlu disimpan tanpa menghapus versi lama.",
      unduh: ["timeline2", "Unduh timeline versi terbaru"],
      langkah: [
        "Unduh timeline versi terbaru melalui tombol di atas.",
        "Pada baris Timeline di menu <b>Dokumen</b>, klik ikon <b>Unggah versi baru</b> (panah ke atas), pilih berkas tersebut, lalu klik <b>Unggah</b>.",
        "Klik tulisan <b>2 versi, lihat riwayat</b> pada baris Timeline.",
      ],
      pertanyaan: "Versi apa saja yang tercatat untuk Timeline?",
    },
    {
      id: "C6", judul: "Memeriksa dokumen baru",
      situasi: "Dokumen yang baru diunggah belum dapat digunakan chatbot sebelum diperiksa. Anda diminta memeriksa dokumen rundown.",
      langkah: [
        "Klik menu <b>Pemeriksaan</b>, lalu pilih dokumen rundown dari daftar <b>Perlu diperiksa</b>.",
        "Baca isinya, lalu jawab pertanyaan <b>Apakah isi dokumen ini sudah benar?</b>",
        "Pada bagian <b>Bantu lengkapi informasinya</b>, klik <b>Buat pertanyaan dengan AI</b>, lalu jawab pertanyaan yang muncul. Karena skenarionya fiktif, Anda boleh memberi jawaban perkiraan yang wajar.",
        "Isi <b>Nama pemeriksa</b> dengan nama panggilan Anda, lalu klik <b>Simpan dan jadikan siap ditanya</b>.",
      ],
      pertanyaan: "Apakah pertanyaan buatan AI sesuai dengan isi dokumen? Jelaskan singkat.",
    },
    {
      id: "C7", judul: "Bertanya tentang dokumen baru",
      situasi: "Anda ingin memastikan chatbot sudah dapat menjawab berdasarkan dokumen rundown yang baru diperiksa.",
      langkah: [
        "Klik menu <b>Chatbot</b>, lalu <b>Percakapan baru</b>.",
        "Ajukan pertanyaan Anda sendiri tentang isi rundown atau tentang hal yang Anda isi saat pemeriksaan.",
        "Perhatikan jawaban dan bagian <b>Sumber</b>.",
      ],
      pertanyaan: "Tuliskan pertanyaan yang Anda ajukan dan ringkasan jawaban chatbot beserta sumber yang disebut.",
    },
  ];

  const LIKERT_SEARCH = [
    ["K1", "Saya dapat memahami informasi yang saya temukan dengan jelas."],
    ["K2", "Saya mudah mengetahui dari dokumen mana informasi tersebut berasal."],
    ["K3", "Informasi yang saya temukan cukup untuk menyelesaikan tugas."],
    ["K4", "Saya yakin jawaban saya benar."],
    ["K5", "Saya akan menggunakan cara ini apabila menjadi panitia baru."],
  ];

  const LIKERT_FEATURE = [
    ["K6", "Fitur dokumen (daftar, isi dokumen, dan riwayat versi) mudah digunakan."],
    ["K7", "Tanda kelengkapan membantu saya mengetahui dokumen yang belum tersedia."],
    ["K8", "Proses unggah dan pemeriksaan dokumen mudah dipahami."],
    ["K9", "Pertanyaan dari sistem saat pemeriksaan membantu melengkapi informasi yang belum tertulis."],
    ["K10", "Secara keseluruhan, prototipe ini membantu proses serah terima kepanitiaan."],
  ];

  const REFLECTION = [
    "Dari kedua cara mencari informasi, mana yang lebih membantu Anda memahami pekerjaan panitia sebelumnya? Mengapa?",
    "Bagian mana dari chatbot yang paling membantu, dan bagian mana yang membingungkan?",
    "Apakah sumber dan status jawaban (terjawab, sebagian, tidak ada di dokumen, bertentangan) membantu Anda menilai apakah jawaban dapat dipercaya?",
    "Ketika sistem menyatakan bahwa informasi tidak tersedia atau bertentangan, apa yang akan Anda lakukan selanjutnya?",
    "Informasi apa yang masih Anda cari tetapi tidak Anda temukan?",
    "Apabila Anda yang menyerahkan dokumen kepada panitia berikutnya, apakah Anda bersedia menjawab pertanyaan tambahan dari sistem saat pemeriksaan? Mengapa?",
    "Apakah Anda mengalami kendala teknis selama pengisian? Jika ya, jelaskan.",
    "Apakah ada masukan lain untuk sistem ini?",
  ];

  const CONSENT = [
    ["usia", "Saya berusia 18–23 tahun."],
    ["status", "Saya mahasiswa aktif atau alumni."],
    ["organisasi", "Saya pernah menjadi pengurus organisasi mahasiswa atau panitia kegiatan mahasiswa."],
    ["sukarela", "Saya telah membaca penjelasan di atas dan bersedia ikut secara sukarela. Saya memahami bahwa saya dapat berhenti kapan saja."],
    ["data", "Saya mengizinkan jawaban saya digunakan untuk penelitian tanpa menampilkan nama saya."],
  ];

  // ---------- keadaan ----------

  let state = freshState();

  function freshState() {
    return { index: 0, answers: {}, startedAt: null, submitted: null, code: null, group: null };
  }

  function saveDraft() {
    try { localStorage.setItem(DRAFT_KEY, JSON.stringify(state)); } catch (_) { /* opsional */ }
  }

  function loadDraft() {
    try {
      const raw = localStorage.getItem(DRAFT_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  function clearDraft() {
    try { localStorage.removeItem(DRAFT_KEY); } catch (_) { /* opsional */ }
  }

  const A = () => state.answers;

  // ---------- susunan langkah ----------

  function buildSteps() {
    const steps = [
      { id: "welcome", render: renderWelcome, nav: false },
      { id: "consent", title: "Persetujuan", render: renderConsent, validate: validateConsent },
      { id: "profile", title: "Data diri", render: renderProfile, validate: validateProfile, beforeLeave: registerParticipant },
      { id: "scenario", title: "Cerita dan petunjuk", render: renderScenario },
    ];

    const order = ORDER[state.group] || ORDER[1];
    order.forEach(([method, set], partIndex) => {
      const part = partIndex + 1;
      steps.push({
        id: `bagian${part}`, title: `Bagian ${part}: ${METHOD[method].judul}`,
        render: () => renderSearchPart(part, method, set),
        validate: () => validateLikert(`kuesioner${part}`, LIKERT_SEARCH),
        onEnter: () => stamp(`bagian${part}.mulai`),
        onLeave: () => stamp(`bagian${part}.selesai`, true),
      });
    });

    steps.push({
      id: "fitur1", title: "Bagian 3: Fitur dokumen",
      render: () => renderFeaturePage(FEATURE_VIEW, "Bagian 3", "Mencoba fitur dokumen",
        "Pada bagian ini Anda mencoba fitur prototipe selain chatbot. Kerjakan tugas berikut secara berurutan."),
      validate: () => validateFeatures(FEATURE_VIEW),
      onEnter: () => stamp("fitur1.mulai"),
      onLeave: () => stamp("fitur1.selesai", true),
    });
    steps.push({
      id: "fitur2", title: "Bagian 4: Unggah dan pemeriksaan",
      render: () => renderFeaturePage(FEATURE_MANAGE, "Bagian 4", "Mengunggah dan memeriksa dokumen",
        "Pada bagian ini Anda menambahkan dokumen ke sistem, memeriksanya, lalu menanyakannya ke chatbot."),
      validate: () => validateFeatures(FEATURE_MANAGE),
      onEnter: () => stamp("fitur2.mulai"),
      onLeave: () => stamp("fitur2.selesai", true),
    });
    steps.push({
      id: "closing", title: "Penutup", render: renderClosing,
      validate: () => validateLikert("kuesioner3", LIKERT_FEATURE),
      nextLabel: "Kirim jawaban",
    });
    steps.push({ id: "done", render: renderDone, nav: false });
    return steps;
  }

  let steps = buildSteps();

  function stamp(key, overwrite) {
    if (overwrite || !A()[key]) A()[key] = new Date().toISOString();
  }

  // ---------- util ----------

  const $ = (id) => document.getElementById(id);

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function textField(key, label, opts = {}) {
    const value = esc(A()[key] || "");
    const hint = opts.hint ? ` <span class="hint">${opts.hint}</span>` : "";
    const input = opts.single
      ? `<input type="text" id="f-${esc(key)}" data-key="${esc(key)}" value="${value}" maxlength="${opts.max || 200}" autocomplete="off">`
      : `<textarea id="f-${esc(key)}" data-key="${esc(key)}" maxlength="${opts.max || 3000}">${value}</textarea>`;
    return `<div class="field"><label for="f-${esc(key)}">${label}${hint}</label>${input}</div>`;
  }

  function radioField(key, legend, options) {
    const current = A()[key];
    return `<fieldset class="field"><legend>${legend}</legend>${options.map(([value, label]) =>
      `<label class="choice"><input type="radio" name="${esc(key)}" data-key="${esc(key)}" value="${esc(value)}" ${String(current) === String(value) ? "checked" : ""}> <span>${label}</span></label>`
    ).join("")}</fieldset>`;
  }

  function checkboxGroup(key, legend, options) {
    const current = A()[key] || [];
    return `<fieldset class="field"><legend>${legend}</legend>${options.map(([value, label]) =>
      `<label class="choice"><input type="checkbox" data-group="${esc(key)}" value="${esc(value)}" ${current.includes(value) ? "checked" : ""}> <span>${label}</span></label>`
    ).join("")}</fieldset>`;
  }

  function scaleField(key, legend, low, high) {
    const current = A()[key];
    return `<fieldset class="field"><legend>${legend} <span class="hint">(1 = ${low}, 5 = ${high})</span></legend><div class="scale">${[1, 2, 3, 4, 5].map((n) =>
      `<label><input type="radio" name="${esc(key)}" data-key="${esc(key)}" value="${n}" ${String(current) === String(n) ? "checked" : ""}>${n}</label>`
    ).join("")}</div></fieldset>`;
  }

  function likertTable(key, items) {
    const rows = items.map(([id, text]) => {
      const name = `${key}.${id}`;
      const current = A()[name];
      return `<tr><td>${esc(text)}</td>${[1, 2, 3, 4, 5].map((n) =>
        `<td><input type="radio" name="${esc(name)}" data-key="${esc(name)}" value="${n}" aria-label="${esc(id)} nilai ${n}" ${String(current) === String(n) ? "checked" : ""}></td>`
      ).join("")}</tr>`;
    }).join("");
    return `<p class="likert-legend">1 = sangat tidak setuju &middot; 2 = tidak setuju &middot; 3 = netral &middot; 4 = setuju &middot; 5 = sangat setuju</p>
      <table class="likert"><tr><th>Pernyataan</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th></tr>${rows}</table>`;
  }

  function validateLikert(key, items) {
    const missing = items.filter(([id]) => !A()[`${key}.${id}`]).map(([id]) => id);
    return missing.length ? `Mohon isi seluruh pernyataan kuesioner (${missing.join(", ")}).` : null;
  }

  function downloadButton(fileKey, label) {
    return `<a class="btn btn-secondary btn-open" href="${FILES[fileKey]}" download>${esc(label)}</a>`;
  }

  function openPrototypeButton() {
    return `<button type="button" class="btn btn-secondary btn-open" data-open-prototype>Buka prototipe di tab baru</button>
      <p class="muted">Saat prototipe terbuka, masukkan nama panggilan yang sama: <b>${esc(A().nickname || "")}</b>.</p>`;
  }

  // ---------- tampilan langkah ----------

  function renderWelcome() {
    const draft = loadDraft();
    const resume = draft && draft.index > 0 && !draft.submitted
      ? `<div class="box"><p>Ada pengisian yang belum selesai di perangkat ini.</p>
         <button type="button" class="btn btn-primary" id="resume">Lanjutkan pengisian</button>
         <button type="button" class="btn btn-secondary" id="restart">Mulai dari awal</button></div>`
      : `<button type="button" class="btn btn-primary" id="start">Mulai pengisian</button>`;
    return `
      <p class="uat-eyebrow">Pengujian Penerimaan Pengguna (UAT)</p>
      <h1>Document Continuity Assistant untuk Serah Terima Kepanitiaan Organisasi Mahasiswa</h1>
      <p>Penelitian ini menguji apakah prototipe <i>Document Continuity Assistant</i> (DCA) membantu panitia baru menemukan, memahami, dan mengelola dokumen dari kepanitiaan sebelumnya. Prototipe menjawab pertanyaan berdasarkan dokumen yang tersedia dan menunjukkan sumbernya.</p>
      <p>Pengisian berlangsung sekitar <b>60 menit</b> dan terdiri atas <b>8 langkah</b>. Isian tersimpan otomatis di perangkat ini, sehingga Anda dapat beristirahat dan melanjutkan kembali.</p>
      <p class="muted">Formulir dapat diisi melalui ponsel, tetapi laptop atau komputer disarankan karena beberapa tugas meminta Anda membuka dan mengunggah berkas.</p>
      ${resume}`;
  }

  function renderConsent() {
    return `
      <h2>Penjelasan dan persetujuan</h2>
      <div class="box">
        <p><b>Yang akan Anda lakukan.</b> Anda berperan sebagai anggota baru panitia acara fiktif <i>Festival Karya Digital</i> dan mengerjakan enam tugas mencari informasi: tiga tugas dengan membuka dokumen dan mencari secara manual, serta tiga tugas dengan chatbot. Setelah itu Anda mencoba fitur prototipe lainnya, mengisi kuesioner, dan menjawab beberapa pertanyaan tentang pengalaman Anda.</p>
        <p><b>Data yang dicatat.</b> Jawaban tugas, waktu pengerjaan, pertanyaan yang Anda ketik ke chatbot, isian kuesioner, dan jawaban pertanyaan penutup. Anda hanya diminta mengisi inisial atau nama panggilan. Hasil penelitian dilaporkan dengan kode peserta, tanpa nama. Wajah, suara, dan layar tidak direkam.</p>
        <p><b>Layanan pihak ketiga.</b> Pertanyaan yang Anda ketik ke chatbot diproses oleh layanan AI Google Gemini. Mohon tidak mengetik data pribadi ke chatbot.</p>
        <p><b>Hak Anda.</b> Keikutsertaan bersifat sukarela. Anda dapat melewati pertanyaan yang tidak wajib, beristirahat, atau berhenti kapan saja dengan menutup halaman ini. Pengujian ini menilai sistem, bukan kemampuan Anda.</p>
        <p><b>Penyimpanan data.</b> Data disimpan hingga penelitian dinyatakan selesai, paling lama satu tahun, kemudian dihapus.</p>
      </div>
      ${checkboxGroup("consent", "Centang seluruh pernyataan berikut apabila sesuai dengan diri Anda", CONSENT)}`;
  }

  function validateConsent() {
    const given = A().consent || [];
    return CONSENT.every(([v]) => given.includes(v))
      ? null
      : "Seluruh pernyataan perlu dicentang untuk mengikuti pengujian. Apabila ada yang tidak sesuai, Anda belum dapat mengikuti pengujian ini. Terima kasih atas minat Anda.";
  }

  function renderProfile() {
    const locked = state.code ? `<div class="box"><p>Kode peserta Anda: <b>${esc(state.code)}</b></p></div>` : "";
    return `
      <h2>Data diri</h2>
      ${locked}
      ${state.code
        ? `<p><b>Inisial atau nama panggilan:</b> ${esc(A().nickname)}</p>`
        : textField("nickname", "Inisial atau nama panggilan", { single: true, max: 40, hint: "contoh: Mika atau MW" })}
      ${radioField("status", "Status Anda saat ini", [["mahasiswa", "Mahasiswa aktif"], ["alumni", "Alumni"]])}
      ${radioField("pengalaman", "Pengalaman organisasi Anda", [["pengurus", "Pernah menjadi pengurus organisasi"], ["panitia", "Pernah menjadi panitia kegiatan"], ["keduanya", "Keduanya"]])}`;
  }

  function validateProfile() {
    if (!state.code && !(A().nickname || "").trim()) return "Isi inisial atau nama panggilan Anda.";
    if (!A().status) return "Pilih status Anda saat ini.";
    if (!A().pengalaman) return "Pilih pengalaman organisasi Anda.";
    return null;
  }

  async function registerParticipant() {
    if (state.code) return null;
    const response = await fetch("/uat/participants", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nickname: A().nickname.trim() }),
    });
    if (response.status === 409) {
      const body = await response.json().catch(() => ({}));
      return body.detail || "Nama panggilan ini sudah dipakai peserta lain. Tambahkan huruf atau angka.";
    }
    if (!response.ok) return "Pendaftaran belum berhasil karena server belum siap. Mohon hubungi peneliti.";
    const data = await response.json();
    state.code = data.participant_code;
    state.group = data.group;
    try { localStorage.setItem(PARTICIPANT_KEY, state.code); } catch (_) { /* opsional */ }
    steps = buildSteps(); // urutan bagian mengikuti kelompok
    return null;
  }

  function renderScenario() {
    return `
      <h2>Cerita dan petunjuk</h2>
      <p><b>Festival Karya Digital (FKD)</b> adalah kegiatan tahunan sebuah organisasi mahasiswa berisi lomba dan pameran karya digital. Panitianya berganti setiap tahun.</p>
      <div class="box"><p><b>Peran Anda:</b> Anda baru terpilih sebagai <b>panitia FKD 2027</b>. Panitia FKD 2026 sudah selesai bertugas dan meninggalkan sejumlah dokumen. Mereka sulit dihubungi, jadi Anda perlu mencari informasi dari dokumen yang ditinggalkan.</p></div>
      <h3>Cara mengerjakan</h3>
      <ol class="steps">
        <li>Pada Bagian 1 dan 2, setiap tugas menyebutkan <b>peran</b> dan <b>situasi</b> Anda. Bacalah dengan saksama.</li>
        <li>Salah satu bagian dikerjakan dengan mencari secara manual, bagian lainnya dengan chatbot. Ikuti cara yang tertulis di setiap bagian.</li>
        <li>Tuliskan jawaban dengan kalimat Anda sendiri, sebaiknya sekitar 4 menit per tugas.</li>
        <li>Apabila informasinya tidak ada atau membingungkan, tuliskan saja apa adanya, termasuk kepada siapa Anda akan bertanya. Itu juga jawaban yang sah.</li>
        <li>Mohon tidak menggunakan internet atau chatbot lain selama pengujian.</li>
      </ol>`;
  }

  function renderSearchPart(part, method, set) {
    const intro = method === "manual"
      ? `<div class="box">
           <p>Unduh dokumen panitia FKD 2026, lalu ekstrak (<i>extract</i>) berkas .zip tersebut. Buka dokumen dengan Word, Excel, atau aplikasi sejenis. Anda boleh membuka beberapa dokumen sekaligus dan menggunakan pencarian (Ctrl+F).</p>
           ${downloadButton("zip", "Unduh dokumen FKD (.zip)")}
           <p>Pada bagian ini <b>jangan</b> menggunakan prototipe.</p>
         </div>`
      : `<div class="box">
           <p>Buka prototipe, lalu pastikan menu <b>Chatbot</b> terbuka. Ketik pertanyaan dengan kalimat Anda sendiri dan tekan Enter. Perhatikan <b>status</b> di atas jawaban dan <b>Sumber</b> di bawahnya. Anda juga boleh membuka menu <b>Dokumen</b> untuk membaca isi dokumen.</p>
           ${openPrototypeButton()}
         </div>
         <h3>Latihan (tidak dinilai)</h3>
         <p>Coba tanyakan ke chatbot: <i>Kapan rapat besar panitia diadakan?</i></p>
         ${textField("latihan.jawaban", "Jawaban chatbot", { hint: "(opsional)" })}`;

    const tasks = SETS[set].map((taskId, i) => {
      const t = TASKS[taskId];
      return `
        <div class="task">
          <h3>Tugas ${part}.${i + 1}</h3>
          <div class="box">
            <p><b>Peran:</b> ${esc(t.peran)}</p>
            <p><b>Situasi:</b> ${esc(t.situasi)}</p>
            <p><b>Tugas:</b> ${esc(t.tugas)}</p>
          </div>
          ${textField(`${taskId}.jawaban`, "Jawaban Anda")}
          ${textField(`${taskId}.sumber`, "Dari dokumen mana Anda memperoleh jawaban tersebut?", { single: true, hint: "(tulis nama dokumennya; boleh lebih dari satu)" })}
          ${textField(`${taskId}.tanya`, "Jika informasinya perlu dipastikan, kepada siapa Anda akan bertanya?", { single: true, hint: "(opsional; tulis peran atau divisinya)" })}
          ${checkboxGroup(`${taskId}.batas`, "Apakah Anda mengalami hal berikut? (opsional)", FLAGS)}
        </div>`;
    }).join("");

    return `
      <p class="uat-eyebrow">Bagian ${part} dari 4</p>
      <h2>${METHOD[method].judul}</h2>
      <p>Kerjakan tiga tugas berikut dengan <b>${METHOD[method].singkat}</b>, lalu isi kuesioner di bagian bawah.</p>
      ${intro}
      ${tasks}
      <h3>Kuesioner: pengalaman ${METHOD[method].singkat}</h3>
      ${likertTable(`kuesioner${part}`, LIKERT_SEARCH)}`;
  }

  function renderFeaturePage(tasks, eyebrow, heading, intro) {
    const blocks = tasks.map((task) => `
      <div class="task">
        <h3>Tugas ${esc(task.id)}: ${esc(task.judul)}</h3>
        ${task.situasi ? `<p><b>Situasi:</b> ${esc(task.situasi)}</p>` : ""}
        ${task.unduh ? downloadButton(task.unduh[0], task.unduh[1]) : ""}
        <ol class="steps">${task.langkah.map((s) => `<li>${s}</li>`).join("")}</ol>
        ${textField(`${task.id}.hasil`, esc(task.pertanyaan))}
        ${radioField(`${task.id}.status`, "Apakah tugas ini berhasil?", [["ya", "Berhasil"], ["sebagian", "Sebagian"], ["tidak", "Tidak berhasil"]])}
        ${scaleField(`${task.id}.kemudahan`, "Seberapa mudah tugas ini?", "sangat sulit", "sangat mudah")}
        ${textField(`${task.id}.kendala`, "Kendala atau kebingungan", { hint: "(opsional)", max: 1500 })}
      </div>`).join("");
    return `
      <p class="uat-eyebrow">${esc(eyebrow)} dari 4</p>
      <h2>${esc(heading)}</h2>
      <p>${esc(intro)}</p>
      ${openPrototypeButton()}
      ${blocks}`;
  }

  function validateFeatures(tasks) {
    for (const task of tasks) {
      if (!A()[`${task.id}.status`]) return `Tugas ${task.id}: pilih apakah tugas berhasil.`;
      if (!A()[`${task.id}.kemudahan`]) return `Tugas ${task.id}: pilih tingkat kemudahan.`;
    }
    return null;
  }

  function renderClosing() {
    return `
      <h2>Penutup</h2>
      <h3>Kuesioner: fitur prototipe</h3>
      ${likertTable("kuesioner3", LIKERT_FEATURE)}
      <h3>Ceritakan pengalaman Anda</h3>
      <p class="muted">Pertanyaan berikut tidak wajib, tetapi jawaban Anda sangat membantu penelitian ini.</p>
      ${REFLECTION.map((q, i) => textField(`refleksi.R${i + 1}`, `${i + 1}. ${esc(q)}`, { max: 2000 })).join("")}
      <p class="muted">Setelah dikirim, jawaban tidak dapat diubah.</p>`;
  }

  function renderDone() {
    return `
      <h2>Jawaban telah terkirim</h2>
      <p class="notice-ok">Terima kasih atas partisipasi Anda dalam pengujian ini.</p>
      <p class="muted">Kode peserta: ${esc(state.code || "")}</p>`;
  }

  // ---------- navigasi ----------

  function current() { return steps[state.index]; }

  function show() {
    const step = current();
    $("step").innerHTML = step.render();
    $("step-error").hidden = true;
    $("nav").hidden = step.nav === false;
    $("back").disabled = state.index <= 1;
    $("next").textContent = step.nextLabel || "Lanjut";

    const total = steps.length - 2; // tanpa halaman pembuka dan selesai
    const position = Math.min(Math.max(state.index, 0), total);
    $("progress").hidden = state.index === 0 || step.id === "done";
    $("progress-label").textContent = `Langkah ${position} dari ${total} · ${step.title || ""}`;
    $("progress-bar").style.width = `${Math.round((position / total) * 100)}%`;

    if (step.onEnter) step.onEnter();
    saveDraft();
    window.scrollTo(0, 0);
  }

  function readInputs() {
    const root = $("step");
    root.querySelectorAll("[data-key]").forEach((el) => {
      if (el.type === "radio") {
        if (el.checked) A()[el.dataset.key] = el.value;
      } else {
        A()[el.dataset.key] = el.value;
      }
    });
    const groups = {};
    root.querySelectorAll("[data-group]").forEach((el) => {
      groups[el.dataset.group] = groups[el.dataset.group] || [];
      if (el.checked) groups[el.dataset.group].push(el.value);
    });
    Object.assign(A(), groups);
  }

  function showError(message) {
    $("step-error").textContent = message;
    $("step-error").hidden = false;
  }

  function goTo(index) {
    state.index = Math.max(0, Math.min(index, steps.length - 1));
    show();
  }

  async function next(event) {
    event.preventDefault();
    readInputs();
    const step = current();
    const problem = step.validate ? step.validate() : null;
    if (problem) {
      showError(problem);
      saveDraft();
      return;
    }
    const button = $("next");
    button.disabled = true;
    try {
      if (step.beforeLeave) {
        const failure = await step.beforeLeave().catch(() => "Koneksi terputus. Coba lagi.");
        if (failure) {
          showError(failure);
          return;
        }
      }
      if (step.onLeave) step.onLeave();
      if (step.id === "closing") {
        await submit();
        return;
      }
      goTo(state.index + 1);
    } finally {
      button.disabled = false;
    }
  }

  function back() {
    readInputs();
    saveDraft();
    goTo(state.index - 1);
  }

  async function submit() {
    $("next").textContent = "Mengirim…";
    const answers = { ...A() };
    delete answers.nickname; // nama panggilan disimpan terpisah dari jawaban
    const payload = {
      participant_code: state.code,
      group: state.group,
      consent: true,
      form_version: FORM_VERSION,
      started_at: state.startedAt,
      submitted_at: new Date().toISOString(),
      answers,
    };
    try {
      const response = await fetch("/uat/responses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      state.submitted = (await response.json()).id;
      clearDraft();
      goTo(steps.length - 1);
    } catch (error) {
      showError(`Jawaban belum terkirim (${error.message}). Jawaban Anda masih tersimpan di perangkat ini. Periksa koneksi, lalu klik Kirim jawaban kembali.`);
      $("next").textContent = current().nextLabel || "Lanjut";
      saveDraft();
    }
  }

  function openPrototype() {
    try {
      localStorage.setItem(PARTICIPANT_KEY, state.code || "");
      // Prototipe meminta nama panggilan yang sama; isian ini sudah terisi di sana.
      localStorage.setItem("dca.nickname", A().nickname || "");
    } catch (_) { /* opsional */ }
    window.open("/", "dca-prototipe");
  }

  function startFresh() {
    clearDraft();
    state = freshState();
    state.startedAt = new Date().toISOString();
    steps = buildSteps();
    goTo(1);
  }

  // Simpan isian saat diketik agar tidak hilang bila halaman tertutup.
  $("step").addEventListener("input", () => { readInputs(); saveDraft(); });
  $("step").addEventListener("click", (event) => {
    const target = event.target.closest("button");
    if (!target) return;
    if (target.matches("[data-open-prototype]")) openPrototype();
    if (target.id === "start" || target.id === "restart") startFresh();
    if (target.id === "resume") {
      state = { ...freshState(), ...loadDraft() };
      steps = buildSteps();
      goTo(state.index);
    }
  });
  $("uat-form").addEventListener("submit", next);
  $("back").addEventListener("click", back);

  show();
})();

/* Formulir UAT Document Continuity Assistant.
 *
 * Alur: pembuka -> persetujuan -> data peserta -> skenario -> petunjuk ->
 * bagian pertama -> bagian kedua -> Bagian C (fitur) -> kuesioner fitur ->
 * wawancara (diisi fasilitator) -> kirim.
 * Urutan cara (folder/prototipe) dan set tugas (A/B) mengikuti nomor kelompok.
 * Kunci jawaban tidak disimpan di halaman ini.
 */
(function () {
  "use strict";

  const FORM_VERSION = "uat-fkd-2026-11-27";
  const DRAFT_KEY = "dca.uat.draft.v1";
  const PARTICIPANT_KEY = "dca.participant"; // dibaca prototipe untuk log jawaban

  // ---------- isi formulir ----------

  const TASKS = {
    A1: {
      peran: "anggota <b>Divisi Humas</b>",
      situasi: "Daftar tugas Anda mencantumkan kewajiban Humas mengirimkan data pendaftar kepada Divisi Logistik pada H-5. Anda ingin memahami alasannya sebelum melaksanakannya.",
      tugas: "Mengapa Humas harus mengirimkan data pendaftar kepada Logistik pada H-5?",
    },
    A2: {
      peran: "anggota <b>Divisi Humas</b>",
      situasi: "Anda sedang menyusun jadwal publikasi FKD 2027 dan perlu mengetahui kapan publikasi pertama harus diterbitkan.",
      tugas: "Kapan publikasi pertama harus dimulai?",
    },
    B1: {
      peran: "anggota <b>Divisi Logistik</b>",
      situasi: "Satu minggu sebelum acara, pihak kampus menyampaikan bahwa ruangan yang telah dipesan tidak dapat digunakan sehingga lokasi acara harus dipindahkan.",
      tugas: "Siapa saja yang harus Anda kabari, dan mengapa?",
    },
    B2: {
      peran: "<b>Ketua</b> FKD 2027",
      situasi: "Anda ingin memastikan seluruh dokumen penting dari panitia 2026 telah diserahkan sebelum panitia 2027 mulai bekerja.",
      tugas: "Dokumen apa saja yang belum diwariskan kepada panitia 2027?",
    },
  };

  const SETS = { A: ["A1", "A2"], B: ["B1", "B2"] };

  // Kelompok -> [[cara, set] bagian pertama, [cara, set] bagian kedua]
  const ORDER = {
    1: [["manual", "A"], ["dca", "B"]],
    2: [["dca", "A"], ["manual", "B"]],
    3: [["manual", "B"], ["dca", "A"]],
    4: [["dca", "B"], ["manual", "A"]],
  };

  const FLAGS = [
    ["tidak_tersedia", "Informasi tidak tersedia"],
    ["bertentangan", "Informasi bertentangan"],
    ["belum_lengkap", "Informasi belum lengkap"],
  ];

  const FEATURE_TASKS = [
    {
      id: "C1", judul: "Melihat daftar dokumen",
      situasi: "Anda ingin mengetahui dokumen apa saja yang telah tersedia di sistem.",
      langkah: ["Pada tab prototipe, klik menu <b>Dokumen</b> pada panel kiri.", "Perhatikan daftar berkas beserta kolom <b>Status</b>-nya."],
      pertanyaan: "Berapa dokumen yang ditampilkan, dan apa status dokumen-dokumen tersebut?",
    },
    {
      id: "C2", judul: "Membuka pratinjau dokumen",
      situasi: "Anda ingin membaca isi timeline tanpa mengunduh berkasnya.",
      langkah: ["Pada menu <b>Dokumen</b>, klik nama berkas <b>Timeline FKD 2027</b>.", "Bacalah isi yang ditampilkan pada jendela pratinjau.", "Tutup jendela pratinjau."],
      pertanyaan: "Tuliskan nama salah satu kegiatan yang tercantum pada timeline.",
    },
    {
      id: "C3", judul: "Memeriksa kelengkapan dokumen",
      situasi: "Sebagai Ketua, Anda ingin mengetahui dokumen wajib yang belum tersedia di sistem.",
      langkah: ["Pada menu <b>Dokumen</b>, perhatikan bagian <b>kelengkapan dokumen</b> di bagian atas daftar berkas.", "Bacalah dokumen wajib yang telah ditemukan dan yang belum ditemukan."],
      pertanyaan: "Dokumen wajib apa saja yang belum ditemukan?",
    },
    {
      id: "C4", judul: "Mengunggah dokumen baru",
      situasi: "Divisi Acara baru saja menyelesaikan rundown hari H dan meminta Anda menyimpannya di sistem.",
      langkah: [
        "Pada menu <b>Dokumen</b>, klik tombol <b>Unggah</b>.",
        "Pilih berkas <b>FKD_D06_Rundown_Hari_H_FKD_2027.xlsx</b> dari folder <i>FKD untuk diunggah</i> pada desktop.",
        "Pastikan pilihan <b>Dokumen baru</b> terpilih.",
        "Pada pilihan jenis dokumen, pilih <b>Lainnya</b>, lalu ketik <b>rundown</b>.",
        "Klik <b>Unggah</b>.",
        "Perhatikan berkas baru pada daftar beserta statusnya.",
      ],
      pertanyaan: "Apa status dokumen rundown setelah diunggah?",
    },
    {
      id: "C5", judul: "Mengunggah versi baru dan melihat riwayat versi",
      situasi: "Timeline FKD 2027 telah diperbarui. Anda perlu menyimpan versi terbarunya tanpa menghapus versi lama.",
      langkah: [
        "Pada baris <b>Timeline FKD 2027</b>, klik ikon <b>Unggah versi baru</b> (tanda panah ke atas) di kolom Aksi.",
        "Pilih berkas <b>FKD_D02_Timeline_FKD_2027_v2.xlsx</b> dari folder <i>FKD untuk diunggah</i>.",
        "Klik <b>Unggah</b>.",
        "Pada baris Timeline, klik tulisan <b>2 versi, lihat riwayat</b>.",
      ],
      pertanyaan: "Versi berapa saja yang tercatat untuk dokumen Timeline?",
    },
    {
      id: "C6", judul: "Memeriksa dokumen baru",
      situasi: "Dokumen yang baru diunggah belum dapat digunakan oleh chatbot sebelum diperiksa. Anda diminta memeriksa dokumen rundown dan melengkapi informasi yang belum tertulis.",
      langkah: [
        "Klik menu <b>Pemeriksaan</b> pada panel kiri.",
        "Pilih dokumen <b>Rundown Hari H FKD 2027</b> dari daftar <i>Perlu diperiksa</i>.",
        "Bacalah pratinjau isi dokumen.",
        "Pada pertanyaan <b>1. Apakah isi dokumen ini sudah benar?</b>, pilih jawaban yang sesuai menurut Anda.",
        "Pada bagian <b>2. Bantu lengkapi informasinya</b>, bacalah tiga pertanyaan dari sistem dan jawablah sebisanya. Karena skenario ini fiktif, Anda dapat memberikan jawaban perkiraan yang wajar sebagai panitia.",
        "Bagian <b>3. Ada info lain yang mau ditambahkan?</b> boleh dikosongkan.",
        "Pada kolom <b>Nama pemeriksa</b>, isikan <b>kode peserta</b> Anda, bukan nama.",
        "Klik <b>Simpan dan jadikan siap ditanya</b>.",
      ],
      pertanyaan: "Apakah tiga pertanyaan dari sistem relevan dengan isi dokumen? Jelaskan secara singkat.",
    },
    {
      id: "C7", judul: "Bertanya tentang dokumen baru",
      situasi: "Setelah rundown diperiksa, Anda ingin memastikan chatbot dapat menjawab pertanyaan tentang dokumen tersebut.",
      langkah: [
        "Klik menu <b>Chatbot</b>, lalu klik <b>Percakapan baru</b>.",
        "Ajukan satu pertanyaan tentang susunan acara pada hari H.",
        "Ajukan satu pertanyaan tentang hal yang Anda jawab pada Tugas C6.",
        "Perhatikan bagian <b>Sumber</b> pada kedua jawaban.",
      ],
      pertanyaan: "Dokumen atau catatan apa yang disebut sebagai sumber pada kedua jawaban?",
    },
  ];

  const LIKERT_SEARCH = [
    ["K1", "Saya dapat memahami jawaban atau informasi yang saya temukan dengan jelas."],
    ["K2", "Saya mudah mengetahui dari dokumen mana informasi tersebut berasal."],
    ["K3", "Informasi yang saya temukan cukup untuk menyelesaikan tugas."],
    ["K4", "Saya yakin jawaban saya benar."],
    ["K5", "Saya akan menggunakan cara ini apabila menjadi panitia baru."],
  ];

  const LIKERT_FEATURE = [
    ["K6", "Fitur dokumen (daftar, pratinjau, dan riwayat versi) mudah digunakan."],
    ["K7", "Tanda kelengkapan membantu saya mengetahui dokumen yang belum tersedia."],
    ["K8", "Proses unggah dan pemeriksaan dokumen mudah dipahami."],
    ["K9", "Pertanyaan dari sistem saat pemeriksaan membantu melengkapi informasi yang belum tertulis."],
    ["K10", "Secara keseluruhan, prototipe ini membantu proses serah terima kepanitiaan."],
  ];

  const INTERVIEW = [
    "Dari kedua cara yang digunakan, cara mana yang lebih membantu Anda memahami pekerjaan panitia sebelumnya? Mengapa?",
    "Bagian mana dari chatbot yang paling membantu, dan bagian mana yang membingungkan?",
    "Apakah sumber dan status jawaban (terjawab, sebagian, tidak ada di dokumen, bertentangan) membantu Anda menilai apakah jawaban dapat dipercaya?",
    "Ketika sistem menyatakan bahwa informasi tidak tersedia atau bertentangan, apa yang akan Anda lakukan selanjutnya?",
    "Informasi apa yang masih Anda cari tetapi tidak Anda temukan di dokumen?",
    "Apabila Anda yang menyerahkan dokumen kepada panitia berikutnya, apakah Anda bersedia menjawab tiga pertanyaan tambahan dari sistem saat pemeriksaan? Mengapa?",
    "Apakah terdapat masukan lain untuk sistem ini?",
  ];

  const METHOD_LABEL = { manual: "Cara 1: Pencarian mandiri pada folder", dca: "Cara 2: Penggunaan prototipe DCA" };

  // ---------- keadaan ----------

  let state = freshState();

  function freshState() {
    return { index: 0, answers: {}, startedAt: null, submitted: null };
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
  const code = () => (A().participant_code || "").toUpperCase();
  const group = () => Number(A().group) || 0;

  // ---------- susunan langkah ----------

  function buildSteps() {
    const steps = [
      { id: "welcome", render: renderWelcome, nav: false },
      { id: "consent", title: "Persetujuan partisipasi", render: renderConsent, validate: validateConsent },
      { id: "profile", title: "Data peserta", render: renderProfile, validate: validateProfile },
      { id: "scenario", title: "Latar skenario", render: renderScenario },
      { id: "instructions", title: "Petunjuk pengerjaan", render: renderInstructions },
    ];

    const order = ORDER[group()];
    if (order) {
      order.forEach(([method, set], partIndex) => {
        const part = partIndex + 1;
        steps.push({ id: `part${part}-intro`, title: `Bagian ${part === 1 ? "pertama" : "kedua"}`, render: () => renderPartIntro(part, method, set) });
        if (method === "dca") {
          steps.push({ id: "practice", title: "Latihan (tidak dinilai)", render: renderPractice });
        }
        SETS[set].forEach((taskId) => {
          steps.push({
            id: taskId, title: `Tugas ${taskId}`,
            render: () => renderSearchTask(taskId, method, part),
            onEnter: () => stamp(`${taskId}.mulai`),
            onLeave: () => stamp(`${taskId}.selesai`, true),
          });
        });
        steps.push({
          id: `kuesioner${part}`, title: `Kuesioner ${part}`,
          render: () => renderLikert(`kuesioner${part}`, LIKERT_SEARCH, `Kuesioner ${part}: penilaian terhadap ${METHOD_LABEL[method].toLowerCase()}`),
          validate: () => validateLikert(`kuesioner${part}`, LIKERT_SEARCH),
        });
      });
    }

    steps.push({ id: "c-intro", title: "Bagian C: Penggunaan fitur", render: renderFeatureIntro });
    FEATURE_TASKS.forEach((task) => {
      steps.push({
        id: task.id, title: `Tugas ${task.id}`,
        render: () => renderFeatureTask(task),
        validate: () => validateFeatureTask(task),
        onEnter: () => stamp(`${task.id}.mulai`),
        onLeave: () => stamp(`${task.id}.selesai`, true),
      });
    });
    steps.push({
      id: "kuesioner3", title: "Kuesioner 3",
      render: () => renderLikert("kuesioner3", LIKERT_FEATURE, "Kuesioner 3: penilaian terhadap fitur prototipe"),
      validate: () => validateLikert("kuesioner3", LIKERT_FEATURE),
    });
    steps.push({ id: "interview", title: "Wawancara singkat", render: renderInterview });
    steps.push({ id: "submit", title: "Kirim jawaban", render: renderSubmit, nextLabel: "Kirim jawaban" });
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
      ? `<input type="text" id="f-${esc(key)}" data-key="${esc(key)}" value="${value}" maxlength="${opts.max || 200}" ${opts.attrs || ""}>`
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

  function openPrototypeButton(label) {
    return `<button type="button" class="btn btn-secondary btn-open" data-open-prototype>${label || "Buka prototipe DCA di tab baru"}</button>
      <p class="muted">Kode peserta <b>${esc(code())}</b> otomatis terisi di prototipe. Apabila tab prototipe sudah terbuka, gunakan tab tersebut.</p>`;
  }

  // ---------- tampilan langkah ----------

  function renderWelcome() {
    const draft = loadDraft();
    const resume = draft && draft.index > 0 && !draft.submitted
      ? `<div class="box"><p>Terdapat pengisian yang belum selesai di perangkat ini${draft.answers && draft.answers.participant_code ? ` (kode peserta ${esc(draft.answers.participant_code)})` : ""}.</p>
         <button type="button" class="btn btn-primary" id="resume">Lanjutkan pengisian</button>
         <button type="button" class="btn btn-secondary" id="restart">Mulai dari awal</button></div>`
      : `<button type="button" class="btn btn-primary" id="start">Mulai pengisian</button>`;
    return `
      <p class="uat-eyebrow">Pengujian Penerimaan Pengguna (UAT)</p>
      <h1>Document Continuity Assistant untuk Serah Terima Kepanitiaan Organisasi Mahasiswa</h1>
      <p>Penelitian ini menguji apakah prototipe <i>Document Continuity Assistant</i> (DCA) membantu panitia baru menemukan, memahami, dan mengelola dokumen dari periode sebelumnya. Prototipe menjawab pertanyaan berdasarkan dokumen yang tersedia dan menunjukkan sumbernya.</p>
      <p>Pengisian berlangsung sekitar <b>60 menit</b> dan dilakukan bersama fasilitator. Seluruh dokumen dalam pengujian ini bersifat fiktif.</p>
      ${resume}`;
  }

  function renderConsent() {
    return `
      <h2>Persetujuan partisipasi</h2>
      <p>Mohon baca penjelasan berikut sebelum melanjutkan.</p>
      <div class="box">
        <p><b>Yang akan Anda lakukan.</b> Anda berperan sebagai anggota baru panitia acara fiktif Festival Karya Digital dan mengerjakan empat tugas pencarian informasi (dua dengan membuka dokumen di folder dan dua dengan prototipe), tujuh tugas penggunaan fitur prototipe, kuesioner singkat, serta wawancara singkat.</p>
        <p><b>Data yang dicatat.</b> Jawaban tugas, waktu pengerjaan, pertanyaan yang Anda ketik ke prototipe, isian kuesioner, dan catatan wawancara. Seluruh data dicatat dengan kode peserta, bukan nama. Wajah, suara, dan layar tidak direkam.</p>
        <p><b>Layanan pihak ketiga.</b> Pertanyaan yang Anda ketik ke prototipe diproses oleh layanan model AI Google Gemini. Mohon tidak mengetik data pribadi ke prototipe.</p>
        <p><b>Hak Anda.</b> Partisipasi bersifat sukarela. Anda dapat tidak menjawab pertanyaan tertentu, beristirahat, atau berhenti kapan saja tanpa konsekuensi.</p>
        <p><b>Risiko.</b> Risiko minimal, misalnya rasa lelah. Pengujian ini menilai sistem, bukan kemampuan Anda.</p>
      </div>
      ${checkboxGroup("consent", "Pernyataan persetujuan", [
        ["usia", "Saya berusia minimal 18 tahun."],
        ["paham", "Saya telah membaca dan memahami penjelasan di atas."],
        ["sukarela", "Saya bersedia mengikuti pengujian ini secara sukarela dan memahami bahwa saya dapat berhenti kapan saja."],
        ["data", "Saya mengizinkan jawaban saya digunakan untuk penelitian dengan kode peserta, tanpa nama."],
      ])}`;
  }

  function validateConsent() {
    const given = A().consent || [];
    return ["usia", "paham", "sukarela", "data"].every((v) => given.includes(v))
      ? null : "Seluruh pernyataan persetujuan perlu dicentang untuk melanjutkan.";
  }

  function renderProfile() {
    return `
      <h2>Data peserta</h2>
      <p class="muted">Kode peserta dan kelompok diisi oleh fasilitator. Jangan menuliskan nama.</p>
      ${textField("participant_code", "Kode peserta", { single: true, max: 20, hint: "contoh: P07", attrs: 'autocomplete="off"' })}
      ${radioField("group", "Kelompok", [["1", "Kelompok 1"], ["2", "Kelompok 2"], ["3", "Kelompok 3"], ["4", "Kelompok 4"]])}
      ${radioField("status", "Status Anda saat ini", [["mahasiswa", "Mahasiswa aktif"], ["alumni", "Alumni"]])}
      ${radioField("pengalaman", "Apakah Anda pernah menjadi pengurus atau panitia organisasi mahasiswa?", [["ya", "Ya"], ["tidak", "Tidak"]])}`;
  }

  function validateProfile() {
    const c = code();
    if (!/^[A-Z0-9_-]{1,20}$/.test(c)) return "Kode peserta hanya boleh berisi huruf, angka, tanda hubung, atau garis bawah.";
    if (!ORDER[group()]) return "Pilih kelompok peserta.";
    if (!A().status) return "Pilih status Anda saat ini.";
    if (!A().pengalaman) return "Jawab pertanyaan pengalaman organisasi.";
    if (A().pengalaman === "tidak") return "Pengujian ini ditujukan bagi peserta yang pernah menjadi pengurus atau panitia organisasi mahasiswa. Mohon sampaikan kepada fasilitator.";
    A().participant_code = c;
    return null;
  }

  function renderScenario() {
    return `
      <h2>Latar skenario</h2>
      <p><b>Festival Karya Digital (FKD)</b> adalah kegiatan tahunan sebuah organisasi mahasiswa yang berisi lomba dan pameran karya digital. Kepanitiaannya berganti setiap tahun.</p>
      <div class="box"><p><b>Peran Anda:</b> Anda baru terpilih sebagai <b>panitia FKD 2027</b>. Panitia FKD 2026 telah menyelesaikan masa tugasnya dan meninggalkan sejumlah dokumen. Karena panitia sebelumnya sulit dihubungi, Anda perlu memperoleh informasi dari dokumen yang tersedia.</p></div>
      <p>FKD dijalankan oleh beberapa divisi. Pada setiap tugas tercantum <b>divisi tempat Anda berperan</b> dan <b>situasi yang sedang Anda hadapi</b>.</p>
      <table class="doc-table">
        <tr><th>Kode</th><th>Dokumen</th><th>Format</th></tr>
        <tr><td>D01</td><td>Struktur Panitia dan Tugas Divisi FKD 2027</td><td>Word</td></tr>
        <tr><td>D02</td><td>Timeline FKD 2027</td><td>Excel</td></tr>
        <tr><td>D03</td><td>Alur Kerja Antar Divisi FKD</td><td>Word</td></tr>
        <tr><td>D04</td><td>Notulensi Rapat Evaluasi FKD 2026</td><td>Word</td></tr>
        <tr><td>D05</td><td>Catatan Handover Ketua FKD 2026</td><td>Word</td></tr>
      </table>`;
  }

  function renderInstructions() {
    return `
      <h2>Petunjuk pengerjaan</h2>
      <p>Pengujian terdiri atas tiga bagian. Bagian pertama dan kedua masing-masing berisi dua tugas pencarian informasi dengan cara yang berbeda. Bagian C berisi tujuh tugas penggunaan fitur prototipe.</p>
      <h3>Ketentuan tugas pencarian informasi</h3>
      <ol class="steps">
        <li>Bacalah <b>Peran</b>, <b>Situasi</b>, dan <b>Tugas</b> dengan saksama.</li>
        <li>Carilah jawabannya dengan cara yang sedang digunakan. Waktu pengerjaan <b>paling lama 5 menit per tugas</b>.</li>
        <li>Selama mencari, sampaikan secara lisan apa yang sedang Anda pikirkan.</li>
        <li>Tuliskan jawaban dengan kalimat Anda sendiri beserta <b>kode dokumen sumbernya</b> (misalnya D03).</li>
        <li>Apabila menurut Anda informasinya tidak tersedia, bertentangan, atau belum lengkap, centang kotak yang sesuai dan jelaskan. Menyatakan bahwa informasi tidak tersedia juga merupakan jawaban yang sah.</li>
        <li>Apabila waktu habis, tuliskan hasil yang telah Anda peroleh, lalu lanjutkan ke tugas berikutnya.</li>
      </ol>
      <h3>${METHOD_LABEL.manual}</h3>
      <ol class="steps">
        <li>Bukalah folder <b>FKD</b> pada desktop.</li>
        <li>Bukalah berkas menggunakan Word atau Excel. Anda dapat membuka beberapa berkas sekaligus dan menggunakan <b>Ctrl+F</b>.</li>
        <li>Mohon tidak menggunakan internet, prototipe, atau chatbot lain.</li>
      </ol>
      <h3>${METHOD_LABEL.dca}</h3>
      <ol class="steps">
        <li>Bukalah prototipe melalui tombol yang tersedia pada halaman tugas, lalu pastikan menu <b>Chatbot</b> terbuka.</li>
        <li>Ketikkan pertanyaan dengan kalimat Anda sendiri, lalu tekan <b>Enter</b>.</li>
        <li>Perhatikan <b>status</b> di atas jawaban dan bagian <b>Sumber</b> di bawah jawaban.</li>
        <li>Apabila ragu, Anda dapat membuka menu <b>Dokumen</b> dan mengeklik berkas untuk melihat isinya.</li>
        <li>Anda dapat mengajukan pertanyaan lanjutan. Mohon tidak menerima jawaban begitu saja; periksalah sumbernya apabila jawaban terasa janggal.</li>
      </ol>`;
  }

  function renderPartIntro(part, method, set) {
    const tool = method === "dca"
      ? openPrototypeButton()
      : `<div class="box"><p>Bukalah folder <b>FKD</b> pada desktop. Mohon tidak membuka prototipe selama bagian ini.</p></div>`;
    return `
      <p class="uat-eyebrow">Bagian ${part === 1 ? "pertama" : "kedua"} &middot; Set ${esc(set)}</p>
      <h2>${METHOD_LABEL[method]}</h2>
      <p>Pada bagian ini Anda mengerjakan dua tugas dengan <b>${METHOD_LABEL[method].split(": ")[1].toLowerCase()}</b>. Setelah itu Anda mengisi kuesioner singkat.</p>
      ${tool}`;
  }

  function renderPractice() {
    return `
      <p class="uat-eyebrow">Latihan &middot; tidak dinilai</p>
      <h2>Latihan menggunakan prototipe</h2>
      <p>Kerjakan tugas berikut agar terbiasa dengan prototipe. Fasilitator dapat membantu.</p>
      ${openPrototypeButton()}
      <div class="box"><p><b>Situasi:</b> Anda baru bergabung dengan kepanitiaan dan ingin mengetahui kapan seluruh panitia berkumpul.</p>
      <p><b>Tugas:</b> Kapan rapat besar panitia diadakan?</p></div>
      ${textField("latihan.jawaban", "Jawaban")}`;
  }

  function renderSearchTask(taskId, method, part) {
    const t = TASKS[taskId];
    const tool = method === "dca"
      ? `<p class="muted">Gunakan prototipe DCA pada tab yang telah dibuka.</p>${openPrototypeButton("Buka kembali prototipe")}`
      : `<p class="muted">Gunakan dokumen pada folder FKD di desktop.</p>`;
    return `
      <p class="uat-eyebrow">Bagian ${part === 1 ? "pertama" : "kedua"} &middot; ${METHOD_LABEL[method]}</p>
      <h2>Tugas ${esc(taskId)}</h2>
      <div class="box">
        <p><b>Peran:</b> ${t.peran}.</p>
        <p><b>Situasi:</b> ${esc(t.situasi)}</p>
        <p><b>Tugas:</b> ${esc(t.tugas)}</p>
      </div>
      ${tool}
      ${textField(`${taskId}.jawaban`, "Jawaban")}
      ${textField(`${taskId}.sumber`, "Kode dokumen sumber", { single: true, hint: "contoh: D03, D04" })}
      ${checkboxGroup(`${taskId}.batas`, "Centang apabila sesuai", FLAGS)}
      ${textField(`${taskId}.penjelasan`, "Penjelasan apabila mencentang kotak di atas", { max: 1500 })}`;
  }

  function renderLikert(key, items, heading) {
    const rows = items.map(([id, text]) => {
      const name = `${key}.${id}`;
      const current = A()[name];
      return `<tr><td>${esc(text)}</td>${[1, 2, 3, 4, 5].map((n) =>
        `<td><input type="radio" name="${esc(name)}" data-key="${esc(name)}" value="${n}" aria-label="${esc(id)} nilai ${n}" ${String(current) === String(n) ? "checked" : ""}></td>`
      ).join("")}</tr>`;
    }).join("");
    return `
      <h2>${esc(heading)}</h2>
      <p class="likert-legend">1 = sangat tidak setuju &middot; 2 = tidak setuju &middot; 3 = netral &middot; 4 = setuju &middot; 5 = sangat setuju</p>
      <table class="likert"><tr><th>Pernyataan</th><th>1</th><th>2</th><th>3</th><th>4</th><th>5</th></tr>${rows}</table>
      ${textField(`${key}.komentar`, "Komentar", { hint: "(opsional)", max: 1500 })}`;
  }

  function validateLikert(key, items) {
    const missing = items.filter(([id]) => !A()[`${key}.${id}`]).map(([id]) => id);
    return missing.length ? `Mohon isi seluruh pernyataan (${missing.join(", ")}).` : null;
  }

  function renderFeatureIntro() {
    return `
      <p class="uat-eyebrow">Bagian C</p>
      <h2>Penggunaan fitur prototipe</h2>
      <p>Bagian ini menguji fitur prototipe selain chatbot. Seluruh tugas dikerjakan dengan prototipe secara berurutan. Berkas yang perlu diunggah tersedia di folder <b>FKD untuk diunggah</b> pada desktop.</p>
      <p>Setelah setiap tugas, isilah status keberhasilan, hasil yang Anda lihat, kendala, dan tingkat kemudahan.</p>
      ${openPrototypeButton()}`;
  }

  function renderFeatureTask(task) {
    return `
      <p class="uat-eyebrow">Bagian C &middot; Penggunaan fitur</p>
      <h2>Tugas ${esc(task.id)}: ${esc(task.judul)}</h2>
      <div class="box"><p><b>Situasi:</b> ${esc(task.situasi)}</p></div>
      <h3>Langkah</h3>
      <ol class="steps">${task.langkah.map((s) => `<li>${s}</li>`).join("")}</ol>
      <div class="box"><p><b>Pertanyaan:</b> ${esc(task.pertanyaan)}</p></div>
      ${textField(`${task.id}.hasil`, "Jawaban atau hasil yang Anda lihat")}
      ${radioField(`${task.id}.status`, "Apakah tugas ini berhasil diselesaikan?", [["ya", "Ya"], ["sebagian", "Sebagian"], ["tidak", "Tidak"]])}
      ${scaleField(`${task.id}.kemudahan`, "Tingkat kemudahan", "sangat sulit", "sangat mudah")}
      ${textField(`${task.id}.kendala`, "Kendala atau kebingungan", { hint: "(opsional)", max: 1500 })}`;
  }

  function validateFeatureTask(task) {
    if (!A()[`${task.id}.status`]) return "Pilih status keberhasilan tugas.";
    if (!A()[`${task.id}.kemudahan`]) return "Pilih tingkat kemudahan.";
    return null;
  }

  function renderInterview() {
    return `
      <p class="uat-eyebrow">Diisi oleh fasilitator</p>
      <h2>Wawancara singkat</h2>
      <p class="muted">Fasilitator mengajukan pertanyaan berikut secara lisan dan mencatat jawaban peserta secara ringkas. Seluruh isian bersifat opsional.</p>
      ${INTERVIEW.map((q, i) => textField(`wawancara.W${i + 1}`, `${i + 1}. ${esc(q)}`, { max: 2000 })).join("")}
      ${textField("fasilitator.catatan", "Catatan fasilitator (bantuan yang diberikan, kendala teknis)", { hint: "(opsional)", max: 3000 })}`;
  }

  function renderSubmit() {
    return `
      <h2>Kirim jawaban</h2>
      <p>Terima kasih. Seluruh bagian telah diisi. Klik <b>Kirim jawaban</b> untuk menyimpan jawaban Anda.</p>
      <div class="box"><p>Kode peserta: <b>${esc(code())}</b> &middot; Kelompok ${esc(group())}</p></div>
      <p class="muted">Setelah dikirim, jawaban tidak dapat diubah dari halaman ini.</p>`;
  }

  function renderDone() {
    return `
      <h2>Jawaban telah tersimpan</h2>
      <p class="notice-ok">Terima kasih atas partisipasi Anda dalam pengujian ini.</p>
      <p class="muted">Nomor penyimpanan: ${esc(state.submitted || "")}</p>
      <button type="button" class="btn btn-secondary" id="new-participant">Mulai untuk peserta berikutnya</button>`;
  }

  // ---------- navigasi ----------

  function current() { return steps[state.index]; }

  function show() {
    const step = current();
    $("step").innerHTML = step.render();
    $("step-error").hidden = true;
    const hasNav = step.nav !== false;
    $("nav").hidden = !hasNav;
    $("back").disabled = state.index <= 1;
    $("next").textContent = step.nextLabel || "Lanjut";

    const total = steps.length - 2; // tanpa halaman pembuka dan selesai
    const position = Math.min(Math.max(state.index, 0), total);
    $("progress").hidden = state.index === 0 || step.id === "done";
    $("progress-label").textContent = `${step.title || ""} · langkah ${position} dari ${total}`;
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
    if (step.id === "profile") steps = buildSteps(); // urutan mengikuti kelompok
    if (step.onLeave) step.onLeave();
    if (step.id === "submit") {
      await submit();
      return;
    }
    goTo(state.index + 1);
  }

  function back() {
    readInputs();
    saveDraft();
    goTo(state.index - 1);
  }

  async function submit() {
    const button = $("next");
    button.disabled = true;
    button.textContent = "Mengirim…";
    const answers = { ...A() };
    const payload = {
      participant_code: code(),
      group: group(),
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
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`);
      }
      const saved = await response.json();
      state.submitted = saved.id;
      clearDraft();
      goTo(steps.length - 1);
    } catch (error) {
      showError(`Jawaban belum terkirim (${error.message}). Jawaban Anda masih tersimpan di perangkat ini; mohon hubungi fasilitator, lalu klik Kirim jawaban kembali.`);
      saveDraft();
    } finally {
      button.disabled = false;
      button.textContent = current().nextLabel || "Lanjut";
    }
  }

  function openPrototype() {
    try { localStorage.setItem(PARTICIPANT_KEY, code()); } catch (_) { /* opsional */ }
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
    if (target.id === "start" || target.id === "restart" || target.id === "new-participant") startFresh();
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

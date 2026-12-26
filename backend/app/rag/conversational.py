from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ConversationalMatch:
    intent: str  # "greeting" | "closing"
    reply: str


# Punctuation & filler normalization
_PUNCT_RE = re.compile(r"[^\w\s']")
_MULTI_SPACE_RE = re.compile(r"\s+")

# Optional trailing addressee/filler words allowed in pure greetings or closings
_FILLER_TOKENS = {
    "juruif",
    "bot",
    "chatbot",
    "asisten",
    "admin",
    "min",
    "kak",
    "ka",
    "bang",
    "mas",
    "mbak",
    "pak",
    "bu",
    "bro",
    "sis",
    "semua",
    "semuanya",
    "teman",
    "teman2",
    "ya",
    "yah",
    "yaa",
    "deh",
    "dong",
    "nih",
    "sih",
    "kok",
    "oke",
    "ok",
    "okay",
    "baik",
    "sip",
    "siap",
    "nah",
    "udah",
    "sudah",
    "cukup",
    "banyak",
    "banget",
    "sekali",
    "lagi",
    "dulu",
    "dl",
}

# Multi-word & single-word greeting phrases (normalized lowercase)
_GREETING_PHRASES: list[tuple[str, str]] = [
    ("assalamualaikum warahmatullahi wabarakatuh", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalamu'alaikum warahmatullahi wabarakatuh", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalamualaikum wr wb", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalamu'alaikum wr wb", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalamualaikum", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalamu'alaikum", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("assalammualaikum", "Waalaikumsalam warahmatullahi wabarakatuh!"),
    ("salam sejahtera", "Salam sejahtera!"),
    ("selamat pagi", "Selamat pagi!"),
    ("selamat siang", "Selamat siang!"),
    ("selamat sore", "Selamat sore!"),
    ("selamat malam", "Selamat malam!"),
    ("met pagi", "Selamat pagi!"),
    ("met siang", "Selamat siang!"),
    ("met sore", "Selamat sore!"),
    ("met malam", "Selamat malam!"),
    ("good morning", "Selamat pagi!"),
    ("good afternoon", "Selamat siang!"),
    ("good evening", "Selamat malam!"),
    ("apa kabar", "Halo! Kabar baik, terima kasih sudah menyapa."),
    ("permisi", "Halo, silakan!"),
    ("pagi", "Selamat pagi!"),
    ("siang", "Selamat siang!"),
    ("sore", "Selamat sore!"),
    ("malam", "Selamat malam!"),
    ("halo", "Halo!"),
    ("hallo", "Halo!"),
    ("halloo", "Halo!"),
    ("hai", "Hai!"),
    ("haii", "Hai!"),
    ("hay", "Hai!"),
    ("hey", "Hai!"),
    ("hi", "Hai!"),
    ("hello", "Halo!"),
    ("helo", "Halo!"),
    ("salam", "Salam!"),
    ("p", "Halo!"),
]

# Multi-word & single-word closing phrases
_CLOSING_PHRASES: list[tuple[str, str]] = [
    ("selamat tinggal", "goodbye"),
    ("sampai jumpa", "goodbye"),
    ("sampai ketemu lagi", "goodbye"),
    ("bye bye", "goodbye"),
    ("byebye", "goodbye"),
    ("good bye", "goodbye"),
    ("goodbye", "goodbye"),
    ("bye", "goodbye"),
    ("dadah", "goodbye"),
    ("dada", "goodbye"),
    ("dah", "goodbye"),
    ("daah", "goodbye"),
    ("pamit", "goodbye"),
    ("see you", "goodbye"),
    ("sudah selesai", "done"),
    ("udah selesai", "done"),
    ("selesai", "done"),
    ("sudah cukup", "done"),
    ("udah cukup", "done"),
    ("cukup itu saja", "done"),
    ("itu saja", "done"),
    ("terima kasih banyak", "thanks"),
    ("terima kasih", "thanks"),
    ("terimakasih", "thanks"),
    ("makasih banyak", "thanks"),
    ("makasih", "thanks"),
    ("maksih", "thanks"),
    ("tq", "thanks"),
    ("thx", "thanks"),
    ("thanks", "thanks"),
    ("thank you", "thanks"),
    ("tengkyu", "thanks"),
    ("matur nuwun", "thanks"),
    ("hatur nuhun", "thanks"),
]

# Question indicators that suggest the user actually asked an academic query alongside a greeting
_QUESTION_MARKERS = {
    "apa",
    "apakah",
    "bagaimana",
    "gimana",
    "berapa",
    "siapa",
    "kapan",
    "dimana",
    "kenapa",
    "mengapa",
    "syarat",
    "ketentuan",
    "prosedur",
    "alur",
    "aturan",
    "pedoman",
    "skripsi",
    "proposal",
    "sempro",
    "sidang",
    "kp",
    "mbkm",
    "sks",
    "dosen",
    "pembimbing",
    "penguji",
    "revisi",
    "artikel",
    "jurnal",
    "ai",
    "genai",
    "chatgpt",
    "tugas",
    "akhir",
    "bimbingan",
    "daftar",
    "mendaftar",
    "jelaskan",
    "sebutkan",
    "tanya",
    "bertanya",
}


def _normalize(text: str) -> str:
    lowered = text.strip().lower()
    # Collapse stretched repeated letters like "haloooo" -> "haloo" -> matched cleanly
    cleaned = _PUNCT_RE.sub(" ", lowered)
    return _MULTI_SPACE_RE.sub(" ", cleaned).strip()


def _collapse_elongated(token: str) -> str:
    return re.sub(r"(.)\1{2,}", r"\1", token)


def _remaining_is_only_filler(remainder: str) -> bool:
    if not remainder.strip():
        return True
    tokens = [_collapse_elongated(t) for t in remainder.split()]
    # Reject if any token looks like a real question word or content word
    for tok in tokens:
        if tok in _QUESTION_MARKERS:
            return False
        if tok not in _FILLER_TOKENS:
            return False
    return True


def _build_greeting_reply(salutation: str, has_active_docs: bool) -> str:
    doc_note = (
        ""
        if has_active_docs
        else (
            "\n\n*Catatan: Saat ini belum ada dokumen pedoman akademik aktif yang terindeks "
            "di sistem. Silakan hubungi administrator untuk mengunggah dokumen terlebih dahulu.*"
        )
    )
    return (
        f"{salutation} Selamat datang di **JuruIF**.\n\n"
        "**Tujuan JuruIF:**\n"
        "JuruIF membantu Anda mencari informasi dari dokumen pedoman dan petunjuk teknis akademik "
        "Teknik Informatika yang terindeks pada sistem ini. Setiap jawaban disusun langsung dari isi "
        "dokumen resmi beserta rujukan nama dokumen dan nomor halamannya.\n\n"
        "**Cara memulai percakapan:**\n"
        "1. Tulis pertanyaan spesifik pada kolom pesan di bawah (misalnya mengenai syarat, prosedur, "
        "tahapan, atau ketentuan yang tercantum pada dokumen pedoman).\n"
        "2. Tekan **Kirim** atau tombol `Enter` untuk mendapatkan jawaban.\n"
        "3. Klik chip **Sumber Rujukan** di bawah jawaban untuk memeriksa kutipan teks asli dan nomor halamannya.\n"
        "4. Anda dapat langsung mengajukan pertanyaan lanjutan pada percakapan yang sama untuk memperdalam topik terkait."
        f"{doc_note}\n\n"
        "Silakan tuliskan pertanyaan akademik yang ingin Anda cari!"
    )


def _build_closing_reply(kind: str) -> str:
    if kind == "thanks":
        opening = "Sama-sama! Senang bisa membantu Anda."
    elif kind == "done":
        opening = "Baik, percakapan selesai. Senang bisa membantu Anda."
    else:
        opening = "Sampai jumpa! Terima kasih telah menggunakan JuruIF."

    return (
        f"{opening}\n\n"
        "Jika nanti ada informasi akademik lain yang ingin Anda tanyakan, silakan kembali "
        "kapan saja atau klik **Percakapan Baru** untuk memulai topik baru. "
        "Untuk kepastian administratif, tetap verifikasi ketentuan penting ke dokumen resmi program studi."
    )


def detect_conversational_intent(
    question: str,
    has_active_docs: bool = True,
) -> ConversationalMatch | None:
    """
    Detects pure greeting or pure closing utterances without hijacking real academic questions
    (e.g., 'Halo, apa saja syarat dosen penguji?' will return None so it runs through RAG).
    """
    norm = _normalize(question)
    if not norm:
        return None

    words = [_collapse_elongated(w) for w in norm.split()]
    # Real academic queries with many words should always go to RAG
    if len(words) > 7:
        return None

    collapsed_norm = " ".join(words)

    # Check if message contains a closing phrase with only filler words remaining
    for phrase, kind in _CLOSING_PHRASES:
        if collapsed_norm == phrase:
            return ConversationalMatch(intent="closing", reply=_build_closing_reply(kind))
        if collapsed_norm.startswith(phrase + " ") or collapsed_norm.endswith(" " + phrase):
            remainder = collapsed_norm.replace(phrase, "", 1).strip()
            if _remaining_is_only_filler(remainder):
                return ConversationalMatch(intent="closing", reply=_build_closing_reply(kind))

    # Check if message is a pure greeting (with optional polite filler/addressee)
    for phrase, salutation in _GREETING_PHRASES:
        if collapsed_norm == phrase:
            return ConversationalMatch(
                intent="greeting",
                reply=_build_greeting_reply(salutation, has_active_docs),
            )
        if collapsed_norm.startswith(phrase + " ") or collapsed_norm.endswith(" " + phrase):
            remainder = collapsed_norm.replace(phrase, "", 1).strip()
            # Allow combinations like "halo selamat pagi" or "hai juruif"
            if _remaining_is_only_filler(remainder):
                return ConversationalMatch(
                    intent="greeting",
                    reply=_build_greeting_reply(salutation, has_active_docs),
                )
            # Also handle two-part greeting like "halo selamat pagi"
            for phrase2, sal2 in _GREETING_PHRASES:
                if remainder == phrase2:
                    chosen = sal2 if sal2 != "Halo!" else salutation
                    return ConversationalMatch(
                        intent="greeting",
                        reply=_build_greeting_reply(chosen, has_active_docs),
                    )

    return None

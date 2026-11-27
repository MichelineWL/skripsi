"""Pengenalan error Gemini yang perlu pesan jelas untuk pengguna."""

BILLING_DEPLETED_MESSAGE = (
    "Saldo kredit Gemini habis. Isi ulang saldo di Google AI Studio "
    "(ai.studio/projects) untuk project yang dipakai API key ini, lalu coba lagi."
)


def is_billing_depleted(exc: Exception) -> bool:
    """402: saldo prepaid project habis. Menunggu atau pindah model tidak membantu."""
    if getattr(exc, "code", None) == 402 or getattr(exc, "status_code", None) == 402:
        return True
    return "prepayment credits" in str(exc).lower()

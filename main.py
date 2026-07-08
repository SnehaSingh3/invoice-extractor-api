import re
from datetime import datetime
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Invoice Structured-Output Service")

CURRENCY_SYMBOL_MAP = {"$": "USD", "€": "EUR", "£": "GBP", "USD": "USD", "EUR": "EUR", "GBP": "GBP"}

VENDOR_LABEL_RE = re.compile(
    r"(?:vendor|from|bill(?:ed)?\s*from|seller|company)\s*[:\-]\s*([^\n,]+)",
    re.IGNORECASE,
)
# Company-like name: capitalized words possibly with -digits, ending in a legal suffix
VENDOR_SUFFIX_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*)*\s+"
    r"(?:Industries|Inc\.?|LLC|Ltd\.?|Corp\.?|Co\.?|Technologies|Solutions|Enterprises|Group))\b"
)

AMOUNT_LABEL_RE = re.compile(
    r"(?:total\s*(?:due|amount)?|amount\s*due|balance\s*due|grand\s*total|payable)\s*[:\-]?\s*"
    r"(?:USD|EUR|GBP|[$€£])?\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
ANY_MONEY_RE = re.compile(r"(?:USD|EUR|GBP|[$€£])\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
PLAIN_NUMBER_RE = re.compile(r"\b(\d{2,6}(?:\.\d{1,2})?)\b")

ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")
SLASH_DATE_RE = re.compile(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](20\d{2})\b")
TEXT_DATE_RE = re.compile(
    r"\b(\d{1,2})?\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s*,?\s*(\d{1,2})?,?\s*(20\d{2})\b",
    re.IGNORECASE,
)
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


class ExtractRequest(BaseModel):
    text: Optional[str] = Field(default="")


class ExtractResponse(BaseModel):
    vendor: str
    amount: float
    currency: str
    date: str


def extract_currency(text: str) -> str:
    for code in ("USD", "EUR", "GBP"):
        if re.search(rf"\b{code}\b", text, re.IGNORECASE):
            return code
    for sym, code in CURRENCY_SYMBOL_MAP.items():
        if sym in text:
            return code
    return "USD"  # sensible default, never crash


def extract_amount(text: str) -> float:
    m = AMOUNT_LABEL_RE.search(text)
    if m:
        return float(m.group(1).replace(",", ""))
    m = ANY_MONEY_RE.search(text)
    if m:
        return float(m.group(1).replace(",", ""))
    candidates = [float(x.replace(",", "")) for x in PLAIN_NUMBER_RE.findall(text)]
    if candidates:
        return max(candidates)
    return 0.0


def extract_vendor(text: str) -> str:
    m = VENDOR_LABEL_RE.search(text)
    if m:
        return m.group(1).strip().rstrip(".")
    m = VENDOR_SUFFIX_RE.search(text)
    if m:
        return m.group(1).strip()
    # fallback: first non-empty line
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return "Unknown Vendor"


def extract_date(text: str) -> str:
    m = ISO_DATE_RE.search(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    m = TEXT_DATE_RE.search(text)
    if m:
        day = m.group(1) or m.group(3) or "01"
        month = MONTHS.get(m.group(2)[:3].title(), 1)
        year = m.group(4)
        try:
            return f"{year}-{month:02d}-{int(day):02d}"
        except ValueError:
            pass

    m = SLASH_DATE_RE.search(text)
    if m:
        a, b, year = m.group(1), m.group(2), m.group(3)
        try:
            # assume DD/MM/YYYY (common on invoices); fall back safely
            day, month = int(a), int(b)
            if month > 12:
                day, month = month, day
            return f"{year}-{month:02d}-{day:02d}"
        except ValueError:
            pass

    return datetime.utcnow().strftime("%Y-%m-%d")


@app.post("/extract", response_model=ExtractResponse)
def extract(req: ExtractRequest):
    text = (req.text or "").strip()
    if not text:
        return JSONResponse(
            status_code=200,
            content={"vendor": "Unknown Vendor", "amount": 0.0, "currency": "USD",
                     "date": datetime.utcnow().strftime("%Y-%m-%d")},
        )
    try:
        return ExtractResponse(
            vendor=extract_vendor(text),
            amount=extract_amount(text),
            currency=extract_currency(text),
            date=extract_date(text),
        )
    except Exception:
        # Never 500 — best-effort fallback
        return JSONResponse(
            status_code=200,
            content={"vendor": "Unknown Vendor", "amount": 0.0, "currency": "USD",
                     "date": datetime.utcnow().strftime("%Y-%m-%d")},
        )


@app.get("/")
def health():
    return {"status": "ok"}

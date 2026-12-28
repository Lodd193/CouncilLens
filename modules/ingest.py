import re
import time
import requests
import pdfplumber
from bs4 import BeautifulSoup
from pathlib import Path

BASE_URL = "https://sandwell.moderngov.co.uk"
SAMPLE_DIR = Path("sample_data")

# Committee IDs on the ModernGov site above. Each council has its own numbers.
COMMITTEE_IDS = {
    "Council": 137,
    "Cabinet": 143,
    "Planning": 141,
    "Audit": 140,
    "Overview and Scrutiny": 144,
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.5",
}


def _session():
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def get_meeting_ids(committee_id, session=None, max_meetings=20):
    """Return list of (meeting_title, MId) for a committee."""
    s = session or _session()
    url = f"{BASE_URL}/ieListMeetings.aspx?CommitteeId={committee_id}"
    resp = s.get(url, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    meetings = []
    for link in soup.find_all("a", href=True):
        href = link["href"]
        m = re.search(r"MId=(\d+)", href)
        if m and "ieListDocuments" in href:
            mid = m.group(1)
            title = link.get_text(strip=True)
            if title and (mid, title) not in [(x[0], x[1]) for x in meetings]:
                meetings.append((mid, title))
        if len(meetings) >= max_meetings:
            break
    return meetings


def get_minutes_pdf_url(mid, session=None):
    """Return the URL of the minutes PDF for a meeting, or None."""
    s = session or _session()
    url = f"{BASE_URL}/ieListDocuments.aspx?MId={mid}"
    resp = s.get(url, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    for link in soup.find_all("a", href=True):
        href = link["href"]
        text = link.get_text(strip=True).lower()
        if href.lower().endswith(".pdf") and "minute" in text:
            full_url = href if href.startswith("http") else BASE_URL + "/" + href.lstrip("/")
            if full_url.startswith(BASE_URL):
                return full_url
    return None


MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB


def download_pdf(pdf_url, dest_path, session=None):
    """Download a PDF to dest_path. Returns True on success."""
    s = session or _session()
    resp = s.get(pdf_url, timeout=30)
    if resp.status_code == 200 and resp.content[:4] == b"%PDF":
        if len(resp.content) > MAX_PDF_BYTES:
            print(f"  Skipped (too large: {len(resp.content)//1024}KB): {pdf_url}")
            return False
        dest_path.write_bytes(resp.content)
        return True
    return False


def extract_text_from_pdf(pdf_path):
    """Return plain text from all pages of a PDF."""
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"
    return text.strip()


def chunk_text(text, chunk_size=800, overlap=100):
    """Split text into overlapping chunks by word count."""
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start += chunk_size - overlap
    return chunks


def download_sample_data(n=5):
    """Download n minutes PDFs from the council's ModernGov site into sample_data/."""
    SAMPLE_DIR.mkdir(exist_ok=True)
    s = _session()
    downloaded = 0

    for committee_name, committee_id in COMMITTEE_IDS.items():
        if downloaded >= n:
            break
        print(f"Checking {committee_name}...")
        try:
            meetings = get_meeting_ids(committee_id, session=s, max_meetings=10)
        except Exception as e:
            print(f"  Failed to list meetings: {e}")
            continue

        for mid, title in meetings:
            if downloaded >= n:
                break
            try:
                pdf_url = get_minutes_pdf_url(mid, session=s)
                if not pdf_url:
                    continue
                safe_name = re.sub(r"[^a-z0-9]+", "_", title.lower())[:60]
                dest = SAMPLE_DIR / f"{safe_name}.pdf"
                if dest.exists():
                    print(f"  Already have: {dest.name}")
                    downloaded += 1
                    continue
                print(f"  Downloading: {title}")
                if download_pdf(pdf_url, dest, session=s):
                    print(f"  Saved: {dest.name}")
                    downloaded += 1
                time.sleep(0.5)
            except Exception as e:
                print(f"  Error on MId={mid}: {e}")
                continue

    print(f"\nTotal: {downloaded} PDFs in {SAMPLE_DIR}/")


if __name__ == "__main__":
    download_sample_data(n=5)

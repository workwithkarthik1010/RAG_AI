import csv
import ipaddress
import io
import re
import socket
import ssl
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import httpcore
from bs4 import BeautifulSoup
from docx import Document
from httpcore._backends.auto import AutoBackend
from pypdf import PdfReader


MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
MAX_URL_SIZE_BYTES = 5 * 1024 * 1024
CHUNK_SIZE_TOKENS = 430
CHUNK_OVERLAP_TOKENS = 75
ALLOWED_FILE_TYPES = {
    ".pdf": ("application/pdf", "pdf"),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "docx",
    ),
    ".txt": ("text/plain", "txt"),
    ".csv": ("text/csv", "csv"),
}


class _PinnedAsyncNetworkBackend(httpcore.AsyncNetworkBackend):
    def __init__(self):
        self._backend = AutoBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options=None,
    ):
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        public_addresses = [
            address for address in addresses if not _is_forbidden_host(address[4][0])
        ]
        if not public_addresses:
            raise ValueError("Website URL resolves to a private or internal network")
        return await self._backend.connect_tcp(
            public_addresses[0][4][0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )


class _PinnedAsyncTransport(httpx.AsyncBaseTransport):
    def __init__(self):
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl.create_default_context(),
            network_backend=_PinnedAsyncNetworkBackend(),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        core_request = httpcore.Request(
            method=request.method,
            url=httpcore.URL(
                scheme=request.url.raw_scheme,
                host=request.url.raw_host,
                port=request.url.port,
                target=request.url.raw_path,
            ),
            headers=request.headers.raw,
            content=request.stream,
            extensions=request.extensions,
        )
        core_response = await self._pool.handle_async_request(core_request)
        return httpx.Response(
            status_code=core_response.status,
            headers=core_response.headers,
            stream=_AsyncResponseStream(core_response.stream),
            extensions=core_response.extensions,
        )

    async def aclose(self) -> None:
        await self._pool.aclose()


class _AsyncResponseStream(httpx.AsyncByteStream):
    def __init__(self, stream):
        self._stream = stream

    async def __aiter__(self):
        async for chunk in self._stream:
            yield chunk


@dataclass(frozen=True)
class TextSegment:
    text: str
    page_number: int | None = None
    source_location: str | None = None


def normalize_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def validate_file(filename: str, content_type: str, size: int) -> tuple[str, str]:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_FILE_TYPES:
        raise ValueError("Only PDF, DOCX, TXT, and CSV files are supported")
    expected_content_type, source_type = ALLOWED_FILE_TYPES[suffix]
    accepted_content_types = {
        expected_content_type,
        "application/octet-stream",
    }
    if suffix == ".csv":
        accepted_content_types.update({"application/csv", "application/vnd.ms-excel", "text/plain"})
    if content_type and content_type.split(";", 1)[0].lower() not in accepted_content_types:
        raise ValueError("The uploaded file content type does not match its extension")
    if size <= 0:
        raise ValueError("The uploaded file is empty")
    if size > MAX_FILE_SIZE_BYTES:
        raise ValueError("The uploaded file exceeds the 10 MB limit")
    return source_type, expected_content_type


def extract_pdf(content: bytes) -> list[TextSegment]:
    reader = PdfReader(content if hasattr(content, "read") else __import__("io").BytesIO(content))
    segments = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = normalize_text(page.extract_text() or "")
        if text:
            segments.append(TextSegment(text, page_number=page_number, source_location=f"page {page_number}"))
    if not segments:
        raise ValueError("The PDF contains no readable text")
    return segments


def extract_docx(content: bytes) -> list[TextSegment]:
    document = Document(__import__("io").BytesIO(content))
    paragraphs = [normalize_text(paragraph.text) for paragraph in document.paragraphs]
    text = normalize_text("\n\n".join(paragraph for paragraph in paragraphs if paragraph))
    if not text:
        raise ValueError("The DOCX file contains no readable text")
    return [TextSegment(text, source_location="document")]


def extract_txt(content: bytes) -> list[TextSegment]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("The TXT file must be UTF-8 encoded") from error
    text = normalize_text(text)
    if not text:
        raise ValueError("The TXT file contains no readable text")
    return [TextSegment(text, source_location="text")]


def extract_csv(content: bytes) -> list[TextSegment]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("The CSV file must be UTF-8 encoded") from error

    segments = []
    try:
        for row_number, row in enumerate(csv.reader(io.StringIO(text, newline="")), start=1):
            cells = [normalize_text(cell) for cell in row]
            if any(cells):
                segments.append(
                    TextSegment(
                        " | ".join(cells),
                        source_location=f"row {row_number}",
                    )
                )
    except csv.Error as error:
        raise ValueError("The CSV file is malformed") from error

    if not segments:
        raise ValueError("The CSV file contains no readable text")
    return segments


def extract_html_text(content: bytes, source_location: str) -> list[TextSegment]:
    soup = BeautifulSoup(content, "html.parser")
    for element in soup(["script", "style", "noscript", "svg"]):
        element.decompose()
    title = normalize_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    if soup.title:
        soup.title.decompose()
    body_container = soup.body or soup
    body = normalize_text(body_container.get_text("\n", strip=True))
    text = normalize_text(f"{title}\n\n{body}" if title else body)
    if not text:
        raise ValueError("The website contains no readable text")
    return [TextSegment(text, source_location=source_location)]


def extract_file(source_type: str, content: bytes) -> list[TextSegment]:
    if source_type == "pdf":
        return extract_pdf(content)
    if source_type == "docx":
        return extract_docx(content)
    if source_type == "txt":
        return extract_txt(content)
    if source_type == "csv":
        return extract_csv(content)
    raise ValueError("Unsupported document type")


def _is_forbidden_host(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
        or address.is_multicast
    )


def validate_url(url: str) -> str:
    candidate = (url or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Website URL must use http or https")
    if parsed.username or parsed.password:
        raise ValueError("Website URL must not contain credentials")
    if parsed.port is not None and parsed.port not in {80, 443}:
        raise ValueError("Website URL uses a disallowed port")
    if _is_forbidden_host(parsed.hostname):
        raise ValueError("Website URL resolves to a private or internal network")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as error:
        raise ValueError("Website URL hostname could not be resolved") from error
    if any(_is_forbidden_host(address[4][0]) for address in addresses):
        raise ValueError("Website URL resolves to a private or internal network")
    return candidate


def _validate_redirect_url(url: str) -> str:
    return validate_url(url)


async def fetch_website_text(url: str) -> list[TextSegment]:
    validate_url(url)
    current_url = url
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(15.0),
        follow_redirects=False,
        trust_env=False,
        transport=_PinnedAsyncTransport(),
        headers={"User-Agent": "RAG-AI-Knowledge-Ingestion/1.0"},
    ) as client:
        for _ in range(5):
            response = await client.get(current_url)
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location")
                if not location:
                    raise ValueError("Website returned an invalid redirect")
                current_url = _validate_redirect_url(urljoin(current_url, location))
                continue
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" not in content_type:
                raise ValueError("Website URL did not return HTML content")
            if len(response.content) > MAX_URL_SIZE_BYTES:
                raise ValueError("Website content exceeds the 5 MB limit")
            return extract_html_text(response.content, current_url)
        raise ValueError("Website redirected too many times")


def split_text(
    text: str,
    chunk_size: int = CHUNK_SIZE_TOKENS,
    overlap: int = CHUNK_OVERLAP_TOKENS,
    tokenizer=None,
) -> list[str]:
    if chunk_size < 100:
        raise ValueError("Chunk size must be at least 100 tokens")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk overlap must be non-negative and smaller than chunk size")

    paragraphs = [normalize_text(part) for part in re.split(r"\n\s*\n", text) if normalize_text(part)]
    chunks: list[str] = []

    if tokenizer is not None:
        current_ids: list[int] = []

        def encode(value: str) -> list[int]:
            return tokenizer.encode(value, add_special_tokens=False)

        def decode(values: list[int]) -> str:
            return normalize_text(tokenizer.decode(values, skip_special_tokens=True))

        def flush_tokens() -> None:
            nonlocal current_ids
            if not current_ids:
                return
            chunks.append(decode(current_ids))
            current_ids = current_ids[-overlap:] if overlap else []

        for paragraph in paragraphs:
            paragraph_ids = encode(paragraph)
            if len(paragraph_ids) <= chunk_size:
                if current_ids and len(current_ids) + len(paragraph_ids) > chunk_size:
                    flush_tokens()
                current_ids.extend(paragraph_ids)
                continue

            if current_ids:
                flush_tokens()
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
                sentence_ids = encode(sentence)
                if len(sentence_ids) <= chunk_size:
                    if current_ids and len(current_ids) + len(sentence_ids) > chunk_size:
                        flush_tokens()
                    current_ids.extend(sentence_ids)
                    continue
                for index in range(0, len(sentence_ids), chunk_size - overlap):
                    piece = decode(sentence_ids[index:index + chunk_size])
                    if piece:
                        chunks.append(piece)
                current_ids = []
        flush_tokens()
        return chunks

    current_words: list[str] = []

    def flush() -> None:
        nonlocal current_words
        if not current_words:
            return
        chunks.append(" ".join(current_words))
        if overlap:
            current_words = current_words[-overlap:]
        else:
            current_words = []

    for paragraph in paragraphs:
        paragraph_words = paragraph.split()
        if len(paragraph_words) > chunk_size:
            if current_words:
                flush()
            for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
                sentence_words = sentence.split()
                if len(sentence_words) > chunk_size:
                    for index in range(0, len(sentence_words), chunk_size - overlap):
                        piece = " ".join(sentence_words[index:index + chunk_size])
                        if piece:
                            chunks.append(piece)
                    current_words = []
                    continue
                if len(current_words) + len(sentence_words) > chunk_size:
                    flush()
                current_words.extend(sentence_words)
            continue
        if current_words and len(current_words) + len(paragraph_words) > chunk_size:
            flush()
        current_words.extend(paragraph_words)
    flush()
    return chunks


def chunk_segments(segments: list[TextSegment], tokenizer=None) -> list[dict]:
    chunks = []
    for segment in segments:
        for text in split_text(segment.text, tokenizer=tokenizer):
            chunks.append(
                {
                    "text": text,
                    "page_number": segment.page_number,
                    "source_location": segment.source_location,
                }
            )
    return chunks

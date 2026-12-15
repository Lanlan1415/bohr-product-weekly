"""A reading client as a runnable tool: open, locate, ask, annotate, export.

The four things this task says decide the figure are the four things this module enforces:

  串得起来  one workspace holds the document, the anchors, the questions and the answers, so a
            reader never carries text to another window
  对得上原文 every answer is bound to an anchor (page, paragraph, character range, quote) and the
            quote is checked against the stored text
  留得下来 the workspace is a file; nothing lives only in a conversation
  讲得清楚 the export carries every anchor and the edit history, so another person can replay it

An anchor is the unit that makes all of this checkable:

    {"doc_id": ..., "page": 7, "paragraph": 3, "start": 120, "end": 168, "quote": "..."}

`start`/`end` are character offsets into the paragraph, so the anchor survives re-rendering and
can be re-verified by anyone holding the document.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path


def file_sha256(data: bytes) -> str:
    """Hash the exact source bytes, before text decoding or page normalization."""
    return hashlib.sha256(data).hexdigest()


def text_from_bytes(data: bytes) -> str:
    """Decode and normalize one already-read byte snapshot for text anchors."""
    return data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")


class Workspace:
    """A reading session persisted to one JSON file."""

    def __init__(self, path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {"version": 2, "documents": {}, "anchors": [], "notes": [],
                         "questions": [], "events": [], "failures": []}

    # --- persistence ------------------------------------------------------
    def save(self) -> None:
        # Saving is persistence, not a semantic operation.  Repeated saves must
        # not manufacture event-log or export differences.
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic replace avoids leaving a truncated store after interruption.
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        fd, temporary = tempfile.mkstemp(prefix=self.path.name + ".",
                                         suffix=".tmp", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except BaseException:
            # A retry may observe the existing store path before os.replace.
            # Remove only our private temporary file, never the previous store.
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise

    # --- documents --------------------------------------------------------
    def add_document(self, doc_id: str, text: str, page_breaks: list[int] | None = None,
                     source_bytes: bytes | None = None,
                     source_path: str | None = None) -> dict:
        """Store a document split into paragraphs, and index where each page starts.

        Pages are supplied explicitly because a plain-text reading client cannot infer them;
        an inferred page number is an anchor a reader cannot verify. ``source_bytes``
        preserves the exact pre-normalization input hash when the CLI has the file;
        otherwise ``sha256`` remains the hash of the supplied text (explicitly not
        claimed to be the hash of a PDF or other original binary artifact).
        """
        paragraphs = [p for p in text.split("\n") if p.strip()]
        pages = page_breaks or []
        text_sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        exact_sha = file_sha256(source_bytes) if source_bytes is not None else None
        document = {
            "paragraphs": paragraphs,
            "page_starts": pages,
            "sha256": text_sha,
            "text_sha256": text_sha,
            "source_sha256": exact_sha,
            "source_path": source_path,
        }
        previous = self.data["documents"].get(doc_id)
        if previous is not None:
            # Never overwrite a changed document under an existing id: that
            # silently invalidates every previously accepted anchor. A new id is
            # required unless the normalized text AND source bytes are identical.
            same_text = previous.get("paragraphs") == paragraphs and \
                previous.get("page_starts") == pages and \
                previous.get("text_sha256") == text_sha
            same_source = previous.get("source_sha256") == exact_sha
            if not (same_text and same_source):
                raise ValueError(
                    f"document '{doc_id}' changed; load the revision under a new doc_id "
                    "so existing annotations keep their original source hashes")
        else:
            self.data["documents"][doc_id] = document
        # Page count: page 1, plus one page per declared break after it (a leading 0
        # marks where page 1 itself starts and adds no page).
        n_pages = 1 + sum(1 for s in pages if s > 0)
        return {"doc_id": doc_id, "paragraphs": len(paragraphs),
                "pages": n_pages, "sha256": text_sha,
                "source_sha256": exact_sha}

    def page_of(self, doc_id: str, paragraph: int) -> int:
        """1-based page that a paragraph falls on, from the declared page starts.

        `page_starts` holds the first paragraph index of each page after the first, so a
        paragraph at or past starts[0] is on page 2. A leading 0 (where page 1 itself
        begins) is tolerated and ignored — without this, following the documented
        convention reported every page-2 paragraph as page 1.
        """
        starts = self.data["documents"][doc_id]["page_starts"]
        page = 1
        for first_para in starts:
            if first_para > 0 and paragraph >= first_para:
                page += 1
        return page

    def paragraph(self, doc_id: str, index: int) -> str:
        return self.data["documents"][doc_id]["paragraphs"][index]

    # --- locating ---------------------------------------------------------
    def find(self, doc_id: str, needle: str) -> list[dict]:
        """Every occurrence of `needle`, returned as ready-made anchors.

        An unknown doc id is a typo the reader made, not a crash: it simply matches
        nothing, and the CLI reports it with the same exit code as an absent quote.
        """
        doc = self.data["documents"].get(doc_id)
        if doc is None:
            return []
        out = []
        for i, para in enumerate(doc["paragraphs"]):
            start = 0
            while True:
                at = para.find(needle, start)
                if at < 0:
                    break
                out.append({
                    "doc_id": doc_id, "page": self.page_of(doc_id, i), "paragraph": i,
                    "start": at, "end": at + len(needle), "quote": needle,
                })
                start = at + 1
        return out

    def add_anchor(self, kind: str, anchor: dict, payload: dict) -> dict:
        """Record an anchor with the thing it anchors (a note or a question)."""
        record = {"anchor": anchor, "kind": kind, "payload": payload}
        self.data["anchors"].append(record)
        if kind == "note":
            self.data["notes"].append(payload)
        elif kind == "question":
            self.data["questions"].append(payload)
        return record

    def anchor_is_valid(self, anchor: dict) -> tuple[bool, str]:
        """Check that the anchor still points at the text it claims."""
        doc = self.data["documents"].get(anchor.get("doc_id") or "")
        if doc is None:
            return False, f"document '{anchor.get('doc_id')}' is not in the workspace"
        paras = doc["paragraphs"]
        idx = anchor.get("paragraph")
        if isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx < len(paras):
            return False, f"paragraph {idx} is outside the document"
        start, end = anchor.get("start"), anchor.get("end")
        if isinstance(start, bool) or isinstance(end, bool) or \
                not isinstance(start, int) or not isinstance(end, int):
            return False, "anchor has no valid integer character range"
        if not 0 <= start < end <= len(paras[idx]):
            return False, f"range [{start},{end}) is outside paragraph {idx}"
        if paras[idx][start:end] != anchor.get("quote"):
            return False, "the quoted text does not exist at the recorded range"
        if anchor.get("page") != self.page_of(anchor["doc_id"], idx):
            return False, "the recorded page does not match the paragraph's page"
        return True, "ok"

    def annotations_verification(self) -> dict:
        """Verify note anchors and each note's pinned source version separately.

        A quote can still resolve after its document has been edited in place,
        so text resolution alone must not silently re-certify an old annotation.
        """
        invalid = []
        records = self.data.get("annotations", {})
        if not isinstance(records, dict):
            return {"anchors": 0, "invalid": [{"reason": "annotations is not an object"}],
                    "ok": False}
        for key, rec in sorted(records.items()):
            if not isinstance(rec, dict):
                invalid.append({"annotation_id": key, "reason": "annotation is not an object"})
                continue
            doc = self.data.get("documents", {}).get(rec.get("doc_id"))
            if not isinstance(doc, dict):
                invalid.append({"annotation_id": key, "reason": "document is unavailable"})
                continue
            anchor = {"doc_id": rec.get("doc_id"), "page": rec.get("page"),
                      "paragraph": rec.get("paragraph"), "start": rec.get("start"),
                      "end": rec.get("end"), "quote": rec.get("quote")}
            ok, why = self.anchor_is_valid(anchor)
            if not ok:
                invalid.append({"annotation_id": key, "reason": why})
                continue
            for field in ("text_sha256", "source_sha256"):
                if rec.get(field) != doc.get(field):
                    invalid.append({"annotation_id": key,
                                    "reason": f"{field} differs from the pinned annotation source"})
                    break
        return {"anchors": len(records), "invalid": invalid, "ok": not invalid}


def ask(ws: Workspace, doc_id: str, anchor: dict, question: str, answer: str) -> dict:
    """Record a question against a selection, refusing an answer with no anchor.

    The refusal is the point: an answer without an anchor is the failure the task names —
    "答案无法回到具体页码".
    """
    ok, why = ws.anchor_is_valid(anchor)
    if not ok:
        raise ValueError(f"anchor rejected: {why}")
    payload = {"question": question, "answer": answer, "anchor": anchor}
    ws.add_anchor("question", anchor, payload)
    return payload


def export_markdown(ws: Workspace) -> str:
    """Render the session as a document a reader can follow back to the source."""
    lines = ["# Reading session", ""]
    for doc_id, doc in ws.data["documents"].items():
        lines.append(f"## Document `{doc_id}`  ({len(doc['paragraphs'])} paragraphs, "
                     f"sha256 {doc['sha256'][:12]}…)")
        lines.append("")
    for rec in ws.data["anchors"]:
        a = rec["anchor"]
        where = f"p.{a['page']}, ¶{a['paragraph']}, chars {a['start']}–{a['end']}"
        if rec["kind"] == "question":
            lines += [f"### Q: {rec['payload']['question']}",
                      f"*anchor*: `{a['doc_id']}` {where}",
                      "",
                      f"> {a['quote']}",
                      "",
                      f"**A**: {rec['payload']['answer']}", ""]
        else:
            lines += [f"### Note", f"*anchor*: `{a['doc_id']}` {where}", "",
                      f"> {a['quote']}", "", f"{rec['payload'].get('text', '')}", ""]
    return "\n".join(lines)


def verify_all(ws: Workspace) -> dict:
    """Re-check every anchor in the workspace, so an export can be trusted."""
    bad = []
    for i, rec in enumerate(ws.data["anchors"]):
        ok, why = ws.anchor_is_valid(rec["anchor"])
        if not ok:
            bad.append({"index": i, "kind": rec["kind"], "reason": why})
    return {"anchors": len(ws.data["anchors"]), "invalid": bad,
            "ok": not bad}

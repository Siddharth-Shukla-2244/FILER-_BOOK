// Turns the Internet Archive's raw OCR text of a scanned book into clean
// paragraphs that reflow on any screen.

const ARCHIVE = 'https://archive.org';
const ID = /^[A-Za-z0-9._-]+$/;
const LETTER = /\p{L}/gu;
const MIN_PARAGRAPHS = 30;
const MIN_LETTER_SHARE = 0.72;

const letterShare = text => (text.match(LETTER) || []).length / (text.replace(/\s/g, '').length || 1);

// OCR breaks lines where the printed page did. Rejoin them, mending words
// that were hyphenated across a line ("undis-\ncovered" -> "undiscovered").
function unwrap(block) {
  return block.split('\n').map(line => line.trim()).filter(Boolean)
    .reduce((text, line) => !text ? line : /\p{Ll}-$/u.test(text) && /^\p{Ll}/u.test(line) ? text.slice(0, -1) + line : `${text} ${line}`, '')
    .replace(/\s+/g, ' ').replace(/\s+([,.;:!?])/g, '$1');
}

// Paragraphs of readable prose; scanner noise (covers, stamps, page numbers) is dropped.
export function toParagraphs(raw) {
  return raw.replace(/\r\n?/g, '\n').split(/\n\s*\n/).map(unwrap).filter(paragraph => {
    if (paragraph.length < 2) return false;
    const share = letterShare(paragraph);
    return paragraph.length < 40 ? share >= 0.8 && /\p{L}{2}/u.test(paragraph) : share >= 0.6;
  });
}

// OCR of some scans (often non-Latin scripts read as English) is gibberish.
// Such text is not offered; the scanned pages are shown instead.
export function isReadable(paragraphs) {
  if (paragraphs.length < MIN_PARAGRAPHS) return false;
  const middle = paragraphs.slice(Math.floor(paragraphs.length * 0.3), Math.floor(paragraphs.length * 0.7)).join(' ');
  const words = middle.split(' ');
  const wordy = words.filter(word => /^[\p{P}]*\p{L}[\p{L}'’-]*[\p{P}]*$/u.test(word)).length / (words.length || 1);
  return letterShare(middle) >= MIN_LETTER_SHARE && wordy >= 0.8;
}

const JUDGE_AFTER = 80; // paragraphs needed before deciding whether the text is usable

// Streams a book's text, calling onParagraphs(batch) as cleaned paragraphs
// arrive, so reading can start before a slow download finishes. Resolves to
// true when the whole book was delivered, false when the book has no usable
// text (in which case onParagraphs was never called). Only archive.org is
// contacted, and the identifier is validated before it is placed in a URL.
export async function streamBookText(archiveId, signal, onParagraphs) {
  if (!ID.test(archiveId)) return false;
  const listing = await fetch(`${ARCHIVE}/metadata/${archiveId}/files`, { signal });
  if (!listing.ok) return false;
  const files = (await listing.json())?.result;
  const file = Array.isArray(files) && files.find(item => item?.format === 'DjVuTXT' && typeof item.name === 'string');
  if (!file || Number(file.size) > 6_000_000) return false; // very large texts would stall a phone
  const response = await fetch(`${ARCHIVE}/download/${archiveId}/${encodeURIComponent(file.name)}`, { signal });
  if (!response.ok || !response.body) return false;

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let held = []; // paragraphs kept back until the text has been judged readable
  let accepted = false;
  const deliver = (paragraphs, finished) => {
    if (accepted) { if (paragraphs.length) onParagraphs(paragraphs); return true; }
    held = held.concat(paragraphs);
    if (held.length < JUDGE_AFTER && !finished) return true;
    if (!isReadable(held)) return false;
    accepted = true;
    onParagraphs(held);
    held = [];
    return true;
  };
  for (;;) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done }).replace(/\r\n?/g, '\n');
    // Only complete paragraphs are taken; the unfinished tail waits for the next chunk.
    const cut = done ? buffer.length : buffer.lastIndexOf('\n\n');
    if (cut > 0 || done) {
      const ok = deliver(toParagraphs(buffer.slice(0, Math.max(cut, 0))), done);
      buffer = buffer.slice(Math.max(cut, 0));
      if (!ok) { reader.cancel().catch(() => {}); return false; }
    }
    if (done) return accepted;
  }
}

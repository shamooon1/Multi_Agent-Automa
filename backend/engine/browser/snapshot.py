"""Numbered snapshot of the interactive elements on a page.

Each visible interactive element gets a ``data-automa-id`` attribute, so the
model can say "click 12" instead of guessing a CSS selector.
"""

from typing import Any, Dict, List

MAX_ELEMENTS = 80
MAX_TEXT_CHARS = 5000

SNAPSHOT_JS = r"""
(maxElements) => {
  document.querySelectorAll('[data-automa-id]').forEach(el => el.removeAttribute('data-automa-id'));
  const selector = [
    'a[href]', 'button', 'input:not([type=hidden])', 'textarea', 'select',
    '[role=button]', '[role=link]', '[role=tab]', '[role=menuitem]', '[role=checkbox]',
    '[role=option]', '[role=searchbox]', '[role=combobox]', '[contenteditable=true]',
    'summary', '[onclick]'
  ].join(',');
  const vh = window.innerHeight, vw = window.innerWidth;
  const clean = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const out = [];
  let id = 0;
  for (const el of document.querySelectorAll(selector)) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const st = window.getComputedStyle(el);
    if (st.visibility === 'hidden' || st.display === 'none' || st.opacity === '0') continue;
    // Keep elements in or near the viewport (one screen below).
    if (r.bottom < -50 || r.top > vh * 2 || r.right < 0 || r.left > vw) continue;
    if (el.disabled) continue;
    id += 1;
    el.setAttribute('data-automa-id', String(id));
    out.push({
      id,
      tag: el.tagName.toLowerCase(),
      role: el.getAttribute('role') || '',
      type: (el.getAttribute('type') || '').toLowerCase(),
      text: clean(el.innerText || el.value || ''),
      name: clean(el.getAttribute('name')),
      id_attr: clean(el.id),
      aria: clean(el.getAttribute('aria-label')),
      title: clean(el.getAttribute('title')),
      placeholder: clean(el.getAttribute('placeholder')),
      autocomplete: clean(el.getAttribute('autocomplete')),
      value: el.tagName === 'SELECT' ? clean(el.value) : '',
      options: el.tagName === 'SELECT'
        ? Array.from(el.options).slice(0, 15).map(o => clean(o.text))
        : [],
      href: el.tagName === 'A' ? (el.href || '').slice(0, 200) : '',
      in_view: r.top >= 0 && r.bottom <= vh,
    });
    if (out.length >= maxElements) break;
  }
  return out;
}
"""


def take_snapshot(page: Any) -> Dict[str, Any]:
    """Title, URL, visible text and numbered interactive elements."""

    elements: List[Dict[str, Any]] = page.evaluate(SNAPSHOT_JS, MAX_ELEMENTS)
    try:
        text = page.evaluate("() => document.body ? document.body.innerText : ''") or ""
    except Exception:
        text = ""
    text = " ".join(text.split())
    if len(text) > MAX_TEXT_CHARS:
        text = text[: MAX_TEXT_CHARS - 3] + "..."
    try:
        scroll = page.evaluate(
            "() => ({y: Math.round(window.scrollY), h: document.documentElement.scrollHeight, vh: window.innerHeight})"
        )
    except Exception:
        scroll = {}
    return {
        "url": page.url,
        "title": page.title(),
        "text": text,
        "elements": elements,
        "scroll": scroll,
    }


def describe_element(element: Dict[str, Any]) -> str:
    """One compact line per element for the model."""

    parts = [f"[{element['id']}] <{element['tag']}"]
    if element.get("type"):
        parts.append(f" type={element['type']}")
    if element.get("role"):
        parts.append(f" role={element['role']}")
    parts.append(">")
    label = (
        element.get("text")
        or element.get("aria")
        or element.get("placeholder")
        or element.get("title")
        or element.get("name")
        or ""
    )
    if label:
        parts.append(f" {label}")
    if element.get("placeholder") and element.get("placeholder") != label:
        parts.append(f" (placeholder: {element['placeholder']})")
    if element.get("options"):
        parts.append(f" options={element['options']}")
    if element.get("href"):
        parts.append(f" -> {element['href'][:100]}")
    if not element.get("in_view"):
        parts.append(" (below fold)")
    return "".join(parts)

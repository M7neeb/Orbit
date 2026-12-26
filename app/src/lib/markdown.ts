import DOMPurify from 'dompurify';
import { Marked } from 'marked';
import { signed } from './writing';

const marked = new Marked({ gfm: true, breaks: true });
const TAGS = ['p', 'br', 'strong', 'em', 'del', 'code', 'pre', 'ul', 'ol', 'li', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'a', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'input'];

const purify = DOMPurify(window);
purify.addHook('uponSanitizeElement', (node, { tagName }) => {
  if (tagName === 'input' && (node as Element).getAttribute('type') !== 'checkbox') (node as Element).remove();
});
purify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'INPUT') node.setAttribute('disabled', '');
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  }
});

/** A box to tick carries the line it stands on as its value. In code the same characters are only text. */
const boxes = (html: string) => html.replace(/(<input [^>]*type="checkbox")>\s*\uE000(\d+)\uE001\s*/g, '$1 value="$2"> ').replace(/ ?\uE000\d+\uE001/g, '');

/** The text as safe HTML. No pictures: loading one would tell a stranger's server what was asked. */
export const render = (text: string): string =>
  purify.sanitize(boxes(marked.parse(signed(text, (line) => `\uE000${line}\uE001`), { async: false })), { ALLOWED_TAGS: TAGS, ALLOWED_ATTR: ['href', 'start', 'align', 'type', 'checked', 'disabled', 'value'], ADD_URI_SAFE_ATTR: ['type', 'start', 'align'], ALLOWED_URI_REGEXP: /^(?:https?:|mailto:)/i });

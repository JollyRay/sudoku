/** Render bracketed explanations as accessible, plain-text tooltips. */
const tooltip = document.createElement('div');
tooltip.id = 'bunker-note';
tooltip.className = 'note-tooltip';
tooltip.setAttribute('role', 'tooltip');
tooltip.hidden = true;
document.body.append(tooltip);

const renderedValues = new WeakMap();
let activeButton = null;
let hideTimer;

function hideNote() {
    clearTimeout(hideTimer);
    activeButton?.removeAttribute('aria-describedby');
    activeButton = null;
    tooltip.hidden = true;
    tooltip.textContent = '';
}

export function hideNotesIn(node) {
    if (node.contains(activeButton)) hideNote();
}

function showNote(button) {
    hideNote();
    activeButton = button;
    tooltip.textContent = button.dataset.note;
    tooltip.hidden = false;
    button.setAttribute('aria-describedby', tooltip.id);
    positionNote();
}

function positionNote() {
    if (!activeButton) return;
    const rect = activeButton.getBoundingClientRect();
    const margin = 12;
    const width = document.documentElement.clientWidth;
    const height = document.documentElement.clientHeight;
    if (rect.bottom < 0 || rect.top > height || rect.right < 0 || rect.left > width) {
        hideNote();
        return;
    }
    const left = Math.max(margin, Math.min(rect.left, width - tooltip.offsetWidth - margin));
    const below = rect.bottom + 6;
    const top = below + tooltip.offsetHeight <= height - margin ? below : rect.top - tooltip.offsetHeight - 6;
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${Math.max(margin, top)}px`;
}

function scheduleHide() {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
        if (document.activeElement !== activeButton && !tooltip.matches(':hover')) hideNote();
    }, 150);
}

function noteButton(text) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'note-button';
    button.textContent = '?';
    button.dataset.note = text;
    button.setAttribute('aria-label', 'Показать пояснение');
    button.addEventListener('pointerenter', () => showNote(button));
    button.addEventListener('pointerleave', scheduleHide);
    button.addEventListener('focus', () => showNote(button));
    button.addEventListener('blur', scheduleHide);
    button.addEventListener('click', () => showNote(button));
    return button;
}

export function renderNotes(node, text) {
    if (renderedValues.get(node) === text) return;
    hideNotesIn(node);
    const content = document.createDocumentFragment();
    let start = 0;
    let opening = 0;
    let depth = 0;
    for (let index = 0; index < text.length; index++) {
        if (text[index] === '[') {
            if (depth++ === 0) opening = index;
        } else if (text[index] === ']' && depth > 0 && --depth === 0) {
            content.append(document.createTextNode(text.slice(start, opening)));
            const explanation = text.slice(opening + 1, index);
            content.append(explanation.trim() ? noteButton(explanation) : document.createTextNode(text.slice(opening, index + 1)));
            start = index + 1;
        }
    }
    content.append(document.createTextNode(text.slice(start)));
    node.replaceChildren(content);
    renderedValues.set(node, text);
}

tooltip.addEventListener('pointerenter', () => clearTimeout(hideTimer));
tooltip.addEventListener('pointerleave', scheduleHide);
document.addEventListener('click', event => {
    if (!event.target.closest('.note-button') && !tooltip.contains(event.target)) hideNote();
});
document.addEventListener('keydown', event => {
    if (event.key === 'Escape') hideNote();
});
document.addEventListener('scroll', event => {
    if (!tooltip.contains(event.target)) positionNote();
}, true);
window.addEventListener('resize', hideNote);

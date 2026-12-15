const MEDIA = '(min-width: 900px) and (pointer: fine)';
const ROW = 24, MARGIN = 12;
const SCREEN_COLUMNS = 24, COLUMNS = SCREEN_COLUMNS * 2;
const PANEL_INSET = 2 * (MARGIN + 16 + 1); // Grid margin, padding and border.
const DEFAULT_WIDTH = 820;

function edgeSpeed(position, limit) {
    const edge = 40;
    const distance = position < edge ? position - edge : Math.max(0, position - limit + edge);
    return Math.sign(distance) * Math.min(20, Math.ceil(Math.abs(distance) / 2));
}

/** @typedef {{x: number, y: number, w: number, h: number, minW?: number, maxW?: number, minH?: number}} PanelGeometry */
/** @typedef {Partial<PanelGeometry> & {id?: string}} PanelUpdate */
/** @typedef {HTMLElement & {gridstackNode?: PanelGeometry}} LayoutPanel */
/**
 * The part of the vendored GridStack API used by this module.
 * @typedef {object} LayoutGrid
 * @property {(active?: boolean) => void} batchUpdate
 * @property {(panel: LayoutPanel, geometry: PanelUpdate) => void} update
 * @property {(panel: LayoutPanel, geometry: PanelUpdate) => void} makeWidget
 * @property {(panel: LayoutPanel, removeDOM: boolean, triggerEvent: boolean) => void} removeWidget
 * @property {(removeDOM: boolean, triggerEvent: boolean) => void} removeAll
 * @property {(removeDOM: boolean) => void} destroy
 * @property {(events: string, handler: (event: MouseEvent, panel: LayoutPanel) => void) => void} on
 */
/** @typedef {{init: (options: object, host: HTMLElement) => LayoutGrid}} GridStackFactory */
/**
 * @param {HTMLElement} root
 * @param {{matchMedia?: (query: string) => MediaQueryList, GridStackClass?: GridStackFactory,
 *     ResizeObserverClass?: typeof ResizeObserver}} [options]
 * @returns {{addOpponent(panel: LayoutPanel): void, removeOpponent(panel: LayoutPanel): void, dispose(): void}}
 */
export function mountLayout(root, {
    matchMedia = window.matchMedia.bind(window),
    GridStackClass = /** @type {Window & {GridStack?: GridStackFactory}} */ (window).GridStack,
    ResizeObserverClass = globalThis.ResizeObserver
} = {}) {
    const host = /** @type {HTMLElement} */ (root.querySelector('#play-layout'));
    const reset = /** @type {HTMLButtonElement} */ (root.querySelector('#reset-layout'));
    const own = /** @type {LayoutPanel} */ (root.querySelector('#own-panel'));
    const controls = /** @type {LayoutPanel} */ (root.querySelector('#controls-panel'));
    const panels = new Set([own, controls]);
    const media = matchMedia(MEDIA);
    let grid = /** @type {LayoutGrid | null} */ (null), disposed = false;
    const columnWidth = () => host.getBoundingClientRect().width / COLUMNS;
    const minWidth = () => Math.ceil((320 + PANEL_INSET) / columnWidth());
    const body = (panel) => panel.querySelector('.panel-body');
    let resizingBoard = null;
    const widthChanged = (panel) => resizingBoard?.panel === panel && resizingBoard.w !== panel.gridstackNode.w;
    function fitPanel(panel) {
        const node = panel.gridstackNode;
        if (!grid || !node) return;
        const minH = Math.ceil((body(panel).scrollHeight + PANEL_INSET) / ROW);
        const minW = minWidth();
        // GridStack clamps the drag to the minimum height at pointer-down. Once
        // the board width changes, that old floor is no longer a requested height.
        const autoHeight = node.h === node.minH || widthChanged(panel);
        const h = autoHeight ? minH : Math.max(node.h, minH);
        if (node.minH !== minH || node.minW !== minW || node.h !== h)
            grid.update(panel, { minH, minW, h });
    }
    function fit() {
        if (!grid || disposed) return;
        grid.batchUpdate();
        for (const panel of panels) fitPanel(panel);
        grid.batchUpdate(false);
    }
    function appendWidget(panel) {
        if (!grid) return;
        // Use occupied rows, not GridStack's minimum canvas height.
        let y = 0;
        for (const item of panels) {
            const node = item.gridstackNode;
            if (node) y = Math.max(y, node.y + node.h);
        }
        // An even number of columns keeps the initial board centered on the first screen.
        const defaultWidth = 2 * Math.round(DEFAULT_WIDTH / columnWidth() / 2);
        const w = own.gridstackNode?.w ?? Math.max(minWidth(), Math.min(SCREEN_COLUMNS / 2, defaultWidth));
        const x = own.gridstackNode?.x ?? (SCREEN_COLUMNS - w) / 2;
        panel.classList.add('grid-stack-item');
        // Even a fully expanded panel must fit entirely on the second screen.
        grid.makeWidget(panel, { id: panel.id, x, y, w, h: 1, minW: minWidth(), maxW: SCREEN_COLUMNS });
        fitPanel(panel);
    }
    function applyDefaults() {
        if (!grid) return;
        grid.batchUpdate();
        grid.removeAll(false, false);
        for (const panel of panels) appendWidget(panel);
        grid.batchUpdate(false);
        const page = host.ownerDocument?.scrollingElement;
        if (page) page.scrollLeft = 0;
    }
    // Follow the pointer, not the bottom of a board taller than the viewport.
    let dragged = null, frame = 0, pointer = null;
    function scrollAtEdge() {
        frame = 0;
        const page = host.ownerDocument.scrollingElement;
        if (!dragged || !page || !pointer) return;
        const { clientX, clientY } = pointer;
        const dx = edgeSpeed(clientX, page.clientWidth), dy = edgeSpeed(clientY, page.clientHeight);
        if (!dx && !dy) return;
        const { scrollLeft, scrollTop } = page;
        page.scrollBy(dx, dy);
        if (page.scrollLeft !== scrollLeft || page.scrollTop !== scrollTop) {
            // Recompute the drop cell even while the mouse is held still at the edge.
            host.ownerDocument.dispatchEvent(new MouseEvent('mousemove', { clientX, clientY, buttons: 1 }));
        }
    }
    function trackPointer(event) {
        pointer = event;
        if (!frame) frame = requestAnimationFrame(scrollAtEdge);
    }
    function stopScroll() {
        if (!dragged) return;
        host.ownerDocument.removeEventListener('mousemove', trackPointer, true);
        cancelAnimationFrame(frame);
        frame = 0;
        pointer = dragged = null;
    }
    function clearGeometry() {
        const focused = /** @type {HTMLElement | null} */ (globalThis.document?.activeElement);
        host.removeAttribute('style');
        host.classList.remove('grid-stack', 'layout-desktop');
        for (const panel of panels) {
            panel.classList.remove('grid-stack-item');
            panel.removeAttribute('style');
            for (const attribute of [...panel.attributes]) if (attribute.name.startsWith('gs-')) panel.removeAttribute(attribute.name);
        }
        host.append(...panels);
        if (focused?.isConnected && globalThis.document.activeElement !== focused) focused.focus({ preventScroll: true });
    }
    function deactivate() {
        stopScroll();
        resizingBoard = null;
        if (grid) {
            grid.destroy(false);
            grid = null;
        }
        clearGeometry();
        reset.hidden = true;
    }
    function activate() {
        if (disposed) return;
        if (!media.matches || !GridStackClass) {
            deactivate();
            return;
        }
        if (grid) return;
        host.classList.add('grid-stack', 'layout-desktop');
        grid = GridStackClass.init({
            column: COLUMNS,
            cellHeight: ROW,
            minRow: 64,
            margin: MARGIN,
            auto: false,
            animate: false,
            mode: 'float',
            handle: '.panel-drag-handle',
            draggable: { cancel: 'input,textarea,select,option,.cell', scroll: false },
            resizable: { handles: 'se' },
            alwaysShowResizeHandle: true
        }, host);
        applyDefaults();
        grid.on('dragstart', (event, panel) => {
            dragged = panel;
            host.ownerDocument.addEventListener('mousemove', trackPointer, true);
            trackPointer(event);
        });
        grid.on('resizestart', (event, panel) => {
            if (panel !== controls) resizingBoard = { panel, w: panel.gridstackNode.w };
        });
        grid.on('dragstop resizestop', () => {
            stopScroll();
            fit();
            resizingBoard = null;
        });
        reset.hidden = false;
    }
    const observer = ResizeObserverClass ? new ResizeObserverClass(() => {
        fit();
        // GridStack sizes only the placeholder until drop. Match the live panel too.
        if (resizingBoard && widthChanged(resizingBoard.panel)) {
            const { panel } = resizingBoard;
            panel.style.height = `${panel.gridstackNode.h * ROW}px`;
        }
    }) : null;
    for (const panel of panels) observer?.observe(body(panel));
    media.addEventListener('change', activate);
    reset.addEventListener('click', applyDefaults);
    activate();
    return {
        addOpponent(panel) {
            panels.add(panel);
            host.append(panel);
            appendWidget(panel);
            observer?.observe(body(panel));
        },
        removeOpponent(panel) {
            if (dragged === panel) stopScroll();
            if (resizingBoard?.panel === panel) resizingBoard = null;
            observer?.unobserve(body(panel));
            panels.delete(panel);
            grid?.removeWidget(panel, false, false);
            panel.remove();
        },
        dispose() {
            disposed = true;
            observer?.disconnect();
            media.removeEventListener('change', activate);
            reset.removeEventListener('click', applyDefaults);
            deactivate();
        }
    };
}

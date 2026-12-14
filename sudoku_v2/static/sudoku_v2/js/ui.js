import { renderBoard } from './board.js?v=17';
import { createInputController } from './input.js?v=19';
import { loadSymbolSheet, renderSymbol, disposeSymbolSheet } from './symbols.js?v=12';
import { createEffectsController, effectBadges } from './effects.js?v=17';
import { mountLayout } from './layout.js?v=20';
import { mountTwitchSettings } from './twitch.js?v=15';
import { mountHostMenu } from './host-menu.js?v=24';
import { createEventBindings } from './events.js?v=12';

function fillSelect(select, options, value) {
    const signature = JSON.stringify(options);
    if (select.dataset.options !== signature) {
        select.replaceChildren(...options.map(([v, label]) => new Option(label, v)));
        select.dataset.options = signature;
    }
    select.value = value ?? '';
}

/**
 * @typedef {object} GameUIOptions
 * @property {import('./config.js').SudokuConfig} config
 * @property {ReturnType<typeof import('./state.js').createGameState>} store
 * @property {ReturnType<typeof import('./network.js').connectWebsocket>} network
 */
/**
 * @param {{startedAt?: number | null, finishedAt?: number | null} | null | undefined} board
 * @param {number} nowMs
 * @returns {string}
 */
export function formatElapsed(board, nowMs) {
    if (board?.startedAt == null) return '00:00';
    const seconds = Math.max(0, Math.floor(((board.finishedAt ?? nowMs) - board.startedAt) / 1000));
    const minutes = Math.floor(seconds / 60), s = String(seconds % 60).padStart(2, '0');
    return minutes >= 60 ? `${Math.floor(minutes / 60)}:${String(minutes % 60).padStart(2, '0')}:${s}` : `${String(minutes).padStart(2, '0')}:${s}`;
}
const emptyBoard = (name) => ({ name, size: 9, values: {}, fixedCells: [], wrongCells: [], bonuses: {}, generationId: null, revision: 0 });
const progress = (board) => `${Object.values(board?.values ?? {}).filter((v) => v !== '').length} / ${(board?.size ?? 9) ** 2}`;
/**
 * @param {HTMLElement} container
 * @param {{config: import('./config.js').SudokuConfig,
 *     input: ReturnType<typeof import('./input.js').createInputController>}} options
 * @returns {void}
 */
export function renderNumberPad(container, { config, input }) {
    const values = config.allowedValues.filter((value) => value !== ''), signature = JSON.stringify(values);
    container.dataset.size = values.length > 9 ? '16' : '9';
    if (container.dataset.values !== signature) {
        container.replaceChildren(...values.map((value) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'number-key';
            button.dataset.value = value;
            const span = document.createElement('span');
            span.className = 'key-symbol';
            button.append(span);
            return button;
        }));
        container.dataset.values = signature;
    }
    for (const key of container.children) {
        const value = Number(key.dataset.value), disabled = !input.canChooseValue(value);
        if (key.disabled !== disabled) key.disabled = disabled;
        key.classList.toggle('is-exhausted', !input.hasCapacity(value));
        if (config.preferences.digitFirstMode) key.setAttribute('aria-pressed', String(config.runtime.forcedValue === value));
        else key.removeAttribute('aria-pressed');
        key.setAttribute('aria-label', `${config.preferences.digitFirstMode ? 'Выбрать' : 'Ввести'} ${value}`);
        renderSymbol(key.firstElementChild, value, config.runtime.symbolSheet);
    }
}
/**
 * @param {HTMLElement} root
 * @param {GameUIOptions} options
 * @returns {{dispose(): void}}
 */
export function mountGame(root, { store, config, network }) {
    const $ = (id) => root.querySelector(`#${id}`);
    const input = createInputController({ store, config, sendCellValue: network.sendCellValue });
    const { bind, dispose: disposeBindings } = createEventBindings();
    $('room-name').textContent = config.room;
    $('own-name').textContent = config.username;
    bind($('own-board'), 'click', (e) => {
        const cell = e.target.closest('[data-cell-index]');
        if (cell) input.activateCell(Number(cell.dataset.cellIndex));
    });
    bind($('own-board'), 'focusin', (e) => {
        const cell = e.target.closest('[data-cell-index]');
        if (cell && Number(cell.dataset.cellIndex) !== config.runtime.selectedCell) input.selectCell(Number(cell.dataset.cellIndex));
    });
    bind(document, 'keydown', (e) => {
        if (input.handleKeydown(e) === 'navigate') $('own-board').querySelector(`[data-cell-index="${config.runtime.selectedCell}"]`)?.focus();
    });
    bind($('number-pad'), 'click', (e) => {
        const key = e.target.closest('[data-value]');
        if (key) input.chooseValue(Number(key.dataset.value));
    });
    bind($('erase-value'), 'click', () => input.enterValue(''));
    bind($('notes-mode'), 'click', input.toggleNotes);
    bind($('show-errors'), 'click', () => config.setPreference('showErrors', !config.preferences.showErrors));
    bind($('digit-first'), 'click', () => config.setPreference('digitFirstMode', !config.preferences.digitFirstMode));
    bind($('difficulty'), 'change', (e) => config.setPreference('difficulty', e.target.value));
    bind($('board-size'), 'change', (e) => config.setPreference('size', Number(e.target.value)));
    bind($('generate-board'), 'click', () => network.requestBoardGeneration(config.preferences.difficulty, config.preferences.size));
    function fillBoardOptions(size, difficulty, choice) {
        const sizes = store.catalog.sizes.map((n) => [String(n), `${n} × ${n}`]);
        const levels = store.catalog.difficulties.map((d) => [d.value, d.label]);
        if (config.isHost) levels.unshift(['', 'Не задано']);
        fillSelect(size, sizes, choice.size);
        fillSelect(difficulty, levels, choice.difficulty);
    }
    const renderHostMenu = mountHostMenu(root, { store, config, network, bind, fillBoardOptions });
    const effects = createEffectsController({ now: () => Date.now() + config.runtime.clockOffset, onChange: () => render() });
    const layout = mountLayout(root);
    const opponents = new Map();
    let panelSequence = 0;
    function createOpponent(name) {
        const panel = $('opponent-template').content.firstElementChild.cloneNode(true);
        panel.id = `opponent-panel-${++panelSequence}`;
        panel.setAttribute('aria-label', `Соперник ${name}`);
        panel.querySelector('.player-name').textContent = name;
        const handle = panel.querySelector('.panel-drag-handle');
        handle.title = `Переместить доску игрока ${name}`;
        handle.setAttribute('aria-label', handle.title);
        return {
            panel, frame: panel.querySelector('.board-frame'), timer: panel.querySelector('time'),
            progress: panel.querySelector('.opponent-progress'), badges: panel.querySelector('.opponent-effects'),
            rendered: []
        };
    }
    const updateTimers = () => {
        const now = Date.now() + config.runtime.clockOffset;
        $('own-timer').textContent = formatElapsed(store.getBoard(config.username), now);
        for (const [name, view] of opponents) {
            const board = store.getBoard(name);
            view.timer.textContent = formatElapsed(board, now);
            const badges = effectBadges(board, effects.activeFor(name, board.generationId), store.catalog.bonuses ?? [], now);
            const host = view.badges, signature = JSON.stringify(badges);
            if (host.dataset.badges !== signature) {
                host.replaceChildren(...badges.map((b) => {
                    const span = document.createElement('span');
                    span.className = 'effect-badge';
                    span.textContent = b.text;
                    span.setAttribute('aria-label', b.label);
                    span.title = b.label;
                    return span;
                }));
                host.dataset.badges = signature;
            }
        }
    };
    function render() {
        const own = store.getBoard(config.username) ?? emptyBoard(config.username);
        const others = store.getBoards().filter((b) => b.name !== config.username);
        const names = new Set(others.map((b) => b.name));
        for (const [name, view] of opponents) if (!names.has(name)) {
            effects.reconcile({ name, generationId: null, activeEffects: [] });
            layout.removeOpponent(view.panel);
            opponents.delete(name);
        }
        effects.reconcile(own);
        config.runtime.bonusCatalog = store.catalog.bonuses ?? [];
        const highlightValue = config.preferences.digitFirstMode ? config.runtime.forcedValue : null;
        const now = Date.now() + config.runtime.clockOffset;
        renderBoard($('own-board'), own, { config, selectedCell: config.runtime.selectedCell, highlightValue, effects: effects.activeFor(own.name, own.generationId), now });
        for (const board of others) {
            effects.reconcile(board);
            const active = effects.activeFor(board.name, board.generationId);
            const view = opponents.get(board.name) ?? createOpponent(board.name);
            // Local input changes frequently and should not repaint every opponent's cells.
            const inputs = [board, config.runtime.symbolSheet, config.preferences.showErrors, store.catalog.bonuses, ...active];
            if (inputs.length !== view.rendered.length || inputs.some((item, i) => item !== view.rendered[i])) {
                renderBoard(view.frame, board, { config, effects: active, now });
                view.progress.textContent = progress(board);
                view.rendered = inputs;
            }
            if (!opponents.has(board.name)) {
                opponents.set(board.name, view);
                layout.addOpponent(view.panel);
            }
        }
        $('own-progress').textContent = progress(own);
        renderNumberPad($('number-pad'), { config, input });
        const erase = $('erase-value'), canErase = input.canEnter();
        erase.classList.toggle('is-unavailable', !canErase);
        erase.disabled = !canErase;
        for (const [id, prop] of [['notes-mode', 'notesMode'], ['show-errors', 'showErrors'], ['digit-first', 'digitFirstMode']]) {
            $(id).setAttribute('aria-pressed', String(config.preferences[prop]));
            $(id).disabled = !own.generationId || config.runtime.status === 'closed' || id !== 'show-errors' && Boolean(own.completed);
        }
        renderHostMenu(own, others);
        $('generation-panel').hidden = !config.runtime.ready || Boolean(config.runtime.hostName);
        $('host-waiting').hidden = !config.runtime.hostName || config.isHost || Boolean(own.generationId);
        if (!config.runtime.hostName) {
            fillBoardOptions($('board-size'), $('difficulty'), config.preferences);
            $('generate-board').disabled = config.generationBusy || !store.catalog.difficulties.length;
        }
        $('connection-status').dataset.status = config.runtime.status;
        $('connection-status').textContent = { connecting: 'Подключение…', connected: config.runtime.ready ? 'В комнате' : 'Загружаем поле…', offline: 'Нет связи', closed: 'Соединение закрыто' }[config.runtime.status];
        const message = config.runtime.message || config.runtime.imageMessage || config.local.persistenceError || (config.runtime.ready && !store.catalog.difficulties?.length ? 'Пока нет доступных сложностей. Добавьте задачи на сервере.' : '');
        $('game-message').textContent = message;
        $('game-message').hidden = !message;
        updateTimers();
    }
    const unsubscribeStore = store.subscribe(render), unsubscribeConfig = config.subscribe(render);
    const disposeSettings = mountSettings(root, { config, store });
    const disposeTwitch = mountTwitchSettings(root, { config, network });
    const timer = setInterval(updateTimers, 1000);
    bind(document, 'visibilitychange', render);
    render();
    return { dispose() {
        unsubscribeStore();
        unsubscribeConfig();
        input.dispose();
        disposeSettings();
        disposeTwitch();
        effects.dispose();
        layout.dispose();
        for (const { panel } of opponents.values()) panel.remove();
        clearInterval(timer);
        disposeBindings();
    } };
}
function shortcutLabel(key) {
    if (key === 'Control') return 'Ctrl';
    if (key === ' ') return 'Пробел';
    return key.length === 1 ? key.toUpperCase() : key;
}

/**
 * @param {HTMLElement} root
 * @param {Pick<GameUIOptions, 'config' | 'store'>} options
 * @returns {() => void}
 */
function mountSettings(root, { config, store }) {
    const $ = (id) => root.querySelector(`#${id}`), dialog = $('settings-dialog');
    const { bind, dispose: disposeBindings } = createEventBindings();
    let disposed = false, selectionVersion = 0, loadVersion = 0, sheet = null, lastSource, loadingSource;
    const changeKey = $('change-notes-key'), keyLabel = $('notes-key');
    let listening = false;
    function listenForKey(active) {
        listening = active;
        changeKey.textContent = active ? 'Отмена' : 'Изменить';
        $('notes-key-hint').textContent = active ? 'Нажмите нужную клавишу.' : 'Одно нажатие переключает ввод чисел и заметок.';
    }
    bind(changeKey, 'click', () => {
        changeKey.focus();
        listenForKey(!listening);
    });
    bind(changeKey, 'blur', () => listenForKey(false));
    bind(changeKey, 'keydown', (event) => {
        // A held Enter must not activate the button again after assignment.
        if (!listening && !event.repeat) return;
        event.preventDefault();
        if (event.repeat) return;
        config.setNotesKey(event);
        listenForKey(false);
    });
    listenForKey(false);
    bind($('open-menu'), 'click', () => {
        dialog.showModal();
        config.runtime.menuOpen = true;
        config.emit();
    });
    bind($('close-menu'), 'click', () => dialog.close());
    bind(dialog, 'close', () => {
        config.runtime.menuOpen = false;
        config.emit();
        $('open-menu').focus();
    });
    bind(dialog, 'click', (e) => {
        if (e.target === dialog && e.clientX > dialog.getBoundingClientRect().right) dialog.close();
    });
    const preview = () => {
        const size = store.getBoard(config.username)?.size ?? 9;
        $('symbol-preview').dataset.size = String(size);
        $('symbol-preview').replaceChildren(...Array.from({ length: size }, (_, i) => {
            const element = document.createElement('span');
            element.setAttribute('aria-label', String(i + 1));
            renderSymbol(element, i + 1, sheet);
            return element;
        }));
    };
    const showSheet = (next) => {
        disposeSymbolSheet(sheet);
        sheet = next;
        config.runtime.symbolSheet = sheet;
        preview();
        config.emit();
    };
    const refreshSymbols = async () => {
        const preset = store.catalog.symbolPresets?.find((p) => p.id === config.preferences.symbolPresetId);
        const source = config.local.symbolSource === 'custom' && config.local.sprite ? config.local.sprite : preset?.imageUrl ?? null;
        if (source === lastSource) {
            if (loadingSource !== undefined && loadingSource !== source) {
                loadVersion++;
                loadingSource = undefined;
            }
            return;
        }
        if (source === loadingSource) return;
        loadingSource = source;
        const version = ++loadVersion;
        try {
            const next = source ? await loadSymbolSheet(source) : null;
            if (disposed || version !== loadVersion) {
                disposeSymbolSheet(next);
                return;
            }
            lastSource = source;
            loadingSource = undefined;
            config.runtime.imageMessage = '';
            showSheet(next);
        } catch {
            if (disposed || version !== loadVersion) return;
            loadingSource = undefined;
            lastSource = source;
            config.runtime.imageMessage = 'Не удалось открыть изображение. Выберите другой файл или набор.';
            config.emit();
        }
    };
    bind($('symbol-preset'), 'change', (e) => {
        selectionVersion++;
        config.local.symbolSource = e.target.value === 'custom' ? 'custom' : 'preset';
        if (e.target.value !== 'custom') config.setPreference('symbolPresetId', e.target.value);
        config.local.saveNotes();
    });
    bind($('symbol-file'), 'change', async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const version = ++selectionVersion;
        try {
            const decoded = await loadSymbolSheet(file);
            disposeSymbolSheet(decoded);
            if (disposed || version !== selectionVersion) return;
            config.local.sprite = file;
            config.local.symbolSource = 'custom';
            config.runtime.imageMessage = '';
            config.local.saveNotes();
            await config.local.saveSprite(file);
        } catch {
            if (!disposed && version === selectionVersion) {
                config.runtime.imageMessage = 'Не удалось открыть файл как изображение. Предыдущее оформление сохранено.';
                config.emit();
            }
        } finally {
            e.target.value = '';
        }
    });
    function update() {
        const label = shortcutLabel(config.runtime.notesKey.key);
        if (keyLabel.textContent !== label) keyLabel.textContent = label;
        if ($('symbol-preview').dataset.size !== String(store.getBoard(config.username)?.size ?? 9)) preview();
        const message = config.runtime.message || config.runtime.imageMessage || config.local.persistenceError;
        $('settings-message').textContent = message;
        $('settings-message').hidden = !message;
        const presets = store.catalog.symbolPresets ?? [];
        const options = [...presets.map((p) => [p.id, p.label]), ...config.local.sprite ? [['custom', 'Мой файл']] : []];
        const custom = config.local.symbolSource === 'custom' && config.local.sprite;
        fillSelect($('symbol-preset'), options, custom ? 'custom' : config.preferences.symbolPresetId);
        $('symbol-file-name').textContent = config.local.sprite?.name ?? (config.local.sprite ? 'Ваше изображение сохранено в браузере' : '');
        void refreshSymbols();
    }
    const subscriptions = [config.subscribe(update), store.subscribe(update)];
    const initialVersion = selectionVersion;
    config.local.loadSprite().then((blob) => {
        if (disposed || selectionVersion !== initialVersion) return;
        config.local.sprite = blob;
        config.emit();
    });
    update();
    return () => {
        disposed = true;
        loadVersion++;
        subscriptions.forEach((fn) => fn());
        disposeBindings();
        disposeSymbolSheet(sheet);
    };
}

import {BunkerSocket} from './socket.js';

const byId = id => document.getElementById(id);
const root = byId('main');
const code = root.dataset.roomCode;
let room = null;
let typesSignature = '';
const personalRows = new Map();
const abilityRows = new Map();
const optionsCache = new WeakMap();
let suspendedFocus = null;

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function renderNotes(node, text) {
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
            if (explanation.trim()) {
                const note = element('span', '?', 'attribute-note');
                note.title = explanation;
                content.append(note);
            } else {
                content.append(document.createTextNode(text.slice(opening, index + 1)));
            }
            start = index + 1;
        }
    }
    content.append(document.createTextNode(text.slice(start)));
    node.replaceChildren(content);
}

function showError(error) {
    byId('error-message').textContent = error.code === 'NO_CANDIDATES'
        ? 'Для игры ещё не добавлены все характеристики и сценарии. Сообщите об этом ведущему.'
        : error.message || 'Не удалось выполнить действие. Обновите данные и попробуйте снова.';
    byId('error-notice').hidden = false;
    byId('action-feedback').textContent = '';
}

function hideError() {
    byId('error-notice').hidden = true;
}

function setOptions(id, options, fallbackIndex = 0) {
    const select = byId(id);
    const signature = JSON.stringify(options);
    if (optionsCache.get(select) === signature) return;
    const previous = select.value;
    select.replaceChildren(...options.map(({value, label}) => {
        const option = element('option', label);
        option.value = value;
        return option;
    }));
    select.value = options.some(option => option.value === previous) ? previous : options[fallbackIndex]?.value || options[0]?.value || '';
    optionsCache.set(select, signature);
}

function renderPersonal() {
    const types = room.attribute_types;
    const signature = JSON.stringify(types);
    if (typesSignature !== signature) {
        personalRows.clear();
        byId('personal-body').replaceChildren();
        const heading = element('tr');
        const playerHeading = element('th', 'Игрок');
        playerHeading.scope = 'col';
        heading.append(playerHeading);
        for (const kind of types) {
            const row = element('tr');
            const label = element('th', kind.label);
            label.scope = 'row';
            const value = element('td', '', 'personal-value');
            const control = element('td');
            const button = element('button', 'Открыть', 'reveal-button');
            button.type = 'button';
            button.dataset.attribute = kind.value;
            button.addEventListener('click', () => {
                const cell = room.self.attributes[kind.value];
                act('attribute.set_revealed', {attribute_type: kind.value, is_revealed: !cell.is_revealed});
            });
            control.append(button);
            row.append(label, value, control);
            byId('personal-body').append(row);
            personalRows.set(kind.value, {value, button, row, label: kind.label});
            const column = element('th', kind.label);
            column.scope = 'col';
            heading.append(column);
        }
        byId('board-head').replaceChildren(heading);
        typesSignature = signature;
    }
    let revealed = 0;
    for (const [kind, nodes] of personalRows) {
        const cell = room.self.attributes[kind];
        renderNotes(nodes.value, cell?.value || '');
        nodes.button.textContent = cell?.is_revealed ? 'Скрыть' : 'Открыть';
        nodes.button.setAttribute('aria-pressed', String(Boolean(cell?.is_revealed)));
        nodes.button.setAttribute('aria-label', `${cell?.is_revealed ? 'Скрыть' : 'Открыть'}: ${nodes.label}`);
        nodes.row.classList.toggle('is-revealed', Boolean(cell?.is_revealed));
        revealed += Number(Boolean(cell?.is_revealed));
    }
    const generated = Boolean(room.round_id);
    byId('personal-table').hidden = !generated;
    byId('personal-empty').hidden = generated;
    byId('personal-empty').textContent = room.self.is_host ? 'Нажмите «Начать игру», чтобы получить персонажей.' : 'Персонаж ещё не создан. Дождитесь, когда ведущий начнёт игру.';
    byId('personal-count').hidden = !generated;
    byId('personal-count').textContent = `${revealed} / ${types.length} открыто`;
}

function renderAbilities(reset) {
    byId('abilities-panel').hidden = !room.round_id;
    room.self.abilities.forEach((cell, index) => {
        let nodes = abilityRows.get(index);
        if (!nodes) {
            const form = element('form');
            const fieldset = element('fieldset');
            const label = element('label', `Возможность ${index + 1}`);
            const input = element('textarea');
            input.id = `ability-${index}`;
            input.rows = 3;
            input.maxLength = 4000;
            label.htmlFor = input.id;
            const hint = element('p', '', 'hint');
            hint.id = `${input.id}-status`;
            input.setAttribute('aria-describedby', hint.id);
            const controls = element('div', undefined, 'button-row');
            const save = element('button', 'Сохранить', 'button secondary');
            save.type = 'submit';
            const reveal = element('button', 'Открыть', 'reveal-button');
            reveal.type = 'button';
            controls.append(save, reveal);
            fieldset.append(label, input, hint, controls);
            form.append(fieldset);
            byId('abilities-fields').append(form);
            nodes = {input, save, reveal, hint, fieldset, dirty: false};
            abilityRows.set(index, nodes);
            input.addEventListener('input', () => {
                nodes.dirty = input.value !== room.self.abilities[index].value;
                renderControls();
            });
            form.addEventListener('submit', event => {
                event.preventDefault();
                act('ability.update', {index, value: input.value, is_revealed: room.self.abilities[index].is_revealed});
            });
            reveal.addEventListener('click', () => {
                act('ability.update', {index, value: input.value, is_revealed: !room.self.abilities[index].is_revealed});
            });
        }
        // Presence updates and another player's moves must not erase a draft.
        if (reset || !nodes.dirty || nodes.input.value === cell.value) {
            nodes.input.value = cell.value;
            nodes.dirty = false;
        }
    });
}

function renderBoard() {
    const boards = new Map(room.board.map(board => [board.player_id, board]));
    const rows = room.players.flatMap(player => {
        const row = element('tr');
        row.dataset.playerId = player.id;
        row.classList.toggle('is-eliminated', player.is_eliminated);
        const name = element('th');
        name.scope = 'row';
        name.append(element('span', player.nick, 'board-name'));
        if (player.id === room.self.player_id) name.append(element('span', 'Вы', 'self-label'));
        const statuses = [];
        if (player.id === room.host_player_id) statuses.push('Ведущий');
        if (player.is_eliminated) statuses.push('Выбыл');
        if (!player.is_online) statuses.push('Не в сети');
        if (statuses.length) name.append(element('span', statuses.join(', '), 'player-status'));
        row.append(name);
        for (const kind of room.attribute_types) {
            const cell = boards.get(player.id)?.attributes[kind.value];
            const visible = Boolean(cell?.is_revealed);
            const value = element('td', undefined, visible ? 'public-value' : 'hidden-value');
            if (visible) renderNotes(value, cell.value);
            else value.textContent = room.round_id ? 'Закрыто' : 'Нет персонажа';
            value.dataset.attribute = kind.value;
            row.append(value);
        }
        if (!room.round_id) return [row];
        const abilities = element('tr', undefined, 'board-abilities');
        abilities.classList.toggle('is-eliminated', player.is_eliminated);
        const label = element('th', room.ability_type.label);
        label.scope = 'row';
        label.setAttribute('aria-label', `${player.nick}: ${room.ability_type.label}`);
        abilities.append(label);
        boards.get(player.id).abilities.forEach((cell, index) => {
            const value = element('td');
            value.colSpan = room.attribute_types.length / 2;
            value.append(element('span', `Возможность ${index + 1}`, 'ability-label'));
            const content = element('div', undefined, cell.is_revealed ? 'public-value' : 'hidden-value');
            if (cell.is_revealed) renderNotes(content, cell.value || 'Не заполнено');
            else content.textContent = 'Закрыто';
            value.append(content);
            abilities.append(value);
        });
        return [row, abilities];
    });
    byId('board-body').replaceChildren(...rows);
    byId('board-empty').hidden = rows.length > 0;
    byId('board-scroll').hidden = rows.length === 0;
    byId('player-count').textContent = `Игроков: ${room.players.length}`;
}

function renderAdmin() {
    byId('admin-panel').hidden = !room.self.is_host;
    if (!room.self.is_host) return;
    const players = room.players.map(player => ({value: player.id, label: player.nick}));
    setOptions('swap-first', players);
    setOptions('swap-second', players, 1);
    setOptions('replace-player', players);
    setOptions('eliminate-player', players);
    for (const id of ['swap-type', 'replace-type']) setOptions(id, room.attribute_types);
    validatePair();
    updateElimination();
}

function validatePair() {
    const equal = byId('swap-first').value === byId('swap-second').value;
    byId('swap-second').setCustomValidity(equal ? 'Выберите двух разных игроков.' : '');
    byId('swap-hint').textContent = room?.players.length < 2 ? 'Для обмена нужен ещё один игрок.' : 'Обмениваются только значения. Раскрытость полей сохраняется.';
}

function updateElimination() {
    const player = room?.players.find(item => item.id === byId('eliminate-player').value);
    byId('eliminate-button').textContent = player?.is_eliminated ? 'Вернуть в игру' : 'Отметить выбывшим';
    byId('eliminate-status').textContent = player?.is_eliminated ? 'Игрок отмечен выбывшим. Его можно вернуть.' : 'Выбывший остаётся в лобби и видит свою карточку.';
}

function renderControls() {
    const enabled = client.ready && !client.pending;
    const focused = document.activeElement;
    if (!enabled && root.contains(focused) && (focused.closest('fieldset') || focused.matches('.reveal-button'))) {
        suspendedFocus = focused;
    }
    const host = Boolean(room?.self.is_host);
    const started = Boolean(room?.round_id);
    byId('generate-button').disabled = !enabled || !host;
    byId('confirm-reset').disabled = !enabled || !host;
    byId('generate-button').textContent = client.pending?.type === 'round.generate' ? 'Создаём персонажей…' : started ? 'Новая игра' : 'Начать игру';
    for (const id of ['swap-form', 'replace-form', 'eliminate-form']) {
        byId(id).querySelector('fieldset').disabled = !enabled || !host || !started || (id === 'swap-form' && room.players.length < 2);
    }
    for (const {button} of personalRows.values()) button.disabled = !enabled || !started;
    for (const [index, nodes] of abilityRows) {
        const revealed = room.self.abilities[index].is_revealed;
        nodes.fieldset.disabled = !enabled || !started;
        nodes.save.disabled = !nodes.dirty;
        nodes.reveal.textContent = nodes.dirty
            ? revealed ? 'Сохранить и скрыть' : 'Сохранить и открыть'
            : revealed ? 'Скрыть' : 'Открыть';
        nodes.reveal.setAttribute('aria-pressed', String(revealed));
        nodes.reveal.setAttribute('aria-label', `${nodes.reveal.textContent}: возможность ${index + 1}`);
        nodes.fieldset.classList.toggle('is-revealed', revealed);
        nodes.hint.textContent = nodes.dirty ? 'Есть несохранённые изменения.' : revealed ? 'Видно всем игрокам.' : 'Видно только вам.';
    }
    root.setAttribute('aria-busy', String(Boolean(client.pending)));
    if (enabled && suspendedFocus) {
        if (document.activeElement === document.body && suspendedFocus.isConnected && !suspendedFocus.matches(':disabled')) {
            suspendedFocus.focus({preventScroll: true});
        }
        suspendedFocus = null;
    }
}

function act(type, payload) {
    hideError();
    byId('action-feedback').textContent = '';
    client.mutate(type, payload);
}

const client = new BunkerSocket(code, {
    onState(message) {
        const previousRound = room?.round_id;
        room = message.payload;
        byId('round-status').textContent = room.round_id ? 'Игра идёт' : 'Ожидание игры';
        byId('scenario-name').hidden = !room.scenario;
        renderNotes(byId('scenario-name'), room.scenario?.name || '');
        renderNotes(byId('scenario-text'), room.scenario?.text || (room.self.is_host ? 'Начните игру: у всех появятся персонажи и общий сценарий.' : 'Ведущий начнёт игру, когда все соберутся.'));
        if (previousRound !== room.round_id) byId('reset-confirmation').hidden = true;
        renderPersonal();
        renderAbilities(previousRound !== room.round_id);
        renderBoard();
        renderAdmin();
        renderControls();
    },
    onStatus(state, detail) {
        const labels = {connecting: 'Подключаемся…', syncing: 'Обновляем…', ready: 'На связи', offline: 'Нет связи', ended: 'Вход завершён'};
        byId('connection-status').textContent = labels[state];
        byId('connection-status').dataset.state = state;
        byId('connection-notice').hidden = state === 'ready' || (state === 'connecting' && !client.snapshot);
        byId('connection-detail').textContent = detail;
        byId('return-to-entry').hidden = state !== 'ended';
        byId('reconnect-button').hidden = !['offline', 'connecting'].includes(state) || client.terminal;
        if (state === 'ended') {
            byId('round-status').textContent = 'Игра недоступна';
            hideError();
        }
        renderControls();
    },
    onError: showError,
    onAck(command) {
        const messages = {
            'round.generate': 'Новая игра началась. Все характеристики закрыты.',
            'attribute.swap': 'Значения обменены.',
            'attribute.replace': 'Характеристика заменена.',
            'player.set_eliminated': command.payload.is_eliminated ? 'Игрок отмечен выбывшим.' : 'Игрок возвращён в игру.',
            'attribute.set_revealed': command.payload.is_revealed ? 'Характеристика открыта всем.' : 'Характеристика скрыта.',
            'ability.update': command.payload.is_revealed ? 'Возможность сохранена и открыта всем.' : 'Возможность сохранена. Видно только вам.',
        };
        byId('action-feedback').textContent = messages[command.type];
    },
});

byId('generate-button').addEventListener('click', () => {
    if (!room.round_id) act('round.generate', {});
    else {
        byId('reset-confirmation').hidden = false;
        byId('confirm-reset').focus();
    }
});
byId('confirm-reset').addEventListener('click', () => {
    byId('reset-confirmation').hidden = true;
    act('round.generate', {});
});
byId('cancel-reset').addEventListener('click', () => {
    byId('reset-confirmation').hidden = true;
    byId('generate-button').focus();
});
byId('swap-form').addEventListener('submit', event => {
    event.preventDefault();
    act('attribute.swap', {player_ids: [byId('swap-first').value, byId('swap-second').value], attribute_type: byId('swap-type').value});
});
byId('replace-form').addEventListener('submit', event => {
    event.preventDefault();
    act('attribute.replace', {player_id: byId('replace-player').value, attribute_type: byId('replace-type').value, value: byId('replacement-value').value});
});
byId('eliminate-form').addEventListener('submit', event => {
    event.preventDefault();
    const player = room.players.find(item => item.id === byId('eliminate-player').value);
    if (player) act('player.set_eliminated', {player_id: player.id, is_eliminated: !player.is_eliminated});
});
for (const id of ['swap-first', 'swap-second']) byId(id).addEventListener('change', validatePair);
byId('eliminate-player').addEventListener('change', updateElimination);
byId('dismiss-error').addEventListener('click', hideError);
byId('reconnect-button').addEventListener('click', () => client.connect());
window.addEventListener('pagehide', () => client.suspend());
window.addEventListener('pageshow', event => { if (event.persisted) client.connect(); });
window.addEventListener('offline', () => client.offline());
window.addEventListener('online', () => { if (!client.ready && !client.terminal) client.connect(); });
client.connect();

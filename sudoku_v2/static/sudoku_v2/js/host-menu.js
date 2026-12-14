// Keep each player's draft in its own controls, independently of live moves and personal preferences.
export function mountHostMenu(root, { store, config, network, bind, fillBoardOptions }) {
    const menu = root.querySelector('#host-menu');
    const players = root.querySelector('#host-players');
    const template = root.querySelector('#host-player-template');
    const createAll = root.querySelector('#host-generate-all');
    const rows = new Map();

    function addPlayer(board) {
        const row = template.content.firstElementChild.cloneNode(true);
        const name = board.name;
        const title = name === config.username ? `${name} (вы)` : name;
        row.dataset.name = name;
        row.setAttribute('aria-label', title);
        row.querySelector('.host-name').textContent = title;
        const size = row.querySelector('.host-size');
        const difficulty = row.querySelector('.host-difficulty');
        fillBoardOptions(size, difficulty, board);
        rows.set(name, { row, size, difficulty, button: row.querySelector('.host-create') });
        players.append(row);
    }

    function assignmentFor(boardName, { size, difficulty }) {
        const board = store.getBoard(boardName);
        const remove = !difficulty.value;
        if (remove && !board.generationId) return null;
        const item = remove ? { boardName, remove } : { boardName, size: Number(size.value), difficulty: difficulty.value };
        if (board.generationId && (remove || !board.completed)) item.confirmReset = board.generationId;
        return item;
    }

    function refreshButtons() {
        const busy = config.generationBusy;
        let hasChanges = false;
        for (const [name, controls] of rows) {
            const { button } = controls;
            const item = assignmentFor(name, controls);
            const remove = Boolean(item?.remove);
            hasChanges ||= Boolean(item);
            button.disabled = busy || !item;
            button.classList.toggle('is-remove', remove);
            const label = remove ? 'Удалить доску' : 'Создать';
            if (button.textContent !== label) button.textContent = label;
        }
        createAll.disabled = busy || !hasChanges;
    }

    function submit(target) {
        const assignments = [], resets = [], removals = [];
        for (const [boardName, controls] of rows) {
            if (target && boardName !== target) continue;
            const item = assignmentFor(boardName, controls);
            if (!item) continue;
            if (item.remove) removals.push(boardName);
            else if (item.confirmReset) resets.push(boardName);
            assignments.push(item);
        }
        if (!assignments.length) return;
        if (resets.length || removals.length) {
            const lines = [];
            if (resets.length) lines.push(`Создать заново — ${resets.join(', ')}`);
            if (removals.length) lines.push(`Удалить доску — ${removals.join(', ')}`);
            lines.push('', 'Прогресс на этих досках будет потерян. Продолжить?');
            if (!window.confirm(lines.join('\n'))) return;
        }
        network.requestAssignments(assignments);
    }

    bind(players, 'change', refreshButtons);
    bind(players, 'click', (event) => {
        const button = event.target.closest('.host-create');
        if (button) submit(button.closest('.host-player').dataset.name);
    });
    bind(createAll, 'click', () => submit(null));

    return function render(own, others) {
        menu.hidden = !config.isHost;
        if (menu.hidden) return;
        for (const [name, { row }] of rows) {
            if (!store.getBoard(name)) {
                row.remove();
                rows.delete(name);
            }
        }
        for (const board of [own, ...others]) if (!rows.has(board.name)) addPlayer(board);
        refreshButtons();
    };
}

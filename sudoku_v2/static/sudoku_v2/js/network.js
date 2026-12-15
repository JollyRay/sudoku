function defaultUrl() {
    return `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/sudoku-v2/`;
}
export function connectWebsocket({
    store,
    config,
    url = defaultUrl(),
    WebSocketClass = WebSocket,
    reconnect = true,
    returnToJoin = () => location.replace('/sudoku-v2/'),
    twitchTimeoutMs = 10000
}) {
    let socket, retryTimer, generationTimer, contextRetryTimer, disposed = false, attempts = 0, contextVersion = null;
    // Only tracks replies to already sent moves; disconnected edits are never queued.
    const sentEdits = new Map();
    let editSequence = 0;
    const twitchRequests = new Map();
    let twitchSequence = 0, lastTwitchSequence = 0;
    const twitchKinds = new Set(['connect_twitch', 'disconnect_twitch', 'get_twitch_status']);
    const rejectTwitch = () => {
        for (const request of twitchRequests.values()) {
            clearTimeout(request.timer);
            request.reject(new Error('Нет связи с сервером'));
        }
        twitchRequests.clear();
    };
    const requestTwitch = (kind, data = {}) => new Promise((resolve, reject) => {
        if (disposed || !config.runtime.ready) {
            reject(new Error('Нет связи с сервером'));
            return;
        }
        const sequence = ++twitchSequence, requestId = `tw-${sequence}`;
        const timer = setTimeout(() => {
            twitchRequests.delete(requestId);
            reject(new Error('Ответ Twitch задерживается. Обновите статус.'));
        }, twitchTimeoutMs);
        twitchRequests.set(requestId, { resolve, reject, timer, sequence });
        try {
            send(kind, { ...data, requestId });
        } catch (error) {
            clearTimeout(timer);
            twitchRequests.delete(requestId);
            reject(error);
        }
    });
    const receiveTwitch = (kind, data) => {
        const request = data.requestId ? twitchRequests.get(data.requestId) : null;
        if (data.requestId && !request) return;
        if (request) {
            clearTimeout(request.timer);
            twitchRequests.delete(data.requestId);
        }
        if (kind === 'error') {
            request?.reject(new Error(data.code));
            return;
        }
        if (Array.isArray(data.bindings) && (!request || request.sequence >= lastTwitchSequence) && (data.serverNow ?? 0) >= config.runtime.twitch.serverNow) {
            if (request) lastTwitchSequence = request.sequence;
            config.runtime.twitch = data;
            config.emit('twitch');
        }
        request?.resolve(data);
    };
    const status = (value) => {
        config.runtime.status = value;
        if (value !== 'connected') config.runtime.ready = false;
        config.emit();
    };
    const send = (kind, data = {}) => {
        if (!socket || socket.readyState !== 1) throw new Error('Нет подключения к серверу');
        socket.send(JSON.stringify({ kind, data }));
    };
    const flushContext = () => {
        if (!config.runtime.ready || contextVersion !== null || !config.dirtyPreferences.size) return;
        clearTimeout(contextRetryTimer);
        contextVersion = config.preferenceVersion;
        send('set_context', { ...config.toSendableContext(), generationId: store.getBoard(config.username)?.generationId ?? null });
    };
    const finishGeneration = () => {
        clearTimeout(generationTimer);
        config.runtime.pending = false;
    };
    const finishEdit = (requestId) => {
        // Servers predating move IDs reply in send order.
        const id = requestId ?? sentEdits.keys().next().value;
        const request = sentEdits.get(id);
        if (!request) return;
        clearTimeout(request.timer);
        sentEdits.delete(id);
        return request.edit;
    };
    const clearRequests = () => {
        finishGeneration();
        for (const request of sentEdits.values()) clearTimeout(request.timer);
        sentEdits.clear();
    };
    // Use the accepted board revision, since a late snapshot can be ignored.
    const unsubscribeBoard = store.subscribe(() => {
        if (!sentEdits.size) return;
        const generationId = store.getBoard(config.username)?.generationId;
        for (const [id, request] of sentEdits) {
            if (request.generationId !== generationId) finishEdit(id);
        }
    });
    const connectionFailed = () => {
        clearRequests();
        status('offline');
        socket.close();
    };
    // Every request expires ten seconds after sending, regardless of other traffic.
    const startTimer = () => setTimeout(connectionFailed, 10000);
    const open = () => {
        if (disposed) return;
        const current = new WebSocketClass(url);
        socket = current;
        status('connecting');
        current.addEventListener('open', () => {
            if (disposed || current !== socket) return;
            contextVersion = null;
            send('get_board_data');
            status('connected');
        });
        current.addEventListener('message', (event) => {
            if (disposed || current !== socket) return;
            let reply;
            try {
                reply = JSON.parse(event.data);
            } catch {
                // Leave the original request deadline in force.
                return;
            }
            if (!reply || reply.data === null) return;
            const { kind, data = {} } = reply;
            if (kind === 'twitch_status' || kind === 'error' && twitchKinds.has(data.requestKind)) {
                receiveTwitch(kind, data);
            } else if (['board_data', 'set_value', 'boards_generated'].includes(kind)) {
                const own = data.board?.name === config.username;
                const acknowledgedEdit = own && kind === 'set_value' ? finishEdit(data.requestId) : undefined;
                if (data.config?.username === config.username) {
                    clearRequests();
                    config.runtime.ready = true;
                    attempts = 0;
                } else if (kind === 'boards_generated') finishGeneration();
                store.applySnapshot(data, acknowledgedEdit);
                config.emit();
                flushContext();
            } else if (kind === 'participants_data') {
                store.applySnapshot(data);
            } else if (kind === 'bonus_applied') {
                store.applyBonusEvent(data);
            } else if (kind === 'context_data') {
                config.ackContext(data.config, contextVersion ?? -1);
                contextVersion = null;
                flushContext();
            } else if (kind === 'error') {
                if (data.requestKind === 'set_context' || ['stale_context', 'invalid_context'].includes(data.code)) {
                    contextVersion = null;
                    if (data.code === 'board_busy') {
                        clearTimeout(contextRetryTimer);
                        contextRetryTimer = setTimeout(flushContext, 250);
                    }
                } else if (['generate_board', 'generate_boards'].includes(data.requestKind)) {
                    finishGeneration();
                } else if (data.requestKind === 'set_value') {
                    const edit = finishEdit(data.requestId);
                    if (edit) store.applySnapshot({}, edit);
                }
                if (['stale_generation', 'stale_context', 'reset_required'].includes(data.code)) {
                    config.runtime.ready = false;
                    send('get_board_data');
                }
                config.emit();
            }
        });
        current.addEventListener('close', (event) => {
            if (disposed || current !== socket) return;
            clearRequests();
            rejectTwitch();
            clearTimeout(contextRetryTimer);
            contextVersion = null;
            if (event.code === 4409) {
                status('closed');
                returnToJoin();
                return;
            }
            if (event.code === 4401) {
                status('closed');
                return;
            }
            status('offline');
            if (reconnect) retryTimer = setTimeout(open, Math.min(15000, 1000 * 2 ** attempts++));
        });
    };
    const unsubscribe = config.subscribe((reason) => {
        if (reason === 'preferences') flushContext();
    });
    const requestGeneration = (kind, data) => {
        if (config.generationBusy) return false;
        config.runtime.pending = true;
        config.emit();
        try {
            send(kind, data);
            generationTimer = startTimer();
            return true;
        } catch {
            connectionFailed();
            return false;
        }
    };
    const api = {
        connectTwitch: (channel, cooldownSeconds = 0) => requestTwitch('connect_twitch', { channel, cooldownSeconds }),
        disconnectTwitch: (channel) => requestTwitch('disconnect_twitch', { channel }),
        getTwitchStatus: () => requestTwitch('get_twitch_status'),
        sendCellValue(boardName, generationId, cellIndex, value) {
            if (disposed || config.runtime.status === 'closed' || config.runtime.pending) return false;
            const edit = store.editCell(cellIndex, value);
            if (config.runtime.ready && socket?.readyState === 1) {
                try {
                    const requestId = ++editSequence;
                    send('set_value', { boardName, generationId, cellIndex, value, requestId });
                    sentEdits.set(requestId, { edit, generationId, timer: startTimer() });
                } catch {
                    connectionFailed();
                }
            }
            return true;
        },
        requestBoardGeneration(difficulty, size = 9) {
            return !config.runtime.hostName && requestGeneration('generate_board', { difficulty, size });
        },
        requestAssignments(assignments) {
            return config.isHost && requestGeneration('generate_boards', { assignments });
        },
        dispose() {
            disposed = true;
            clearTimeout(retryTimer);
            clearTimeout(contextRetryTimer);
            clearRequests();
            rejectTwitch();
            unsubscribe();
            unsubscribeBoard();
            socket?.close();
        }
    };
    open();
    return api;
}
